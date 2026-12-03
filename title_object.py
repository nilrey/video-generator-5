"""
TitleObject — заголовок/подзаголовок сцены как объект с update(t).
Может мигать, плавно проявляться, менять прозрачность.
"""

import numpy as np


class TitleObject:
    def __init__(
        self,
        ax,
        text,
        x,
        y,
        w,
        h,
        fontsize=44,
        color="white",
        weight="bold",
        ha="center",
        va="center",
        zorder=10,
        # динамика (по умолчанию — статичный)
        alpha_base=1.0,
        alpha_amp=0.0,        # амплитуда пульсации прозрачности
        blink_freq=0.0,       # Гц; 0 — не мигает
        blink_speed=1.0,      # общий множитель, как у слайда
        fade_in=0.0,          # секунд; 0 — без появления
        seed=0,
    ):
        self.ax = ax
        self.w, self.h = w, h
        self.alpha_base = alpha_base
        self.alpha_amp = alpha_amp
        self.blink_freq = blink_freq
        self.blink_speed = blink_speed
        self.fade_in = fade_in
        self._phase = np.random.default_rng(seed).uniform(0, 2 * np.pi)

        self.text = ax.text(
            x, y, text,
            color=color, fontsize=fontsize, ha=ha, va=va,
            fontweight=weight, zorder=zorder,
        )
        self.text.set_alpha(self._alpha_at(0.0))

    def _alpha_at(self, t):
        a = self.alpha_base
        if self.blink_freq > 0 and self.alpha_amp > 0:
            s = 0.5 + 0.5 * np.sin(
                2 * np.pi * self.blink_freq * self.blink_speed * t + self._phase
            )
            a = self.alpha_base + self.alpha_amp * (s - 0.5) * 2  # [-amp, +amp]
        if self.fade_in > 0 and t < self.fade_in:
            a *= t / self.fade_in
        return float(np.clip(a, 0.0, 1.0))

    def update(self, t):
        self.text.set_alpha(self._alpha_at(t))

    def set_blink_speed(self, speed):
        self.blink_speed = float(speed)

    def set_visible(self, flag):
        self.text.set_visible(bool(flag))