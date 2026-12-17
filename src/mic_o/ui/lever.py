"""Alavanca visual  Microfone ⇄ Saída de Áudio."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPalette
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from mic_o.core.constants import MODE_LABEL, MODE_MIC, MODE_OFF, MODE_PLAYBACK


class LeverSwitch(QAbstractButton):
    POS = {MODE_MIC: 0.0, MODE_OFF: 0.5, MODE_PLAYBACK: 1.0}
    COLORS = {MODE_MIC: "#22c55e", MODE_OFF: "#8b929c", MODE_PLAYBACK: "#3b82f6"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mode = MODE_OFF
        self._pos = 0.5
        self._busy = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._anim.valueChanged.connect(self._on_anim)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(72)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip("Clique para alternar entre Microfone e Saída de Áudio")

    def sizeHint(self):
        return QSize(380, 72)

    def set_mode(self, mode: str):
        self._mode = mode
        self._anim.stop()
        self._anim.setStartValue(float(self._pos))
        self._anim.setEndValue(self.POS[mode])
        self._anim.start()
        self.update()

    def set_busy(self, busy: bool):
        self._busy = busy
        self.setEnabled(not busy)
        self.update()

    def _on_anim(self, value):
        self._pos = float(value)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.65)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        radius = r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        text_c = self.palette().color(QPalette.ColorRole.WindowText)
        track = QColor(text_c)
        track.setAlpha(26)
        p.setBrush(track)
        p.drawRoundedRect(r, radius, radius)

        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(True)
        p.setFont(font)
        label_c = QColor(text_c)
        label_c.setAlpha(150)
        p.setPen(label_c)
        lw = r.width() * 0.3
        p.drawText(QRectF(r.left() + radius * 0.6, r.top(), lw, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "MICROFONE")
        p.drawText(QRectF(r.right() - radius * 0.6 - lw, r.top(), lw, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, "SAÍDA")

        knob_w = r.width() * 0.42
        x = r.left() + 4 + self._pos * (r.width() - knob_w - 8)
        knob = QRectF(x, r.top() + 4, knob_w, r.height() - 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.COLORS[self._mode]))
        p.drawRoundedRect(knob, knob.height() / 2, knob.height() / 2)
        font.setPointSize(11)
        p.setFont(font)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(knob, Qt.AlignmentFlag.AlignCenter,
                   "Aguarde…" if self._busy else MODE_LABEL[self._mode])
