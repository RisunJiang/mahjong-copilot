#!/usr/bin/env bash
# Mahjong Copilot - one-click setup (Ubuntu)
# Usage:  bash install-ubuntu.sh
set -u
cd "$(dirname "$0")"

echo "============================================"
echo " Mahjong Copilot - one-click setup (Ubuntu)"
echo "============================================"
echo

# --- 1. Check for Python 3.11+ ---
have_python=0
if command -v python3 >/dev/null 2>&1; then
  if python3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,11) else 1)"; then
    have_python=1
  fi
fi

if [ "$have_python" -eq 0 ]; then
  echo "Python 3.11+ not found. Installing via apt (will ask for your password)..."
  sudo apt-get update
  sudo apt-get install -y python3 python3-venv python3-pip
  if ! python3 -c "import sys; raise SystemExit(0 if sys.version_info>=(3,11) else 1)"; then
    echo
    echo "Python is still missing or too old. Your Ubuntu may be an old release."
    echo "Please upgrade Ubuntu, or install Python 3.12 from https://www.python.org/downloads/"
    exit 1
  fi
fi
echo "Found: $(python3 --version)"
echo

# --- 2. Create virtual environment ---
if [ ! -d .venv ]; then
  echo "Creating virtual environment .venv ..."
  if ! python3 -m venv .venv; then
    echo "venv creation failed, installing python3-venv and retrying..."
    sudo apt-get install -y python3-venv
    python3 -m venv .venv || { echo "Still failed, stopping."; exit 1; }
  fi
else
  echo "Virtual environment .venv already exists, skipping."
fi

# --- 3. Install Copilot SDK + runtime + CLI login (real mode) ---
real_mode=0
echo
read -r -p "Install GitHub Copilot SDK for real Copilot mode? [y/N] " ans
case "$ans" in
  y|Y)
    if .venv/bin/python -m pip install github-copilot-sdk; then
      echo "Checking for a manually downloaded runtime package in this folder..."
      runtime_ok=0
      if .venv/bin/python install_runtime_local.py; then
        runtime_ok=1
      else
        echo "Downloading Copilot runtime (about 100 MB from GitHub)..."
        if .venv/bin/python -m copilot download-runtime || .venv/bin/python -m copilot download-runtime; then
          runtime_ok=1
        else
          echo "Runtime download did not finish (network cut is common)."
          echo "Or download the .tgz with your browser, put it in this folder,"
          echo "and run install again; it will use the local file."
          echo "Mock mode below still works without the runtime."
        fi
      fi
      if [ "$runtime_ok" -eq 1 ]; then
        echo "SDK and runtime installed."
        copilot_exe="$(command -v copilot || true)"
        if [ -z "$copilot_exe" ] && [ -x "$HOME/.local/bin/copilot" ]; then
          copilot_exe="$HOME/.local/bin/copilot"
        fi
        if [ -z "$copilot_exe" ]; then
          echo
          echo "Real mode also needs the Copilot CLI once, for login"
          echo "(needs your own Copilot subscription)."
          read -r -p "Install Copilot CLI now? [y/N] " cli_ans
          case "$cli_ans" in
            y|Y)
              if curl -fsSL https://gh.io/copilot-install | bash; then
                copilot_exe="$(command -v copilot || true)"
                if [ -z "$copilot_exe" ] && [ -x "$HOME/.local/bin/copilot" ]; then
                  copilot_exe="$HOME/.local/bin/copilot"
                fi
              fi
              ;;
          esac
        fi
        if [ -n "$copilot_exe" ]; then
          echo "Copilot CLI found: $copilot_exe"
          read -r -p "Log in to Copilot now? [Y/n] (n only if you are sure you already logged in) " logged_ans
          case "$logged_ans" in
            n|N) real_mode=1 ;;
            *)
              echo "Logging in now. Follow the on-screen code in your browser."
              if "$copilot_exe" login --device-code; then
                real_mode=1
              else
                echo "Login did not finish. Mock mode below still works;"
                echo "run copilot login --device-code later."
              fi
              ;;
          esac
        else
          echo "Copilot CLI not installed. Mock mode below still works."
        fi
      fi
    else
      echo "SDK install FAILED. Mock mode below still works."
    fi
    ;;
esac

# --- 4. Start the bridge (real mode if login done, else mock) ---
echo
if [ "$real_mode" -eq 1 ]; then
  echo "Starting mahjong bridge in REAL Copilot mode."
  echo "Open this address in your browser:  http://127.0.0.1:8765/"
  echo "Keep this terminal open while playing. Press Ctrl+C to stop."
  echo "Next time just run: bash start-ubuntu.sh (no install needed)."
  echo
  exec .venv/bin/python bridge.py
else
  echo "Starting mahjong bridge in MOCK mode (no Copilot account needed)."
  echo "Open this address in your browser:  http://127.0.0.1:8765/"
  echo "Keep this terminal open while playing. Press Ctrl+C to stop."
  echo "Next time just run: bash start-ubuntu.sh (no install needed)."
  echo
  exec .venv/bin/python bridge.py --mock
fi
