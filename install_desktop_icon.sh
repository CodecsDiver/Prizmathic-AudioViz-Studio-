#!/usr/bin/env bash
# Puts a Prizmathic icon on your Desktop and in your app menu. Run once: ./install_desktop_icon.sh
set -e
project_folder="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
desktop_folder="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
menu_folder="$HOME/.local/share/applications"
chmod +x "$project_folder/prismatic.sh"
mkdir -p "$desktop_folder" "$menu_folder"

launcher_text="[Desktop Entry]
Type=Application
Name=Prizmathic
Comment=Run and tune Python visualizers with music
Exec=\"$project_folder/prismatic.sh\"
Icon=$project_folder/prismatic_icon.svg
Terminal=false
Categories=Graphics;AudioVideo;"

echo "$launcher_text" > "$desktop_folder/prismatic.desktop"
echo "$launcher_text" > "$menu_folder/prismatic.desktop"
chmod +x "$desktop_folder/prismatic.desktop" "$menu_folder/prismatic.desktop"
# Some desktops (GNOME, KDE) also want the launcher marked as trusted
gio set "$desktop_folder/prismatic.desktop" metadata::trusted true 2>/dev/null || true
echo "Prizmathic icon added to $desktop_folder and your app menu."
