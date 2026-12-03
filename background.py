"""
Background — фоновый слой сцены. Поддерживает:
  - сплошной цвет
  - градиент (вертикальный/горизонтальный)
  - текстуру-изображение (numpy array) с прозрачностью
  - лёгкую пульсацию яркости (опционально)

Рисуется на отдельном Axes позади остальных (zorder отрицательный).
"""

import numpy as np
import matplotlib.colors as mcolors
from matplotlib.patches import Rectangle


class Background:
    def __init__(
        self,
        ax,
        w,
        h,
        color="#0e1116",
        # градиент
        gradient=None,            # (top_color, bottom_color) или None
        gradient_axis="vertical", # "vertical" | "horizontal"
        # текстура
        texture=None,             # np.ndarray HxW (grayscale 0..1) или HxWx3/4
        texture_alpha=1.0,
        texture_extent=None,      # (x0, x1, y0, y1); по умолчанию весь кадр
        # динамика
        pulse_freq=0.0,           # Гц; 0 — статично
        pulse_amp=0.0,            # доля яркости
        blink_speed=1.0,
        zorder=-10,
        seed=0,
    ):
        self.ax = ax
        self.w, self.h = w, h
        self.color = color
        self.gradient = gradient
        self.gradient_axis = gradient_axis
        self.texture = texture
        self.texture_alpha = texture_alpha
        self.texture_extent = texture_extent or (0, w, h, 0)
        self.pulse_freq = pulse_freq
        self.pulse_amp = pulse_amp
        self.blink_speed = blink_speed
        self.zorder = zorder
        self._phase = np.random.default_rng(seed).uniform(0, 2 * np.pi)

        self._artists = []
        self._build()

    def _build(self):
        # 1) базовый слой: цвет или градиент
        if self.gradient is not None:
            top, bottom = self.gradient
            if self.gradient_axis == "vertical":
                arr = np.linspace(0, 1, 256).reshape(-1, 1)
            else:
                arr = np.linspace(0, 1, 256).reshape(1, -1)
            c0 = np.array(mcolors.to_rgb(top))
            c1 = np.array(mcolors.to_rgb(bottom))
            img = c0[None, None, :] * (1 - arr[..., None]) + \
                  c1[None, None, :] * arr[..., None]
            self._base = self.ax.imshow(
                img, extent=(0, self.w, self.h, 0),
                aspect="auto", zorder=self.zorder, interpolation="bilinear",
            )
            self._artists.append(self._base)
        else:
            rect = Rectangle((0, 0), self.w, self.h,
                             facecolor=self.color, edgecolor="none",
                             zorder=self.zorder)
            self.ax.add_patch(rect)
            self._base = rect
            self._artists.append(rect)

        # 2) текстура поверх базового слоя
        self._tex = None
        if self.texture is not None:
            self._tex = self.ax.imshow(
                self.texture, extent=self.texture_extent,
                aspect="auto", alpha=self.texture_alpha,
                zorder=self.zorder + 1, interpolation="bilinear",
            )
            self._artists.append(self._tex)

    def update(self, t):
        if self.pulse_freq <= 0 or self.pulse_amp <= 0:
            return
        s = 0.5 + 0.5 * np.sin(
            2 * np.pi * self.pulse_freq * self.blink_speed * t + self._phase
        )
        k = 1.0 + self.pulse_amp * (s - 0.5) * 2  # [1-amp, 1+amp]
        k = float(np.clip(k, 0.0, 2.0))
        if isinstance(self._base, Rectangle):
            base_rgb = np.array(mcolors.to_rgb(self.color))
            self._base.set_facecolor(np.clip(base_rgb * k, 0, 1))
        else:
            self._base.set_alpha(float(np.clip(1.0 * k, 0, 1)))

    def set_blink_speed(self, speed):
        self.blink_speed = float(speed)

    def set_visible(self, flag):
        for a in self._artists:
            a.set_visible(bool(flag))