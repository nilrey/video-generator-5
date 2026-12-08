# -*- coding: utf-8 -*-
"""
cloud_db_services.py
Анимированный объект для YouTube-ролика: облако с базой данных и стрелками к сервисам.

Что рисуем:
    Облако («пузыри» из FancyBboxPatch) с базой данных (цилиндр из эллипсов)
    внутри и тремя сервисами (квадратами), соединёнными стрелками с бегущими точками.

Что анимируется:
    - «дыхание» облака (масштаб sin),
    - бегущие точки по стрелкам,
    - LED-подобное мигание иконки БД.

Цветовая гамма:
    тёмный фон #0e1116, акценты #6ea8fe / #39e08a.

Контракт:
    - класс CloudDbServices, конструктор (self, ax, w=..., h=..., ...kwargs);
    - рисует только в локальных координатах 0..w, 0..h, ось Y инвертирована;
    - геометрия авто-масштабируется от w/h;
    - палитра DEFAULT_COLORS + colors (поверх дефолта);
    - update(t), set_visible(flag), set_blink_speed(speed), set_duration(d);
    - все художники в self._artists;
    - в конце файла CLASS и PREVIEW.
"""

import numpy as np
import matplotlib.colors as mcolors
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, Circle, Ellipse, Rectangle, Polygon
from matplotlib.lines import Line2D


# ----------------------------------------------------------------------------
# Палитра по умолчанию
# ----------------------------------------------------------------------------
DEFAULT_COLORS = {
    "bg":          "#0e1116",
    "cloud":       "#1b2330",
    "cloud_edge":  "#2e3d52",
    "db":          "#6ea8fe",
    "db_dark":     "#3b5f9e",
    "led":         "#39e08a",
    "service":     "#6ea8fe",
    "service_edge":"#2e3d52",
    "arrow":       "#3a4a5e",
    "dot":         "#39e08a",
    "text":        "#c8d6e8",
}


def _to_rgb(c):
    """Конвертация цвета в np.array RGB один раз."""
    return np.array(mcolors.to_rgb(c))


