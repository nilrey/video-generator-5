# preview.py
"""
Превью отдельного объекта сцены в PNG.

Объект сам себя описывает: в модуле объявлены CLASS и PREVIEW.
preview.py находит модуль по имени (objects.<name> → <name>),
читает декларацию и строит объект через Scene.

Использование:
    python preview.py laptop_slide
    python preview.py nuronet_layers --t 2.5
    python preview.py server_rack --at 0.25,0.5,0.9 --out prv-rack-grid.png
    python preview.py background --bg
    python preview.py connector

Результат по умолчанию: prv-<name>.png (или prv-<name>-grid.png при --at).
"""
from __future__ import annotations

import argparse
import importlib
import sys

import matplotlib

matplotlib.use("Agg")  # точка входа — здесь

from scene import Scene  # noqa: E402


# ---------------------------------------------------------------------------
# Загрузка модуля объекта по имени + извлечение CLASS/PREVIEW
# ---------------------------------------------------------------------------
class PreviewSpec:
    __slots__ = ("name", "module", "cls", "kind", "px_rect",
                 "local_size", "duration", "kwargs")

    def __init__(self, name, module, cls, decl):
        self.name = name
        self.module = module
        self.cls = cls
        self.kind = decl.get("kind", "inset")
        self.px_rect = decl.get("px_rect")
        self.local_size = decl.get("local_size")
        self.duration = decl.get("duration", 8.0)
        self.kwargs = dict(decl.get("kwargs", {}))


def load_preview_spec(name: str) -> PreviewSpec:
    """Ищет модуль по имени и читает CLASS/PREVIEW."""
    candidates = [f"objects.{name}", name]
    module = None
    tried = []
    for mod_name in candidates:
        tried.append(mod_name)
        try:
            module = importlib.import_module(mod_name)
            break
        except ModuleNotFoundError:
            continue

    if module is None:
        raise SystemExit(
            f"[preview] не найден модуль объекта '{name}'. "
            f"Пробовал: {', '.join(tried)}"
        )

    cls = getattr(module, "CLASS", None)
    decl = getattr(module, "PREVIEW", None)
    if cls is None or decl is None:
        raise SystemExit(
            f"[preview] модуль {module.__name__} не объявляет CLASS и/или PREVIEW"
        )
    return PreviewSpec(name, module.__name__, cls, decl)


# ---------------------------------------------------------------------------
# Сборка одного объекта на Scene
# ---------------------------------------------------------------------------
def _build_single(scene: Scene, spec: PreviewSpec, with_bg: bool):
    if with_bg:
        scene.add_background(kind="gradient", direction="vertical",
                             color_top="#101826", color_bottom="#05070c")

    if spec.kind == "main":
        obj = spec.cls(scene.ax, **spec.kwargs)
        scene.add(obj)
    elif spec.kind == "inset":
        if spec.px_rect is None or spec.local_size is None:
            raise SystemExit(
                f"[preview] {spec.name}: для kind='inset' нужны px_rect и local_size"
            )
        obj = scene.add_inset(
            spec.cls,
            px_rect=spec.px_rect,
            local_size=spec.local_size,
            zorder=0,
            **spec.kwargs,
        )
    else:
        raise SystemExit(f"[preview] {spec.name}: неизвестный kind={spec.kind!r}")

    if hasattr(obj, "set_duration"):
        obj.set_duration(spec.duration)
    return obj


def _render_single(scene: Scene, t: float, out: str):
    scene.update(t)
    scene.fig.savefig(out, dpi=100, facecolor=scene.fig.get_facecolor())
    print(f"[preview] saved {out}  (t={t:.2f}s)")


def _render_grid(scene: Scene, times, out: str):
    import numpy as np
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    n = len(times)
    fig, axes = plt.subplots(1, n, figsize=(5.4 * n, 9.6), dpi=80)
    if n == 1:
        axes = [axes]
    canvas = FigureCanvasAgg(fig)
    for ax, t in zip(axes, times):
        scene.update(t)
        canvas.draw()
        arr = np.asarray(canvas.buffer_rgba())
        ax.imshow(arr)
        ax.set_title(f"t={t:.2f}s", color="white", fontsize=10)
        ax.axis("off")
    fig.patch.set_facecolor("#000000")
    fig.tight_layout()
    fig.savefig(out, dpi=80)
    print(f"[preview] saved grid {out}  (t={times})")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PNG-превью объекта сцены")
    ap.add_argument("object", help="имя модуля объекта (например, laptop_slide)")
    ap.add_argument("--t", type=float, default=None,
                    help="время кадра в секундах (по умолчанию середина duration)")
    ap.add_argument("--at", type=str, default=None,
                    help="список времён через запятую для сетки кадров")
    ap.add_argument("--out", type=str, default=None,
                    help="выходной файл (по умолчанию prv-<name>.png)")
    ap.add_argument("--bg", action="store_true",
                    help="добавить градиентный фон холста")
    args = ap.parse_args(argv)

    spec = load_preview_spec(args.object)
    scene = Scene()
    _build_single(scene, spec, with_bg=args.bg)

    if args.at:
        times = [float(x) for x in args.at.split(",") if x.strip()]
        out = args.out or f"prv-{spec.name}-grid.png"
        _render_grid(scene, times, out)
        return 0

    t = args.t if args.t is not None else spec.duration * 0.5
    out = args.out or f"prv-{spec.name}.png"
    _render_single(scene, t, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())