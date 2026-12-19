"""Drop-down lists on macOS that open downwards, in the app's style (owner's request, 2026-12-19).

Qt's default there is a square list laid over the field itself, which does not
behave like a drop-down. Windows keeps its existing look.
"""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QComboBox, QListView, QStyledItemDelegate

from smartclip.osapi import IS_MACOS


GAP = 4  # px between the field and its list


class DropDown(QComboBox):
    """A combo box whose list opens under it, or above it when there is no room."""

    def __init__(self, parent=None, is_macos: bool = IS_MACOS) -> None:
        super().__init__(parent)
        self._is_macos = is_macos

    def showPopup(self) -> None:  # noqa: N802 (Qt name)
        super().showPopup()
        if not self._is_macos:
            return
        popup = self.view().window()
        below = self.mapToGlobal(QPoint(0, self.height() + GAP))
        screen = self.screen().availableGeometry()
        if below.y() + popup.height() > screen.bottom():
            below = self.mapToGlobal(QPoint(0, -popup.height() - GAP))
        popup.move(below)


def style(box: QComboBox, is_macos: bool = IS_MACOS) -> None:
    """Prepare one drop-down, after its entries are added. Colours come from the theme."""
    if not is_macos:
        return
    view = QListView()
    box.setView(view)
    box.setItemDelegate(QStyledItemDelegate(box))  # so the style sheet draws the rows
    view.setSpacing(1)
    view.setCursor(Qt.CursorShape.PointingHandCursor)
    box.setCursor(Qt.CursorShape.PointingHandCursor)
    # The popup is its own window; without this its corners stay square.
    popup = view.window()
    popup.setWindowFlags(
        Qt.WindowType.Popup
        | Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.NoDropShadowWindowHint
    )
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
