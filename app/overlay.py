"""The popup: a small dark pill near the bottom of the screen. It never takes keyboard focus."""
import math
from collections import deque

from PySide6.QtCore import QPointF, QPropertyAnimation, QEasingCurve, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

MODES = {"auto": "Auto", "english": "English", "hinglish": "Hinglish"}

BG = QColor(24, 25, 28, 246)
LINE = QColor(255, 255, 255, 28)
TEXT = QColor(242, 243, 245)
MUTED = QColor(158, 162, 170)
CHIP = QColor(255, 255, 255, 18)
CHIP_HOVER = QColor(255, 255, 255, 36)
LIVE = QColor(255, 138, 76)
ERROR = QColor(255, 120, 120)

WIDTH, HEIGHT, MARGIN = 620, 64, 16  # margin leaves room for the shadow
BARS = 14


class Overlay(QWidget):
    finish = Signal()
    cancel = Signal()
    next_mode = Signal()

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setFixedSize(WIDTH + 2 * MARGIN, HEIGHT + 2 * MARGIN)
        self.setWindowTitle("Vocanto")
        self.font_main = QFont("Segoe UI Variable Text", 11)
        self.font_main.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Nirmala UI"])
        self.font_chip = QFont(self.font_main)
        self.font_chip.setPointSizeF(9.5)
        self.font_chip.setWeight(QFont.DemiBold)
        self.levels = deque([0.0] * BARS, BARS)
        self.level = 0.0
        self.text, self.state, self.mode = "", "listening", "auto"
        self.hover = None
        self.drag = None
        self.moved_to = None
        self.frame = QTimer(self, interval=33, timeout=self._tick)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self, duration=130)
        self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.hide_timer = QTimer(self, singleShot=True, timeout=self._fade_out)
        self.fade.finished.connect(lambda: self.windowOpacity() < 0.05 and self.hide())

    # --- driven by the app ---
    def open(self, mode):
        self.hide_timer.stop()
        self.mode, self.text, self.state, self.level = mode, "", "listening", 0.0
        self.levels.extend([0.0] * BARS)
        self._place()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
        self._fade_to(1.0)
        self.frame.start()

    def close_soon(self, error=""):
        self.frame.stop()
        if error:
            self.state, self.text = "error", error
            self.update()
        self.hide_timer.start(3500 if error else 0)

    def set_level(self, rms):
        loudness = (20 * math.log10(rms + 1e-6) + 58) / 48  # -58 dB (room noise) to -10 dB (loud voice)
        self.level = max(self.level, min(1.0, max(0.0, loudness)))

    def set_text(self, text, state="listening"):
        self.text, self.state = text, state
        self.update()

    def set_mode(self, mode):
        self.mode = mode
        self.update()

    # --- placement and animation ---
    def _place(self):
        if self.moved_to:
            self.move(self.moved_to)
            return
        area = (QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()).availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 24)

    def _fade_to(self, value):
        self.fade.stop()
        self.fade.setStartValue(self.windowOpacity())
        self.fade.setEndValue(value)
        self.fade.start()

    def _fade_out(self):
        self._fade_to(0.0)

    def _tick(self):
        self.levels.append(self.level)
        self.level *= 0.6
        self.update()

    # --- layout ---
    def _rects(self):
        m, cy = MARGIN, MARGIN + HEIGHT / 2
        chip_w = QFontMetricsF(self.font_chip).horizontalAdvance(MODES[self.mode]) + 26
        close = QRectF(m + WIDTH - 46, cy - 16, 32, 32)
        done = QRectF(close.left() - 38, cy - 16, 32, 32)
        chip = QRectF(done.left() - chip_w - 8, cy - 15, chip_w, 30)
        return {"close": close, "done": done, "chip": chip}

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        body = QRectF(MARGIN, MARGIN, WIDTH, HEIGHT)
        p.setPen(Qt.NoPen)
        for i in range(MARGIN, 0, -2):  # soft shadow
            p.setBrush(QColor(0, 0, 0, 5))
            p.drawRoundedRect(body.adjusted(-i, -i + 4, i, i), 20 + i, 20 + i)
        p.setPen(QPen(LINE, 1))
        p.setBrush(BG)
        p.drawRoundedRect(body, 20, 20)
        rects, cy = self._rects(), body.center().y()

        p.setPen(Qt.NoPen)
        p.setBrush(ERROR if self.state == "error" else LIVE)
        x = body.left() + 22
        for v in self.levels:
            h = 4 + 26 * (0 if self.state == "error" else v)
            p.drawRoundedRect(QRectF(x, cy - h / 2, 3, h), 1.5, 1.5)
            x += 6

        left = x + 14
        area = QRectF(left, body.top(), rects["chip"].left() - 14 - left, HEIGHT)
        p.setFont(self.font_main)
        if self.text:
            p.setPen(ERROR if self.state == "error" else MUTED if self.state == "typed" else TEXT)
            # Keep the newest words in view.
            side = Qt.ElideRight if self.state == "error" else Qt.ElideLeft
            shown = p.fontMetrics().elidedText(self.text, side, int(area.width()))
        else:
            p.setPen(MUTED)
            shown = "Listening… tap Shift to finish"
        p.drawText(area, Qt.AlignVCenter | Qt.AlignLeft, shown)

        for name, r in rects.items():
            p.setPen(Qt.NoPen)
            p.setBrush(CHIP_HOVER if self.hover == name else CHIP if name == "chip" else Qt.transparent)
            p.drawRoundedRect(r, 15, 15)
        p.setFont(self.font_chip)
        p.setPen(TEXT)
        p.drawText(rects["chip"], Qt.AlignCenter, MODES[self.mode])
        pen = QPen(TEXT, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        c = rects["done"].center()
        tick = QPainterPath(c + QPointF(-6, 0))
        tick.lineTo(c + QPointF(-2, 4))
        tick.lineTo(c + QPointF(6, -5))
        p.drawPath(tick)
        c = rects["close"].center()
        p.setPen(QPen(MUTED, 1.8, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(c + QPointF(-5, -5), c + QPointF(5, 5))
        p.drawLine(c + QPointF(-5, 5), c + QPointF(5, -5))

    # --- mouse ---
    def _hit(self, pos):
        return next((n for n, r in self._rects().items() if r.contains(pos)), None)

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.moved_to = e.globalPosition().toPoint() - self.drag
            self.move(self.moved_to)
            return
        hover = self._hit(e.position())
        if hover != self.hover:
            self.hover = hover
            self.setCursor(Qt.PointingHandCursor if hover else Qt.ArrowCursor)
            self.setToolTip({"close": "Discard", "done": "Finish (Shift)",
                             "chip": "Change language"}.get(hover, ""))
            self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        hit = self._hit(e.position())
        if hit == "close":
            self.cancel.emit()
        elif hit == "done":
            self.finish.emit()
        elif hit == "chip":
            self.next_mode.emit()
        else:
            self.drag = e.globalPosition().toPoint() - self.pos()

    def mouseReleaseEvent(self, _):
        self.drag = None
