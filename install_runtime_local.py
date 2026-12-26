#!/usr/bin/env python3
"""Install the Copilot runtime from a manually downloaded .tgz in this folder.

Why this exists: `python -m copilot download-runtime` downloads about
100 MB from GitHub in one go, which often gets cut on slow networks.
If the user downloads the same file with a browser (which can resume)
and puts it next to this script, we install from that local file instead
of downloading again.

Exit codes:
  0  runtime is installed (from the local file, or already cached)
  2  no usable local file found; caller should download as usual
  1  a local file was found but is corrupt/incomplete; caller may download
"""

import shutil
import sys
import tarfile
import tempfile
from pathlib import Path


def main() -> int:
    here = Path(__file__).resolve().parent
    candidates = sorted(here.glob("github-copilot-*.tgz"))
    if not candidates:
        print("[runtime] No local github-copilot-*.tgz in this folder.")
        return 2

    try:
        from copilot._cli_download import (
            _HOSTLESS_ASSETS_MARKER,
            _materialize_runtime_bundle,
            get_cache_dir,
        )
        from copilot._cli_version import (
            CLI_VERSION,
            get_cli_binary_name,
            get_runtime_platform,
        )
    except Exception as exc:  # SDK not installed yet, or layout changed
        print(f"[runtime] Cannot use the SDK installer helpers: {exc}")
        return 2

    platform = get_runtime_platform()
    expected_name = f"github-copilot-{CLI_VERSION}-{platform}.tgz"
    local_file = here / expected_name
    if not local_file.is_file():
        found = ", ".join(p.name for p in candidates)
        print(f"[runtime] Found {found}, but this SDK needs {expected_name}.")
        return 2

    wrapper_name = (
        "copilot-runtime.exe" if sys.platform == "win32" else "copilot-runtime"
    )
    pair_dir = get_cache_dir(CLI_VERSION) / "prebuilds" / platform
    required = (
        pair_dir / wrapper_name,
        pair_dir / "runtime.node",
        pair_dir / _HOSTLESS_ASSETS_MARKER,
    )
    if all(p.is_file() and p.stat().st_size > 0 for p in required):
        print(f"[runtime] Already installed at {pair_dir}, nothing to do.")
        return 0

    print(f"[runtime] Installing from local file {expected_name} "
          f"({local_file.stat().st_size / 1e6:.0f} MB), no download needed.")
    data = local_file.read_bytes()
    # Integrity check first: a cut-off download must not be installed.
    try:
        with tarfile.open(fileobj=__import__("io").BytesIO(data), mode="r:gz") as tar:
            for member in tar:
                if member.isfile():
                    extracted = tar.extractfile(member)
                    if extracted is not None:
                        while extracted.read(1024 * 1024):
                            pass
    except Exception as exc:
        print(f"[runtime] Local file is incomplete or corrupt: {exc}")
        print("[runtime] Re-download it with your browser, or let the "
              "installer download it.")
        return 1

    pair_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=pair_dir.parent, prefix=".runtime-bundle-"))
    try:
        # Use the SDK's own extraction rules so the cache layout matches
        # exactly what the SDK looks for at startup.
        _materialize_runtime_bundle(data, platform, staging)
        staged_wrapper = staging / wrapper_name
        staged_runtime = staging / "runtime.node"
        if (not staged_wrapper.is_file() or staged_wrapper.stat().st_size == 0
                or not staged_runtime.is_file()
                or staged_runtime.stat().st_size == 0):
            raise RuntimeError(
                "package does not contain a complete runtime bundle")
        (staging / _HOSTLESS_ASSETS_MARKER).write_text("1\n", encoding="ascii")
        # Compatibility alias, same as the SDK's download_cli creates.
        shutil.copyfile(staged_wrapper, staging / get_cli_binary_name())
        if pair_dir.exists():
            shutil.rmtree(pair_dir)
        staging.replace(pair_dir)
    except Exception as exc:
        shutil.rmtree(staging, ignore_errors=True)
        print(f"[runtime] Could not install from local file: {exc}")
        return 1

    print(f"[runtime] Installed to {pair_dir}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
