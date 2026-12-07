import numpy as np
import matplotlib.colors as mcolors
from matplotlib.patches import Rectangle, FancyBboxPatch, Circle, Polygon


# ============================================================================
# LaptopSlide — ноутбук с открытой крышкой и кодом на экране.
# ============================================================================
class LaptopSlide:
    """
    Рисует ноутбук (база + открытая крышка) с «кодом» на экране.

    Контракт с Scene (как у ServerRackSlide):
      * конструктор принимает ax, w, h (локальные пиксели вставки);
      * рисует в локальных координатах 0..w, 0..h (ось Y инвертирована);
      * update(t) — анимация: мигающий курсор, «печать» строк, мерцание
        индикатора питания, лёгкое свечение экрана;
      * set_visible(flag) — прячет всех художников;
      * set_blink_speed(speed) — общий множитель скорости анимации;
      * set_duration(d) — если нужно привязать тайминги к длительности ролика.

    Внутренняя геометрия задаётся в локальных пикселях и масштабируется
    автоматически вместе с Axes.
    """

    # Палитра по умолчанию (можно переопределить через kwargs).
    DEFAULT_COLORS = dict(
        body="#2b3038",          # корпус ноутбука (база и рамка крышки)
        body_edge="#454c57",     # светлая грань корпуса
        screen_bg="#0d1b2a",     # фон экрана
        screen_glow="#1b3a5c",   # «свечение» экрана (градиент)
        code_kw="#7f9cf5",       # ключевые слова
        code_str="#68d391",      # строки
        code_num="#f6ad55",      # числа
        code_com="#5a6b7a",      # комментарии
        code_plain="#cbd5e0",    # обычный текст
        cursor="#e2e8f0",        # курсор
        power_led="#39e08a",     # индикатор питания
        keyboard="#1c2026",      # клавиатура
        trackpad="#22272e",      # тачпад
    )

    def __init__(
        self,
        ax,
        w=360,
        h=600,
        # геометрия (в локальных пикселях; None → авто от w/h)
        base_w=None,             # ширина базы ноутбука
        base_h=None,             # толщина базы
        lid_w=None,              # ширина крышки (чуть шире базы)
        lid_h=None,              # высота крышки
        # цвета
        transparent_bg=True,     # фон локального Axes прозрачный
        bg="#0e1116",            # используется, только если transparent_bg=False
        colors=None,             # dict поверх DEFAULT_COLORS
        # содержимое экрана
        code_lines=None,         # список строк кода; None → дефолтный код
        font_family="monospace",
        font_size=None,          # None → авто от lid_w
        # динамика
        type_speed=14.0,         # символов в секунду при «печати»
        cursor_blink_freq=1.2,   # Гц мигания курсора
        glow_freq=0.25,          # Гц лёгкого свечения экрана
        glow_amp=0.06,           # амплитуда свечения (доля яркости)
        blink_speed=1.0,
        seed=7,
    ):
        # --- базовые ссылки и размеры локального Axes ---
        self.ax = ax
        self.w, self.h = w, h

        # --- цвета: дефолт + переопределения ---
        pal = dict(self.DEFAULT_COLORS)
        if colors:
            pal.update(colors)
        # Конвертируем в RGB-массивы один раз — так быстрее менять яркость.
        self._rgb = {k: np.array(mcolors.to_rgb(v)) for k, v in pal.items()}

        # --- геометрия: авто-масштаб, если не задана явно ---
        # Ноутбук занимает ~80% ширины и ~70% высоты локального Axes.
        self.lid_w = lid_w if lid_w is not None else w * 0.80
        self.lid_h = lid_h if lid_h is not None else h * 0.55
        self.base_w = base_w if base_w is not None else w * 0.92
        self.base_h = base_h if base_h is not None else h * 0.06

        # Размер шрифта кода — пропорционален ширине крышки.
        self.font_size = font_size if font_size is not None else max(6, self.lid_w * 0.028)
        self.font_family = font_family

        # Центрируем ноутбук по горизонтали; по вертикали — чуть ниже центра,
        # чтобы над ним оставалось место (например, под заголовок в кадре).
        self.base_x = (w - self.base_w) / 2
        self.base_y = h * 0.72               # верх базы (ось Y инвертирована)
        self.lid_x = (w - self.lid_w) / 2
        self.lid_y = self.base_y - self.lid_h  # крышка стоит над базой

        # --- содержимое экрана ---
        self.code_lines = code_lines if code_lines is not None else [
            "import torch",
            "from model import Net",
            "",
            "net = Net()",
            "opt = torch.optim.Adam(",
            "    net.parameters(),",
            "    lr=1e-3)",
            "",
            "for x, y in loader:",
            "    loss = net.loss(x, y)",
            "    loss.backward()",
            "    opt.step()",
            "    opt.zero_grad()",
        ]
        # Полный текст для «печати» и позиции начала каждой строки.
        self._full_text = "\n".join(self.code_lines)
        self._line_starts = []
        pos = 0
        for ln in self.code_lines:
            self._line_starts.append(pos)
            pos += len(ln) + 1               # +1 за '\n'

        # --- динамика ---
        self.type_speed = float(type_speed)
        self.cursor_blink_freq = float(cursor_blink_freq)
        self.glow_freq = float(glow_freq)
        self.glow_amp = float(glow_amp)
        self.blink_speed = float(blink_speed)
        self._duration = None
        self._rng = np.random.default_rng(seed)
        self._glow_phase = self._rng.uniform(0, 2 * np.pi)

        # --- настройка локального Axes ---
        ax.set_xlim(0, w)
        ax.set_ylim(h, 0)                    # инвертированная ось Y
        ax.axis("off")
        if transparent_bg:
            ax.patch.set_alpha(0)            # виден фон главного холста
        else:
            ax.set_facecolor(bg)

        # --- художники и построение ---
        self._artists = []
        self._text_artist = None             # один text на весь код
        self._cursor_artist = None
        self._power_led = None
        self._screen_glow_rect = None
        self._build()

        self.visible = True

    # ------------------------------------------------------------------
    # Построение геометрии
    # ------------------------------------------------------------------
    def _add(self, artist):
        """Регистрирует художника, чтобы set_visible мог его спрятать."""
        self._artists.append(artist)
        return artist

    def _build(self):
        """Строит все статические элементы ноутбука."""
        # 1) «Свечение» экрана — полупрозрачный прямоугольник поверх фона
        #    экрана. Яркость меняется в update(t).
        self._screen_glow_rect = self._add(self.ax.add_patch(Rectangle(
            (self.lid_x, self.lid_y), self.lid_w, self.lid_h,
            facecolor=self._rgb["screen_bg"], edgecolor="none",
            zorder=1, alpha=1.0,
        )))

        # 2) Корпус крышки (рамка вокруг экрана) — рисуем ПОД экраном,
        #    поэтому zorder меньше. Толщина рамки ~4% ширины крышки.
        frame = self.lid_w * 0.04
        self._add(self.ax.add_patch(FancyBboxPatch(
            (self.lid_x - frame, self.lid_y - frame),
            self.lid_w + 2 * frame, self.lid_h + 2 * frame,
            boxstyle="round,pad=0,rounding_size=10",
            facecolor=self._rgb["body"], edgecolor=self._rgb["body_edge"],
            lw=2, zorder=0,
        )))

        # 3) Код на экране — один text с многострочным содержимым.
        #    Позиция — левый верхний угол экрана с небольшим отступом.
        pad_x = self.lid_w * 0.06
        pad_y = self.lid_h * 0.08
        self._text_artist = self._add(self.ax.text(
            self.lid_x + pad_x, self.lid_y + pad_y, "",
            color=self._rgb["code_plain"], fontsize=self.font_size,
            family=self.font_family, ha="left", va="top",
            zorder=3, linespacing=1.25,
        ))
        # Курсор — отдельный text "▌", чтобы мигать независимо от кода.
        self._cursor_artist = self._add(self.ax.text(
            0, 0, "▌",
            color=self._rgb["cursor"], fontsize=self.font_size,
            family=self.font_family, ha="left", va="top",
            zorder=4, alpha=0.0,
        ))

        # 4) База ноутбука (корпус снизу) — рисуем ПОВЕРХ нижней части крышки,
        #    чтобы получился «излом».
        self._add(self.ax.add_patch(FancyBboxPatch(
            (self.base_x, self.base_y), self.base_w, self.base_h,
            boxstyle="round,pad=0,rounding_size=8",
            facecolor=self._rgb["body"], edgecolor=self._rgb["body_edge"],
            lw=2, zorder=5,
        )))

        # 5) Клавиатура — тёмный прямоугольник на базе (вид сверху).
        kb_pad = self.base_h * 0.18
        self._add(self.ax.add_patch(Rectangle(
            (self.base_x + self.base_w * 0.08, self.base_y + kb_pad),
            self.base_w * 0.84, self.base_h - 2 * kb_pad,
            facecolor=self._rgb["keyboard"], edgecolor="none", zorder=6,
        )))

        # 6) Тачпад — маленький прямоугольник по центру базы.
        tp_w = self.base_w * 0.18
        tp_h = self.base_h * 0.35
        self._add(self.ax.add_patch(Rectangle(
            (self.base_x + (self.base_w - tp_w) / 2,
             self.base_y + self.base_h - kb_pad - tp_h * 1.2),
            tp_w, tp_h,
            facecolor=self._rgb["trackpad"], edgecolor=self._rgb["body_edge"],
            lw=0.8, zorder=7,
        )))

        # 7) Индикатор питания на базе (справа).
        self._power_led = self._add(self.ax.add_patch(Circle(
            (self.base_x + self.base_w * 0.94, self.base_y + self.base_h * 0.5),
            self.base_h * 0.10,
            facecolor=self._rgb["power_led"], edgecolor="none",
            zorder=8, alpha=1.0,
        )))

        # 8) «Подставка» — тонкая полоса под базой (намёк на стол).
        self._add(self.ax.add_patch(Rectangle(
            (self.base_x - self.base_w * 0.04,
             self.base_y + self.base_h - 2),
            self.base_w * 1.08, 3,
            facecolor=self._rgb["body_edge"], edgecolor="none",
            zorder=4, alpha=0.5,
        )))

    # ------------------------------------------------------------------
    # Динамика
    # ------------------------------------------------------------------
    def _typed_text(self, t):
        """
        Возвращает часть кода, «напечатанную» к моменту t.
        Скорость — type_speed символов/с (с учётом blink_speed).
        """
        if self.type_speed <= 0:
            return self._full_text
        n = int(self.type_speed * self.blink_speed * t)
        return self._full_text[:n]

    def _cursor_position(self, typed):
        """Позиция курсора (x, y) в локальных координатах — сразу после
        последнего напечатанного символа."""
        # Разбиваем на строки и находим позицию конца.
        lines = typed.split("\n")
        last = lines[-1]
        # Приблизительная ширина символа monospace ≈ 0.6 * font_size.
        char_w = self.font_size * 0.6
        pad_x = self.lid_w * 0.06
        pad_y = self.lid_h * 0.08
        x = self.lid_x + pad_x + len(last) * char_w
        y = self.lid_y + pad_y + (len(lines) - 1) * self.font_size * 1.25
        return x, y

    def update(self, t):
        """Анимация: печать кода, мигание курсора, свечение, LED питания."""
        if not self.visible:
            return

        spd = self.blink_speed

        # 1) «Печать» кода.
        typed = self._typed_text(t)
        self._text_artist.set_text(typed)

        # 2) Курсор: мигает, пока идёт печать, и продолжает мигать после.
        cx, cy = self._cursor_position(typed)
        self._cursor_artist.set_position((cx, cy))
        blink = 0.5 + 0.5 * np.sin(
            2 * np.pi * self.cursor_blink_freq * spd * t
        )
        self._cursor_artist.set_alpha(float(blink))

        # 3) Лёгкое «свечение» экрана — меняем яркость фона экрана.
        g = 0.5 + 0.5 * np.sin(
            2 * np.pi * self.glow_freq * spd * t + self._glow_phase
        )
        k = 1.0 + self.glow_amp * (g - 0.5) * 2
        base = self._rgb["screen_bg"]
        glow = self._rgb["screen_glow"]
        col = np.clip(base * (1 - 0.5 * (k - 1)) + glow * 0.5 * (k - 1), 0, 1)
        self._screen_glow_rect.set_facecolor(col)

        # 4) LED питания — ровное дыхание.
        led = 0.55 + 0.45 * np.sin(2 * np.pi * 0.4 * spd * t)
        self._power_led.set_facecolor(
            np.clip(self._rgb["power_led"] * (0.4 + 0.6 * led), 0, 1)
        )

    # ------------------------------------------------------------------
    # Настройки извне (контракт с Scene)
    # ------------------------------------------------------------------
    def set_blink_speed(self, speed):
        self.blink_speed = float(speed)

    def set_duration(self, duration):
        self._duration = float(duration)

    def set_visible(self, flag):
        self.visible = bool(flag)
        for a in self._artists:
            a.set_visible(self.visible)

CLASS = LaptopSlide
PREVIEW = dict(
    kind="inset",
    px_rect=(330, 730, 420, 460),
    local_size=(420, 460),
    duration=8.0,
    kwargs=dict(transparent_bg=True),
)