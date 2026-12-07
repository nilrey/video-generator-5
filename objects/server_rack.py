"""
Рисует серверную стойку: корпус, юниты с серверами, индикаторы (мигают),
вентиляционные решётки, кабели. Некоторые индикаторы "ошибочные" — горят красным.

Не выполняет ничего при импорте. Холст (ax) передаётся снаружи.
Управление — через метод update(t), где t в секундах.
"""

import numpy as np
import matplotlib.colors as mcolors
from matplotlib.patches import Rectangle, FancyBboxPatch, Circle, Polygon


class ServerRackSlide:
    """Сцена с серверной стойкой: юниты, индикаторы, кабели."""

    def __init__(
        self,
        ax,
        w=1080,
        h=1920,
        # геометрия стойки (None → авто-масштаб от w/h)
        rack_w=None,              # ширина корпуса стойки
        rack_h=None,              # высота корпуса
        rack_units=24,            # количество юнитов (1U)
        unit_gap=6,               # зазор между юнитами
        # цвета
        bg="#0e1116",
        rack_c="#1a1f27",         # корпус стойки
        rack_edge="#3a4553",      # рамка стойки
        unit_c="#222933",         # панель юнита
        unit_edge="#39424f",
        vent_c="#12161c",         # вентиляционная решётка
        led_ok="#39e08a",         # зелёный индикатор
        led_act="#6ea8fe",        # синий (активность)
        led_err="#ff5c5c",        # красный (ошибка)
        led_off="#2a3340",        # выключен
        cable_c="#8aa0c0",
        # прозрачность фона локального Axes
        transparent_bg=False,     # True → фон Axes прозрачный (виден холст)
        # ошибки
        err_units=(3, 7, 11, 18),  # индексы юнитов с ошибкой
        err_start=0.4,             # доля длительности
        # динамика
        blink_speed=1.0,
        seed=42,
    ):
        # --- базовые ссылки и размеры локального Axes ---
        self.ax = ax
        self.w, self.h = w, h

        # --- авто-масштаб геометрии стойки, если не задана явно ---
        # Стойка занимает ~48% ширины и ~85% высоты локального Axes.
        # Это позволяет одному и тому же классу рисоваться и в большом
        # Axes (w=1080, h=1920), и в маленькой вставке (w=360, h=1080).
        if rack_w is None:
            rack_w = w * 0.48
        if rack_h is None:
            rack_h = h * 0.85

        self.rack_w = rack_w
        self.rack_h = rack_h
        self.rack_units = rack_units
        self.unit_gap = unit_gap

        # --- цвета: конвертируем в RGB-массивы один раз ---
        self.bg = bg
        self.rack_c_rgb = np.array(mcolors.to_rgb(rack_c))
        self.rack_edge_rgb = np.array(mcolors.to_rgb(rack_edge))
        self.unit_c_rgb = np.array(mcolors.to_rgb(unit_c))
        self.unit_edge_rgb = np.array(mcolors.to_rgb(unit_edge))
        self.vent_rgb = np.array(mcolors.to_rgb(vent_c))
        self.led_ok_rgb = np.array(mcolors.to_rgb(led_ok))
        self.led_act_rgb = np.array(mcolors.to_rgb(led_act))
        self.led_err_rgb = np.array(mcolors.to_rgb(led_err))
        self.led_off_rgb = np.array(mcolors.to_rgb(led_off))
        self.cable_rgb = np.array(mcolors.to_rgb(cable_c))

        # --- ошибки: отбрасываем индексы вне диапазона [0, rack_units) ---
        # Это делает класс устойчивым к любому числу юнитов: если сцена
        # передала err_units=(3, 7, 11, 18) при rack_units=12, индекс 18
        # просто игнорируется, а не роняет update() с IndexError.
        self.err_units = [u for u in err_units if 0 <= u < rack_units]
        self.err_start = err_start
        self.blink_speed = blink_speed
        self._duration = None
        self._err_start_sec = err_start

        self._rng = np.random.default_rng(seed)

        # --- настройка локального Axes ---
        # Ось Y инвертирована (0 сверху), координаты — локальные пиксели.
        ax.set_xlim(0, w)
        ax.set_ylim(h, 0)
        ax.axis("off")
        # Фон: прозрачный для вставок (виден градиент главного холста),
        # иначе — сплошной bg.
        if transparent_bg:
            ax.patch.set_alpha(0)
        else:
            ax.set_facecolor(bg)

        # --- геометрия стойки внутри локального Axes ---
        # Центрируем по горизонтали; по вертикали — по центру.
        self.rack_x = (w - rack_w) / 2
        self.rack_y = (h - rack_h) / 2
        # Высота одного юнита: (высота стойки - зазоры) / число юнитов.
        self.unit_h = (rack_h - (rack_units + 1) * unit_gap) / rack_units

        # --- мягкая проверка границ (не падаем на маленьких вставках) ---
        self._check_bounds()

        # --- художники ---
        self.leds = []            # список (unit_idx, led_idx, circle, kind)
        self.unit_patches = []
        self.vent_lines = []
        self._build_rack()
        self._build_units()
        self._build_cables()

        # --- фазы/частоты для мигания индикаторов ---
        n_leds = len(self.leds)
        self.led_phase = self._rng.uniform(0, 2 * np.pi, n_leds)
        self.led_freq = self._rng.uniform(0.8, 3.2, n_leds)
        self.err_phase = self._rng.uniform(0, 2 * np.pi, len(self.err_units))
        self.err_freq = self._rng.uniform(0.6, 1.1, len(self.err_units))

        self.visible = True


    def _check_bounds(self):
        """
        Мягкая проверка, что стойка влезает в локальный Axes.
        Раньше были жёсткие assert'ы — они роняли программу при малых
        вставках (например, w=360 при rack_w=520). Теперь при выходе за
        границы просто печатаем предупреждение: объект всё равно нарисуется,
        возможно, с небольшим обрезом — это лучше, чем падение рендера.
        """
        eps = 1e-6
        if not (eps < self.rack_x < self.w - eps and
                eps < self.rack_y < self.h - eps):
            print(
                f"[ServerRackSlide] предупреждение: стойка вне Axes "
                f"(rack_x={self.rack_x:.1f}, rack_y={self.rack_y:.1f}, "
                f"w={self.w}, h={self.h})"
            )
        if self.rack_x + self.rack_w > self.w + eps:
            print(
                f"[ServerRackSlide] предупреждение: стойка шире Axes "
                f"(rack_x+rack_w={self.rack_x + self.rack_w:.1f} > w={self.w})"
            )
        if self.rack_y + self.rack_h > self.h + eps:
            print(
                f"[ServerRackSlide] предупреждение: стойка выше Axes "
                f"(rack_y+rack_h={self.rack_y + self.rack_h:.1f} > h={self.h})"
            )

    def _build_rack(self):
        # корпус
        body = FancyBboxPatch(
            (self.rack_x, self.rack_y), self.rack_w, self.rack_h,
            boxstyle="round,pad=0,rounding_size=18",
            facecolor=self.rack_c_rgb, edgecolor=self.rack_edge_rgb,
            lw=3, zorder=1,
        )
        self.ax.add_patch(body)
        # верхняя и нижняя "крышки"
        for y in (self.rack_y - 24, self.rack_y + self.rack_h + 4):
            cap = Rectangle((self.rack_x - 14, y), self.rack_w + 28, 20,
                            facecolor=self.rack_edge_rgb, edgecolor="none",
                            zorder=2)
            self.ax.add_patch(cap)

    def _build_units(self):
        x0 = self.rack_x + 30
        w_unit = self.rack_w - 60
        for u in range(self.rack_units):
            y = self.rack_y + self.unit_gap + u * (self.unit_h + self.unit_gap)
            # панель юнита
            patch = Rectangle((x0, y), w_unit, self.unit_h,
                              facecolor=self.unit_c_rgb,
                              edgecolor=self.unit_edge_rgb, lw=1.2,
                              zorder=3)
            self.ax.add_patch(patch)
            self.unit_patches.append(patch)

            # вентиляционная решётка (слева)
            vent_x = x0 + 16
            vent_w = w_unit * 0.42
            n_slits = max(3, int(self.unit_h // 6))
            for k in range(n_slits):
                vy = y + (k + 0.5) * self.unit_h / n_slits
                ln, = self.ax.plot(
                    [vent_x, vent_x + vent_w], [vy, vy],
                    color=self.vent_rgb, lw=1.4, alpha=0.9, zorder=4,
                    solid_capstyle="round",
                )
                self.vent_lines.append(ln)

            # индикаторы справа: 3 шт
            led_x0 = x0 + w_unit - 24
            for li in range(3):
                cx = led_x0 - li * 16
                cy = y + self.unit_h / 2
                kind = ("ok", "act", "err")[li]
                base_col = {
                    "ok": self.led_ok_rgb,
                    "act": self.led_act_rgb,
                    "err": self.led_err_rgb,
                }[kind]
                circ = Circle((cx, cy), 4.2,
                              facecolor=base_col, edgecolor="none",
                              zorder=6, alpha=1.0)
                self.ax.add_patch(circ)
                self.leds.append((u, li, circ, kind))

    def _build_cables(self):
        # несколько кабелей, уходящих вниз от стойки
        x_base = self.rack_x + self.rack_w * 0.5
        y_base = self.rack_y + self.rack_h
        n = 5
        for k in range(n):
            off = (k - (n - 1) / 2) * 40
            pts = [
                (x_base + off, y_base),
                (x_base + off + self._rng.uniform(-20, 20), y_base + 60),
                (x_base + off * 1.6, y_base + 140),
            ]
            xs, ys = zip(*pts)
            ln, = self.ax.plot(xs, ys, color=self.cable_rgb, lw=3,
                               alpha=0.6, zorder=0, solid_capstyle="round")
            # запоминаем базовый цвет (для мигания не нужен, оставим статичным)

    # ---------- динамика ----------
    def update(self, t):
        if not self.visible:
            return
        spd = self.blink_speed
        err_units_set = set(self.err_units)

        started = t >= self._err_start_sec
        # карта фаз ошибок по юнитам
        err_map = {u: k for k, u in enumerate(self.err_units)}

        for idx, (u, li, circ, kind) in enumerate(self.leds):
            s = 0.5 + 0.5 * np.sin(
                2 * np.pi * self.led_freq[idx] * spd * t + self.led_phase[idx]
            )
            if kind == "ok":
                col = self.led_ok_rgb * (0.55 + 0.45 * s)
            elif kind == "act":
                col = self.led_act_rgb * (0.25 + 0.75 * s)
            else:  # err
                if u in err_units_set and started:
                    k = err_map[u]
                    se = 0.5 + 0.5 * np.sin(
                        2 * np.pi * self.err_freq[k] * spd * t
                        + self.err_phase[k]
                    )
                    col = self.led_err_rgb * (0.35 + 0.65 * se)
                else:
                    col = self.led_off_rgb
            circ.set_facecolor(np.clip(col, 0, 1))

        # лёгкое "дыхание" юнитов с ошибкой
        # (защитная проверка: err_units мог быть изменён извне)
        for u in self.err_units:
            if not (0 <= u < len(self.unit_patches)):
                continue
            patch = self.unit_patches[u]
            if started:
                k = err_map[u]
                se = 0.5 + 0.5 * np.sin(
                    2 * np.pi * self.err_freq[k] * spd * t + self.err_phase[k]
                )
                col = self.unit_c_rgb * (1 - 0.25 * se) + self.led_err_rgb * (0.25 * se)
                patch.set_facecolor(np.clip(col, 0, 1))
            else:
                patch.set_facecolor(self.unit_c_rgb)

    # ---------- настройки извне ----------
    def set_blink_speed(self, speed):
        self.blink_speed = float(speed)

    def set_duration(self, duration):
        self._duration = duration
        self._err_start_sec = self.err_start * duration

    def set_visible(self, flag):
        self.visible = bool(flag)
        for _, _, c, _ in self.leds:
            c.set_visible(self.visible)
        for p in self.unit_patches:
            p.set_visible(self.visible)
        for ln in self.vent_lines:
            ln.set_visible(self.visible)


# --- декларация для preview.py (см. preview.py, конвенция CLASS + PREVIEW) ---
CLASS = ServerRackSlide
PREVIEW = dict(
    kind="inset",
    px_rect=(390, 510, 300, 900),
    local_size=(360, 1080),
    duration=8.0,
    kwargs=dict(rack_units=12, err_units=[3, 7], err_start=0.5,
                transparent_bg=True),
)