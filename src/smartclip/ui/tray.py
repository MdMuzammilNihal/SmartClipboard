"""The notification-area (tray) icon (UI plan M3, owner's request 2026-11-26).

What it gives the owner: proof that the app is running (it can start hidden
at login), a paused look, one click to open the window, and a small menu with
Open, Pause or Resume capture, and Quit. Quit used to be only in the settings.

Behaviour (decisions made here, to be confirmed by the owner):

- The icon stays while the app runs, whether the window is shown or hidden.
  It is removed at Quit so Windows does not keep a ghost icon.
- A left click opens the window; the menu is on the right click.
- If Windows has no notification area (rare), the app runs exactly as before.

macOS (CLAUDE.md section 18; NOT TESTED ON A MAC): the same QSystemTrayIcon is
the menu-bar item. template=True draws a one-colour icon and marks it as a
mask, so macOS tints it for a light or dark menu bar. On macOS a click on the
item opens its menu (the menu holds "Open Smart Clipboard"), so the left-click
shortcut below does not apply there; the native menu also ignores the style
sheet and the bold default entry. The Dock icon is hidden by the app's
packaging (LSUIElement) or at start-up, not here. Whether start-up
notifications show depends on the notification permission, unchecked.

SECURITY REVIEW (owner): everything shown here is fixed wording. The tooltip,
the menu and the one start-up message never contain clipboard content, item
ids or window titles. No notification is ever sent about a copied item.
"""

from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from smartclip import logsafe
from smartclip.ui import theme as themes

_log = logsafe.get_logger("tray")

ICON_SIZES = (16, 20, 24, 32, 48, 64)
# The menu bar is about 18 points tall; the larger sizes serve Retina screens.
TEMPLATE_ICON_SIZES = (16, 18, 22, 32, 36, 44)
_PAUSED_ALPHA = 0.5  # template icons show "paused" by being dimmer
_RUNNING_FILL = themes.LIGHT.accent  # the app's purple
_PAUSED_FILL = "#7a828c"  # grey: nothing is being captured

OPEN_TEXT = "Open Smart Clipboard"
PAUSE_TEXT = "Pause capture"
RESUME_TEXT = "Resume capture"
QUIT_TEXT = "Quit"
RUNNING_TIP = "Smart Clipboard"
PAUSED_TIP = "Smart Clipboard (capture paused)"
HOTKEYS_TITLE = "Smart Clipboard"
HOTKEYS_TEXT = "Some hotkeys are used by another app: "


