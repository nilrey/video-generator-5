Текущее состояние проекта
Назначение

Проект — рендеринг вертикальных видео (Shorts, 1080×1920, mp4/libx264) из анимированных сцен на matplotlib. Реализована архитектура переиспользуемых объектов сцены: каждый визуальный элемент — самостоятельный класс с методом update(t), который управляющий скрипт вызывает на каждом кадре. Импорт модулей не имеет побочных эффектов.

Сложные объекты (стойки, ноутбук, нейросеть) живут в собственных локальных Axes-вставках (fig.add_axes), размещённых на главном холсте прямоугольником в долях фигуры. Объект рисует в локальных координатах 0..w, 0..h и ничего не знает о своём положении на холсте; масштаб получается автоматически.
Структура файлов
text

PROJECT_MAP.md
scene.py                  — управляющий скрипт: собирает объекты на одном холсте и рендерит.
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
                                
background.py             — Background
title_object.py           — TitleObject
laptop_slide.py           — LaptopSlide
objects/
    __init__.py
    nuronet_layers.py     — NetworkSlide
    server_rack.py        — ServerRackSlide

Компоненты
scene.py — управляющий скрипт

class Scene — контейнер объектов на главном холсте (fig/ax) + менеджер вставок.

    __init__ — создаёт fig 1080×1920, главный ax на весь кадр, оси xlim(0,W), ylim(H,0) (инверсия Y), тёмный фон. Инициализирует self.objects (все объекты с update(t)) и self.insets (список вставок с obj, ax, rect, zorder).

    Константы слоёв: Z_BG=-10, Z_INSET_BASE=0, Z_OVERLAY=10, Z_TITLE=20.

    add(obj) — регистрирует объект в self.objects.

    add_background(**kwargs) — фабрика Background.

    add_texture(texture, **kwargs) — текстура поверх фона (фабрика Background с отключённым базовым прямоугольником).

    px_rect_to_fig(x, y, w, h) — пересчёт прямоугольника из пикселей главного холста (Y сверху) в доли фигуры (Y снизу) для fig.add_axes.

    add_inset(factory, rect=None, *, px_rect=None, zorder=None, local_size=None, **kwargs) — создаёт локальный Axes (fig.add_axes(rect, zorder=...)), делает его фон прозрачным (ax_local.patch.set_alpha(0)), убирает деления/рамки, вызывает factory(ax_local, w=local_w, h=local_h, **kwargs), складывает объект в self.objects и запись в self.insets. На объект вешает _inset_ax, _inset_rect, _inset_zorder — для управления видимостью и будущих анимаций положения. rect и local_size можно не задавать, если есть px_rect.

    set_object_visible(obj, flag) — для вставок прячет ax_local.set_visible(flag) (быстро, надёжно); для объектов на главном ax — fallback через obj.set_visible(flag).

    update(t) — обходит self.objects, вызывает obj.update(t), если метод есть (устойчиво к декоративным объектам без динамики).

    render(out, fps, duration) — FFMpegWriter (libx264, yuv420p, crf 20), цикл по кадрам: update(f/fps) → grab_frame(). Вставки попадают в кадр автоматически — grab_frame снимает весь fig. Печатает прогресс и реальный fps.

main() — сборка сцены: фон-градиент с пульсацией, три ServerRackSlide в ряд (вставки 300×900, local_size=360×1080, rack_units=12, разные err_units, seed), LaptopSlide в левом нижнем углу (вставка 420×460), два TitleObject («Как сеть учится?», «кто виноват в ошибке?») на главном ax поверх вставок. Рендер в out/<timestamp>.mp4.
background.py — Background

Фоновый слой (zorder=−10, текстура −9).

    __init__ — цвет / градиент (vertical/horizontal) / текстура (numpy array) / texture_alpha / texture_extent; опциональная пульсация (pulse_freq, pulse_amp, blink_speed); seed для фазы.

    _build — создаёт базовый слой (Rectangle или imshow-градиент) и слой текстуры.

    update(t) — пульсация яркости/альфы (если pulse_freq>0), иначе no-op.

    set_blink_speed, set_visible.

