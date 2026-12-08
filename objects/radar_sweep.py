"""objects/radar_sweep.py - RadarSweep: круговой радар с вращающимся сектором и метками.

Назначение
----------
Объект рисует стилизованный радар: окружности дальности, перекрестие,
вращающийся световой сектор с градиентным хвостом, мигающие метки целей
и подписи дистанции. Анимация: сектор вращается с заданной скоростью,
метки пульсируют (мигают) с частотой blink_speed, хвост сектора
постепенно затухает.

Параметры конструктора
----------------------
ax : Axes
    Готовый локальный Axes от Scene.add_inset.
w, h : float
    Локальные размеры области объекта.
n_rings : int
    Число концентрических окружностей дальности.
n_ticks : int
    Число радиальных делений (лучей перекрестия).
n_blips : int
    Число меток целей на экране.
sweep_speed : float
    Скорость вращения сектора, оборотов в секунду (умножается на blink_speed).
blip_phase_jitter : float
    Разброс начальных фаз меток в долях периода [0, 1].
colors : dict или None
    Цвета: ring, cross, sweep_core, sweep_tail, blip, text, bg.
blink_speed : float
    Множитель темпа анимации (0 - замирание, 1 - базовый темп).
seed : int или None
    Сид для np.random.default_rng.
transparent_bg : bool
    Если True - фон прозрачный, иначе заливается colors["bg"].

Что анимируется в update(t)
---------------------------
- Угол сектора: sweep_angle = 2*pi*sweep_speed*blink_speed*t.
- Прозрачность и размер меток: пульсация по синусу с фазой метки.
- Яркость хвоста сектора: несколько сегментов с убывающей альфой,
  каждый со сдвигом угла назад от текущего.
"""

import numpy as np
from matplotlib.patches import Circle, Wedge
from matplotlib.lines import Line2D
from matplotlib.text import Text


