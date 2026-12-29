"""Frameless transparent always-on-top draggable cartoon pet widget with Retina SmoothPixmapTransform rendering."""

from __future__ import annotations

import math
from shiboken6 import isValid
from collections import OrderedDict
from typing import Dict, Optional

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QMouseEvent, QMovie, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from src import skins

SPRITE_FILES: Dict[str, str] = {
    "idle": "assets/pet_idle.webp",
    "listening": "assets/pet_listening.webp",
    "thinking": "assets/pet_thinking.webp",
    "speaking": "assets/pet_speaking.webp",
    "dragging": "assets/pet_dragging.webp",
    "sleep": "assets/pet_sleep.webp",
    "coding": "assets/pet_coding.webp",
    "surprised": "assets/pet_surprised.webp",
}


class _SmoothSpriteCanvas(QWidget):
    """Caches scaled frames at display pixel density with smooth floating, breathing, and state-aware animations."""

    def __init__(self, size_px: int, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.rank = 0
        self.celebrate = False
        self.anim_state = "idle"
        self.action_fx: str = ""  # "reminder" | "control" | "highlight" | "memory" | "locked" | "error" | "happy"
        self.hovered = False
        self.performance_mode = "Balanced"
        self._phase = 0.0
        self._movie: Optional[QMovie] = None
        self.setFixedSize(size_px, size_px)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(100)  # Adaptive FPS: 10 FPS idle, 30 FPS active, 3 FPS sleep
        self._anim_timer.timeout.connect(self._tick_anim)

    def _target_interval_ms(self) -> int:
        if self.celebrate or self.action_fx or self.anim_state == "dragging":
            return {"Gaming": 66, "Battery Saver": 83}.get(self.performance_mode, 33)
        if self.anim_state in ("speaking", "listening", "thinking"):
            return {"Gaming": 66, "Battery Saver": 83}.get(self.performance_mode, 50)
        if self.anim_state == "sleep":
            return {"Gaming": 400, "Battery Saver": 500}.get(self.performance_mode, 300)
        return {"Gaming": 180, "Battery Saver": 240}.get(self.performance_mode, 100)

    def sync_clock(self):
        self._anim_timer.setInterval(self._target_interval_ms())

    def _tick_anim(self) -> None:
        target = self._target_interval_ms()
        if self._anim_timer.interval() != target:
            self._anim_timer.setInterval(target)
        scale = target / 33.0
        speed = {
            "speaking": 0.16,
            "listening": 0.12,
            "thinking": 0.13,
            "dragging": 0.08,
            "sleep": 0.035,
        }.get(self.anim_state, 0.075)
        self._phase = (self._phase + speed * scale) % (math.pi * 200.0)
        self.update()

    def set_movie(self, movie: Optional[QMovie]) -> None:
        if self._movie is movie:
            return
        if self._movie is not None:
            self._movie.stop()
        self._movie = movie
        # One paint clock samples the movie and advances the motion effects.
        # Avoid independent paint requests for movie frames between ticks.
        self.sync_clock()
        if self._movie is not None and self.isVisible():
            self._movie.start()
        self.update()

    def hideEvent(self, event):
        self._anim_timer.stop()
        if self._movie and isValid(self._movie) and self._movie.state() == QMovie.MovieState.Running:
            self._movie.setPaused(True)
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        if self._movie:
            self._movie.start()

    def _draw_state_fx(self, painter: QPainter, w: float, h: float) -> None:
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QFont, QPen

        cx, cy = w * 0.5, h * 0.5
        base_r = min(w, h) * 0.44
        fx = self.action_fx
        painter.save()

        # Priority action FX (reminder, control, highlight, memory, locked, error, happy)
        if fx == "reminder":
            # Golden pulsing alert halo rings
            for k in range(2):
                prog = (self._phase * 0.45 + k * 0.5) % 1.0
                r = base_r * (0.76 + 0.36 * prog)
                alpha = int((1.0 - prog) * 195)
                painter.setPen(QPen(QColor(251, 191, 36, alpha), 2.8))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPoint(int(cx), int(cy)), int(r), int(r))
        elif fx == "control":
            # Futuristic rotating cyan tech-ring + electric sparks
            rect = QRectF(cx - base_r, cy - base_r, base_r * 2, base_r * 2)
            pen = QPen(QColor(34, 211, 238, 215), 2.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            rot = self._phase * 65.0
            for seg in range(4):
                painter.drawArc(rect, int((rot + seg * 90) * 16), 46 * 16)
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(6):
                ang = self._phase * 1.9 + i * (math.pi / 3.0)
                sr = base_r * (0.85 + 0.20 * math.sin(self._phase * 2.5 + i))
                painter.setBrush(QColor(103, 232, 249, 210))
                painter.drawEllipse(QPoint(int(cx + math.cos(ang) * sr), int(cy + math.sin(ang) * sr)), 3, 3)
        elif fx == "highlight":
            # Vertical neon cyan holographic scanner beam
            scan_p = 0.5 + 0.5 * math.sin(self._phase * 2.1)
            sy = h * (0.14 + 0.72 * scan_p)
            painter.setPen(QPen(QColor(56, 189, 248, 220), 2.8))
            painter.drawLine(int(w * 0.08), int(sy), int(w * 0.92), int(sy))
            painter.setPen(QPen(QColor(165, 243, 252, 95), 7.0))
            painter.drawLine(int(w * 0.12), int(sy), int(w * 0.88), int(sy))
        elif fx == "memory":
            # Floating violet sparkles
            font = QFont("Segoe UI", 11, QFont.Weight.Bold)
            painter.setFont(font)
            for i in range(4):
                prog = (self._phase * 0.28 + i * 0.25) % 1.0
                sx = w * (0.20 + i * 0.20) + math.sin(self._phase + i) * 5.0
                sy = h * (0.82 - 0.72 * prog)
                painter.setPen(QColor(192, 132, 252, int((1.0 - prog) * 235)))
                painter.drawText(int(sx), int(sy), "✦")
        elif fx in ("locked", "error"):
            # Amber/red shield ring
            col = QColor(248, 113, 113, 185) if fx == "error" else QColor(251, 146, 60, 185)
            painter.setPen(QPen(col, 2.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPoint(int(cx), int(cy)), int(base_r * 0.96), int(base_r * 0.96))
        elif fx == "happy":
            # Joyful multi-color star burst
            font = QFont("Segoe UI", 10, QFont.Weight.Bold)
            painter.setFont(font)
            colors = (QColor(56, 189, 248), QColor(167, 139, 250), QColor(52, 211, 153), QColor(251, 191, 36))
            for i in range(4):
                prog = (self._phase * 0.35 + i * 0.25) % 1.0
                ang = i * (math.pi / 2.0) + self._phase * 0.6
                r = base_r * (0.55 + 0.52 * prog)
                c = QColor(colors[i])
                c.setAlpha(int((1.0 - prog) * 240))
                painter.setPen(c)
                painter.drawText(int(cx + math.cos(ang) * r), int(cy + math.sin(ang) * r), "★")
        elif self.anim_state == "listening":
            # Smooth expanding indigo sonar rings
            for k in range(2):
                prog = ((self._phase * 0.35 + k * 0.5) % 1.0)
                r = base_r * (0.78 + 0.34 * prog)
                alpha = int((1.0 - prog) * 155)
                painter.setPen(QPen(QColor(99, 102, 241, alpha), 2.3))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPoint(int(cx), int(cy)), int(r), int(r))
        elif self.anim_state == "speaking":
            # Pulsing emerald voice-aura + side soundwave arcs
            pulse = 0.5 + 0.5 * math.sin(self._phase * 2.2)
            r = base_r * (0.86 + 0.14 * pulse)
            painter.setPen(QPen(QColor(52, 211, 153, int(95 + 95 * pulse)), 2.4 + pulse * 1.3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPoint(int(cx), int(cy)), int(r), int(r))
            arc_r = base_r * (1.02 + 0.08 * pulse)
            arc_rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2, arc_r * 2)
            painter.setPen(QPen(QColor(110, 231, 183, int(130 * pulse + 50)), 2.0))
            painter.drawArc(arc_rect, -32 * 16, 64 * 16)
            painter.drawArc(arc_rect, 148 * 16, 64 * 16)
        elif self.anim_state == "thinking":
            # Three sleek orbiting indigo/cyan dots
            painter.setPen(Qt.PenStyle.NoPen)
            for i in range(3):
                ang = self._phase * 1.25 + i * (2.0 * math.pi / 3.0)
                dx = cx + math.cos(ang) * (base_r * 0.98)
                dy = cy + math.sin(ang) * (base_r * 0.98)
                painter.setBrush(QColor(165, 180, 252, 225) if i % 2 == 0 else QColor(56, 189, 248, 225))
                painter.drawEllipse(QPoint(int(dx), int(dy)), 4, 4)
        elif self.anim_state == "sleep":
            # Single subtle, slow-drifting 'z' with a quiet pause between drifts
            cycle = (self._phase * 0.08) % 1.0
            if cycle < 0.65:
                prog = cycle / 0.65
                zx = w * 0.72 + math.sin(self._phase * 0.6) * 2.5
                zy = h * (0.36 - 0.22 * prog)
                alpha = int(math.sin(prog * math.pi) * 145)
                font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
                painter.setFont(font)
                painter.setPen(QColor(148, 163, 184, alpha))
                painter.drawText(int(zx), int(zy), "z")
        elif self.anim_state == "dragging":
            # Soft cyan lift halo
            painter.setPen(QPen(QColor(56, 189, 248, 120), 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPoint(int(cx), int(cy)), int(base_r * 0.94), int(base_r * 0.94))
        painter.restore()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        self._draw_state_fx(painter, w, h)

        # Expressive motion choreography per state & action FX
        dx_shake = 0.0
        if self.action_fx == "reminder":
            bob_y = -abs(math.sin(self._phase * 2.4)) * 7.5
            scale = 1.0 + 0.04 * abs(math.sin(self._phase * 2.4))
            tilt = math.sin(self._phase * 2.0) * 4.5
        elif self.action_fx in ("error", "locked"):
            bob_y = 0.0
            dx_shake = math.sin(self._phase * 6.0) * 3.5
            scale = 0.98
            tilt = math.sin(self._phase * 5.0) * 2.5
        elif self.action_fx == "happy":
            bob_y = -abs(math.sin(self._phase * 2.2)) * 6.5
            scale = 1.02 + 0.03 * abs(math.sin(self._phase * 2.2))
            tilt = math.sin(self._phase * 1.5) * 3.5
        elif self.anim_state == "dragging":
            bob_y = 0.0
            scale = 1.04
            tilt = math.sin(self._phase * 1.4) * 3.5
        elif self.anim_state == "sleep":
            bob_y = math.sin(self._phase * 0.65) * 1.4
            scale = 0.97 + 0.01 * math.sin(self._phase * 0.65)
            tilt = 0.0
        elif self.anim_state == "speaking":
            bob_y = -abs(math.sin(self._phase * 1.8)) * 5.0
            scale = 0.99 + 0.03 * abs(math.sin(self._phase * 1.8))
            tilt = math.sin(self._phase * 0.9) * 1.8
        elif self.anim_state == "thinking":
            bob_y = math.sin(self._phase * 1.2) * 3.2
            scale = 0.99 + 0.015 * math.sin(self._phase)
            tilt = math.sin(self._phase * 0.85) * 3.0
        else:
            bob_y = math.sin(self._phase) * 3.6 - (3.5 if self.hovered else 0.0)
            scale = (0.985 + 0.018 * math.sin(self._phase * 0.95)) * (1.04 if self.hovered else 1.0)
            tilt = math.sin(self._phase * 0.6) * (2.2 if self.hovered else 0.8)

        painter.save()
        painter.translate(w * 0.5 + dx_shake, h * 0.5 + bob_y)
        painter.rotate(tilt)
        painter.scale(scale, scale)
        painter.translate(-w * 0.5, -h * 0.5)

        if self._movie is not None:
            pix = self._movie.currentPixmap()
            if not pix.isNull():
                target = QRect(0, 0, self.width(), self.height())
                painter.drawPixmap(target, pix)
                if self.rank >= 6:
                    self.decorations(painter)
                painter.restore()
                return

        # Fallback avatar if sprite file is missing
        painter.setBrush(QColor(59, 130, 246, 230))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(8, 8, self.width() - 16, self.height() - 16)
        painter.restore()


    def decorations(self, painter):
        from PySide6.QtGui import QPolygon
        painter.save()
        painter.scale(self.width()/160,self.height()/160)
        painter.setPen(Qt.NoPen)
        f = self._movie.currentFrameNumber()
        if self.rank >= 51:
            painter.setBrush(QColor("#ffca51"))
            painter.drawPolygon(QPolygon([QPoint(x,y) for x,y in
                [(61,6),(72,13),(80,2),(88,13),(99,6),(94,23),(66,23)]]))
            painter.setBrush(QColor("#fb647d"))
            painter.drawEllipse(77,13,6,6)
        if self.rank >= 76:
            painter.setBrush(QColor("#98f7ff"))
            for i in range(10):
                a = i*math.pi/5+f*.05
                r = 2+i%3
                painter.drawEllipse(QPoint(80+int(73*math.cos(a)),80+int(73*math.sin(a))),r,r)
        if self.celebrate:
            painter.setPen(QColor("#ff648d"))
            font = painter.font()
            font.setPixelSize(20)
            painter.setFont(font)
            for i in range(5 if self.rank>=31 else 1):
                painter.drawText(8+i*32,90-(f*8+i*19)%71,"♥")
        painter.restore()


class PetWindow(QWidget):
    """Always-on-top transparent cartoon pet supporting 5 core states + 3 context moods."""

    left_clicked = Signal()
    right_clicked = Signal()
    position_changed = Signal(int, int)
    hide_requested = Signal()
    visibility_changed = Signal(bool)

    def __init__(self, pet_size: int = 148, sleep_timeout_sec: int = 180, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._pet_size = max(88, min(260, int(pet_size)))
        self._core_state: str = "idle"
        self._activity_mood: str = "normal"  # "normal" | "coding" | "surprised"
        self._is_sleeping: bool = False
        self._is_ghost: bool = False
        self._restore_after_fullscreen = False
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        # Drag tracking
        self._press_global: Optional[QPoint] = None
        self._drag_offset: QPoint = QPoint(0, 0)
        self._is_dragging: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)

        self._bubble = QLabel("", self)
        self._bubble.setWordWrap(True)
        self._bubble.setMaximumWidth(300)
        self._bubble.setMinimumWidth(96)
        self._bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._bubble.setStyleSheet(
            """
            QLabel {
                background-color: rgba(14, 16, 24, 244);
                color: #E5E7EB;
                border: 1px solid rgba(99, 102, 241, 185);
                border-radius: 10px;
                padding: 5px 10px;
                font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif;
                font-size: 10px;
                font-weight: 500;
            }
            """
        )
        self._bubble.hide()

        self._sprite_canvas = _SmoothSpriteCanvas(self._pet_size, self)

        layout.addWidget(self._bubble, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._sprite_canvas, alignment=Qt.AlignmentFlag.AlignCenter)

        # Floating hover-only Hide ('×') button at top-right of pet (appears only on cursor hover)
        self._hide_btn = QPushButton("×", self)
        self._hide_btn.setFixedSize(22, 22)
        self._hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hide_btn.setToolTip("Hide pet (Ctrl+Shift+H or tray menu to show again)")
        self._hide_btn.setStyleSheet(
            "QPushButton { background-color: rgba(17, 18, 21, 215); color: #E2E8F0; "
            "border: 1px solid rgba(148, 163, 184, 140); border-radius: 11px; "
            "font-size: 13px; font-weight: 700; padding: 0px; }"
            "QPushButton:hover { background-color: rgba(239, 68, 68, 235); color: #FFFFFF; border-color: #FCA5A5; }"
        )
        self._hide_btn.clicked.connect(self.hide_requested.emit)
        self._hide_btn.hide()
        self._hide_btn_timer = QTimer(self)
        self._hide_btn_timer.setSingleShot(True)
        self._hide_btn_timer.setInterval(450)
        self._hide_btn_timer.timeout.connect(self._maybe_hide_btn)

        self.skin = "Robo"
        self._movies = OrderedDict()
        self._release_timer = QTimer(self)
        self._release_timer.setSingleShot(True)
        self._release_timer.timeout.connect(self._release_hidden_movies)
        self._render_px = 0
        self.set_pet_size(self._pet_size)

        self._bubble_timer = QTimer(self)
        self._bubble_timer.setSingleShot(True)
        self._bubble_timer.timeout.connect(self._bubble.hide)

        self._action_fx_timer = QTimer(self)
        self._action_fx_timer.setSingleShot(True)
        self._action_fx_timer.timeout.connect(self._clear_action_fx)

        self._sleep_timer = QTimer(self)
        self._sleep_timer.setSingleShot(True)
        self._sleep_timer.setInterval(max(30, int(sleep_timeout_sec)) * 1000)
        self._sleep_timer.timeout.connect(self._enter_sleep)
        self._sleep_timer.start()

        self._apply_effective_sprite()

    def set_companion(self, skin, rank):
        self._sprite_canvas.rank = rank
        if self.skin != skin:
            self.skin = skin
            self._sprite_canvas.set_movie(None)
            self._movies.clear()
            self._apply_effective_sprite()
        self._sprite_canvas.update()

    def celebrate(self):
        self._sprite_canvas.celebrate = True
        self._sprite_canvas.update()
        QTimer.singleShot(2200, self._finish_celebration)

    def _finish_celebration(self):
        self._sprite_canvas.celebrate = False
        self._sprite_canvas.update()

    def _movie_for(self, key):
        px = min(320, round(self._pet_size * self.devicePixelRatioF()))
        if px != self._render_px:
            self._sprite_canvas.set_movie(None)
            self._movies.clear()
            self._render_px = px
        if key not in self._movies:
            path = skins.path(self.skin, key)
            if not path.exists():
                return self._movie_for("idle") if key != "idle" else None
            movie = QMovie(str(path))
            movie.setScaledSize(QSize(px, px))
            # Cache only short, small loops. The two-entry LRU bounds retention.
            cache = (px <= 192
                     and not self.skin.startswith("Local") and 0 < movie.frameCount() <= 24)
            movie.setCacheMode(QMovie.CacheMode.CacheAll if cache else QMovie.CacheMode.CacheNone)
            self._movies[key] = movie
            if len(self._movies) > 2:
                self._movies.popitem(last=False)
        self._movies.move_to_end(key)
        movie = self._movies[key]
        mode = self._sprite_canvas.performance_mode
        if key == "sleep":
            speed = {"Gaming": 28, "Battery Saver": 23}.get(mode, 38)
        elif key in ("idle", "coding", "surprised"):
            speed = {"Gaming": 40, "Battery Saver": 30}.get(mode, 88 if key == "idle" else 72)
        else:
            speed = {"Gaming": 92, "Battery Saver": 80}.get(mode, 100)
        if movie.speed() != speed:
            movie.setSpeed(speed)
        return movie

    def set_performance_mode(self, mode):
        self._sprite_canvas.performance_mode = mode
        self._sprite_canvas.sync_clock()
        self._apply_effective_sprite()

    def _release_hidden_movies(self):
        if not self.isVisible():
            self._sprite_canvas.set_movie(None)
            self._movies.clear()

    def hideEvent(self, event):
        super().hideEvent(event)
        # A compositor capture hides and restores the widget in the same turn.
        self._release_timer.start(750)
        self.visibility_changed.emit(False)

    def showEvent(self, event):
        super().showEvent(event)
        self._release_timer.stop()
        self._apply_effective_sprite()
        self.visibility_changed.emit(True)

    def event(self, event):
        if event.type() == event.Type.DevicePixelRatioChange and hasattr(self, "_movies"):
            self._apply_effective_sprite()
        return super().event(event)

    def set_pet_size(self, pet_size: int) -> None:
        self._pet_size = max(88, min(260, int(pet_size)))
        self._sprite_canvas.setFixedSize(self._pet_size, self._pet_size)
        self.setFixedSize(max(320, self._pet_size + 120), self._pet_size + 132)
        self._apply_effective_sprite()
        self.update()

    def set_sleep_timeout(self, seconds: int) -> None:
        self._sleep_timer.setInterval(max(30, int(seconds)) * 1000)
        self.touch_activity()

    def touch_activity(self) -> None:
        if self._is_sleeping:
            self._is_sleeping = False
            self._sprite_canvas.anim_state = self._core_state
            self._apply_effective_sprite()
        self._sleep_timer.start()

    def set_core_state(self, state: str) -> None:
        if state not in ("idle", "listening", "thinking", "speaking", "dragging"):
            state = "idle"
        self._core_state = state
        self._sprite_canvas.anim_state = "sleep" if state == "idle" and self._is_sleeping else state
        if state != "idle":
            self._is_sleeping = False
            self._sleep_timer.stop()
        else:
            self._sleep_timer.start()
        self._apply_effective_sprite()

    def set_activity_mood(self, mood: str) -> None:
        if mood not in ("normal", "coding", "surprised"):
            mood = "normal"
        self._activity_mood = mood
        if self._core_state == "idle" and not self._is_sleeping:
            self._apply_effective_sprite()

    def flash_surprised(self, duration_ms: int = 3500) -> None:
        prev = self._activity_mood
        self._activity_mood = "surprised"
        self._apply_effective_sprite()
        QTimer.singleShot(duration_ms, lambda: self.set_activity_mood(prev))

    def play_action_fx(self, fx: str, duration_ms: int = 2400) -> None:
        """Trigger a distinct temporary animation overlay for reminders, controls, highlight, memory, lock, or happy."""
        valid = ("reminder", "control", "highlight", "memory", "locked", "error", "happy")
        if fx not in valid:
            return
        self._sprite_canvas.action_fx = fx
        self._sprite_canvas.sync_clock()
        self._sprite_canvas.update()
        if duration_ms > 0:
            self._action_fx_timer.start(duration_ms)

    def _clear_action_fx(self) -> None:
        self._sprite_canvas.action_fx = ""
        self._sprite_canvas.update()

    def show_bubble(self, text: str, duration_ms: int = 4200) -> None:
        if self._is_ghost:
            return
        clean = " ".join((text or "").split())
        if not clean:
            self._bubble.hide()
            return
        if len(clean) > 220:
            clean = clean[:217] + "..."
        self._bubble.setText(clean)
        self._bubble.adjustSize()
        self._bubble.show()
        if duration_ms > 0:
            # Give longer multi-line bubbles slightly more reading time
            read_ms = max(duration_ms, min(7000, 2600 + len(clean) * 32))
            self._bubble_timer.start(read_ms)
        else:
            self._bubble_timer.stop()

    def show(self) -> None:
        if self._is_ghost:
            self._restore_after_fullscreen = True
            return
        super().show()

    def hide(self) -> None:
        self._restore_after_fullscreen = False
        self._bubble.hide()
        super().hide()

    def capture_without_pet(self, capture):
        """Run synchronous capture on the UI thread without changing manual hide state."""
        import sys
        visible = self.isVisible()
        if visible:
            # Hide the parent only. Qt retains child visibility, including bubble state.
            super().hide()
        try:
            if sys.platform == "win32":
                import ctypes
                try:
                    result = ctypes.windll.dwmapi.DwmFlush()
                except (OSError, AttributeError):
                    result = -1
                if result != 0:
                    return False, "Could not prepare a clean screenshot. Try again."
            return capture()
        finally:
            if visible and not self._is_ghost:
                super().show()

    def set_ghost_mode(self, enabled: bool) -> None:
        if enabled == self._is_ghost:
            return
        self._is_ghost = enabled
        if enabled:
            self._restore_after_fullscreen = self.isVisible()
            self._bubble.hide()
            super().hide()
        elif self._restore_after_fullscreen:
            self._restore_after_fullscreen = False
            super().show()

    def _enter_sleep(self) -> None:
        if self._core_state == "idle":
            self._is_sleeping = True
            self._sprite_canvas.anim_state = "sleep"
            self._apply_effective_sprite()
            self.show_bubble("Zzz...", duration_ms=2500)

    def _resolve_sprite_key(self) -> str:
        if self._is_dragging:
            return "dragging"
        if self._core_state != "idle":
            return self._core_state
        if self._is_sleeping:
            return "sleep"
        if self._activity_mood in ("coding", "surprised"):
            return self._activity_mood
        return "idle"

    def _apply_effective_sprite(self) -> None:
        if not self.isVisible():
            return
        key = self._resolve_sprite_key()
        movie = self._movie_for(key)
        self._sprite_canvas.set_movie(movie)

    def place_default_position(self, saved_x: int = -1, saved_y: int = -1) -> None:
        screens = QGuiApplication.screens()
        if saved_x >= 0 and saved_y >= 0:
            pt = QPoint(saved_x, saved_y)
            for scr in screens:
                if scr.availableGeometry().contains(pt):
                    self.move(pt)
                    return

        primary = QGuiApplication.primaryScreen()
        if primary is not None:
            avail = primary.availableGeometry()
            x = avail.right() - self.width() - 28
            y = avail.bottom() - self.height() - 28
            self.move(x, y)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.touch_activity()
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            self._is_dragging = False
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self.right_clicked.emit()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press_global is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            curr = event.globalPosition().toPoint()
            if not self._is_dragging:
                if math.hypot(curr.x() - self._press_global.x(), curr.y() - self._press_global.y()) >= 6:
                    self._is_dragging = True
                    self._apply_effective_sprite()
            if self._is_dragging:
                self.move(curr - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._press_global is not None:
            was_dragging = self._is_dragging
            self._press_global = None
            self._is_dragging = False
            self._apply_effective_sprite()
            if was_dragging:
                pos = self.pos()
                self.position_changed.emit(pos.x(), pos.y())
            else:
                self.left_clicked.emit()
            event.accept()

    def _position_hide_btn(self) -> None:
        if hasattr(self, "_hide_btn") and hasattr(self, "_sprite_canvas"):
            g = self._sprite_canvas.geometry()
            if g.width() > 20:
                x = max(4, min(self.width() - self._hide_btn.width() - 4, g.right() - self._hide_btn.width() + 2))
                y = max(4, g.top() + 4)
            else:
                x = max(4, self.width() - self._hide_btn.width() - 8)
                y = 8
            self._hide_btn.move(x, y)
            self._hide_btn.raise_()

    def _maybe_hide_btn(self) -> None:
        if hasattr(self, "_hide_btn"):
            if not self.underMouse() and not self._hide_btn.underMouse():
                self._sprite_canvas.hovered = False
                self._hide_btn.hide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_hide_btn()

    def enterEvent(self, event) -> None:  # noqa: N802
        super().enterEvent(event)
        self._hide_btn_timer.stop()
        self._sprite_canvas.hovered = True
        self._sprite_canvas.update()
        self._position_hide_btn()
        self._hide_btn.show()
        self._hide_btn.raise_()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._sprite_canvas.hovered = False
        super().leaveEvent(event)
        self._hide_btn_timer.start()