title_object.py — TitleObject

Заголовок/подзаголовок как объект (zorder=10 по умолчанию).

    __init__ — текст, позиция, шрифт, цвет, alpha_base, alpha_amp, blink_freq, blink_speed, fade_in, zorder.

    _alpha_at(t) — расчёт альфы: пульсация + fade-in, клип в [0,1].

    update(t) — применяет альфу.

    set_blink_speed, set_visible.

objects/server_rack.py — ServerRackSlide

Сцена «серверная стойка»: корпус, юниты с панелями, вентиляционные решётки, индикаторы (мигают), кабели. Часть индикаторов и юнитов к середине видео становится «ошибочной» (красной).

    __init__ — параметры: rack_w=None, rack_h=None (авто-масштаб от w/h: w*0.48, h*0.85), rack_units, unit_gap, цвета (rack_c, rack_edge, unit_c, unit_edge, vent_c, led_ok/act/err/off, cable_c), err_units, err_start, blink_speed, seed, transparent_bg (прозрачный фон Axes). Настраивает локальный Axes (xlim(0,w), ylim(h,0), axis("off"), при transparent_bg — ax.patch.set_alpha(0), иначе set_facecolor(bg)). Фильтрует err_units по диапазону [0, rack_units). Строит leds, unit_patches, vent_lines, кабели, фазы/частоты (led_phase/freq, err_phase/freq). _duration=None, _err_start_sec=err_start.

    _check_bounds — мягкая проверка: печатает предупреждение при выходе стойки за границы Axes (раньше были assert).

    _build_rack / _build_units / _build_cables — корпус, юниты с решётками и LED, кабели.

    update(t) — LED мигают (ok — зелёный, act — синий, err — красный после _err_start_sec, иначе led_off); юниты с ошибкой «дышат» красным после старта.

    set_blink_speed, set_duration(duration) (задаёт _err_start_sec = err_start·duration), set_visible.

objects/nuronet_layers.py — NetworkSlide

Сцена «слои нейронов со связями»: связи мигают, часть нейронов к середине видео становится «ошибочными» (красными).

    __init__ — параметры: layer_sizes=(3,5,8,2), orientation («vertical»/«horizontal»), геометрия r_neuron=None, step=None, margin_top=None, margin_bottom=None (авто-масштаб от min(w,h) и h), цвета (neuron_c, err_c, link_c, link_dim), err_nodes, err_start, blink_speed, seed, transparent_bg (прозрачный фон Axes). Фильтрует err_nodes по валидным (слой, нейрон). Строит nodes, links, художников, фазы/частоты (link_phase/freq, err_phase/freq). _duration=None, _err_start_sec=err_start.

    _build_nodes — координаты нейронов; отступы по краям в долях w/h (left=w*0.10, right=w*0.90), а не фиксированные 120 px.

    _build_links / _edge_points — связи всех пар между соседними слоями, обрезка линий по радиусу нейрона.

    _check_bounds — мягкая проверка: печатает предупреждение при выходе нейрона за границы Axes (раньше были assert).

    _build_link_artists / _build_neuron_artists — Line2D и Circle.

    _update_err_nodes(t, neuron_rgb) — до _err_start_sec нейрон нейтрален, после — пульсирует между neuron_c и err_c. Определение одно (дубль из файла удалён); в update вызывается один раз.

    update(t) — связи: s=0.5+0.5·sin(2π·f·blink_speed·t+φ), цвет link_dim → link_base; обычные нейроны — общая пульсация яркости; ошибки — через _update_err_nodes.

    set_blink_speed, set_duration(duration) (задаёт _err_start_sec = err_start·duration), set_visible.

laptop_slide.py — LaptopSlide

