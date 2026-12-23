"""Futuristic holographic boot-up & pet materialization animation with sci-fi sound."""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from src import skins
from src.config import play_audio_cue


class FuturisticLaunchOverlay(QWidget):
    """60 FPS frameless holographic HUD boot sequence that materializes the pet."""

    finished = Signal()

    DURATION_MS = 2600
    TICK_MS = 16  # ~60 FPS

    def __init__(
        self,
        pet_name: str = "Chotu",
        skin: str = "Robo",
        sound_enabled: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._pet_name = (pet_name or "Chotu").strip().upper()
        self._sound_enabled = sound_enabled
        self._elapsed_ms = 0
        self._done = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(480, 480)

        # Load pet sprite frame for holographic materialization
        sprite_path = skins.path(skin, "idle")
        self._sprite = QPixmap(str(sprite_path)) if sprite_path.exists() else QPixmap()

        # Precompute 28 deterministic converging particle orbits
        self._particles = [
            (
                (i * 137.5) % 360.0,         # angle deg
                135.0 + (i % 5) * 20.0,      # start radius
                2.2 + (i % 3) * 1.1,         # dot radius
                (i % 2 == 0),                # cyan vs indigo
            )
            for i in range(28)
        ]

        self._timer = QTimer(self)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )
        self._elapsed_ms = 0
        self._done = False
        self.show()
        self.raise_()
        play_audio_cue("cue_boot_futuristic.wav", self._sound_enabled)
        self._timer.start()

    def _tick(self) -> None:
        self._elapsed_ms += self.TICK_MS
        if self._elapsed_ms >= self.DURATION_MS:
            self._timer.stop()
            if not self._done:
                self._done = True
                self.hide()
                self.finished.emit()
                self.deleteLater()
            return
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        t = min(1.0, self._elapsed_ms / float(self.DURATION_MS))
        cx, cy = self.width() / 2.0, self.height() / 2.0 - 18.0

        # Master fade in (0..0.12) & fade out (0.84..1.0)
        if t < 0.12:
            alpha_master = t / 0.12
        elif t > 0.84:
            alpha_master = max(0.0, (1.0 - t) / 0.16)
        else:
            alpha_master = 1.0
        p.setOpacity(alpha_master)

        # 1. Soft holographic radial energy aura
        aura_r = 165.0 * (0.45 + 0.55 * min(1.0, t / 0.45))
        grad = QRadialGradient(QPointF(cx, cy), aura_r)
        grad.setColorAt(0.0, QColor(56, 189, 248, 120))
        grad.setColorAt(0.45, QColor(99, 102, 241, 68))
        grad.setColorAt(1.0, QColor(15, 23, 42, 0))
        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), aura_r, aura_r)

        # 2. Counter-rotating segmented futuristic HUD rings
        outer_r = 142.0 * (0.6 + 0.4 * min(1.0, t / 0.40))
        inner_r = 108.0 * (0.55 + 0.45 * min(1.0, t / 0.45))
        rot1 = t * 240.0
        rot2 = -t * 320.0

        pen_cyan = QPen(QColor(56, 189, 248, 220), 2.5)
        pen_cyan.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_cyan)
        p.setBrush(Qt.BrushStyle.NoBrush)
        outer_rect = QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
        for seg in range(4):
            p.drawArc(outer_rect, int((rot1 + seg * 90) * 16), 55 * 16)

        pen_indigo = QPen(QColor(129, 140, 248, 210), 2.0)
        pen_indigo.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_indigo)
        inner_rect = QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2)
        for seg in range(6):
            p.drawArc(inner_rect, int((rot2 + seg * 60) * 16), 34 * 16)

        # 3. Converging energy particles
        p.setPen(Qt.PenStyle.NoPen)
        conv = min(1.0, t / 0.58)
        eased = 1.0 - (1.0 - conv) ** 3
        for ang_deg, start_r, dot_r, is_cyan in self._particles:
            r = start_r * (1.0 - 0.88 * eased)
            rad = math.radians(ang_deg + t * 140.0)
            px = cx + math.cos(rad) * r
            py = cy + math.sin(rad) * r
            p_alpha = int(230 * (1.0 - 0.65 * max(0.0, (t - 0.55) / 0.45)))
            col = QColor(56, 189, 248, p_alpha) if is_cyan else QColor(167, 139, 250, p_alpha)
            p.setBrush(col)
            p.drawEllipse(QPointF(px, py), dot_r, dot_r)

        # 4. Energy lock flash wave (t = 0.38..0.68)
        if 0.36 <= t <= 0.72:
            fp = (t - 0.36) / 0.36
            wave_r = 35.0 + fp * 145.0
            wave_alpha = int(200 * (1.0 - fp))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(125, 211, 252, wave_alpha), 3.0 * (1.0 - fp * 0.6)))
            p.drawEllipse(QPointF(cx, cy), wave_r, wave_r)

        # 5. Materialize Pet Sprite at center (t >= 0.34)
        if t >= 0.34 and not self._sprite.isNull():
            sp = min(1.0, (t - 0.34) / 0.28)
            scale = 0.35 + 0.65 * (1.0 - (1.0 - sp) ** 3)
            size = int(164 * scale)
            scaled = self._sprite.scaled(
                size, size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.save()
            p.setOpacity(alpha_master * sp)
            sx = int(cx - scaled.width() / 2)
            sy = int(cy - scaled.height() / 2)
            p.drawPixmap(sx, sy, scaled)

            # Holographic horizontal scan beam sweeping down the sprite
            if t < 0.78:
                scan_p = (t - 0.34) / 0.44
                scan_y = sy + scan_p * scaled.height()
                p.setPen(QPen(QColor(103, 232, 249, 210), 2.5))
                p.drawLine(QPointF(sx - 8, scan_y), QPointF(sx + scaled.width() + 8, scan_y))
            p.restore()

        # 6. Futuristic HUD Status Pill at bottom
        if t < 0.42:
            status_text = "INITIALIZING NEURAL CORE..."
            pill_border = QColor(99, 102, 241, 200)
        elif t < 0.68:
            status_text = "LINKING OFFLINE VOICE ENGINE..."
            pill_border = QColor(56, 189, 248, 220)
        else:
            status_text = f"SYSTEM ONLINE  •  {self._pet_name} READY"
            pill_border = QColor(34, 211, 238, 240)

        pill_rect = QRectF(56, self.height() - 68, self.width() - 112, 38)
        p.setBrush(QColor(15, 23, 42, 225))
        p.setPen(QPen(pill_border, 1.5))
        p.drawRoundedRect(pill_rect, 19, 19)

        font = QFont("Segoe UI", 10, QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        p.setFont(font)
        p.setPen(QColor(224, 242, 254, 245))
        p.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, status_text)
        p.end()
