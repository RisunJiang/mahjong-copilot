#!/usr/bin/env python3
"""Mahjong Copilot bridge.

Serves mahjong.html on 127.0.0.1 and answers POST /api/decide.
Real mode uses the official github-copilot-sdk with the locally logged-in
user (use_logged_in_user=True) and a minimal-permission sandbox session
per seat (separate sessions so one seat's hand never enters another
seat's conversation history).

Mock mode (--mock) needs no login and no SDK: a small heuristic returns a
legal decision with a thinking string, for offline end-to-end testing.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
HTML_FILE = HERE / "mahjong.html"


# ---------------------------------------------------------------- mock ----
def mock_decide(payload: dict[str, Any]) -> dict[str, Any]:
    legal = payload.get("legalActions") or []
    if not legal:
        return {"thinking": "没有合法动作。", "action": "过", "tile": None}
    for wanted in ("胡", "自摸"):
        for a in legal:
            if a.get("action") == wanted:
                return {"thinking": f"能{wanted}就{wanted}，不犹豫。",
                        "action": wanted, "tile": a.get("tile")}
    discards = [a for a in legal if a.get("action") == "打出"]
    if discards:
        hand = [t.get("id") for t in payload.get("myHand") or []]
        def score(a: dict[str, Any]) -> float:
            t = a.get("tile")
            s = 0.0
            n = hand.count(t)
            s += 2.2 if n == 1 else 0.6 if n == 2 else -1.5
            if isinstance(t, int) and t < 27:
                for d in (-2, -1, 1, 2):
                    if t + d in hand and (t + d) // 9 == t // 9:
                        s -= 1.7 if abs(d) == 1 else 0.55
            elif isinstance(t, int):
                s += 0.9
            return s
        best = max(discards, key=score)
        return {"thinking": f"（mock 启发式）{best.get('tileName')} 最孤张，先打它。",
                "action": "打出", "tile": best.get("tile")}
    for wanted in ("杠", "碰", "吃"):
        for a in legal:
            if a.get("action") == wanted:
                return {"thinking": f"（mock）有{wanted}就{wanted}。",
                        "action": wanted, "tile": a.get("tile")}
    a = legal[0]
    return {"thinking": "（mock）没有更好的选择。", "action": a.get("action"),
            "tile": a.get("tile")}


# ------------------------------------------------------------- copilot ----
class CopilotBridge:
    """One CopilotClient, one sandboxed session per seat."""

    def __init__(self, model: str = "") -> None:
        self.model = model
        self.usable_ids: list[str] = []
        self._client: Any = None
        self._sessions: dict[int, Any] = {}
        self._lock = asyncio.Lock()
        self._init_lock = asyncio.Lock()
        self.status = "not started"

    async def ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        async with self._init_lock:
            if self._client is not None:
                return self._client
            return await self._start_client()

    async def _start_client(self) -> Any:
        from copilot import CopilotClient, RuntimeConnection

        env = dict(os.environ)
        env["COPILOT_AUTO_UPDATE"] = "false"
        client = CopilotClient(
            connection=RuntimeConnection.for_stdio(),
            use_logged_in_user=True,
            env=env,
            log_level="error",
        )
        await asyncio.wait_for(client.start(), timeout=30)
        # Three-layer verification: auth status + usable model list.
        auth = await asyncio.wait_for(client.get_auth_status(), timeout=15)
        # SDK field is is_authenticated (generated dataclass), not the
        # camelCase wire name; accept both across SDK versions.
        is_authenticated = getattr(auth, "is_authenticated", None)
        if is_authenticated is None:
            is_authenticated = getattr(auth, "isAuthenticated", False)
        if not is_authenticated:
            await client.stop()
            raise RuntimeError(
                "本机尚未登录 Copilot，请先安装 Copilot CLI（Windows: winget install GitHub.Copilot），再执行 copilot login --device-code")
        models = await asyncio.wait_for(client.list_models(), timeout=15)
        usable = [m for m in models
                  if getattr(getattr(m, "policy", None), "state", None) != "disabled"]
        if not usable:
            await client.stop()
            raise RuntimeError("当前账号没有可用模型（list_models 为空或全部被策略禁用）")
        usable_ids = [getattr(m, "id", None) or getattr(m, "name", "")
                      for m in usable]
        self.usable_ids = usable_ids
        if self.model and self.model not in usable_ids:
            print(f"[bridge] 模型 {self.model} 不在可用列表里，改用第一个：{usable_ids[0]}")
            self.model = ""
        if not self.model:
            self.model = usable_ids[0]
        self._client = client
        self.status = f"ok, model={self.model}"
        print(f"[bridge] Copilot 已登录，可用模型 {len(usable)} 个，使用模型：{self.model}")
        print("[bridge] 可用模型列表（游戏画面上方下拉框里也能选）：")
        for mid in usable_ids:
            mark = "  <- 当前使用" if mid == self.model else ""
            print(f"[bridge]   {mid}{mark}")
        return client

    async def _session(self, seat: int) -> Any:
        if seat in self._sessions:
            return self._sessions[seat]
        from copilot.rpc import PermissionDecisionReject

        client = await self.ensure_client()
        session = await asyncio.wait_for(
            client.create_session(
                model=self.model,
                system_message={"mode": "append", "content": (
                    "你是一名麻将玩家，目标是尽快和牌并多赢筹码。每次收到一个 JSON 局面，"
                    "先读 rules 字段里的本局规则（国标含完整81番表，计分以rules为准，不要按其它版本估算），再结合自己的手牌、副露、四家弃牌和牌墙剩余张数做决定，"
                    "只能从 legalActions 里选一个动作。wildTiles 是万能牌（混儿），可代替任何一张牌，"
                    "一般不要打出。考虑向听数和有效牌张数，也要留意别家可能听牌、避免放炮。"
                    "只输出一个 JSON 对象，不要输出其它文字，格式："
                    '{"thinking":"简短中文思考说明","action":"动作名","tile":牌的id数字或null}。'
                    "打出/碰/杠/吃时 tile 必须是 legalActions 里对应的牌 id。"
                )},
                tools=[],
                available_tools=[],  # no host file/shell tools
                on_permission_request=lambda req, inv: PermissionDecisionReject(),
                skip_custom_instructions=True,
                enable_config_discovery=False,
                enable_file_hooks=False,
                enable_session_store=False,
                enable_skills=False,
                plugin_directories=[],
                mcp_servers={},
                disabled_mcp_servers=["github-mcp-server", "playwright", "fetch", "time"],
                # NOTE: never pass enable_managed_settings=False.
            ),
            timeout=30,
        )
        self._sessions[seat] = session
        return session

    async def decide(self, payload: dict[str, Any]) -> dict[str, Any]:
        async with self._lock:
            seat = int(payload.get("seat", 0))
            session = await self._session(seat)
            prompt = ("局面 JSON 如下，请选一个合法动作，只输出 JSON：\n"
                      + json.dumps(payload, ensure_ascii=False))
            try:
                resp = await asyncio.wait_for(
                    session.send_and_wait(prompt, timeout=55), timeout=60)
            except BaseException:
                bad = self._sessions.pop(seat, None)
                if bad is not None:
                    for coro in (bad.abort(), bad.disconnect()):
                        try:
                            await asyncio.wait_for(coro, timeout=3)
                        except Exception:
                            pass
                raise
            data = getattr(resp, "data", None)
            text = getattr(data, "content", "") or ""
            return parse_decision(text)

    async def set_model(self, name: str) -> str:
        """Switch model for subsequent decisions; old sessions are dropped
        because a session is bound to the model it was created with."""
        async with self._lock:
            await self.ensure_client()
            if name not in self.usable_ids:
                raise ValueError(f"模型 {name} 不在可用列表里")
            if name != self.model:
                self.model = name
                old = list(self._sessions.values())
                self._sessions.clear()
                for sess in old:
                    try:
                        await asyncio.wait_for(sess.disconnect(), timeout=3)
                    except Exception:
                        pass
                self.status = f"ok, model={self.model}"
                print(f"[bridge] Copilot 模型已切换为：{self.model}")
            return self.model

    async def close(self) -> None:
        if self._client is not None:
            try:
                await asyncio.wait_for(self._client.stop(), timeout=10)
            except Exception:
                pass
            self._client = None


def parse_decision(text: str) -> dict[str, Any]:
    text = re.sub(r"```(?:json)?", "", text).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError(f"模型回复不是 JSON：{text[:200]}")
    obj = json.loads(m.group(0))
    return {"thinking": str(obj.get("thinking", "")),
            "action": obj.get("action"), "tile": obj.get("tile"),
            # Raw model reply, shown verbatim in the chat panel.
            "raw": text.strip()[:2000]}


# ---------------------------------------------------------------- http ----
class Bridge:
    def __init__(self, mock: bool, model: str) -> None:
        self.mock = mock
        self.copilot = None if mock else CopilotBridge(model)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def startup_check(self) -> None:
        if self.mock:
            print("[bridge] mock 模式：不用 Copilot、不用登录，启发式决策。")
            return
        fut = asyncio.run_coroutine_threadsafe(
            self.copilot.ensure_client(), self.loop)
        try:
            fut.result(timeout=60)
        except Exception as exc:  # keep serving; frontend falls back
            self.copilot.status = f"error: {exc}"
            print(f"[bridge] Copilot 核验失败：{exc}")
            print("[bridge] 页面仍可打开，Copilot 决策会回退内置 AI。"
                  "请按 README 登录后重启 bridge.py。")

    def decide(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.mock:
            result = mock_decide(payload)
            result["raw"] = json.dumps(
                {k: result[k] for k in ("thinking", "action", "tile")},
                ensure_ascii=False)
            return result
        fut = asyncio.run_coroutine_threadsafe(
            self.copilot.decide(payload), self.loop)
        return fut.result(timeout=65)

    def models(self) -> dict[str, Any]:
        if self.mock:
            return {"mock": True, "current": "", "models": []}
        fut = asyncio.run_coroutine_threadsafe(
            self.copilot.ensure_client(), self.loop)
        fut.result(timeout=60)  # raises if not logged in
        return {"mock": False, "current": self.copilot.model,
                "models": self.copilot.usable_ids}

    def set_model(self, name: str) -> dict[str, Any]:
        if self.mock:
            raise ValueError("练习模式没有模型可选")
        fut = asyncio.run_coroutine_threadsafe(
            self.copilot.set_model(name), self.loop)
        current = fut.result(timeout=65)
        return {"mock": False, "current": current,
                "models": self.copilot.usable_ids}


def make_handler(bridge: Bridge):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quieter logs
            print("[bridge]", fmt % args)

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            # Deliberately no Access-Control-Allow-Origin: same-origin only.
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict[str, Any]) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin", "")
            host = self.headers.get("Host", "")
            return not origin or origin in (f"http://{host}", f"https://{host}")

        def do_GET(self) -> None:
            if self.path == "/favicon.ico":
                # Browsers ask for a site icon; answer with a mahjong tile
                # instead of logging a 404.
                icon = ("<svg xmlns='http://www.w3.org/2000/svg' "
                        "viewBox='0 0 100 100'><text y='.9em' "
                        "font-size='90'>🀄</text></svg>").encode("utf-8")
                self._send(200, icon, "image/svg+xml")
            elif self.path in ("/", "/mahjong.html"):
                if not HTML_FILE.exists():
                    self._json(404, {"error": "mahjong.html not found next to bridge.py"})
                    return
                self._send(200, HTML_FILE.read_bytes(),
                           "text/html; charset=utf-8")
            elif self.path == "/api/health":
                self._json(200, {"ok": True, "mock": bridge.mock,
                                 "copilot": "mock" if bridge.mock
                                 else bridge.copilot.status})
            elif self.path == "/api/models":
                try:
                    self._json(200, bridge.models())
                except Exception as exc:
                    self._json(200, {"mock": bridge.mock, "current": "",
                                     "models": [], "error": str(exc)})
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path not in ("/api/decide", "/api/model"):
                self._json(404, {"error": "not found"})
                return
            if not self._origin_ok():
                self._json(403, {"error": "cross-origin request forbidden"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/model":
                    result = bridge.set_model(str(payload.get("model", "")))
                else:
                    result = bridge.decide(payload)
                self._json(200, result)
            except Exception as exc:
                self._json(502, {"error": str(exc)})

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="Mahjong Copilot bridge")
    ap.add_argument("--mock", action="store_true",
                    help="offline heuristic mode, no Copilot login needed")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default=os.environ.get("COPILOT_MODEL", ""),
                    help="model id; default: first usable model")
    args = ap.parse_args()

    bridge = Bridge(mock=args.mock, model=args.model)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(bridge))
    print(f"[bridge] 打开浏览器访问 http://127.0.0.1:{args.port}/  （Ctrl+C 停止）")
    # Verify Copilot login in the background so the page loads at once;
    # the page polls /api/models and greys out Copilot seats until the
    # check passes (or permanently if not logged in).
    threading.Thread(target=bridge.startup_check, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[bridge] 已停止。")


if __name__ == "__main__":
    main()
