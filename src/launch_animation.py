"""10-second futuristic holographic boot-up & pet materialization animation with sci-fi soundscape."""

from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from src import skins
from src.config import get_resource_path, play_audio_cue


class FuturisticLaunchOverlay(QWidget):
    """60 FPS 10-second frameless holographic HUD boot sequence that materializes the pet."""

    finished = Signal()

    DURATION_MS = 10000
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
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(560, 580)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        # Load pet sprite frame for holographic materialization
        sprite_path = skins.path(skin, "idle")
        self._sprite = QPixmap(str(sprite_path)) if sprite_path.exists() else QPixmap()

        # Precompute 42 deterministic converging orbital particles
        self._particles = [
            (
                (i * 137.508) % 360.0,       # golden-angle distribution
                145.0 + (i % 7) * 18.0,      # start radius
                1.8 + (i % 4) * 0.9,         # dot radius
                i % 3,                        # 0=cyan, 1=indigo, 2=violet
            )
            for i in range(42)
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
        self.activateWindow()
        cue_name = (
            "cue_boot_futuristic_10s.wav"
            if get_resource_path("assets/cue_boot_futuristic_10s.wav").exists()
            else "cue_boot_futuristic.wav"
        )
        play_audio_cue(cue_name, self._sound_enabled)
        self._timer.start()

    def skip(self) -> None:
        """Allow user to skip the animation cleanly."""
        self._finish()

    def _finish(self) -> None:
        self._timer.stop()
        if not self._done:
            self._done = True
            self.hide()
            self.finished.emit()
            self.deleteLater()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Space, Qt.Key.Key_Return):
            self.skip()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._elapsed_ms >= 1200:
            self.skip()
            return
        super().mousePressEvent(event)

    def _tick(self) -> None:
        self._elapsed_ms += self.TICK_MS
        if self._elapsed_ms >= self.DURATION_MS:
            self._finish()
            return
        self.update()

    def current_stage_text(self, t: float) -> str:
        """Return the English futuristic HUD status string for normalized progress t in [0, 1]."""
        if t < 0.22:
            return "INITIALIZING NEURAL CORE..."
        if t < 0.48:
            return "CALIBRATING VOICE & MEMORY MATRIX..."
        if t < 0.74:
            return "SYNCING QUICK CONTROLS & REMINDERS..."
        return f"SYSTEM ONLINE  •  {self._pet_name} READY"

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        t = min(1.0, self._elapsed_ms / float(self.DURATION_MS))
        cx, cy = self.width() / 2.0, self.height() / 2.0 - 34.0

        # Smooth master fade in (0..0.07) & dissolve out (0.91..1.0)
        if t < 0.07:
            alpha_master = t / 0.07
        elif t > 0.91:
            alpha_master = max(0.0, (1.0 - t) / 0.09)
        else:
            alpha_master = 1.0
        p.setOpacity(alpha_master)

        # 1. Deep holographic backdrop aura
        pulse = 0.5 + 0.5 * math.sin(t * math.pi * 10.0)
        aura_r = 210.0 * (0.45 + 0.55 * min(1.0, t / 0.22)) + pulse * 8.0
        grad = QRadialGradient(QPointF(cx, cy), aura_r)
        grad.setColorAt(0.0, QColor(56, 189, 248, 130))
        grad.setColorAt(0.42, QColor(99, 102, 241, 82))
        grad.setColorAt(0.75, QColor(15, 23, 42, 165))
        grad.setColorAt(1.0, QColor(10, 12, 20, 0))
        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), aura_r, aura_r)

        # 2. Rotating hexagonal energy frame
        hex_r = 178.0 * min(1.0, 0.55 + 0.45 * min(1.0, t / 0.25))
        hex_rot = math.radians(t * 95.0)
        hex_path = QPainterPath()
        for k in range(6):
            ang = hex_rot + k * (math.pi / 3.0)
            pt = QPointF(cx + math.cos(ang) * hex_r, cy + math.sin(ang) * hex_r)
            if k == 0:
                hex_path.moveTo(pt)
            else:
                hex_path.lineTo(pt)
        hex_path.closeSubpath()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(56, 189, 248, 95), 1.4))
        p.drawPath(hex_path)

        # 3. Three counter-rotating segmented neon HUD rings
        outer_r = 162.0 * (0.65 + 0.35 * min(1.0, t / 0.22))
        mid_r = 132.0 * (0.60 + 0.40 * min(1.0, t / 0.28))
        inner_r = 104.0 * (0.55 + 0.45 * min(1.0, t / 0.32))
        rot1 = t * 520.0
        rot2 = -t * 680.0
        rot3 = t * 410.0

        pen_cyan = QPen(QColor(56, 189, 248, 225), 2.6)
        pen_cyan.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_cyan)
        outer_rect = QRectF(cx - outer_r, cy - outer_r, outer_r * 2, outer_r * 2)
        for seg in range(4):
            p.drawArc(outer_rect, int((rot1 + seg * 90) * 16), 54 * 16)

        pen_indigo = QPen(QColor(129, 140, 248, 215), 2.2)
        pen_indigo.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_indigo)
        mid_rect = QRectF(cx - mid_r, cy - mid_r, mid_r * 2, mid_r * 2)
        for seg in range(6):
            p.drawArc(mid_rect, int((rot2 + seg * 60) * 16), 34 * 16)

        pen_violet = QPen(QColor(167, 139, 250, 175), 1.6)
        pen_violet.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_violet)
        inner_rect = QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2)
        for seg in range(8):
            p.drawArc(inner_rect, int((rot3 + seg * 45) * 16), 20 * 16)

        # 4. Orbital telemetry degree ticks
        p.setPen(QPen(QColor(148, 163, 184, 110), 1.2))
        for deg in range(0, 360, 10):
            rad = math.radians(deg + t * 30.0)
            r0 = 186.0
            r1 = 195.0 if deg % 30 == 0 else 190.0
            p.drawLine(
                QPointF(cx + math.cos(rad) * r0, cy + math.sin(rad) * r0),
                QPointF(cx + math.cos(rad) * r1, cy + math.sin(rad) * r1),
            )

        # 5. Converging orbital energy particles
        p.setPen(Qt.PenStyle.NoPen)
        conv = min(1.0, t / 0.72)
        eased = 1.0 - (1.0 - conv) ** 3
        palette = (
            QColor(56, 189, 248),
            QColor(129, 140, 248),
            QColor(192, 132, 252),
        )
        for ang_deg, start_r, dot_r, col_idx in self._particles:
            r = start_r * (1.0 - 0.82 * eased) + (12.0 * pulse if t > 0.72 else 0.0)
            rad = math.radians(ang_deg + t * 320.0)
            px = cx + math.cos(rad) * r
            py = cy + math.sin(rad) * r
            p_alpha = int(235 * (1.0 - 0.55 * max(0.0, (t - 0.74) / 0.26)))
            c = QColor(palette[col_idx])
            c.setAlpha(p_alpha)
            p.setBrush(c)
            p.drawEllipse(QPointF(px, py), dot_r, dot_r)

        # 6. Dual energy shockwave flashes (at calibration lock t=0.46 & online lock t=0.73)
        for wave_start in (0.45, 0.72):
            if wave_start <= t <= wave_start + 0.16:
                fp = (t - wave_start) / 0.16
                wave_r = 34.0 + fp * 185.0
                wave_alpha = int(220 * (1.0 - fp))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(125, 211, 252, wave_alpha), 3.4 * (1.0 - fp * 0.6)))
                p.drawEllipse(QPointF(cx, cy), wave_r, wave_r)

        # 7. Progressive holographic materialization of the Pet Sprite (t >= 0.42)
        if t >= 0.42 and not self._sprite.isNull():
            sp = min(1.0, (t - 0.42) / 0.30)
            ease_sp = 1.0 - (1.0 - sp) ** 3
            float_y = math.sin(t * math.pi * 6.0) * 5.0 if t > 0.72 else 0.0
            scale = 0.48 + 0.52 * ease_sp
            size = int(172 * scale)
            scaled = self._sprite.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = int(cx - scaled.width() / 2)
            sy = int(cy - scaled.height() / 2 + float_y)

            p.save()
            # Reveal from bottom to top during scan (0.42..0.72)
            reveal_frac = min(1.0, (t - 0.42) / 0.30)
            clip_h = int(scaled.height() * reveal_frac)
            clip_y = sy + scaled.height() - clip_h
            p.setClipRect(QRectF(sx - 12, clip_y, scaled.width() + 24, clip_h + 4))
            p.setOpacity(alpha_master * (0.35 + 0.65 * ease_sp))
            p.drawPixmap(sx, sy, scaled)
            p.restore()

            # Glowing cyan laser scan beam moving up during materialization
            if t < 0.75:
                scan_y = clip_y
                beam_grad = QLinearGradient(sx - 18, scan_y, sx + scaled.width() + 18, scan_y)
                beam_grad.setColorAt(0.0, QColor(56, 189, 248, 0))
                beam_grad.setColorAt(0.2, QColor(103, 232, 249, 240))
                beam_grad.setColorAt(0.5, QColor(255, 255, 255, 255))
                beam_grad.setColorAt(0.8, QColor(103, 232, 249, 240))
                beam_grad.setColorAt(1.0, QColor(56, 189, 248, 0))
                p.setPen(QPen(beam_grad, 3.0))
                p.drawLine(QPointF(sx - 18, scan_y), QPointF(sx + scaled.width() + 18, scan_y))

        # 8. Live 16-bar futuristic neural equalizer above status pill
        bar_count = 16
        bar_w = 5.0
        bar_gap = 5.0
        total_eq_w = bar_count * bar_w + (bar_count - 1) * bar_gap
        eq_x0 = cx - total_eq_w / 2.0
        eq_base_y = self.height() - 108.0
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(bar_count):
            phase = t * 22.0 + i * 0.55
            center_bias = 1.0 - abs(i - (bar_count - 1) / 2.0) / (bar_count / 2.0)
            bar_h = 5.0 + (22.0 * (0.4 + 0.6 * center_bias)) * (0.5 + 0.5 * math.sin(phase))
            bar_col = QColor(56, 189, 248, 200) if i % 2 == 0 else QColor(129, 140, 248, 200)
            p.setBrush(bar_col)
            bx = eq_x0 + i * (bar_w + bar_gap)
            p.drawRoundedRect(QRectF(bx, eq_base_y - bar_h, bar_w, bar_h), 2.5, 2.5)

        # 9. Futuristic HUD Status Pill + Progress Bar at bottom
        status_text = self.current_stage_text(t)
        pill_border = (
            QColor(34, 211, 238, 240)
            if t >= 0.74
            else (QColor(56, 189, 248, 220) if t >= 0.22 else QColor(99, 102, 241, 210))
        )

        pill_rect = QRectF(52, self.height() - 92, self.width() - 104, 42)
        p.setBrush(QColor(14, 16, 24, 235))
        p.setPen(QPen(pill_border, 1.5))
        p.drawRoundedRect(pill_rect, 21, 21)

        font = QFont("Segoe UI", 10, QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        p.setFont(font)
        p.setPen(QColor(224, 242, 254, 245))
        p.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, status_text)

        # Progress bar below pill
        prog_rect = QRectF(96, self.height() - 40, self.width() - 192, 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(30, 41, 59, 190))
        p.drawRoundedRect(prog_rect, 2.5, 2.5)

        fill_w = prog_rect.width() * t
        fill_grad = QLinearGradient(prog_rect.left(), 0, prog_rect.right(), 0)
        fill_grad.setColorAt(0.0, QColor(99, 102, 241))
        fill_grad.setColorAt(1.0, QColor(34, 211, 238))
        p.setBrush(fill_grad)
        p.drawRoundedRect(QRectF(prog_rect.left(), prog_rect.top(), fill_w, prog_rect.height()), 2.5, 2.5)

        # Subtle skip hint
        hint_font = QFont("Segoe UI", 8.5)
        p.setFont(hint_font)
        p.setPen(QColor(148, 163, 184, 170))
        p.drawText(
            QRectF(0, self.height() - 28, self.width(), 20),
            Qt.AlignmentFlag.AlignCenter,
            "Click or press Esc to skip",
        )
        p.end()