def draw_icon(size: int, paused: bool) -> QPixmap:
    """One icon image: a clipboard on a rounded square, bars on it while paused.

    Drawn in code (no image file, no new dependency). A filled square keeps it
    visible on both a light and a dark taskbar.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill = QColor(_PAUSED_FILL if paused else _RUNNING_FILL)
    white = QColor("#ffffff")
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    corner = size * 0.24
    painter.drawRoundedRect(QRectF(0, 0, size, size), corner, corner)

    # The clipboard board, with its clip across the top edge.
    board = QRectF(size * 0.26, size * 0.22, size * 0.48, size * 0.58)
    painter.setBrush(white)
    painter.drawRoundedRect(board, size * 0.07, size * 0.07)
    clip = QRectF(size * 0.38, size * 0.14, size * 0.24, size * 0.16)
    painter.setPen(QPen(fill, max(1.0, size * 0.045)))
    painter.drawRoundedRect(clip, size * 0.05, size * 0.05)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    if paused:  # two pause bars on the board
        bar_w, bar_h = size * 0.08, size * 0.24
        top = size * 0.40
        painter.drawRoundedRect(QRectF(size * 0.37, top, bar_w, bar_h), 1, 1)
        painter.drawRoundedRect(QRectF(size * 0.55, top, bar_w, bar_h), 1, 1)
    else:  # two text lines on the board
        for y in (0.44, 0.58):
            painter.drawRoundedRect(QRectF(size * 0.34, size * y, size * 0.32, size * 0.055), 1, 1)
    painter.end()
    return pixmap


def draw_template_icon(size: int, paused: bool) -> QPixmap:
    """A one-colour (black, with transparency) clipboard for the macOS menu bar.

    macOS tints a template image to suit the menu bar, so only the shape and
    its transparency matter. Running: the clipboard with two text lines cut
    out. Paused: the same clipboard with two pause bars cut out, and dimmer.
    """
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#000000"))
    painter.drawRoundedRect(QRectF(size * 0.16, size * 0.16, size * 0.68, size * 0.78), size * 0.1, size * 0.1)
    painter.drawRoundedRect(QRectF(size * 0.34, size * 0.04, size * 0.32, size * 0.2), size * 0.06, size * 0.06)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
    if paused:
        for x in (0.34, 0.54):
            painter.drawRoundedRect(QRectF(size * x, size * 0.40, size * 0.12, size * 0.34), 1, 1)
    else:
        for y in (0.42, 0.60):
            painter.drawRoundedRect(QRectF(size * 0.30, size * y, size * 0.40, size * 0.07), 1, 1)
    if paused:
        # Dim the finished shape in one step; painting each part at half opacity
        # would leave a darker band where the clip overlaps the board.
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.fillRect(pixmap.rect(), QColor(0, 0, 0, round(255 * _PAUSED_ALPHA)))
    painter.end()
    return pixmap


def make_icon(paused: bool, template: bool = False) -> QIcon:
    """The tray icon in every size the system may ask for."""
    icon = QIcon()
    if template:
        for size in TEMPLATE_ICON_SIZES:
            icon.addPixmap(draw_template_icon(size, paused))
        icon.setIsMask(True)
        return icon
    for size in ICON_SIZES:
        icon.addPixmap(draw_icon(size, paused))
    return icon


class TrayIcon(QObject):
    """The icon, its tooltip and its right-click menu. UI thread only."""

    def __init__(
        self,
        is_paused: Callable[[], bool],
        open_window: Callable[[], None],
        toggle_pause: Callable[[], None],
        quit_app: Callable[[], None],
        current_theme: Callable[[], themes.Theme] = themes.current_theme,
        available: Callable[[], bool] = QSystemTrayIcon.isSystemTrayAvailable,
        template: bool = False,
        opens_on_click: bool = True,
    ) -> None:
        super().__init__()
        self._is_paused = is_paused
        self._open_window = open_window
        self._toggle_pause = toggle_pause
        self._quit_app = quit_app
        self._current_theme = current_theme
        self._available = available
        self._opens_on_click = opens_on_click
        self._native_menu = template

        self.icon = QSystemTrayIcon(self)
        self.menu = QMenu()
        self.open_action = QAction(OPEN_TEXT, self.menu)
        font = QFont(self.open_action.font())
        font.setBold(True)  # the default action: what a click does
        self.open_action.setFont(font)
        self.pause_action = QAction(PAUSE_TEXT, self.menu)
        self.quit_action = QAction(QUIT_TEXT, self.menu)
        self.menu.addAction(self.open_action)
        self.menu.addSeparator()
        self.menu.addAction(self.pause_action)
        self.menu.addSeparator()
        self.menu.addAction(self.quit_action)
        self.icon.setContextMenu(self.menu)

        self.open_action.triggered.connect(lambda _checked=False: self._open_window())
        self.pause_action.triggered.connect(lambda _checked=False: self._toggle_pause())
        self.quit_action.triggered.connect(lambda _checked=False: self._quit_app())
        self.icon.activated.connect(self.on_activated)
        self.menu.aboutToShow.connect(self.sync)
        self._icons = {False: make_icon(False, template), True: make_icon(True, template)}
        self.sync()

    @property
    def available(self) -> bool:
        """True if the system can show the icon."""
        return self._available()

    def start(self) -> bool:
        """Show the icon. False (and the app carries on) if there is no tray."""
        if not self.available:
            logsafe.log_event(_log, "tray_unavailable")
            return False
        self.sync()
        self.icon.show()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)  # no ghost icon left behind
        logsafe.log_event(_log, "tray_started")
        return True

    def stop(self) -> None:
        self.icon.hide()

    def sync(self, *_args: object) -> None:
        """Make the icon, tooltip and menu text match the paused state."""
        paused = self._is_paused()
        self.icon.setIcon(self._icons[paused])
        self.icon.setToolTip(PAUSED_TIP if paused else RUNNING_TIP)
        self.pause_action.setText(RESUME_TEXT if paused else PAUSE_TEXT)
        if self._native_menu:
            return  # the macOS menu bar draws its own menu
        theme = self._current_theme()
        self.menu.setStyleSheet(
            f"""
            QMenu {{
                background: {theme.card}; color: {theme.text};
                border: 1px solid {theme.border}; padding: 4px;
            }}
            QMenu::item {{ padding: 6px 22px; border-radius: 6px; }}
            QMenu::item:selected {{ background: {theme.card_selected}; color: {theme.text}; }}
            QMenu::separator {{ height: 1px; background: {theme.border}; margin: 4px 8px; }}
            """
        )

    def on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """A left click opens the window. (A double click also sends a click first.)"""
        if self._opens_on_click and reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._open_window()

    def show_hotkey_clash(self, names: list[str]) -> None:
        """Tell the owner which hotkeys another app already holds (fixed words and hotkey names)."""
        if names and self.icon.isVisible():
            self.icon.showMessage(
                HOTKEYS_TITLE,
                HOTKEYS_TEXT + ", ".join(names),
                QSystemTrayIcon.MessageIcon.Warning,
                8000,
            )
