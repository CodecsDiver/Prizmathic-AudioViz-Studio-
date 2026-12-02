"""Prizmathic application entry point: starts the bridge and loads the interface."""

import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

import frame_view  # noqa: F401  (registers the FrameView item for QML)
from bridge import Bridge
from settings import migrate_old_folders


def main() -> int:
    application = QGuiApplication(sys.argv)
    application.setApplicationName("Prizmathic")
    application.setOrganizationName("abs0lute zer0")
    application.setDesktopFileName("prismatic")
    migrate_old_folders()  # keep settings, theme, and bakes saved under the old name
    icon_path = Path(__file__).resolve().with_name("prismatic_icon.svg")
    if icon_path.is_file():
        application.setWindowIcon(QIcon(str(icon_path)))

    # "Basic" style: follows our theme colors, and custom-styled sliders still respond to the mouse
    # (Fusion ignores clicks on sliders with a custom look, which broke every slider)
    QQuickStyle.setStyle("Basic")

    interface_path = Path(__file__).resolve().with_name("Main.qml")
    if not interface_path.is_file():
        print(f"Missing interface: {interface_path}", file=sys.stderr)
        return 1

    bridge = Bridge()
    application.aboutToQuit.connect(bridge.shutdown)

    interface_engine = QQmlApplicationEngine()
    interface_engine.rootContext().setContextProperty("bridge", bridge)
    interface_engine.load(QUrl.fromLocalFile(str(interface_path)))
    if not interface_engine.rootObjects():
        print("Unable to load the Prizmathic interface.", file=sys.stderr)
        return 1

    exit_code = application.exec()
    # Close the interface before the bridge, so QML never reads a bridge that's gone
    del interface_engine
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
