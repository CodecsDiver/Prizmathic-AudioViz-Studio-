"""FrameView: a QML item that shows the visualizer's latest frame, fitted or filled."""

from PySide6.QtCore import Property, QRectF, Signal
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQml import QmlElement
from PySide6.QtQuick import QQuickPaintedItem

# QML code uses this item after:  import Prismatic.Visuals
QML_IMPORT_NAME = "Prismatic.Visuals"
QML_IMPORT_MAJOR_VERSION = 1


@QmlElement
class FrameView(QQuickPaintedItem):
    """Paints one image centered: "fit" shows all of it, "fill" covers the item (cropping the edges)."""

    fillModeChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_image = QImage()
        self.fill_mode = "fit"

    def get_fill_mode(self):
        return self.fill_mode

    def set_fill_mode(self, mode):
        if mode != self.fill_mode:
            self.fill_mode = mode
            self.fillModeChanged.emit()
            self.update()

    fillMode = Property(str, get_fill_mode, set_fill_mode, notify=fillModeChanged)

    def show_frame(self, image):
        """Swap in a new frame and repaint."""
        self.current_image = image
        self.update()

    def clear(self):
        """Show nothing."""
        self.current_image = QImage()
        self.update()

    def paint(self, painter):
        if self.current_image.isNull():
            return
        image_width, image_height = self.current_image.width(), self.current_image.height()
        width_scale, height_scale = self.width() / image_width, self.height() / image_height
        scale = max(width_scale, height_scale) if self.fill_mode == "fill" else min(width_scale, height_scale)
        target_width, target_height = image_width * scale, image_height * scale
        target_rect = QRectF((self.width() - target_width) / 2, (self.height() - target_height) / 2, target_width, target_height)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setClipRect(QRectF(0, 0, self.width(), self.height()))
        painter.drawImage(target_rect, self.current_image)
