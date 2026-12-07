"""
рисует 4 слоя нейросетей со связями между нейронами. Связи "мигают", нейроны иногда загораются красным, изображая "ошибочный" нейрон

Не выполняет ничего при импорте. Холст (ax) передаётся снаружи.
Управление — через метод update(t), где t в секундах.
"""

import numpy as np
import matplotlib.colors as mcolors
from matplotlib.patches import Circle


class NetworkSlide:
    """Сцена с 4 слоями нейронов, связями и ошибочными нейронами."""

    def __init__(
        self,
        ax,
        w=1080,
        h=1920,
        # геометрия (None → авто-масштаб от w/h)
        layer_sizes=(3, 5, 8, 2),
        orientation="vertical",
        r_neuron=None,            # радиус нейрона
        step=None,                # шаг между нейронами в слое
        margin_top=None,          # отступ сверху
        margin_bottom=None,       # отступ снизу
        # цвета
        bg="#0e1116",
        neuron_c="#6ea8fe",
        err_c="#ff5c5c",
        link_c="#8aa0c0",
        link_dim="#2a3340",
        # прозрачность фона локального Axes
        transparent_bg=False,     # True → фон Axes прозрачный (виден холст)
        # ошибки
        err_nodes=((0, 1), (2, 3), (2, 6)),
        err_start=0.45,           # доля длительности
        # динамика
        blink_speed=1.0,
        seed=42,
    ):
        # --- базовые ссылки и размеры локального Axes ---
        self.ax = ax
        self.w, self.h = w, h

        # --- слои ---
        self.layer_sizes = list(layer_sizes)
        self.layers = len(self.layer_sizes)

        # --- авто-масштаб геометрии, если не задана явно ---
        # Опорная величина — меньшая сторона Axes. Так сеть выглядит
        # одинаково пропорционально и в большом, и в маленьком Axes.
        ref = min(w, h)
        self.r_neuron = r_neuron if r_neuron is not None else ref * 0.045
        self.step = step if step is not None else ref * 0.12
        self.margin_top = margin_top if margin_top is not None else h * 0.12
        self.margin_bottom = (
            margin_bottom if margin_bottom is not None else h * 0.08
        )

        # --- цвета: конвертируем в RGB-массивы один раз ---
        self.bg = bg
        self.neuron_c = neuron_c
        self.err_c = err_c
        self.link_c = link_c
        self.link_dim = np.array(mcolors.to_rgb(link_dim))
        self.link_c_rgb = np.array(mcolors.to_rgb(link_c))
        self.neuron_c_rgb = np.array(mcolors.to_rgb(neuron_c))
        self.err_c_rgb = np.array(mcolors.to_rgb(err_c))

        # --- ошибки: отбрасываем пары с индексами вне диапазона ---
        # Это делает класс устойчивым к любому layer_sizes: если сцена
        # передала err_nodes=((0,1),(2,6)) при layer_sizes=(3,5,8,2),
        # пара (2,6) останется (слой 2, нейрон 6 — валиден), а вот (3,0)
        # при layers=4 уже была бы отброшена.
        self.err_nodes = [
            (i, j) for (i, j) in err_nodes
            if 0 <= i < self.layers and 0 <= j < self.layer_sizes[i]
        ]
        self.err_start = err_start
        self.blink_speed = blink_speed
        self._duration = None
        self._err_start_sec = err_start

        self.orientation = orientation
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

        # --- построение узлов и связей ---
        self.nodes = self._build_nodes()
        self.links = self._build_links()
        # Мягкая проверка границ — не падаем при мелких неточностях.
        self._check_bounds()

        # --- художники ---
        self.link_lines = []
        self.link_base_colors = []
        self.neuron_circles = []
        self._build_link_artists()
        self._build_neuron_artists()

        # --- фазы/частоты для мигания ---
        # Обратите внимание: len(self.err_nodes) уже отфильтрован, так что
        # массивы фаз совпадают по длине со списком ошибочных нейронов.
        self.link_phase = self._rng.uniform(0, 2 * np.pi, len(self.links))
        self.link_freq = self._rng.uniform(1.0, 2.4, len(self.links))
        self.err_phase = self._rng.uniform(0, 2 * np.pi, len(self.err_nodes))
        self.err_freq = self._rng.uniform(0.6, 1.1, len(self.err_nodes))

        # --- чтобы можно было менять извне ---
        self.visible = True

    # ---------- построение ----------
    def _build_nodes(self):
        """
        Строит координаты нейронов для каждого слоя.

        Отступы по краям берутся в долях от w/h, а не в фиксированных
        пикселях — иначе при маленькой вставке (например, w=360) сеть
        сжималась бы в узкую полосу 120..240 px.
        """
        nodes = []

        if self.orientation == "horizontal":
            # Слои идут сверху вниз: центры слоёв распределены по Y,
            # нейроны внутри слоя — по X.
            layer_centers_y = np.linspace(
                self.margin_top,
                self.h - self.margin_bottom,
                self.layers,
            )
            cx = self.w / 2
            for i, n in enumerate(self.layer_sizes):
                y = layer_centers_y[i]
                # Разброс нейронов вокруг центра слоя.
                xs = cx + (np.arange(n) - (n - 1) / 2) * self.step
                nodes.append([(float(x), float(y)) for x in xs])
        else:
            # vertical: слои идут слева направо.
            # Отступы по краям — в долях ширины Axes (а не 120 px).
            left = self.w * 0.10
            right = self.w * 0.90
            layer_centers_x = np.linspace(left, right, self.layers)
            # Центр по вертикали — между margin_top и margin_bottom.
            cy = (self.margin_top + (self.h - self.margin_bottom)) / 2
            for i, n in enumerate(self.layer_sizes):
                x = layer_centers_x[i]
                # Разброс нейронов вокруг центра слоя.
                ys = cy + (np.arange(n) - (n - 1) / 2) * self.step
                nodes.append([(float(x), float(y)) for y in ys])

        return nodes


    def _build_links(self):
        links = []
        for i in range(self.layers - 1):
            for a in range(self.layer_sizes[i]):
                for b in range(self.layer_sizes[i + 1]):
                    links.append((i, a, i + 1, b))
        return links

    def _check_bounds(self):
        """
        Мягкая проверка, что все нейроны влезают в локальный Axes.
        Раньше были жёсткие assert'ы — они роняли рендер, если авто-масштаб
        чуть промахнулся. Теперь при выходе за границы печатаем
        предупреждение и продолжаем: лучше небольшая обрезка, чем краш
        всего ролика.
        """
        eps = 1e-6
        for i, layer in enumerate(self.nodes):
            for j, (x, y) in enumerate(layer):
                if not (eps < x < self.w - eps and eps < y < self.h - eps):
                    print(
                        f"[NetworkSlide] предупреждение: нейрон "
                        f"слоя {i}, индекс {j} вне Axes: "
                        f"({x:.1f}, {y:.1f}) при w={self.w}, h={self.h}"
                    )

    @staticmethod
    def _edge_points(p1, p2, r):
        x1, y1 = p1
        x2, y2 = p2
        dx, dy = x2 - x1, y2 - y1
        d = np.hypot(dx, dy)
        if d == 0:
            return p1, p2
        ux, uy = dx / d, dy / d
        return (x1 + ux * r, y1 + uy * r), (x2 - ux * r, y2 - uy * r)

    def _build_link_artists(self):
        for (i, a, j, b) in self.links:
            p1, p2 = self._edge_points(self.nodes[i][a], self.nodes[j][b],
                                       self.r_neuron)
            ln, = self.ax.plot([p1[0], p2[0]], [p1[1], p2[1]],
                               color=self.link_c, lw=1.2, alpha=1.0, zorder=1,
                               solid_capstyle="round")
            self.link_lines.append(ln)
            self.link_base_colors.append(self.link_c_rgb.copy())

    def _build_neuron_artists(self):
        for i in range(self.layers):
            row = []
            for j in range(self.layer_sizes[i]):
                x, y = self.nodes[i][j]
                c = Circle((x, y), self.r_neuron, facecolor=self.neuron_c,
                           edgecolor="white", lw=2, alpha=1.0, zorder=3)
                self.ax.add_patch(c)
                row.append(c)
            self.neuron_circles.append(row)
            
    def _update_err_nodes(self, t, neuron_rgb):
        started = t >= self._err_start_sec
        for k, (i, j) in enumerate(self.err_nodes):
            circ = self.neuron_circles[i][j]
            if not started:
                circ.set_facecolor(neuron_rgb)
            else:
                s = 0.5 + 0.5 * np.sin(
                    2 * np.pi * self.err_freq[k] * self.blink_speed * t
                    + self.err_phase[k]
                )
                col = self.neuron_c_rgb * (1 - s) + self.err_c_rgb * s
                circ.set_facecolor(np.clip(col, 0, 1))
            circ.set_alpha(1.0)
            
    # ---------- динамика ----------
    def update(self, t):
        """t — время в секундах."""
        if not self.visible:
            return

        spd = self.blink_speed

        # --- 1) связи: плавное мигание между link_dim и link_c ---
        for k, ln in enumerate(self.link_lines):
            s = 0.5 + 0.5 * np.sin(
                2 * np.pi * self.link_freq[k] * spd * t + self.link_phase[k]
            )
            col = self.link_dim + (self.link_base_colors[k] - self.link_dim) * s
            ln.set_color(col)

        # --- 2) обычные нейроны: лёгкое «дыхание» яркости ---
        ns = 0.85 + 0.15 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.8 * spd * t))
        neuron_rgb = np.clip(self.neuron_c_rgb * ns, 0, 1)
        err_set = set(self.err_nodes)
        for i in range(self.layers):
            for j in range(self.layer_sizes[i]):
                if (i, j) not in err_set:
                    self.neuron_circles[i][j].set_facecolor(neuron_rgb)
                    self.neuron_circles[i][j].set_alpha(1.0)

        # --- 3) ошибочные нейроны: красное мигание после err_start ---
        # Один вызов — раньше было два подряд, что давало лишнюю работу.
        self._update_err_nodes(t, neuron_rgb)
        

    def _update_err_nodes(self, t, neuron_rgb):
        err_set = set(self.err_nodes)
        # доля прогресса: сцена не знает DURATION, поэтому err_start
        # трактуем как «долю от длительности», которую задаёт управляющий скрипт.
        # По умолчанию — порог в секундах, задаётся через set_duration().
        started = t >= self._err_start_sec
        for k, (i, j) in enumerate(self.err_nodes):
            circ = self.neuron_circles[i][j]
            if not started:
                circ.set_facecolor(neuron_rgb)
            else:
                s = 0.5 + 0.5 * np.sin(
                    2 * np.pi * self.err_freq[k] * self.blink_speed * t
                    + self.err_phase[k]
                )
                col = self.neuron_c_rgb * (1 - s) + self.err_c_rgb * s
                circ.set_facecolor(np.clip(col, 0, 1))
            circ.set_alpha(1.0)

    # ---------- настройки извне ----------
    def set_blink_speed(self, speed):
        self.blink_speed = float(speed)

    def set_duration(self, duration):
        """Управляющий скрипт сообщает длительность — нужно для err_start."""
        self._duration = duration
        self._err_start_sec = self.err_start * duration

    def set_visible(self, flag):
        self.visible = bool(flag)
        for ln in self.link_lines:
            ln.set_visible(self.visible)
        for row in self.neuron_circles:
            for c in row:
                c.set_visible(self.visible)

CLASS = NetworkSlide
PREVIEW = dict(
    kind="inset",
    px_rect=(140, 560, 800, 800),
    local_size=(800, 800),
    duration=8.0,
    kwargs=dict(layer_sizes=(3, 5, 8, 2), err_nodes=[(2, 3)], err_start=0.5,
                transparent_bg=True),
)