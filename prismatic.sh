#!/usr/bin/env bash
# Starts Prizmathic from its own folder. The desktop icon runs this.
# Desktop launchers often lack ~/.local/bin in PATH, which is where uv usually lives.
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
cd "$(dirname "$(readlink -f "$0")")" || exit 1
exec uv run main.py
