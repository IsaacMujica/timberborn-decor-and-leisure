"""Stamp a per-mod marker badge on the top-right of a 112x112 Timberborn toolbar icon.
Usage: python3 -I stamp_marker.py <mod> <in.png> <out.png>
Mods: library, decor, food, storage, recovered. Pure PIL, drawn at 4x then downsampled."""
import sys
from PIL import Image, ImageDraw

S = 4  # supersample
MODS = {  # badge fill, glyph
    "library":   ((70, 96, 150), "book"),
    "decor":     ((86, 132, 70), "leaf"),
    "food":      ((176, 96, 48), "bowl"),
    "storage":   ((128, 92, 60), "crate"),
    "recovered": ((120, 80, 140), "pile"),
}
CREAM = (246, 236, 210, 255)
OUTLINE = (40, 32, 24, 255)

def glyph(d, kind, cx, cy, r):
    w = max(2, int(r * 0.16))
    if kind == "book":  # open book: two pages + spine
        d.polygon([(cx, cy - r*.30), (cx - r*.62, cy - r*.45), (cx - r*.62, cy + r*.35), (cx, cy + r*.48)], fill=CREAM)
        d.polygon([(cx, cy - r*.30), (cx + r*.62, cy - r*.45), (cx + r*.62, cy + r*.35), (cx, cy + r*.48)], fill=CREAM)
        d.line([(cx, cy - r*.30), (cx, cy + r*.48)], fill=OUTLINE, width=w)
    elif kind == "leaf":
        tip, base = (cx + r*.55, cy - r*.55), (cx - r*.50, cy + r*.50)
        d.polygon([base, (cx - r*.55, cy - r*.20), (cx - r*.15, cy - r*.50), tip,
                   (cx + r*.50, cy - r*.05), (cx + r*.20, cy + r*.40)], fill=CREAM)
        d.line([base, (cx + r*.35, cy - r*.35)], fill=(86, 132, 70, 255), width=w)
    elif kind == "bowl":
        d.chord([cx - r*.62, cy - r*.45, cx + r*.62, cy + r*.55], 0, 180, fill=CREAM)
        d.line([(cx - r*.20, cy - r*.55), (cx - r*.05, cy - r*.15)], fill=CREAM, width=w)
        d.line([(cx + r*.15, cy - r*.55), (cx + r*.30, cy - r*.15)], fill=CREAM, width=w)
    elif kind == "crate":
        d.rectangle([cx - r*.50, cy - r*.45, cx + r*.50, cy + r*.45], fill=CREAM)
        d.line([(cx - r*.50, cy - r*.45), (cx + r*.50, cy + r*.45)], fill=OUTLINE, width=w)
        d.line([(cx - r*.50, cy), (cx + r*.50, cy)], fill=OUTLINE, width=w)
    elif kind == "pile":
        for dx, dy in ((-.32, .22), (.32, .22), (0, -.22)):
            d.ellipse([cx + r*dx - r*.30, cy + r*dy - r*.24, cx + r*dx + r*.30, cy + r*dy + r*.24], fill=CREAM, outline=OUTLINE, width=max(1, w//2))

def stamp(mod, src, dst, size=30, margin=1):
    fill, kind = MODS[mod]
    icon = Image.open(src).convert("RGBA")
    W = icon.width
    layer = Image.new("RGBA", (W * S, W * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    r = size * S / 2
    cx = W * S - margin * S - r
    cy = margin * S + r
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=OUTLINE)
    ri = r - 2 * S
    d.ellipse([cx - ri, cy - ri, cx + ri, cy + ri], fill=fill + (255,))
    glyph(d, kind, cx, cy, ri)
    layer = layer.resize((W, W), Image.LANCZOS)
    Image.alpha_composite(icon, layer).save(dst)

if __name__ == "__main__":
    stamp(sys.argv[1], sys.argv[2], sys.argv[3])
