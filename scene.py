"""
scene.py — управляющий скрипт: собирает объекты на одном холсте и рендерит.

Архитектура (вариант 3 из Идея.txt):
  * Главный холст 1080×1920 — это fig + один главный ax (Scene.ax).
    На нём живут фоновый слой (Background) и заголовки (TitleObject).
  * Каждый «сложный» объект (ServerRackSlide, LaptopSlide, NetworkSlide, ...)
    живёт в СВОЁМ локальном Axes — «вставке» (inset), которая размещается
    на главном холсте прямоугольником в долях фигуры (fig.add_axes).
  * Объект ничего не знает про то, где он находится на главном холсте:
    он рисует в локальных координатах (0..w, 0..h), а масштаб получается
    автоматически, потому что мал сам Axes.
  * Scene.update(t) обходит self.objects и вызывает update(t) у каждого.
  * Scene.render(...) снимает весь fig через grab_frame — вставки попадают
    в кадр автоматически, менять рендер не нужно.

Универсальность:
  * add_inset(factory, ...) принимает ЛЮБУЮ фабрику callable(ax, **kwargs),
    возвращающую объект с update(t). Так можно добавлять новые объекты,
    не трогая Scene.
  * Слои zorder вынесены в константы класса, чтобы не плодить магические числа.
  * set_object_visible умеет прятать как inset-Axes (быстро и надёжно),
    так и объекты на главном ax (fallback через obj.set_visible).

Анимация положения и видимости вставок (добавлено):
  * Каждая вставка может получить motion=callable(t, base_rect, info) -> rect
    в долях фигуры. Scene._apply_inset_motion(t) вызывает её каждый кадр и
    передаёт результат в ax_local.set_position(...). Так работают въезды,
    выезды, дрейф и любые комбинации — объект при этом не меняется.
  * visible_range=(t_start, t_end) задаёт окно видимости вставки; Scene
    включает/выключает Axes по расписанию в _apply_schedule(t).
  * Готовые хелперы движения (slide_in_from_*, drift, fade_in, compose)
    лежат в этом же модуле — это чистые функции, не трогающие Scene.
"""

import os
import time
import datetime
import math

import numpy as np
import matplotlib
matplotlib.use("Agg")                     # бэкенд без GUI — для рендера в файл
import matplotlib.pyplot as plt
# import matplotlib.colors as mcolors
from matplotlib.animation import FFMpegWriter
# from matplotlib.patches import Rectangle, FancyBboxPatch, Circle, Polygon

# Импорт объектов сцены. Каждый объект — независимый класс,
# принимающий (ax, w, h, ...) и умеющий update(t).
from objects.nuronet_layers import NetworkSlide
from objects.server_rack import ServerRackSlide
from objects.laptop_slide import LaptopSlide


from title_object import TitleObject
from background import Background


# ============================================================================
# Motion helpers — чистые функции вида (t, base_rect, info) -> rect.
#
# rect задаётся в долях фигуры [left, bottom, width, height] (как fig.add_axes).
# info — словарь с полями: w, h (главный холст в пикселях), duration (сек),
#        index (порядковый номер вставки в Scene.insets).
# base_rect — исходный прямоугольник вставки; хелперы НЕ мутируют его,
#             а возвращают новый список. Это позволяет безопасно комбинировать
#             их через compose(...) — каждая следующая получает результат
#             предыдущей.
# ============================================================================
def _ease_out_cubic(p):
    """Плавное замедление к концу: быстрый старт, мягкая остановка."""
    p = max(0.0, min(1.0, p))
    return 1.0 - (1.0 - p) ** 3


def _ease_in_out(p):
    """Симметричное сглаживание: медленный старт и финиш."""
    p = max(0.0, min(1.0, p))
    return p * p * (3.0 - 2.0 * p)


def slide_in_from_left(t, base_rect, info, delay=0.0, dur=1.0, distance=0.6):
    """Въезд слева: сдвиг влево на distance (доли фигуры) с затуханием."""
    p = _ease_out_cubic((t - delay) / max(dur, 1e-6))
    left = base_rect[0] - (1.0 - p) * distance
    return [left, base_rect[1], base_rect[2], base_rect[3]]


def slide_in_from_right(t, base_rect, info, delay=0.0, dur=1.0, distance=0.6):
    """Въезд справа: сдвиг вправо на distance."""
    p = _ease_out_cubic((t - delay) / max(dur, 1e-6))
    left = base_rect[0] + (1.0 - p) * distance
    return [left, base_rect[1], base_rect[2], base_rect[3]]