Сцена «ноутбук с открытой крышкой и кодом на экране»: код «печатается» со временем, курсор мигает, экран слегка светится, LED питания «дышит».

    __init__ — параметры: base_w/base_h/lid_w/lid_h (авто-масштаб от w/h), colors (поверх DEFAULT_COLORS), code_lines (дефолтный ML-код), font_family, font_size (авто от lid_w), type_speed, cursor_blink_freq, glow_freq, glow_amp, blink_speed, seed, transparent_bg=True (прозрачный фон Axes). Строит корпус крышки, экран, текст кода, курсор, базу, клавиатуру, тачпад, LED, «подставку». Все художники регистрируются в _artists для set_visible.

    _build — геометрия и художники.

    _typed_text(t) — сколько символов кода «напечатано» к моменту t (type_speed * blink_speed * t).

    _cursor_position(typed) — позиция курсора после последнего символа (приблизительно, monospace ≈ 0.6·font_size).

    update(t) — печать кода, мигание курсора, лёгкое свечение экрана, «дыхание» LED питания.

    set_blink_speed, set_duration, set_visible.

Ключевые архитектурные принципы

    Никакого кода на уровне модуля — только определения; импорт ничего не рендерит и не трогает бэкенд.

    matplotlib.use("Agg") только в scene.py (точка входа).

    update(t) принимает время в секундах — номер кадра остаётся заботой Scene.render.

    Холст передаётся снаружи — объекты не создают fig/ax. Сложные объекты получают свой локальный Axes через Scene.add_inset.

    Вставки: rect — в долях фигуры, local_size — в локальных пикселях (внутренняя геометрия). Масштаб получается автоматически; класс не трогает чужие Axes.

    Прозрачный фон вставок: transparent_bg=True → ax.patch.set_alpha(0), градиент главного холста виден сквозь объект. Иначе — сплошной bg.

    Авто-масштаб геометрии: rack_w/rack_h, r_neuron/step/margin_*, lid_w/lid_h/base_* при None считаются от w/h. Один класс работает и в большом Axes, и в маленькой вставке.

    Мягкие проверки границ: _check_bounds печатает предупреждение вместо assert — рендер не падает из-за мелкой неточности.

    Самозащита объектов: err_units / err_nodes фильтруются по валидному диапазону в конструкторе; update дополнительно страхуется.

    Все настройки — аргументы конструктора (размеры, слои, цвета, скорости, seed).

    zorder разводит слои: фон −10/−9, вставки — Z_INSET_BASE + i, оверлеи — Z_OVERLAY, текст — Z_TITLE. Внутри локального Axes zorder работает локально, конфликтов между вставками нет.

    blink_speed — общий множитель скорости мигания (0 — замирание, 1 — базовый темп, до 10). Применяется в связях, нейронах, ошибках, LED, а также в Background, TitleObject, LaptopSlide.

    Управление видимостью: Scene.set_object_visible(obj, flag) для вставок прячет ax_local (быстро), для объектов на главном ax — obj.set_visible.

Как расширять

    Новый объект — класс с __init__(ax, w, h, ..., transparent_bg=False), update(t) (и опционально set_visible/set_blink_speed/set_duration). Геометрию задавать в локальных пикселях с авто-масштабом при None; _check_bounds — мягкая.

    Размещение на холсте — scene.add_inset(NewClass, px_rect=(x,y,w,h), local_size=(lw,lh), zorder=..., transparent_bg=True, ...).

    Объект на главном ax (заголовок, оверлей) — scene.add(NewObject(...)) как раньше.

    Новый сценарий — отдельный скрипт, собирающий Scene из нужных объектов и вставок; классы переиспользуются как есть.

    Глобальное управление скоростью — можно добавить в Scene метод, проксирующий set_blink_speed во все объекты (сейчас скорость задаётся при создании каждого объекта).

    Анимация положения вставки — через self.insets[i]["ax"].set_position(new_rect) (поле уже хранится).