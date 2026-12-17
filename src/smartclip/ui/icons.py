"""Icons drawn in code, for systems without the Windows icon fonts (macOS port).

On Windows the window draws its icons as characters of the Segoe Fluent Icons
or Segoe MDL2 Assets font. Those fonts do not exist on macOS. Here every icon
the window uses is a small vector drawing made with QPainter: no font file, no
image file, no new dependency, nothing to download or license.

USE_DRAWN is False on Windows, so the Windows window keeps its fonts exactly
as before. window.py asks for a drawing only when USE_DRAWN is true; tests
switch it on to check the drawn path on Windows.

NOT SEEN ON A MAC. The drawings were checked by eye on Windows only, at a few
sizes, in light and dark. They are close to, not copies of, the Windows icons.
"""

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from smartclip.osapi import IS_WINDOWS

USE_DRAWN = not IS_WINDOWS

# Each drawing is made on a 16 x 16 grid and scaled to the size asked for.
_GRID = 16.0
_STROKE = 1.35

# The Windows icon-font characters the window uses, and the drawing for each.
# window.py keeps the characters as its constants, so this is the one table
# to extend when it gains an icon.
NAME_FOR_GLYPH = {
    "": "pause",
    "": "play",
    "": "more",
    "": "pin",
    "": "view",
    "": "hide",
    "": "delete",
    "": "clear",
    "": "settings",
    "": "down",
    "": "up",
    "": "copy",
    "": "paste",
    "": "edit",
    "": "lock",
    "": "unlock",
}


def _line(p: QPainter, x1: float, y1: float, x2: float, y2: float) -> None:
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _poly(p: QPainter, *points: tuple[float, float], close: bool = False) -> None:
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(x, y)
    if close:
        path.closeSubpath()
    p.drawPath(path)


def _box(p: QPainter, x: float, y: float, w: float, h: float, r: float = 1.2) -> None:
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def _filled(p: QPainter, draw: Callable[[], None], colour: QColor) -> None:
    p.save()
    p.setBrush(colour)
    draw()
    p.restore()


def _pause(p: QPainter, c: QColor) -> None:
    _filled(p, lambda: (_box(p, 4.5, 3, 2.6, 10, 0.8), _box(p, 8.9, 3, 2.6, 10, 0.8)), c)


def _play(p: QPainter, c: QColor) -> None:
    _filled(p, lambda: _poly(p, (5, 3), (13, 8), (5, 13), close=True), c)


def _more(p: QPainter, c: QColor) -> None:
    _filled(p, lambda: [p.drawEllipse(QPointF(x, 8), 1.25, 1.25) for x in (3.5, 8, 12.5)], c)


def _pin(p: QPainter, c: QColor) -> None:
    _poly(p, (6, 2.5), (10, 2.5), (9.6, 7), (11.8, 9), (4.2, 9), (6.4, 7), close=True)
    _line(p, 8, 9, 8, 14)


def _eye(p: QPainter) -> None:
    path = QPainterPath(QPointF(2.2, 8))
    path.quadTo(8, 2.6, 13.8, 8)
    path.quadTo(8, 13.4, 2.2, 8)
    p.drawPath(path)
    p.drawEllipse(QPointF(8, 8), 2.1, 2.1)


def _view(p: QPainter, c: QColor) -> None:
    _eye(p)


def _hide(p: QPainter, c: QColor) -> None:
    _eye(p)
    _line(p, 3.4, 12.8, 12.6, 3.2)


def _delete(p: QPainter, c: QColor) -> None:
    _line(p, 3, 4.5, 13, 4.5)
    _poly(p, (6, 4.5), (6, 3), (10, 3), (10, 4.5))
    _poly(p, (4.5, 4.5), (5.3, 13.5), (10.7, 13.5), (11.5, 4.5))
    _line(p, 7, 7, 7, 11)
    _line(p, 9, 7, 9, 11)


def _clear(p: QPainter, c: QColor) -> None:
    _line(p, 4.5, 4.5, 11.5, 11.5)
    _line(p, 11.5, 4.5, 4.5, 11.5)


