#!/usr/bin/env python3
"""Делает наборы иконок лаунчера для тем «iOS» и «Мессенджер 00-х» из forum_assets/icon-ios.png и icon-xp.png.

Результат — android-app/icons/mipmap-*/ic_launcher_{ios,xp}[_round|_foreground].png,
adaptive-xml (mipmap-anydpi-v26) и цвета фона (values/ic_launcher_themes.xml).
Запуск из корня проекта:  python tools/make_theme_icons.py   (нужен Pillow)
Названия в манифесте (activity-alias) добавляет tools/android_patch.py.
"""
import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "forum_assets")
OUT = os.path.join(ROOT, "android-app", "icons")
THEMES = {"ios": "icon-ios.png", "xp": "icon-xp.png"}
DENS = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
FG_SCALE = 80 / 108  # картинка занимает 80dp из 108dp слоя: круглая маска (72dp) целиком закрыта рисунком, а кончик самолётика не обрезается


def edge_color(im):
    """Средний цвет непрозрачных пикселей у самого края значка — под фон адаптивной иконки."""
    w, h = im.size
    px = im.load()
    acc, n = [0, 0, 0], 0
    for i in range(0, w, 2):
        for j in (int(h * .12), int(h * .88)):
            for x, y in ((i, j), (j, i)):
                r, g, b, a = px[min(x, w - 1), min(y, h - 1)]
                if a > 250:
                    acc[0] += r; acc[1] += g; acc[2] += b; n += 1
    return tuple(round(c / max(n, 1)) for c in acc)


def circle(im):
    s = im.size[0]
    m = Image.new("L", (s * 4, s * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, s * 4 - 1, s * 4 - 1), fill=255)
    m = m.resize((s, s), Image.LANCZOS)
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(im, (0, 0), m)
    return out


colors = []
for name, fn in THEMES.items():
    src = Image.open(os.path.join(ASSETS, fn)).convert("RGBA")
    r, g, b = edge_color(src)
    colors.append((name, "#%02x%02x%02x" % (r, g, b)))
    for dn, k in DENS.items():
        d = os.path.join(OUT, "mipmap-" + dn)
        os.makedirs(d, exist_ok=True)
        s = round(48 * k)
        sq = src.resize((s, s), Image.LANCZOS)
        sq.save(os.path.join(d, f"ic_launcher_{name}.png"))
        circle(sq).save(os.path.join(d, f"ic_launcher_{name}_round.png"))
        f = round(108 * k)
        fg = Image.new("RGBA", (f, f), (0, 0, 0, 0))
        side = round(f * FG_SCALE)
        fg.paste(src.resize((side, side), Image.LANCZOS), ((f - side) // 2, (f - side) // 2))
        fg.save(os.path.join(d, f"ic_launcher_{name}_foreground.png"))

ad = os.path.join(OUT, "mipmap-anydpi-v26")
os.makedirs(ad, exist_ok=True)
for name, _ in colors:
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
           f'    <background android:drawable="@color/ic_launcher_{name}_bg"/>\n'
           f'    <foreground android:drawable="@mipmap/ic_launcher_{name}_foreground"/>\n'
           '</adaptive-icon>\n')
    for suf in ("", "_round"):
        open(os.path.join(ad, f"ic_launcher_{name}{suf}.xml"), "w", encoding="utf-8").write(xml)

vd = os.path.join(OUT, "values")
os.makedirs(vd, exist_ok=True)
with open(os.path.join(vd, "ic_launcher_themes.xml"), "w", encoding="utf-8") as f:
    f.write('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n')
    for name, c in colors:
        f.write(f'    <color name="ic_launcher_{name}_bg">{c}</color>\n')
    f.write('</resources>\n')
print("OK", colors)
