"""Turn the id-map renders (icon_raw/<Name><Faction>Ids.png, one flat colour per model part) into toolbar icons
in the stock style: tan ink lines (about RGB 189,163,111) on a transparent 112x112 background, with a soft dark
halo, like the stock Agora or Printing Press icons. Lines are drawn where the part colour changes and on the
silhouette, so each icon is traced from its own model and no two buildings share one.
Usage: python sketch_icons.py <icon_raw dir> <out dir> [names...]   (writes <Name><Faction>Sketch.png)"""
import glob
import os
import sys

from PIL import Image, ImageChops, ImageFilter

INK = (189, 163, 111)
HALO = (40, 32, 24)


def sketch(ids_path, out_path, size=112):
    im = Image.open(ids_path).convert("RGBA")
    rgb, alpha = im.convert("RGB"), im.getchannel("A").point(lambda a: 255 if a > 128 else 0)
    # part borders: any colour change against the right or lower neighbour
    edges = Image.new("L", im.size, 0)
    for dx, dy in ((1, 0), (0, 1)):
        shifted = ImageChops.offset(rgb, dx, dy)
        diff = ImageChops.difference(rgb, shifted).convert("L").point(lambda v: 255 if v > 24 else 0)
        edges = ImageChops.lighter(edges, diff)
    edges = ImageChops.multiply(edges, alpha.filter(ImageFilter.MaxFilter(5)))  # no lines in empty space
    sil = ImageChops.difference(alpha, alpha.filter(ImageFilter.MinFilter(5)))  # outer outline
    lines = ImageChops.lighter(edges, sil).filter(ImageFilter.MaxFilter(7))  # stroke width at 4x
    # fit the drawing to the icon with the stock margin
    box = lines.getbbox()
    if not box:
        raise SystemExit(f"empty id map: {ids_path}")
    lines = lines.crop(box)
    s = (size - 12) / max(lines.size)
    w, h = max(1, round(lines.width * s)), max(1, round(lines.height * s))
    lines = lines.resize((w, h), Image.LANCZOS).point(lambda v: min(255, v * 2))
    mask = Image.new("L", (size, size), 0)
    mask.paste(lines, ((size - w) // 2, size - 6 - h))
    halo = mask.filter(ImageFilter.GaussianBlur(2)).point(lambda v: min(150, v))
    out = Image.new("RGBA", (size, size), HALO + (0,))
    out.putalpha(halo)
    ink = Image.new("RGBA", (size, size), INK + (0,))
    ink.putalpha(mask)
    Image.alpha_composite(out, ink).save(out_path)


if __name__ == "__main__":
    src, dst, names = sys.argv[1], sys.argv[2], sys.argv[3:]
    for p in sorted(glob.glob(os.path.join(src, "*Ids.png"))):
        base = os.path.basename(p)[:-len("Ids.png")]
        if names and not any(base.startswith(n) for n in names):
            continue
        sketch(p, os.path.join(dst, base + "Sketch.png"))