class CloudDbServices:
    """Облако с базой данных и стрелками к сервисам."""

    def __init__(self, ax, w=480, h=400,
                 cloud_w=None, cloud_h=None,
                 db_r=None,
                 n_services=3,
                 colors=None,
                 transparent_bg=True,
                 seed=7,
                 **kwargs):
        self.ax = ax
        self.w = float(w)
        self.h = float(h)
        self.n_services = int(n_services)

        # --- цвета: дефолт + переопределение ---
        self.colors = dict(DEFAULT_COLORS)
        if colors:
            self.colors.update(colors)
        for k, v in list(self.colors.items()):
            self.colors[k] = _to_rgb(v)

        # --- фон ---
        if transparent_bg:
            ax.patch.set_alpha(0)
        else:
            ax.set_facecolor(self.colors["bg"])

        # --- оси ---
        ax.set_xlim(0, self.w)
        ax.set_ylim(self.h, 0)  # инверсия Y
        ax.axis("off")

        # --- ГЕОМЕТРИЯ (авто-масштаб) ---
        # облако
        self.cloud_w = float(cloud_w) if cloud_w is not None else self.w * 0.62
        self.cloud_h = float(cloud_h) if cloud_h is not None else self.h * 0.42
        self.cx = self.w * 0.34
        self.cy = self.h * 0.42

        # база данных
        self.db_r = float(db_r) if db_r is not None else self.cloud_w * 0.12
        self.db_x = self.cx - self.cloud_w * 0.18
        self.db_y = self.cy

        # сервисы — столбиком справа
        self.service_sz = min(self.w, self.h) * 0.11
        self.services = []
        margin_y = self.h * 0.18
        span = self.h - 2 * margin_y
        for i in range(self.n_services):
            if self.n_services == 1:
                sy = self.h * 0.5
            else:
                sy = margin_y + span * i / (self.n_services - 1)
            sx = self.w * 0.82
            self.services.append((sx, sy))

        # --- состояние анимации ---
        self.visible = True
        self.blink_speed = 0.8          # Гц для LED
        self.duration = 8.0
        self._t0 = None
        self.rng = np.random.default_rng(seed)

        self._artists = []
        self._dots = []      # список (dot_patch, p0, p1, phase, speed)
        self._led = None

        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        ax = self.ax
        c = self.colors

        # --- облако: несколько «пузырей» FancyBboxPatch ---
        cw, ch = self.cloud_w, self.cloud_h
        cx, cy = self.cx, self.cy
        bubbles = [
            # (cx, cy, w, h, radius_frac)
            (cx,          cy,          cw * 1.00, ch * 0.85, 0.45),
            (cx - cw*0.22, cy - ch*0.12, cw * 0.62, ch * 0.60, 0.45),
            (cx + cw*0.24, cy - ch*0.10, cw * 0.58, ch * 0.55, 0.45),
            (cx - cw*0.04, cy - ch*0.22, cw * 0.55, ch * 0.50, 0.45),
        ]
        self._cloud_patches = []
        for (bx, by, bw, bh, rf) in bubbles:
            p = FancyBboxPatch(
                (bx - bw / 2, by - bh / 2), bw, bh,
                boxstyle=f"round,pad=0,rounding_size={min(bw,bh)*rf}",
                linewidth=1.4,
                facecolor=c["cloud"], edgecolor=c["cloud_edge"],
                zorder=2,
            )
            ax.add_patch(p)
            self._artists.append(p)
            self._cloud_patches.append((p, bx, by, bw, bh))

        # --- база данных: цилиндр из эллипсов ---
        r = self.db_r
        dx, dy = self.db_x, self.db_y
        body_h = r * 2.4
        # тело (прямоугольник между эллипсами)
        body = Rectangle(
            (dx - r, dy - body_h / 2), 2 * r, body_h,
            facecolor=c["db_dark"], edgecolor=c["db"], linewidth=1.2,
            zorder=4,
        )
        ax.add_patch(body)
        self._artists.append(body)

        top = Ellipse((dx, dy - body_h / 2), 2 * r, r * 0.7,
                      facecolor=c["db"], edgecolor=c["db_dark"],
                      linewidth=1.0, zorder=5)
        bot = Ellipse((dx, dy + body_h / 2), 2 * r, r * 0.7,
                      facecolor=c["db_dark"], edgecolor=c["db"],
                      linewidth=1.0, zorder=4)
        ax.add_patch(top)
        ax.add_patch(bot)
        self._artists.extend([top, bot])

        # «диски» внутри цилиндра
        for k in range(1, 3):
            yy = dy - body_h / 2 + body_h * k / 3
            arc = Ellipse((dx, yy), 2 * r, r * 0.55,
                          facecolor="none", edgecolor=c["db"],
                          linewidth=0.8, alpha=0.55, zorder=5)
            ax.add_patch(arc)
            self._artists.append(arc)

        # LED-иконка над БД
        led_r = r * 0.28
        led = Circle((dx + r * 1.05, dy - body_h / 2 - r * 0.15), led_r,
                     facecolor=c["led"], edgecolor="none", zorder=6)
        ax.add_patch(led)
        self._artists.append(led)
        self._led = led

        # --- сервисы: квадраты ---
        self._svc_patches = []
        ssz = self.service_sz
        for (sx, sy) in self.services:
            sq = FancyBboxPatch(
                (sx - ssz / 2, sy - ssz / 2), ssz, ssz,
                boxstyle="round,pad=0,rounding_size=6",
                facecolor=(*c["service"], 0.10),
                edgecolor=c["service_edge"], linewidth=1.4, zorder=3,
            )
            ax.add_patch(sq)
            self._artists.append(sq)
            self._svc_patches.append((sq, sx, sy))

            # маленький акцент
            dotc = Circle((sx, sy), ssz * 0.12,
                          facecolor=c["service"], edgecolor="none",
                          alpha=0.85, zorder=4)
            ax.add_patch(dotc)
            self._artists.append(dotc)

        # --- стрелки от облака к сервисам + бегущие точки ---
        cloud_right_x = cx + cw * 0.30
        for i, (sx, sy) in enumerate(self.services):
            p0 = np.array([cloud_right_x, cy - ch * 0.05])
            p1 = np.array([sx - ssz * 0.55, sy])

            # линия-стрелка
            line = Line2D([p0[0], p1[0]], [p0[1], p1[1]],
                          color=c["arrow"], linewidth=1.4,
                          alpha=0.85, zorder=2.5)
            ax.add_line(line)
            self._artists.append(line)

            # наконечник
            ang = np.arctan2(p1[1] - p0[1], p1[0] - p0[0])
            hl = min(self.w, self.h) * 0.035
            hw = hl * 0.55
            tip = p1
            b1 = p1 - hl * np.array([np.cos(ang), np.sin(ang)]) \
                 + hw * np.array([-np.sin(ang), np.cos(ang)])
            b2 = p1 - hl * np.array([np.cos(ang), np.sin(ang)]) \
                 - hw * np.array([-np.sin(ang), np.cos(ang)])
            head = Polygon([tip, b1, b2], closed=True,
                           facecolor=c["arrow"], edgecolor="none",
                           alpha=0.85, zorder=2.6)
            ax.add_patch(head)
            self._artists.append(head)

            # бегущая точка
            dot = Circle((p0[0], p0[1]), min(self.w, self.h) * 0.011,
                         facecolor=c["dot"], edgecolor="none", zorder=7)
            ax.add_patch(dot)
            self._artists.append(dot)

            # параметры движения
            speed = 0.35 + 0.12 * i
            phase = float(self.rng.uniform(0, 1))
            self._dots.append([dot, p0.copy(), p1.copy(), phase, speed])

    # ------------------------------------------------------------------
    def update(self, t):
        """Вся анимация. Ранний выход, если не видимо."""
        if not self.visible:
            return

        # --- «дыхание» облака: лёгкое масштабирование ---
        s = 1.0 + np.sin(2 * np.pi * 0.3 * t) * 0.05
        for (p, bx, by, bw, bh) in self._cloud_patches:
            # масштабируем относительно центра облака
            cx, cy = self.cx, self.cy
            nbx = cx + (bx - cx) * s
            nby = cy + (by - cy) * s
            nbw = bw * s
            nbh = bh * s
            p.set_x(nbx - nbw / 2)
            p.set_y(nby - nbh / 2)
            p.set_width(nbw)
            p.set_height(nbh)

        # --- бегущие точки по стрелкам ---
        for (dot, p0, p1, phase, speed) in self._dots:
            u = (t * speed + phase) % 1.0
            x = p0[0] + (p1[0] - p0[0]) * u
            y = p0[1] + (p1[1] - p0[1]) * u
            dot.set_center((x, y))
            # лёгкая пульсация размера
            base_r = min(self.w, self.h) * 0.011
            dot.set_radius(base_r * (0.75 + 0.25 * np.sin(2 * np.pi * 1.5 * t + phase * 6)))

        # --- LED-мигание иконки БД ---
        if self._led is not None:
            freq = self.blink_speed
            # плавное свечение + лёгкое мерцание
            a = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(2 * np.pi * freq * t))
            self._led.set_alpha(float(np.clip(a, 0.15, 1.0)))
            base_r = self.db_r * 0.28
            self._led.set_radius(base_r * (0.9 + 0.1 * np.sin(2 * np.pi * freq * 2 * t)))

    # ------------------------------------------------------------------
    def set_visible(self, flag):
        self.visible = bool(flag)
        for a in self._artists:
            a.set_visible(self.visible)

    def set_blink_speed(self, speed):
        self.blink_speed = max(0.0, float(speed))

    def set_duration(self, d):
        self.duration = max(0.1, float(d))


# ----------------------------------------------------------------------------
# Контракт для предпросмотра
# ----------------------------------------------------------------------------
CLASS = CloudDbServices
PREVIEW = dict(
    kind="inset",
    px_rect=(300, 500, 480, 400),
    local_size=(480, 400),
    duration=8.0,
    kwargs=dict(transparent_bg=True),
)