def slide_in_from_bottom(t, base_rect, info, delay=0.0, dur=1.0, distance=0.6):
    """
    Выезд снизу вверх: сдвиг вниз на distance в долях фигуры.
    Помним: bottom — координата СНИЗУ (ось Y фигуры не инвертирована),
    поэтому «снизу» = меньше bottom → вычитаем (1-p)*distance.
    """
    p = _ease_out_cubic((t - delay) / max(dur, 1e-6))
    bottom = base_rect[1] - (1.0 - p) * distance
    return [base_rect[0], bottom, base_rect[2], base_rect[3]]


def slide_in_from_top(t, base_rect, info, delay=0.0, dur=1.0, distance=0.6):
    """Выезд сверху вниз: сдвиг вверх на distance."""
    p = _ease_out_cubic((t - delay) / max(dur, 1e-6))
    bottom = base_rect[1] + (1.0 - p) * distance
    return [base_rect[0], bottom, base_rect[2], base_rect[3]]


def fade_in(t, base_rect, info, delay=0.0, dur=1.0):
    """Заглушка: возвращает rect без изменений (видимостью управляет visible_range)."""
    return list(base_rect)


def drift(t, base_rect, info, amp_x=0.02, amp_y=0.01, freq=0.3, phase=0.0):
    """
    Лёгкое покачивание вокруг базовой позиции.
    amp_x/amp_y — амплитуды в долях фигуры (маленькие: 0.005–0.02).
    Разные частоты по X и Y, чтобы не было ощущения линейного качания.
    """
    dx = amp_x * math.sin(2 * math.pi * freq * t + phase)
    dy = amp_y * math.cos(2 * math.pi * freq * 0.7 * t + phase)
    return [base_rect[0] + dx, base_rect[1] + dy, base_rect[2], base_rect[3]]


def compose(*funcs):
    """
    Последовательное применение нескольких motion-функций.
    Результат первой передаётся как base_rect во вторую и т.д.
    Пример: compose(slide_in_from_left(...), drift(...)) — сначала въезд,
    затем постоянный дрейф относительно уже сдвинутой позиции.
    """
    def _motion(t, base_rect, info):
        rect = base_rect
        for fn in funcs:
            rect = fn(t, rect, info)
        return rect
    return _motion


def window_visible(t, start, end):
    """True, если t внутри [start, end]. Утилита для ручных расписаний."""
    return start <= t <= end


