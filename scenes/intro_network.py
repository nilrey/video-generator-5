from objects.nuronet_layers import NetworkSlide
from objects.server_rack import ServerRackSlide
from objects.laptop_slide import LaptopSlide
from title_object import TitleObject
from scene import Scene, compose, slide_in_from_left, slide_in_from_bottom, drift

W, H = 1080, 1920
DURATION = 10.0

def build(scene: Scene) -> None:

    # --- 1) фон: лёгкий градиент + мягкая пульсация ---
    scene.add_background(
        gradient=("#11151c", "#0a0d12"),
        gradient_axis="vertical",
        pulse_freq=0.15,
        pulse_amp=0.04,
        blink_speed=1.0,
    )

    # --- 2) три серверные стойки в ряд (вставки) ---
    # Размеры прямоугольников на главном холсте (пиксели).
    rack_px_w, rack_px_h = 300, 900
    gap = 30
    total_w = 3 * rack_px_w + 2 * gap
    x0 = (W - total_w) / 2                  # центрируем ряд по горизонтали
    y0 = (H - rack_px_h) / 2                # центрируем по вертикали

    # --- 2a) сеть: всплывает снизу (delay=0.3), затем лёгкий дрейф ---
    # compose склеивает два движения: сначала въезд, затем покачивание
    # относительно уже сдвинутой позиции.
    scene.add_inset(
        NetworkSlide,
        px_rect=(W // 2 - 300, 950, 600, 700),   # положение и размер на холсте
        local_size=(600, 700),                    # внутренняя геометрия
        zorder=Scene.Z_OVERLAY,
        transparent_bg=True,                      # виден градиент холста
        blink_speed=1.0,
        seed=42,
        layer_sizes=(3, 5, 8, 2),
        err_nodes=((0, 1), (2, 3), (2, 6)),
        orientation="horizontal",
        # Въезд снизу: за 1.2 c, дистанция 0.7 доли фигуры (~1300 px).
        # Дрейф — маленькие амплитуды (0.008/0.006), чтобы не «плыло» на глаз.
        motion=compose(
            lambda t, r, info: slide_in_from_bottom(
                t, r, info, delay=0.3, dur=1.2, distance=0.7
            ),
            lambda t, r, info: drift(
                t, r, info, amp_x=0.008, amp_y=0.006, freq=0.25
            ),
        ),
        visible_range=(0.3, DURATION + 0.1),
    )

    # --- 2b) стойки: въезжают по очереди слева, потом лёгкий дрейф ---
    for i in range(3):
        # x-координата i-й стойки на главном холсте.
        x = x0 + i * (rack_px_w + gap)

        # Разные наборы «ошибочных» юнитов — чтобы стойки отличались.
        err_units = (3, 7, 11, 18) if i == 0 else (2, 9, 15)

        # Каскадная задержка: каждая следующая стойка выезжает на 0.25 c позже.
        delay = 0.5 + i * 0.25

        # Фабрика: lambda принимает ax и пробрасывает kwargs в конструктор.
        # motion-лямбды замыкают delay и i — передаём их как default-args,
        # чтобы значения не «уплывали» при переопределении в цикле.
        scene.add_inset(
            lambda ax, **kw: ServerRackSlide(ax, **kw),
            px_rect=(x, y0, rack_px_w, rack_px_h),
            local_size=(360, 1080),          # внутренняя геометрия — крупнее
            zorder=Scene.Z_INSET_BASE + i,
            transparent_bg=True,
            blink_speed=1.0,
            seed=42 + i,
            err_units=err_units,
            rack_units=12,                   # 12 юнитов достаточно на 300 px
            motion=compose(
                lambda t, r, info, d=delay: slide_in_from_left(
                    t, r, info, delay=d, dur=1.0, distance=0.9
                ),
                lambda t, r, info, ph=i * 1.3: drift(
                    t, r, info, amp_x=0.006, amp_y=0.010,
                    freq=0.2, phase=ph,
                ),
            ),
            visible_range=(delay, DURATION + 0.1),
        )

    # --- 3) ноутбук с кодом: въезжает слева и встаёт справа ---
    # px_rect задаёт КОНЕЧНУЮ позицию (её берёт base_rect).
    # Стартовая позиция = конечная минус distance (см. slide_in_from_left).
    lap_w, lap_h = 420, 460
    lap_left_end_px = int(0.55 * W)          # конечный left в пикселях (≈594)
    # distance в долях фигуры: от left_end до left_start за левым краем.
    # left_start = lap_left_end_px/W - distance → при distance=0.97 получаем ≈ -0.42
    lap_distance = 0.97
    scene.add_inset(
        LaptopSlide,
        px_rect=(lap_left_end_px, H - 520, lap_w, lap_h),  # конечная позиция
        local_size=(lap_w, lap_h),
        zorder=Scene.Z_OVERLAY,
        transparent_bg=True,
        blink_speed=1.0,
        seed=7,
        motion=compose(
            lambda t, r, info: slide_in_from_left(
                t, r, info, delay=1.8, dur=1.4, distance=lap_distance
            ),
            lambda t, r, info: drift(
                t, r, info, amp_x=0.005, amp_y=0.004, freq=0.35
            ),
        ),
        # Видим только во время и после въезда (объект остаётся на экране).
        visible_range=(1.8, DURATION + 0.1),
    )

    # --- 4) заголовки на главном ax, поверх вставок ---
    scene.add(TitleObject(
        scene.ax, "Как сеть учится?",
        x=W / 2, y=110, w=W, h=H,
        fontsize=44, weight="bold",
        zorder=Scene.Z_TITLE,
    ))
    scene.add(TitleObject(
        scene.ax, "кто виноват в ошибке?",
        x=W / 2, y=170, w=W, h=H,
        fontsize=26, color="#9fb3c8", weight="normal",
        alpha_base=0.9, alpha_amp=0.1, blink_freq=0.5,
        zorder=Scene.Z_TITLE,
    ))