class RadarSweep:
    """Радар с вращающимся сектором, кольцами дальности и мигающими метками."""

    def __init__(self, ax, w, h, n_rings=4, n_ticks=12, n_blips=7,
                 sweep_speed=0.25, blip_phase_jitter=0.0, colors=None,
                 blink_speed=1.0, seed=None, transparent_bg=True):
        """Сохраняет параметры, настраивает Axes и строит художников.

        Все геометрические размеры считаются от w/h. Случайность только
        через np.random.default_rng(seed). Никаких новых художников в update.
        """
        self.ax = ax
        self.w = float(w)
        self.h = float(h)

        # Числовые параметры с мягкой валидацией диапазонов.
        self.n_rings = int(max(1, n_rings))
        self.n_ticks = int(max(3, n_ticks))
        self.n_blips = int(max(0, n_blips))
        self.sweep_speed = float(sweep_speed)
        self.blip_phase_jitter = float(np.clip(blip_phase_jitter, 0.0, 1.0))
        self.blink_speed = float(blink_speed)

        # Цветовая схема по умолчанию - зеленоватый фосфорный радар.
        default_colors = {
            "ring": "#2f6b3a",
            "cross": "#2f6b3a",
            "sweep_core": "#8dff9e",
            "sweep_tail": "#3fbf5a",
            "blip": "#d6ff6b",
            "text": "#9be8a6",
            "bg": "#04120a",
        }
        if colors:
            default_colors.update(colors)
        self.colors = default_colors

        # Радиус экрана радара: вписываем в локальную область с отступом.
        self.cx = self.w / 2.0
        self.cy = self.h / 2.0
        self.radius = 0.42 * min(self.w, self.h)

        # Настройка Axes по контракту: Y вниз, без осей, фон по флагу.
        ax.set_xlim(0, self.w)
        ax.set_ylim(self.h, 0)
        ax.set_aspect("equal", adjustable="box")
        ax.axis("off")
        if transparent_bg:
            ax.patch.set_alpha(0)
        else:
            ax.set_facecolor(self.colors["bg"])

        # Генератор случайности и распределение меток по экрану.
        self.rng = np.random.default_rng(seed)
        self._blip_data = self._make_blip_data()

        # Хранилище художников и построение сцены.
        self._artists = {}
        self._build()

    def _make_blip_data(self):
        """Возвращает массив меток: (angle_rad, dist_frac, phase, size)."""
        data = []
        for _ in range(self.n_blips):
            # Угол и расстояние в полярных координатах относительно центра.
            ang = self.rng.uniform(0.0, 2.0 * np.pi)
            dist = self.rng.uniform(0.15, 0.95)
            phase = self.rng.uniform(0.0, 1.0) * self.blip_phase_jitter
            size = self.rng.uniform(0.6, 1.0)
            data.append((ang, dist, phase, size))
        return data

    def _build(self):
        """Создает все художники один раз и складывает их в self._artists."""
        ax = self.ax
        artists = {}

        # Фоновая заливка диска (если фон не прозрачный, это подложка).
        disk = Circle((self.cx, self.cy), self.radius,
                      facecolor=self.colors["bg"], edgecolor="none",
                      alpha=0.35, zorder=0)
        ax.add_patch(disk)
        artists["disk"] = disk

        # Концентрические кольца дальности.
        rings = []
        for i in range(1, self.n_rings + 1):
            r = self.radius * i / self.n_rings
            ring = Circle((self.cx, self.cy), r, facecolor="none",
                          edgecolor=self.colors["ring"], linewidth=1.0,
                          alpha=0.6, zorder=1)
            ax.add_patch(ring)
            rings.append(ring)
        artists["rings"] = rings

        # Радиальные лучи (перекрестие и деления).
        cross = []
        for k in range(self.n_ticks):
            ang = 2.0 * np.pi * k / self.n_ticks
            x2 = self.cx + self.radius * np.cos(ang)
            y2 = self.cy + self.radius * np.sin(ang)
            line = Line2D([self.cx, x2], [self.cy, y2],
                          color=self.colors["cross"], linewidth=0.7,
                          alpha=0.35, zorder=1)
            ax.add_line(line)
            cross.append(line)
        artists["cross"] = cross

        # Внешняя окружность - более яркая граница экрана.
        border = Circle((self.cx, self.cy), self.radius, facecolor="none",
                        edgecolor=self.colors["ring"], linewidth=1.6,
                        alpha=0.9, zorder=2)
        ax.add_patch(border)
        artists["border"] = border

        # Сектор-хвост: несколько сегментов с убывающей альфой.
        self.n_tail = 6
        self.tail_span = np.deg2rad(70.0)  # общая угловая ширина хвоста
        tail = []
        for i in range(self.n_tail):
            seg = Wedge((self.cx, self.cy), self.radius, 0.0, 0.0,
                        facecolor=self.colors["sweep_tail"],
                        edgecolor="none", zorder=3)
            ax.add_patch(seg)
            tail.append(seg)
        artists["tail"] = tail

        # Яркое "перо" сектора - тонкий клин у текущего угла.
        self.core_span = np.deg2rad(10.0)
        core = Wedge((self.cx, self.cy), self.radius, 0.0, 0.0,
                     facecolor=self.colors["sweep_core"],
                     edgecolor="none", alpha=0.55, zorder=4)
        ax.add_patch(core)
        artists["core"] = core

        # Метки целей: кружки с разной альфой и размером.
        blips = []
        for (ang, dist, _phase, size) in self._blip_data:
            x = self.cx + self.radius * dist * np.cos(ang)
            y = self.cy + self.radius * dist * np.sin(ang)
            r = 3.0 * size
            circ = Circle((x, y), r, facecolor=self.colors["blip"],
                          edgecolor="none", alpha=0.9, zorder=5)
            ax.add_patch(circ)
            blips.append(circ)
        artists["blips"] = blips

        # Подпись дистанции в углу экрана.
        label = Text(0.03 * self.w, 0.06 * self.h, "RANGE 40 km",
                     fontsize=7, color=self.colors["text"],
                     ha="left", va="top", zorder=6)
        ax.add_artist(label)
        artists["label"] = label

        self._artists = artists

    def _polar_xy(self, angle, radius):
        """Переводит полярные координаты в экранные (Y вниз)."""
        return (self.cx + radius * np.cos(angle),
                self.cy + radius * np.sin(angle))

    def update(self, t):
        """Обновляет угол сектора, хвост и пульсацию меток по времени t.

        Только меняет свойства существующих художников.
        """
        speed = self.blink_speed
        # Базовый угол сектора, вращается против часовой стрелки.
        angle = 2.0 * np.pi * self.sweep_speed * speed * t

        # Хвост: сегменты назад по углу с убывающей альфой.
        tail = self._artists["tail"]
        for i, seg in enumerate(tail):
            # i=0 - самый дальний хвост, i=n-1 - ближе к перу.
            frac = (i + 1) / self.n_tail
            seg_angle = angle - self.tail_span * (1.0 - frac)
            span = self.tail_span / self.n_tail
            # Wedge принимает градусы, theta1/theta2 по математике (CCW).
            seg.set_theta1(np.rad2deg(seg_angle - span))
            seg.set_theta2(np.rad2deg(seg_angle))
            seg.set_alpha(0.05 + 0.22 * frac)

        # Яркое перо в текущем угле.
        core = self._artists["core"]
        core.set_theta1(np.rad2deg(angle - self.core_span / 2.0))
        core.set_theta2(np.rad2deg(angle + self.core_span / 2.0))
        # Небольшая пульсация яркости пера.
        core.set_alpha(0.45 + 0.15 * (0.5 + 0.5 * np.sin(2.0 * np.pi * speed * t)))

        # Пульсация меток: каждая со своей фазой.
        blips = self._artists["blips"]
        for circ, (_ang, _dist, phase, size) in zip(blips, self._blip_data):
            pulse = 0.5 + 0.5 * np.sin(2.0 * np.pi * (speed * t + phase))
            circ.set_alpha(0.25 + 0.7 * pulse)
            circ.set_radius(3.0 * size * (0.8 + 0.5 * pulse))

    def set_visible(self, flag):
        """Показывает или скрывает всех художников объекта."""
        for key, val in self._artists.items():
            if isinstance(val, list):
                for artist in val:
                    artist.set_visible(flag)
            else:
                val.set_visible(flag)

    def set_blink_speed(self, v):
        """Меняет множитель темпа анимации (0 - замирание)."""
        self.blink_speed = float(v)

    def set_duration(self, duration):
        """Запоминает длительность сцены для возможных таймингов."""
        self.duration = float(duration)

    def _check_bounds(self):
        """Мягко предупреждает, если геометрия выходит за локальную область."""
        if self.radius <= 0:
            print("RadarSweep: radius <= 0, объект не будет виден")
        if self.radius * 2 > min(self.w, self.h):
            print("RadarSweep: радиус больше половины локальной области")


CLASS = RadarSweep
PREVIEW = dict(
    kind="inset",
    px_rect=(240, 660, 600, 600),
    local_size=(600, 600),
    duration=8.0,
    kwargs=dict(
        transparent_bg=True,
        n_rings=4,
        n_ticks=12,
        n_blips=7,
        sweep_speed=0.25,
        blip_phase_jitter=0.6,
        seed=7,
    ),
)