# ============================================================================
# Scene — контейнер объектов и вставок.
# ============================================================================
class Scene:
    """
    Контейнер объектов. Каждый объект умеет update(t).

    Главный холст: self.fig + self.ax (1080×1920 по умолчанию).
    Вставки: self.insets — список словарей с объектом, его локальным Axes,
             прямоугольником в долях фигуры и zorder.
    """

    # --- Константы слоёв zorder (чтобы не плодить магические числа) ---
    Z_BG = -10          # фоновый слой (Background)
    Z_INSET_BASE = 0    # базовая вставка (первая)
    Z_OVERLAY = 10      # оверлеи поверх вставок
    Z_TITLE = 20        # заголовки — самые верхние

    def __init__(self, w=1080, h=1920, bg="#0e1116", duration=8.0):
        # --- размеры главного холста в пикселях ---
        self.w, self.h = w, h
        # --- длительность ролика (используется motion-функциями и render) ---
        self.duration = duration

        # --- фигура: figsize в дюймах при dpi=100 даёт ровно w×h пикселей ---
        self.fig = plt.figure(figsize=(w / 100, h / 100), dpi=100)

        # --- главный ax на всю фигуру [0, 0, 1, 1] ---
        self.ax = self.fig.add_axes([0, 0, 1, 1])

        # --- фон фигуры и главного ax ---
        self.fig.patch.set_facecolor(bg)
        self.ax.set_facecolor(bg)

        # --- координаты главного ax: пиксели, ось Y инвертирована ---
        self.ax.set_xlim(0, w)
        self.ax.set_ylim(h, 0)
        self.ax.axis("off")

        # --- списки объектов и вставок ---
        self.objects = []   # все объекты с update(t)
        self.insets = []    # только вставки (для будущих Switcher/Animator)
        # --- расписание видимости: [(t_start, t_end, obj), ...] ---
        self.schedule = []

    # ------------------------------------------------------------------
    # Добавление объектов на главный ax (фон, заголовки, оверлеи)
    # ------------------------------------------------------------------
    def add(self, obj):
        """Добавляет любой объект с update(t) в общий список."""
        self.objects.append(obj)
        return obj

    def add_background(self, **kwargs):
        """Фоновый слой. Принимает те же аргументы, что Background()."""
        bg = Background(self.ax, self.w, self.h, **kwargs)
        return self.add(bg)

    def add_texture(self, texture, **kwargs):
        """Текстура поверх текущего фона (без отдельного Background)."""
        kwargs.setdefault("zorder", self.Z_BG + 1)
        # Background с одним лишь изображением, без базового прямоугольника
        bg = Background(
            self.ax, self.w, self.h,
            color="none", texture=texture, **kwargs,
        )
        # прячем базовый прямоугольник — остаётся только текстура
        if hasattr(bg, "_base") and hasattr(bg._base, "set_visible"):
            bg._base.set_visible(False)
        return self.add(bg)

    # ------------------------------------------------------------------
    # Вставки: объекты в собственных локальных Axes
    # ------------------------------------------------------------------
    def px_rect_to_fig(self, x, y, w, h):
        """
        Пересчёт прямоугольника из пикселей главного холста (ось Y сверху
        вниз) в доли фигуры (ось Y снизу вверх) для fig.add_axes.

        x, y — левый верхний угол в пикселях; w, h — размеры в пикселях.
        Возвращает [left, bottom, width, height] в долях фигуры (0..1).
        """
        return [
            x / self.w,                       # left
            1.0 - (y + h) / self.h,           # bottom (снизу!)
            w / self.w,                       # width
            h / self.h,                       # height
        ]

    def add_inset(
        self,
        factory,
        rect=None,
        *,
        px_rect=None,
        zorder=None,
        local_size=None,
        motion=None,
        visible_range=None,
        **kwargs,
    ):
        """
        Создаёт локальный Axes («вставку») и поселяет в него объект.

        factory    — callable(ax_local, **kwargs) -> объект с update(t).
                     Обычно это класс (ServerRackSlide, LaptopSlide, ...)
                     или lambda для передачи специфичных аргументов.
        rect       — [left, bottom, width, height] в долях фигуры (0..1).
        px_rect    — альтернатива rect: (x, y, w, h) в пикселях главного
                     холста (левый верхний угол, ось Y сверху).
        zorder     — zorder самого Axes на главном холсте.
                     None → Z_INSET_BASE + len(self.insets).
        local_size — (local_w, local_h) в локальных пикселях — задаёт
                     внутреннюю геометрию объекта. None → берётся из px_rect
                     (или из rect * размеры холста).
        motion     — опциональная функция (t, base_rect, info) -> rect.
                     Вызывается каждый кадр в _apply_inset_motion; результат
                     уходит в ax_local.set_position. None → вставка статична.
        visible_range — (t_start, t_end) в секундах. Вне окна Axes прячется
                     через set_object_visible; внутри — показывается. None →
                     вставка видима всё время.
        **kwargs   — пробрасываются в factory.

        Возвращает созданный объект.
        """
        # --- 1) определяем rect в долях фигуры ---
        if rect is None:
            if px_rect is None:
                raise ValueError("Нужен rect или px_rect")
            rect = self.px_rect_to_fig(*px_rect)

        # --- 2) определяем локальные размеры (внутренняя геометрия) ---
        if local_size is None:
            if px_rect is not None:
                local_size = (px_rect[2], px_rect[3])
            else:
                local_size = (rect[2] * self.w, rect[3] * self.h)

        # --- 3) zorder по умолчанию: следующий слой над базовым ---
        if zorder is None:
            zorder = self.Z_INSET_BASE + len(self.insets)

        # --- 4) создаём локальный Axes ---
        ax_local = self.fig.add_axes(rect, zorder=zorder)
        # Прозрачный фон: градиент главного холста просвечивает сквозь вставку.
        ax_local.patch.set_alpha(0)
        # Убираем деления и рамки — это «холст внутри холста», а не график.
        ax_local.set_xticks([])
        ax_local.set_yticks([])
        for spine in ax_local.spines.values():
            spine.set_visible(False)

        # --- 5) создаём объект через фабрику ---
        obj = factory(ax_local, w=local_size[0], h=local_size[1], **kwargs)

        # --- 6) запоминаем вставку и объект ---
        # Ссылка на Axes — нужна для set_object_visible и будущих анимаций
        # положения (ax_local.set_position).
        obj._inset_ax = ax_local
        obj._inset_rect = list(rect)
        obj._inset_zorder = zorder

        # Запись вставки: base_rect — «якорь» для motion-функций (они его не
        # мутируют), rect — текущий прямоугольник (обновляется при движении).
        inset_info = {
            "obj": obj,
            "ax": ax_local,
            "rect": list(rect),
            "base_rect": list(rect),
            "zorder": zorder,
            "motion": motion,
            "visible_range": visible_range,
            "index": len(self.insets),
        }
        self.insets.append(inset_info)
        self.objects.append(obj)

        # Регистрируем окно видимости в расписании — Scene сам будет
        # включать/выключать Axes без ручного вмешательства.
        if visible_range is not None:
            self.schedule.append((visible_range[0], visible_range[1], obj))

        return obj

    # ------------------------------------------------------------------
    # Управление видимостью
    # ------------------------------------------------------------------
    def set_object_visible(self, obj, flag):
        """
        Прячет/показывает объект. Для вставок — прячет сам Axes (быстро и
        надёжно: не нужно обходить всех художников). Для объектов на главном
        ax — fallback через obj.set_visible(flag).
        """
        ax_local = getattr(obj, "_inset_ax", None)
        if ax_local is not None:
            ax_local.set_visible(bool(flag))
        elif hasattr(obj, "set_visible"):
            obj.set_visible(bool(flag))

    # ------------------------------------------------------------------
    # Обновление/рендер
    # ------------------------------------------------------------------
    def _apply_inset_motion(self, t):
        """
        Двигает вставки: для каждой с motion-функцией пересчитывает rect
        и передаёт его в ax_local.set_position. Объект внутри локального
        Axes об этом ничего не знает — рисует в своих 0..w, 0..h.
        """
        for ins in self.insets:
            motion = ins["motion"]
            if motion is None:
                continue
            info = {
                "w": self.w,
                "h": self.h,
                "duration": self.duration,
                "index": ins["index"],
            }
            try:
                new_rect = motion(t, ins["base_rect"], info)
            except TypeError:
                # поддерживаем и старый стиль (t, base_rect) без info
                new_rect = motion(t, ins["base_rect"])
            if new_rect is not None:
                ins["ax"].set_position(new_rect)
                ins["rect"] = list(new_rect)

    def _apply_schedule(self, t):
        """
        Включает/выключает вставки по visible_range. В отличие от motion,
        это дешёвая операция (флаг visible у Axes), поэтому можно
        вызывать каждый кадр.
        """
        for start, end, obj in self.schedule:
            self.set_object_visible(obj, start <= t <= end)

    def update(self, t):
        """
        Обходит все объекты и вызывает update(t). Устойчиво к объектам без
        метода update (декоративные объекты без динамики).

        Порядок важен: сначала двигаем вставки и применяем расписание
        видимости (это меняет геометрию/видимость Axes), затем — внутренние
        update(t) объектов, чтобы их художники рисовались уже с учётом
        новых позиций/состояний.
        """
        self._apply_inset_motion(t)
        self._apply_schedule(t)
        for obj in self.objects:
            upd = getattr(obj, "update", None)
            if callable(upd):
                upd(t)

    def render(self, out, fps=30, duration=None):
        """
        Рендер всего холста в mp4. Вставки попадают в кадр автоматически,
        потому что grab_frame снимает весь fig.

        duration=None → берётся self.duration (заданный в конструкторе).
        """
        if duration is None:
            duration = self.duration
        self.duration = duration

        # --- число кадров ---
        n_frames = int(fps * duration)

        # --- писатель FFMpeg: h264, yuv420p — совместимо с большинством плееров ---
        writer = FFMpegWriter(
            fps=fps, codec="libx264",
            extra_args=["-pix_fmt", "yuv420p", "-crf", "20"],
        )

        print(f"[render] старт: {out} | {n_frames} кадров @ {fps} fps, {duration}s")
        t0 = time.perf_counter()

        # --- цикл по кадрам: update(t) + снятие кадра ---
        with writer.saving(self.fig, out, dpi=100):
            for f in range(n_frames):
                self.update(f / fps)
                writer.grab_frame()

                # --- прогресс: первый, каждый 100-й и последний кадр ---
                done = f + 1
                if done == 1 or done % 100 == 0 or done == n_frames:
                    elapsed = time.perf_counter() - t0
                    fps_real = done / elapsed if elapsed > 0 else 0.0
                    print(
                        f"[render] кадр {done}/{n_frames} "
                        f"({fps_real:.1f} fps реальн.)"
                    )

        print(f"Готово: {out}")


# ============================================================================
# main — сборка сцены и рендер.
# ============================================================================
def main():

    # --- создаём сцену ---
    from scenes import intro_network
    scene = Scene(intro_network.W, intro_network.H, duration=intro_network.DURATION)
    intro_network.build(scene)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    os.makedirs("out", exist_ok=True)
    scene.render(f"out/{timestamp}.mp4", fps=30)

    # --- 5) рендер ---
    # scene.render(f"out/{timestamp}.mp4", fps=30, duration=DURATION)


if __name__ == "__main__":
    main()