def _settings(p: QPainter, c: QColor) -> None:
    p.drawEllipse(QPointF(8, 8), 4.3, 4.3)
    p.drawEllipse(QPointF(8, 8), 1.6, 1.6)
    p.save()
    pen = QPen(p.pen())
    pen.setWidthF(2.2)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    p.setPen(pen)
    for step in range(8):  # eight teeth around the ring
        p.save()
        p.translate(8, 8)
        p.rotate(step * 45)
        _line(p, 0, -5.4, 0, -6.9)
        p.restore()
    p.restore()


def _down(p: QPainter, c: QColor) -> None:
    _poly(p, (4, 6), (8, 10), (12, 6))


def _up(p: QPainter, c: QColor) -> None:
    _poly(p, (4, 10), (8, 6), (12, 10))


def _copy(p: QPainter, c: QColor) -> None:
    _box(p, 2.5, 5.5, 8, 8)
    _poly(p, (5.5, 5), (5.5, 2.5), (13.5, 2.5), (13.5, 10.5), (11, 10.5))


def _paste(p: QPainter, c: QColor) -> None:
    _box(p, 3, 3.5, 10, 10.5, 1.5)
    _filled(p, lambda: _box(p, 5.5, 2, 5, 3, 1), c)
    _line(p, 5.5, 8.3, 10.5, 8.3)
    _line(p, 5.5, 10.8, 9, 10.8)


def _edit(p: QPainter, c: QColor) -> None:
    _poly(p, (3, 13), (3.6, 10), (10.5, 3.1), (12.9, 5.5), (6, 12.4), close=True)
    _line(p, 9, 4.6, 11.4, 7)


def _lock_body(p: QPainter) -> None:
    _box(p, 3.5, 7, 9, 6.5)


def _lock(p: QPainter, c: QColor) -> None:
    _lock_body(p)
    shackle = QPainterPath(QPointF(5.5, 7))
    shackle.lineTo(5.5, 5)
    shackle.arcTo(QRectF(5.5, 2.5, 5, 5), 180, -180)
    shackle.lineTo(10.5, 7)
    p.drawPath(shackle)


def _unlock(p: QPainter, c: QColor) -> None:
    _lock_body(p)
    shackle = QPainterPath(QPointF(5.5, 7))
    shackle.lineTo(5.5, 5)
    shackle.arcTo(QRectF(5.5, 2.5, 5, 5), 180, -150)  # stops short: the shackle is open
    p.drawPath(shackle)


_DRAWINGS: dict[str, Callable[[QPainter, QColor], None]] = {
    "pause": _pause,
    "play": _play,
    "more": _more,
    "pin": _pin,
    "view": _view,
    "hide": _hide,
    "delete": _delete,
    "clear": _clear,
    "settings": _settings,
    "down": _down,
    "up": _up,
    "copy": _copy,
    "paste": _paste,
    "edit": _edit,
    "lock": _lock,
    "unlock": _unlock,
}

NAMES = tuple(_DRAWINGS)


def paint(painter: QPainter, name: str, rect: QRectF, colour: QColor) -> None:
    """Draw the named icon, fitted into `rect` (kept square, centred) in `colour`."""
    draw = _DRAWINGS[name]
    side = min(rect.width(), rect.height())
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    painter.scale(side / _GRID, side / _GRID)
    pen = QPen(colour, _STROKE)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    draw(painter, colour)
    painter.restore()


def draw_glyph(painter: QPainter, rect: QRectF | object, glyph: str) -> None:
    """Draw the icon for an icon-font character in the painter's current pen colour."""
    area = QRectF(rect)  # accepts the QRect the delegate has
    paint(painter, NAME_FOR_GLYPH[glyph], area, painter.pen().color())


def pixmap(name: str, size: int, colour: QColor, ratio: float = 2.0) -> QPixmap:
    """The icon as an image `size` logical pixels square, sharp at `ratio` times that."""
    pix = QPixmap(round(size * ratio), round(size * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    paint(painter, name, QRectF(0, 0, size, size), colour)
    painter.end()
    return pix


def icon(name: str, normal: QColor, hover: QColor | None = None, size: int = 16) -> QIcon:
    """A QIcon for a button: `normal`, and `hover` while the pointer is over it."""
    result = QIcon()
    result.addPixmap(pixmap(name, size, normal), QIcon.Mode.Normal)
    result.addPixmap(pixmap(name, size, hover or normal), QIcon.Mode.Active)
    result.addPixmap(pixmap(name, size, QColor(normal.red(), normal.green(), normal.blue(), 90)), QIcon.Mode.Disabled)
    return result
