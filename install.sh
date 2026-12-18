#!/bin/sh
# install.sh: one-command setup on macOS.
# Creates the virtual environment in .venv (with uv when available,
# otherwise python3 -m venv), installs requirements.txt and links the
# mcremote command into ~/.local/bin.
set -e
root="$(cd "$(dirname "$0")" && pwd)"
cd "$root"
if command -v uv >/dev/null 2>&1; then
  uv venv --allow-existing --python 3.12 .venv
  uv pip install --python .venv/bin/python -r requirements.txt
else
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
chmod +x bin/mcremote
mkdir -p "$HOME/.local/bin"
ln -sf "$root/bin/mcremote" "$HOME/.local/bin/mcremote"
echo "Installed. Run: mcremote start"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) echo "Add ~/.local/bin to your PATH to use mcremote from any folder." ;;
esac
