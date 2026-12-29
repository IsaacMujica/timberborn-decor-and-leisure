"""Build the Decor & Leisure models and icons in Blender (headless) and export .timbermesh.

Run: blender -b --factory-startup -noaudio --python build_models.py -- <mod_root>
Needs the Timbermesh Blender plugin installed and enabled in the user prefs (factory startup still loads it via addon_utils).
Geometry is original; game materials are referenced by exact name only (the game resolves them at load time).
Tile coords: x in [0, W], y in [0, D] (game X/Z), z up. Blender output is rotated 180 deg so it spans [-W,0] x [-D,0],
matching the official JamStove example.
"""
import bpy, bmesh, json, math, os, random, re, sys
from mathutils import Vector, Matrix

import addon_utils
addon_utils.enable("timbermesh_blender_plugin", default_set=False)
from timbermesh_blender_plugin import timbermesh_exporter

ROOT = sys.argv[sys.argv.index("--") + 1]
UV_SCALE = 0.25
COLORS = {  # only for icon renders (workbench); the game uses its own material
    "wood": (0.55, 0.36, 0.2, 1), "woodlight": (0.72, 0.52, 0.3, 1), "wooddark": (0.35, 0.24, 0.16, 1),
    "plank": (0.62, 0.44, 0.26, 1), "leaf": (0.3, 0.55, 0.2, 1), "dirt": (0.3, 0.2, 0.12, 1),
    "metal": (0.45, 0.45, 0.48, 1), "paint": (0.75, 0.35, 0.2, 1),
    "ugdirt": (0.22, 0.16, 0.11, 1), "lining": (0.45, 0.42, 0.28, 1), "stone": (0.6, 0.58, 0.52, 1),
    "thatch": (0.78, 0.66, 0.38, 1), "plaster": (0.9, 0.88, 0.82, 1), "cap": (0.85, 0.5, 0.2, 1), "glass": (1.0, 0.85, 0.45, 1), "paper": (0.92, 0.9, 0.8, 1),
    "water": (0.3, 0.55, 0.75, 1), "mud": (0.35, 0.25, 0.15, 1), "accent": (0.3, 0.35, 0.55, 1),
    "bark": (0.33, 0.25, 0.17, 1), "barkred": (0.45, 0.25, 0.14, 1), "barkpale": (0.55, 0.5, 0.4, 1),
}
FACTIONS = {
    "Folktails": {"wood": "BaseWood_Brown.Folktails", "woodlight": "BaseWood_LightBrown.Folktails",
                  "plank": "IrregularPlanks_Yellow.Folktails", "leaf": "Shrub.Folktails", "dirt": "DirtCommon",
                  "metal": "BaseMetal.Folktails", "wooddark": "BaseWood_Brown.Folktails",
                  "paint": "PaintedMetal.Folktails", "thatch": "ThatchedRoof.Folktails",
                  "plaster": "Plaster_White.Folktails", "cap": "BaseWood_Yellow.Folktails",
                  "glass": "WindowsAtlas.Folktails", "water": "Water", "mud": "Mud", "paper": "Paper.Folktails",
                  "accent": "BaseWood_White.Folktails",
                  "ugdirt": "DirtUnderground", "lining": "IrregularPlanks_Mossy.Folktails", "stone": "Ruins",
                  "bark": "Oak", "barkred": "Pine", "barkpale": "Maple"},  # Mangrove is Iron Teeth only
    "IronTeeth": {"wood": "BaseWood_DarkBrown.IronTeeth", "woodlight": "BaseWood_Grey.IronTeeth",
                  "plank": "IrregularPlanks_Grey.IronTeeth", "leaf": "Shrub.IronTeeth", "dirt": "DirtCommon",
                  "metal": "BaseMetal.IronTeeth", "wooddark": "BaseWood_DarkBrown.IronTeeth",
                  "paint": "PaintedMetal.IronTeeth", "thatch": "RoofPlanks.IronTeeth",
                  "plaster": "Plaster_White.IronTeeth", "cap": "Plaster_Orange.IronTeeth",
                  "glass": "WindowsAtlas.IronTeeth", "water": "Water", "mud": "Mud", "paper": "Paper.IronTeeth",
                  "accent": "BaseWood_Indigo.IronTeeth",
                  "ugdirt": "DirtUnderground", "lining": "IrregularPlanks_DarkBrown.IronTeeth", "stone": "Ruins",
                  "bark": "Oak", "barkred": "Pine", "barkpale": "Mangrove"},
}


def material(name, role):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.diffuse_color = COLORS[role]
    return m


def to_blender(v):
    return Vector((-v[0], -v[1], v[2]))


def box_uv(bm, scale):
    uv = bm.loops.layers.uv.verify()
    rnd = random.Random(len(bm.faces))
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        a, b = [(1, 2), (0, 2), (0, 1)][ax]
        pts = [(l.vert.co[a] * scale, l.vert.co[b] * scale) for l in f.loops]
        mu, mv = min(p[0] for p in pts), min(p[1] for p in pts)
        su, sv = max(p[0] for p in pts) - mu, max(p[1] for p in pts) - mv
        ou, ov = rnd.uniform(0, max(0.0, 1 - su)), rnd.uniform(0, max(0.0, 1 - sv))  # keep each face inside 0..1
        for l, p in zip(f.loops, pts):
            l[uv].uv = (p[0] - mu + ou, p[1] - mv + ov)


def add_obj(coll, name, bm, mat, scale=UV_SCALE):
    for v in bm.verts:
        v.co = to_blender(v.co)
    leafy = mat.name.startswith(("Shrub", "Oak", "Pine", "Maple", "Mangrove"))  # stacked leaf tiers: flipping blacked them out
    if not leafy and bm.edges and all(len(e.link_faces) == 2 for e in bm.edges):
        # closed shells always face out: the game draws front faces only, and hand-wound faces (slant_roof, sawtooth
        # teeth) came out inside out and showed black or see-through (design check, 2026-12-22)
        # make the winding consistent (solidify left awnings mixed), then the signed volume, the same test
        # tools/check_design.py runs, picks outward: recalc_face_normals alone turned some good meshes inward
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        vol = sum(f.verts[0].co.dot(f.verts[i].co.cross(f.verts[i + 1].co)) for f in bm.faces for i in range(1, len(f.verts) - 1))
        if vol < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
    # The game does not repeat textures past 0..1 (stock UVs never leave it): a face longer than 1/scale showed flat
    # dark, brown or gold panels in game (seen on a long roof deck, 2026-12-23). Cut long meshes so box_uv keeps
    # every face inside 0..1.
    step = 0.9 / scale
    for ax in range(3):
        lo, hi = min(v.co[ax] for v in bm.verts), max(v.co[ax] for v in bm.verts)
        k = lo + step
        while k < hi - 0.01:
            co, no = [0.0] * 3, [0.0] * 3
            co[ax], no[ax] = k, 1.0
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
            k += step
    bm.normal_update()
    box_uv(bm, scale)
    if mat.name.startswith("Shrub."):
        # The stock Shrub atlas keeps its leaves in u 0.5-1, v 0.5-1 (the rest is bark, dirt and planks): measured from
        # Shrub.Folktails/IronTeeth.Model UVs, 2026-12-20. Unclamped box UVs showed bark and dirt patches on our foliage.
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for l in f.loops:
                u, v = l[uv].uv
                l[uv].uv = (0.52 + 0.46 * min(max(u, 0), 1), 0.52 + 0.46 * min(max(v, 0), 1))
    if mat.name in ("Oak", "Pine", "Mangrove", "Maple"):
        # Stock tree atlases (MaterialCollection.Common) keep the bark strip in the lower right: image x 0.66-1.0,
        # y 0.5-1.0 (measured 2026-12-20). Squeeze great-tree trunks into it.
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for l in f.loops:
                u, v = l[uv].uv
                l[uv].uv = (0.68 + 0.3 * min(max(u, 0), 1), 0.03 + 0.42 * min(max(v, 0), 1))
    if mat.name.startswith("WindowsAtlas"):
        # Lights glow only through the windows atlas. u 0.75-0.90, v 0.05-0.23 is lit glass on both factions'
        # atlases (measured 2026-12-24; the old u 0.40-0.50, v 0.55-0.75 spot was mostly wood or frame).
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for l in f.loops:
                u, v = l[uv].uv
                l[uv].uv = (0.78 + 0.08 * min(max(u, 0), 1), 0.08 + 0.12 * min(max(v, 0), 1))
    if mat.name == "Ruins":
        # Ruins is half broken stone wall, half rusty metal (stock sheet, checked 2026-12-27); rocks showed rust patches.
        # Keep every face on one cracked stone block of the top row: u 0.07-0.235, v 0.885-0.93.
        uv = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for l in f.loops:
                u, v = l[uv].uv
                l[uv].uv = (0.07 + 0.165 * min(max(u, 0), 1), 0.885 + 0.045 * min(max(v, 0), 1))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    return o


def box(coll, name, mn, mx, mat):
    """Chamfered box. Style rules learned from the stock models:
    Iron Teeth uprights are chunky (>= 0.14 thick); Folktails long timber pieces lean slightly (hand-built look)."""
    mn, mx = list(mn), list(mx)
    d = [mx[i] - mn[i] for i in range(3)]
    if mat.name.endswith(".IronTeeth") and d[2] > 0.6 and max(d[0], d[1]) < 0.14:
        for i in (0, 1):
            if d[i] < 0.14:
                c = (mn[i] + mx[i]) / 2
                mn[i], mx[i] = c - 0.07, c + 0.07
        d = [mx[i] - mn[i] for i in range(3)]
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector(((mn[i] + mx[i]) / 2 + v.co[i] * d[i] for i in range(3)))
    if min(d) > 0.01:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(0.02, 0.2 * min(d)), segments=1, affect="EDGES",
                        profile=0.5)
    sd = sorted(d)
    if mat.name.endswith(".Folktails") and ("Wood" in mat.name or "Planks" in mat.name) and sd[2] > 4 * sd[1] \
            and sd[2] > 0.4:
        rnd = random.Random(name + str(round(mn[0], 2)) + str(round(mn[1], 2)))
        long_axis = d.index(sd[2])
        tilt_axis = "XYZ"[(long_axis + rnd.choice((1, 2))) % 3]
        cen = Vector(((mn[i] + mx[i]) / 2 for i in range(3)))
        bmesh.ops.rotate(bm, verts=bm.verts, cent=cen,
                         matrix=Matrix.Rotation(math.radians(rnd.uniform(-1.6, 1.6)), 3, tilt_axis))
    return add_obj(coll, name, bm, mat)


def rod(coll, name, x0, x1, y, z, r, mat, segs=8, along_y=False):
    """Horizontal round rod along x (rolled roof edges, rails); along_y swaps x and y (then x0..x1 run along y)."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r, radius2=r, depth=x1 - x0)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "Y"))
    for v in bm.verts:
        v.co = Vector(((x0 + x1) / 2 + v.co[0], y + v.co[1], z + v.co[2]))
        if along_y:
            v.co = Vector((v.co[1], v.co[0], v.co[2]))
    return add_obj(coll, name, bm, mat)


def shrub(coll, name, center, radius, mat, seed, fringe=True):
    """Foliage shaped like the stock Shrub models (2026-12-20 comparison): stacked low tiers with overhanging leaf eaves,
    not a smooth ball. Folktails tiers are 7-sided and loose; Iron Teeth tiers are square and clipped.
    Same extent as blob(): x/y radius, z from center-0.3*rz to center+rz."""
    rnd = random.Random(seed)
    it = mat.name.endswith(".IronTeeth")
    rx, ry, rz = radius
    z0, z1 = center[2] - 0.3 * rz, center[2] + rz
    n = 1 if z1 - z0 < 0.2 else max(2, min(5, round((z1 - z0) / 0.2)))  # 1 tier per 0.2, min 0.12 thick
    segs = 4 if it else (8 if max(rx, ry) > 0.5 else 6 if max(rx, ry) < 0.2 else 7)
    shrink = 0.88 if it else 0.78  # stock tiers shrink ~0.8 each: wide and full, not a pine cone
    rot = math.pi / 4 if it else rnd.uniform(0, math.pi)
    bm = bmesh.new()
    step = (z1 - z0) / n
    card_faces = []
    for k in range(n):
        za = z0 + k * step * 0.85
        zb = za + step * 1.15 if k < n - 1 else z1
        sc = shrink ** k
        sc_top = (0.9 if it else 0.8) * sc if k < n - 1 else 0.6 * sc  # rounded or flat tops, not points
        ring = lambda r, z, jit: [bm.verts.new((center[0] + math.cos(rot + 2 * math.pi * i / segs) * rx * r * (1 + rnd.uniform(-jit, jit)),
                                                 center[1] + math.sin(rot + 2 * math.pi * i / segs) * ry * r * (1 + rnd.uniform(-jit, jit)),
                                                 z + rnd.uniform(-jit, jit) * step * 0.3)) for i in range(segs)]
        j = 0.0 if it else 0.12
        low = ring(0.85 * sc, za, j)           # tucked-in underside that still fills the container
        eave = ring(1.1 * sc, za + step * 0.3, j)  # widest, overhanging leaf edge (stock dark lip)
        top = ring(sc_top, zb - step * 0.1, j)
        apex = bm.verts.new((center[0], center[1], zb))
        for a, b in ((low, eave), (eave, top)):
            for i in range(segs):
                bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i]))
        for i in range(segs):
            bm.faces.new((top[i], top[(i + 1) % segs], apex))
        bm.faces.new(list(reversed(low)))
        # fringe skirt: leaf cards jutting past each eave edge, so the mass reads as leaves, not a boulder
        # (like the leaf cards on the stock Shrub tiers)
        cards = (2 if segs <= 4 else 1) if fringe else 0  # fringe=False: crisp clipped edges
        for i in range(segs):
            a, b = eave[i].co, eave[(i + 1) % segs].co
            for c in range(cards):
                t0, t1 = c / cards + 0.08, (c + 1) / cards - 0.08
                p0, p1 = a.lerp(b, t0), a.lerp(b, t1)
                mid = p0.lerp(p1, 0.5)
                out = Vector((mid[0] - center[0], mid[1] - center[1], 0))
                if out.length < 1e-6:
                    continue
                tip = mid + out.normalized() * (0.06 + 0.12 * max(rx, ry) * sc) + Vector((0, 0, -step * 0.18))
                tri = [bm.verts.new(p0 + Vector((0, 0, 0.004))), bm.verts.new(p1 + Vector((0, 0, 0.004))), bm.verts.new(tip)]
                card_faces.append(bm.faces.new(tri))
                card_faces.append(bm.faces.new([bm.verts.new(v.co) for v in reversed(tri)]))  # seen from below too
    cs = set(card_faces)
    bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if f not in cs])
    for f in card_faces[::2]:  # front card faces point up and out
        f.normal_update()
        if f.normal[2] < 0:
            f.normal_flip()
    for f in card_faces[1::2]:
        f.normal_update()
        if f.normal[2] > 0:
            f.normal_flip()
    return add_obj(coll, name, bm, mat, scale=1.0)  # leaf texture twice as dense as before, like stock


def blob(coll, name, center, radius, mat, seed, smooth=False):
    if mat.name.startswith("Shrub.") and not smooth:  # smooth=True keeps a round clipped ball  # every leaf blob uses the stock-style tiered shrub
        return shrub(coll, name, center, radius, mat, seed)
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    for v in bm.verts:
        j = 1 + rnd.uniform(-0.15, 0.15)
        v.co = Vector((center[0] + v.co[0] * radius[0] * j, center[1] + v.co[1] * radius[1] * j,
                       center[2] + max(v.co[2], -0.3) * radius[2] * j))
    return add_obj(coll, name, bm, mat, scale=0.5)


def new_collection(name):
    c = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(c)
    return c


# ---------- Planter box: 1x1x1, reuses the Shrub need ----------
def planter(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    s = 0.12  # inset from tile edge
    h = 0.42
    # four plank walls + corner posts
    box(coll, "WallS", (s, s, 0), (1 - s, s + 0.06, h), M["plank"])
    box(coll, "WallN", (s, 1 - s - 0.06, 0), (1 - s, 1 - s, h), M["plank"])
    if not full:
        box(coll, "PostA", (s - 0.03, s - 0.03, 0), (s + 0.07, s + 0.07, h + 0.05), M["wood"])
        return
    box(coll, "WallW", (s, s, 0), (s + 0.06, 1 - s, h), M["plank"])
    box(coll, "WallE", (1 - s - 0.06, s, 0), (1 - s, 1 - s, h), M["plank"])
    for i, (x, y) in enumerate([(s, s), (1 - s, s), (s, 1 - s), (1 - s, 1 - s)]):
        box(coll, f"Post{i}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, h + 0.06), M["wood"])
    trim = M["metal"] if f == "IronTeeth" else M["woodlight"]
    box(coll, "TrimS", (s - 0.02, s - 0.02, h - 0.04), (1 - s + 0.02, s + 0.04, h + 0.02), trim)
    box(coll, "TrimN", (s - 0.02, 1 - s - 0.04, h - 0.04), (1 - s + 0.02, 1 - s + 0.02, h + 0.02), trim)
    box(coll, "Soil", (s + 0.06, s + 0.06, 0.05), (1 - s - 0.06, 1 - s - 0.06, h - 0.03), M["dirt"])
    blob(coll, "LeafA", (0.38, 0.4, h + 0.05), (0.2, 0.2, 0.28), M["leaf"], 1)
    blob(coll, "LeafB", (0.64, 0.6, h + 0.05), (0.18, 0.18, 0.36), M["leaf"], 2)
    blob(coll, "LeafC", (0.62, 0.32, h + 0.02), (0.13, 0.13, 0.18), M["leaf"], 3)


# ---------- Garden pergola: 2x2x1, reuses the Roof need ----------
def pergola(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    top = 0.92
    posts = [(0.15, 0.15), (1.85, 0.15), (0.15, 1.85), (1.85, 1.85)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        box(coll, f"Post{i}", (x - 0.07, y - 0.07, 0), (x + 0.07, y + 0.07, top), M["wood"])
        box(coll, f"Foot{i}", (x - 0.1, y - 0.1, 0), (x + 0.1, y + 0.1, 0.08),
            M["metal"] if f == "IronTeeth" else M["woodlight"])
    if not full:
        box(coll, "BeamS", (0.05, 0.1, top - 0.08), (1.95, 0.2, top), M["wood"])
        return
    box(coll, "BeamS", (0.02, 0.09, top - 0.1), (1.98, 0.21, top), M["wood"])
    box(coll, "BeamN", (0.02, 1.79, top - 0.1), (1.98, 1.91, top), M["wood"])
    for k in range(7):  # slats across
        x = 0.12 + k * 0.29
        box(coll, f"Slat{k}", (x - 0.035, 0.0, top), (x + 0.035, 2.0, top + 0.06), M["woodlight"])
    # climbing vine on two posts and a canopy patch
    blob(coll, "VineA", (0.15, 0.15, 0.45), (0.14, 0.14, 0.45), M["leaf"], 11)
    blob(coll, "VineB", (1.85, 1.85, 0.5), (0.14, 0.14, 0.5), M["leaf"], 12)
    blob(coll, "CanopyA", (0.55, 0.5, top + 0.06), (0.4, 0.35, 0.1), M["leaf"], 13)
    blob(coll, "CanopyB", (1.45, 1.5, top + 0.06), (0.4, 0.38, 0.1), M["leaf"], 14)
    if f == "IronTeeth":
        box(coll, "Lamp", (0.95, 0.95, top - 0.3), (1.05, 1.05, top - 0.12), M["paint"])
        box(coll, "LampRod", (0.985, 0.985, top - 0.12), (1.015, 1.015, top), M["metal"])


def cylinder(coll, name, center, radius, z0, z1, mat, segs=8):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=radius, radius2=radius, depth=z1 - z0)
    for v in bm.verts:
        v.co = Vector((center[0] + v.co[0], center[1] + v.co[1], (z0 + z1) / 2 + v.co[2]))
    return add_obj(coll, name, bm, mat)


def tube(coll, name, center, r_out, r_in, z0, z1, mat, segs=12):
    """Open-top barrel wall: closed ring shell (outer wall, inner wall, top and bottom rings), so the inside is drawn."""
    bm = bmesh.new()
    rings = []
    for r, z in ((r_out, z0), (r_out, z1), (r_in, z1), (r_in, z0)):  # outer bottom, outer top, inner top, inner bottom
        rings.append([bm.verts.new((center[0] + r * math.cos(2 * math.pi * i / segs),
                                    center[1] + r * math.sin(2 * math.pi * i / segs), z)) for i in range(segs)])
    for j in range(4):  # outer wall, top ring, inner wall, bottom ring
        a, b = rings[j], rings[(j + 1) % 4]
        for i in range(segs):
            bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i]))
    return add_obj(coll, name, bm, mat)


def log_seat(coll, name, center, length, angle, mat):
    """Horizontal log lying along `angle` (radians), resting on the ground."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=0.14, radius2=0.14, depth=length)
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0),
                     matrix=Matrix.Rotation(math.pi / 2, 3, "Y") @ Matrix.Identity(3))
    bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(angle, 3, "Z"))
    for v in bm.verts:
        v.co = Vector((center[0] + v.co[0], center[1] + v.co[1], 0.14 + v.co[2]))
    return add_obj(coll, name, bm, mat)


def slot(coll, name, pos, face_to):
    """Empty named '#Slot#<Keyword>...'. Game-forward is taken as Blender -Y after the 180-degree turn (inferred,
    confirm in game)."""
    e = bpy.data.objects.new(name, None)
    e.location = to_blender(pos)
    d = to_blender(face_to) - e.location
    e.rotation_euler = (0, 0, math.atan2(d.x, -d.y))
    coll.objects.link(e)
    return e


# ---------- Topiary: 1x1x2, reuses the Shrub need ----------
def topiary(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    pot = M["metal"] if f == "IronTeeth" else M["plank"]
    cylinder(coll, "Pot", (0.5, 0.5), 0.28, 0, 0.32, pot, 8)
    if not full:
        cylinder(coll, "Stake", (0.5, 0.5), 0.03, 0.3, 1.1, M["wood"], 6)
        return
    cylinder(coll, "Soil", (0.5, 0.5), 0.24, 0.3, 0.33, M["dirt"], 8)  # under the rim top: no z-fight
    cylinder(coll, "Rim", (0.5, 0.5), 0.31, 0.28, 0.34, M["wood"], 8)
    cylinder(coll, "Trunk", (0.5, 0.5), 0.045, 0.34, 1.44, M["wooddark"], 6)  # nothing floats
    blob(coll, "BallLow", (0.5, 0.5, 0.72), (0.24, 0.24, 0.2), M["leaf"], 21)
    blob(coll, "BallMid", (0.5, 0.5, 1.12), (0.2, 0.2, 0.18), M["leaf"], 22)
    blob(coll, "BallTop", (0.5, 0.5, 1.48), (0.15, 0.15, 0.16), M["leaf"], 23)


# ---------- Carved totem: 1x1x2, reuses the BeaverStatue need ----------
def totem(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    box(coll, "Plinth", (0.15, 0.15, 0), (0.85, 0.85, 0.14), M["woodlight"])
    if not full:
        cylinder(coll, "Pole", (0.5, 0.5), 0.16, 0.14, 0.9, M["wood"], 8)
        return
    cylinder(coll, "Pole", (0.5, 0.5), 0.17, 0.14, 1.7, M["wood"], 8)
    # three carved "faces": wider rings with a snout block and ear blocks, each turned a little
    for i, z in enumerate((0.45, 0.95, 1.45)):
        cylinder(coll, f"Ring{i}", (0.5, 0.5), 0.22, z - 0.16, z + 0.16, M["woodlight"] if i % 2 else M["wood"], 8)
        box(coll, f"Snout{i}", (0.44, 0.26, z - 0.08), (0.56, 0.32, z + 0.02), M["wooddark"])
        box(coll, f"EarL{i}", (0.3, 0.42, z + 0.14), (0.38, 0.5, z + 0.24), M["wooddark"])
        box(coll, f"EarR{i}", (0.62, 0.42, z + 0.14), (0.7, 0.5, z + 0.24), M["wooddark"])
    # flat tail fan on top
    box(coll, "Tail", (0.3, 0.42, 1.7), (0.7, 0.58, 1.95), M["wooddark"])
    if f == "IronTeeth":
        for i, z in enumerate((0.7, 1.2)):
            cylinder(coll, f"Band{i}", (0.5, 0.5), 0.185, z - 0.03, z + 0.03, M["metal"], 8)


# ---------- Story circle: 3x3 attraction, reuses the Campfire need (sitting, cap 6) ----------
SEATS = 6


def story_circle(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    c = (1.5, 1.5)
    cylinder(coll, "Ground", c, 1.4, 0, 0.03, M["dirt"], 12)
    if not full:
        for i in range(2):
            a = math.pi * 2 * i / SEATS
            log_seat(coll, f"Log{i}", (c[0] + math.cos(a) * 1.05, c[1] + math.sin(a) * 1.05), 0.6, a + math.pi / 2, M["wood"])
        return
    cylinder(coll, "Stump", c, 0.26, 0, 0.4, M["wooddark"], 10)
    cylinder(coll, "StumpTop", c, 0.24, 0.4, 0.43, M["woodlight"], 10)
    box(coll, "StoryLamp", (c[0] - 0.07, c[1] - 0.07, 0.43), (c[0] + 0.07, c[1] + 0.07, 0.65), M["glass"])  # night focal point
    box(coll, "Book", (1.4, 1.42, 0.43), (1.62, 1.58, 0.47), M["plank"])
    for i in range(SEATS):
        a = math.pi * 2 * i / SEATS - math.pi / 2  # first seat faces the entrance side
        p = (c[0] + math.cos(a) * 1.0, c[1] + math.sin(a) * 1.0)
        if i != 0:  # keep the entrance side open
            log_seat(coll, f"Log{i}", p, 0.7, a + math.pi / 2, M["woodlight"])
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.28 if i else 0.03), (c[0], c[1], 0.2))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))
    if f == "IronTeeth":
        cylinder(coll, "Post", (0.25, 2.75), 0.05, 0, 1.2, M["metal"], 6)
        box(coll, "Lamp", (0.18, 2.68, 1.05), (0.32, 2.82, 1.22), M["paint"])


# ================= Iron Teeth designs: riveted metal, square and industrial =================
def rivets(coll, name, pts, z, mat):
    for i, (x, y) in enumerate(pts):
        box(coll, f"{name}{i}", (x - 0.025, y - 0.025, z - 0.025), (x + 0.025, y + 0.025, z + 0.025), mat)


def leaf_cube(coll, name, mn, mx, mat, fringe=True):
    # Iron Teeth gardeners clip everything square: stacked square tiers like the stock Shrub.IronTeeth, filling the box
    rz = (mx[2] - mn[2]) / 1.3
    return shrub(coll, name, ((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2] + 0.3 * rz),
                 ((mx[0] - mn[0]) / 2 * 1.41, (mx[1] - mn[1]) / 2 * 1.41, rz), mat, int(mn[0] * 97 + mn[1] * 31) & 0xffff, fringe)


def planter_it(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    for i, (x, y) in enumerate([(0.2, 0.2), (0.8, 0.2), (0.2, 0.8), (0.8, 0.8)]):  # stubby legs
        box(coll, f"Leg{i}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, 0.12), M["metal"])
    if not full:
        box(coll, "Tub", (0.12, 0.12, 0.12), (0.88, 0.88, 0.2), M["metal"])
        return
    cylinder(coll, "Tub", (0.5, 0.5), 0.4, 0.12, 0.5, M["paint"], 8)
    cylinder(coll, "BandLow", (0.5, 0.5), 0.415, 0.16, 0.2, M["metal"], 8)
    cylinder(coll, "BandHigh", (0.5, 0.5), 0.415, 0.44, 0.52, M["metal"], 8)  # above the tub rim: no z-fight
    rivets(coll, "Rivet", [(0.5 + 0.41 * math.cos(a), 0.5 + 0.41 * math.sin(a)) for a in
                           [k * math.pi / 4 + math.pi / 8 for k in range(8)]], 0.18, M["metal"])
    cylinder(coll, "Soil", (0.5, 0.5), 0.36, 0.45, 0.48, M["dirt"], 8)
    leaf_cube(coll, "LeafA", (0.28, 0.3, 0.48), (0.52, 0.54, 0.78), M["leaf"])
    leaf_cube(coll, "LeafB", (0.5, 0.46, 0.48), (0.72, 0.7, 0.95), M["leaf"])
    box(coll, "Tag", (0.47, 0.06, 0.3), (0.53, 0.1, 0.62), M["wood"])  # little plant label stick


def pergola_it(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    top = 0.9
    posts = [(0.12, 0.12), (1.88, 0.12), (0.12, 1.88), (1.88, 1.88)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        cylinder(coll, f"Pipe{i}", (x, y), 0.05, 0, top, M["metal"], 6)
        box(coll, f"Base{i}", (x - 0.1, y - 0.1, 0), (x + 0.1, y + 0.1, 0.05), M["metal"])
    if not full:
        return
    for i, y in enumerate((0.12, 1.88)):  # side girders
        box(coll, f"Girder{i}", (0.0, y - 0.05, top - 0.12), (2.0, y + 0.05, top), M["paint"])
    for i, x in enumerate((0.12, 1.88)):
        box(coll, f"Cross{i}", (x - 0.04, 0.0, top - 0.1), (x + 0.04, 2.0, top - 0.02), M["metal"])
    # diagonal braces in the corners (two short boxes each)
    for i, (x, y) in enumerate(posts):
        dx = 0.18 if x < 1 else -0.18
        box(coll, f"Brace{i}", (min(x, x + dx), y - 0.025, top - 0.3), (max(x, x + dx), y + 0.025, top - 0.12), M["metal"])
    for k in range(5):  # plank roof boards, wider gaps than Folktails
        y = 0.25 + k * 0.375
        box(coll, f"Board{k}", (0.0, y - 0.09, top), (2.0, y + 0.09, top + 0.05), M["plank"])
    leaf_cube(coll, "Hedge", (0.25, 1.7, 0), (1.75, 1.95, 0.4), M["leaf"])  # clipped hedge on the back side
    box(coll, "Lamp", (0.92, 0.92, top - 0.32), (1.08, 1.08, top - 0.14), M["paint"])
    box(coll, "LampRod", (0.985, 0.985, top - 0.14), (1.015, 1.015, top), M["metal"])


def topiary_it(coll, f, full=True):
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    box(coll, "Crate", (0.22, 0.22, 0), (0.78, 0.78, 0.36), M["plank"])
    if not full:
        box(coll, "Frame", (0.46, 0.46, 0.36), (0.54, 0.54, 1.2), M["metal"])
        return
    for i, z in enumerate((0.05, 0.31)):
        box(coll, f"Strap{i}", (0.2, 0.2, z), (0.8, 0.8, z + 0.04), M["metal"])
    box(coll, "Soil", (0.26, 0.26, 0.3), (0.74, 0.74, 0.38), M["dirt"])
    box(coll, "Stem", (0.47, 0.47, 0.38), (0.53, 0.53, 1.6), M["wooddark"])
    leaf_cube(coll, "CubeLow", (0.27, 0.27, 0.55), (0.73, 0.73, 0.95), M["leaf"])
    leaf_cube(coll, "CubeTop", (0.33, 0.33, 1.1), (0.67, 0.67, 1.44), M["leaf"])
    box(coll, "Spire", (0.46, 0.46, 1.44), (0.54, 0.54, 1.75), M["metal"])  # weather spike on top


def totem_it(coll, f, full=True):
    """Iron Teeth take on a totem: a stack of riveted cog wheels with a bot-like head."""
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    box(coll, "Plinth", (0.12, 0.12, 0), (0.88, 0.88, 0.12), M["metal"])
    box(coll, "Core", (0.42, 0.42, 0.12), (0.58, 0.58, 1.55 if full else 0.8), M["wood"])
    if not full:
        return
    for i, z in enumerate((0.35, 0.75, 1.15)):
        r = 0.3 - i * 0.04
        cylinder(coll, f"Cog{i}", (0.5, 0.5), r, z - 0.07, z + 0.07, M["metal"] if i % 2 == 0 else M["paint"], 10)
        for k in range(8):  # cog teeth
            a = k * math.pi / 4 + i * 0.2
            x, y = 0.5 + (r + 0.03) * math.cos(a), 0.5 + (r + 0.03) * math.sin(a)
            box(coll, f"Tooth{i}_{k}", (x - 0.04, y - 0.04, z - 0.05), (x + 0.04, y + 0.04, z + 0.05), M["metal"])
    box(coll, "Head", (0.32, 0.34, 1.4), (0.68, 0.66, 1.72), M["paint"])
    box(coll, "Visor", (0.36, 0.31, 1.52), (0.64, 0.35, 1.6), M["metal"])  # front band (game -y side)
    box(coll, "EarL", (0.3, 0.42, 1.72), (0.38, 0.52, 1.84), M["metal"])
    box(coll, "EarR", (0.62, 0.42, 1.72), (0.7, 0.52, 1.84), M["metal"])
    box(coll, "Antenna", (0.485, 0.485, 1.72), (0.515, 0.515, 1.98), M["metal"])  # nothing floats


def story_circle_it(coll, f, full=True):
    """Square plaza: four plank benches on metal legs around a metal drum table."""
    M = {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}
    c = (1.5, 1.5)
    box(coll, "Floor", (0.1, 0.1, 0), (2.9, 2.9, 0.04), M["plank"])
    if not full:
        box(coll, "Bench", (0.4, 2.45, 0.04), (2.6, 2.6, 0.12), M["metal"])
        return
    cylinder(coll, "Drum", c, 0.28, 0.04, 0.5, M["paint"], 10)
    cylinder(coll, "DrumLid", c, 0.31, 0.5, 0.54, M["metal"], 10)
    box(coll, "StoryLamp", (c[0] - 0.07, c[1] - 0.07, 0.54), (c[0] + 0.07, c[1] + 0.07, 0.76), M["glass"])  # night focal point
    box(coll, "Lamp", (1.44, 1.44, 0.54), (1.56, 1.56, 0.7), M["metal"])
    # benches: back (north), west, east; south stays open for the entrance
    benches = [((0.5, 2.35), (2.5, 2.65), "x"), ((0.35, 0.6), (0.65, 2.2), "y"), ((2.35, 0.6), (2.65, 2.2), "y")]
    for i, (mn, mx, axis) in enumerate(benches):
        box(coll, f"Seat{i}", (mn[0], mn[1], 0.28), (mx[0], mx[1], 0.34), M["wood"])
        for j, t in enumerate((0.1, 0.9)):
            lx = mn[0] + (mx[0] - mn[0]) * (t if axis == "x" else 0.5)
            ly = mn[1] + (mx[1] - mn[1]) * (t if axis == "y" else 0.5)
            box(coll, f"Leg{i}_{j}", (lx - 0.04, ly - 0.04, 0.04), (lx + 0.04, ly + 0.04, 0.28), M["metal"])
    seats = [(1.0, 2.5), (2.0, 2.5), (0.5, 1.0), (0.5, 1.9), (2.5, 1.0), (2.5, 1.9)]
    for i, p in enumerate(seats):
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.34), (c[0], c[1], 0.3))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))
    for i, (x, y) in enumerate([(0.15, 0.15), (2.85, 0.15)]):  # corner lamp posts flank the entrance
        cylinder(coll, f"Post{i}", (x, y), 0.04, 0, 1.1, M["metal"], 6)
        box(coll, f"PostLamp{i}", (x - 0.07, y - 0.07, 1.0), (x + 0.07, y + 0.07, 1.16), M["paint"])


# ================= Batch 3 =================
def cone(coll, name, center, r1, r2, z0, z1, mat, segs=8):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r1, radius2=r2, depth=z1 - z0)
    for v in bm.verts:
        v.co = Vector((center[0] + v.co[0], center[1] + v.co[1], (z0 + z1) / 2 + v.co[2]))
    return add_obj(coll, name, bm, mat)


def mats(f):
    return {k: material(v, k if k in COLORS else "wood") for k, v in FACTIONS[f].items()}


def gable_slab(coll, name, x, inward, tri, mat, t=0.06):
    """Closed triangular gable end at plane x, `t` thick towards the building (inward = +1 or -1). Replaces
    bmesh.ops.solidify, which left gables 0 thick, so they showed see-through from behind (design check, 2026-12-22)."""
    bm = bmesh.new()
    vs = [bm.verts.new((x, y, z)) for y, z in tri] + [bm.verts.new((x + inward * t, y, z)) for y, z in tri]
    for fc in [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)]:
        bm.faces.new([vs[i] for i in fc])
    return add_obj(coll, name, bm, mat)


def slant_roof(coll, name, x0, x1, y0, y1, z_low, z_high, mat, t=0.06):
    """Roof plane sloping from front (y0, z_low) up to back (y1, z_high). Thatch is thick with a rolled front edge
    and plank roofs get a trim strip, like the stock roofs."""
    if "Thatch" in mat.name:
        t = 0.14
        rod(coll, name + "Roll", x0 - 0.02, x1 + 0.02, y0 + 0.02, z_low + 0.07, 0.09, mat)
    elif "RoofPlanks" in mat.name:
        t = 0.09
        box(coll, name + "Trim", (x0 - 0.02, y0 - 0.03, z_low - 0.02), (x1 + 0.02, y0 + 0.06, z_low + t + 0.02),
            material(FACTIONS["IronTeeth"]["wood"], "wood"))
    bm = bmesh.new()
    pts = [(x0, y0, z_low), (x1, y0, z_low), (x1, y1, z_high), (x0, y1, z_high)]
    vs = [bm.verts.new(p) for p in pts] + [bm.verts.new((p[0], p[1], p[2] + t)) for p in pts]
    for f in [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]:
        bm.faces.new([vs[i] for i in f])
    return add_obj(coll, name, bm, mat)


# --- Scratching post (1x1 attraction, Scratching animation) ---
def scratcher(coll, f, full=True):
    M = mats(f)
    box(coll, "Base", (0.1, 0.35, 0), (0.9, 0.95, 0.08), M["wood"])
    if not full:
        cylinder(coll, "Post", (0.5, 0.75), 0.12, 0.08, 0.7, M["wooddark"], 8)
        return
    cylinder(coll, "Post", (0.5, 0.75), 0.16, 0.08, 1.15, M["wooddark"], 9)  # bark trunk
    for i, z in enumerate((0.35, 0.55, 0.75)):  # rope wraps
        cylinder(coll, f"Rope{i}", (0.5, 0.75), 0.175, z - 0.04, z + 0.04, M["thatch"], 9)
    cylinder(coll, "Cap", (0.5, 0.75), 0.2, 1.15, 1.22, M["woodlight"], 9)
    blob(coll, "Moss", (0.5, 0.75, 1.24), (0.16, 0.16, 0.08), M["leaf"], 31)
    blob(coll, "Fern", (0.2, 0.85, 0.08), (0.12, 0.12, 0.16), M["leaf"], 32)
    slot(coll, "#Slot#Spot", (0.5, 0.42, 0.08), (0.5, 0.75, 0.08))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 0.5, 0))


def scratcher_it(coll, f, full=True):
    M = mats(f)
    box(coll, "Base", (0.1, 0.5, 0), (0.9, 0.9, 0.06), M["metal"])
    for i, x in enumerate((0.2, 0.8)):
        box(coll, f"Upright{i}", (x - 0.05, 0.7, 0.06), (x + 0.05, 0.8, 1.2 if full else 0.6), M["metal"])
    if not full:
        return
    box(coll, "Crossbar", (0.15, 0.7, 1.15), (0.85, 0.8, 1.25), M["paint"])
    for i, z in enumerate((0.3, 0.6, 0.9)):  # bristle brush plates
        box(coll, f"Plate{i}", (0.25, 0.72, z - 0.1), (0.75, 0.78, z + 0.1), M["wood"])
        box(coll, f"Bristle{i}", (0.27, 0.66, z - 0.08), (0.73, 0.72, z + 0.08), M["thatch"])
    rivets(coll, "Rivet", [(0.2, 0.69), (0.8, 0.69)], 1.2, M["metal"])
    slot(coll, "#Slot#Spot", (0.5, 0.42, 0.0), (0.5, 0.75, 0))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 0.5, 0))


# --- Rooftop garden (2x2 attraction, only on roofs/platforms, 4 seats) ---
def rooftop_garden(coll, f, full=True):
    M = mats(f)
    box(coll, "Floor", (0.05, 0.05, 0), (1.95, 1.95, 0.05), M["plank"])
    if not full:
        box(coll, "Bed", (0.1, 1.45, 0.05), (1.9, 1.9, 0.2), M["wood"])
        return
    for i, (mn, mx) in enumerate([((0.1, 1.45), (1.9, 1.9)), ((0.1, 0.5), (0.45, 1.4)), ((1.55, 0.5), (1.9, 1.4))]):
        box(coll, f"Bed{i}", (mn[0], mn[1], 0.05), (mx[0], mx[1], 0.32), M["wood"])
        box(coll, f"Soil{i}", (mn[0] + 0.04, mn[1] + 0.04, 0.3), (mx[0] - 0.04, mx[1] - 0.04, 0.34), M["dirt"])
        cx, cy = (mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2
        blob(coll, f"Plant{i}a", (cx - 0.15, cy, 0.38), (0.16, 0.16, 0.2), M["leaf"], 40 + i)
        blob(coll, f"Plant{i}b", (cx + 0.15, cy + 0.05, 0.38), (0.13, 0.13, 0.26), M["leaf"], 50 + i)
    stools = [(x, y) for y in (1.2, 0.6) for x in (0.6, 1.0, 1.4)]  # 6 seats = capacity (seats added 2026-12-20)
    for i, p in enumerate(stools):
        cylinder(coll, f"Stool{i}", p, 0.12, 0.05, 0.25, M["woodlight"], 8)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.25), (1.0, 0.88, 0.25))
    cylinder(coll, "Table", (1.0, 0.88), 0.14, 0.05, 0.32, M["wooddark"], 8)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def roof_garden_it(coll, f, full=True):
    M = mats(f)
    box(coll, "Grate", (0.05, 0.05, 0), (1.95, 1.95, 0.04), M["metal"])
    if not full:
        box(coll, "Trough", (0.1, 1.6, 0.04), (1.9, 1.9, 0.3), M["metal"])
        return
    box(coll, "Trough", (0.1, 1.55, 0.04), (1.9, 1.9, 0.36), M["paint"])
    box(coll, "TroughSoil", (0.14, 1.59, 0.3), (1.86, 1.86, 0.38), M["dirt"])
    for k in range(4):
        leaf_cube(coll, f"Clip{k}", (0.2 + k * 0.42, 1.62, 0.38), (0.48 + k * 0.42, 1.84, 0.62 + 0.06 * (k % 2)), M["leaf"])
    rivets(coll, "Rivet", [(0.3 + k * 0.45, 1.53) for k in range(4)], 0.2, M["metal"])
    crates = [(x, y) for y in (1.1, 0.55) for x in (0.45, 1.0, 1.55)]  # 6 seats = capacity
    for i, p in enumerate(crates):
        box(coll, f"Crate{i}", (p[0] - 0.13, p[1] - 0.13, 0.04), (p[0] + 0.13, p[1] + 0.13, 0.28), M["plank"])
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.28), (1.0, 0.82, 0.28))
    box(coll, "Barrel", (0.88, 0.7, 0.04), (1.12, 0.94, 0.4), M["metal"])
    for i, x in enumerate((0.08, 1.92)):  # railing posts on the side edges
        box(coll, f"Rail{i}", (x - 0.03, 0.1, 0.04), (x + 0.03, 1.5, 0.5), M["metal"])
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


# --- Garden deck (2x2, you can build on top; small Shrub aura) ---
def deck(coll, f, full=True):
    M = mats(f)
    legs = [(0.12, 0.12), (1.88, 0.12), (0.12, 1.88), (1.88, 1.88), (1.0, 0.12), (1.0, 1.88)]
    for i, (x, y) in enumerate(legs if full else legs[:4]):
        cylinder(coll, f"Leg{i}", (x, y), 0.09, 0, 0.9, M["wood"], 8)
    if not full:
        box(coll, "Joist", (0.0, 0.05, 0.82), (2.0, 0.2, 0.9), M["wood"])
        return
    for k in range(8):  # deck planks across the top surface
        y = 0.125 + k * 0.25
        box(coll, f"Plank{k}", (0.0, y - 0.115, 0.9), (2.0, y + 0.115, 0.98), M["plank"])
    box(coll, "JoistS", (0.0, 0.05, 0.8), (2.0, 0.2, 0.9), M["wooddark"])
    box(coll, "JoistN", (0.0, 1.8, 0.8), (2.0, 1.95, 0.9), M["wooddark"])
    for i, (x, y) in enumerate(legs[:4]):  # moss and ivy creeping up the stilts
        blob(coll, f"Ivy{i}", (x, y, 0.0), (0.16, 0.16, 0.34), M["leaf"], 60 + i)  # grows from the ground, not mid-post (review 2026-12-20)
    blob(coll, "FernUnder", (1.0, 1.0, 0.0), (0.4, 0.3, 0.2), M["leaf"], 65)
    for k, (x, y, r, h) in enumerate([(0.3, 1.7, 0.14, 0.2), (0.55, 1.75, 0.1, 0.14), (1.7, 1.7, 0.16, 0.24), (1.75, 0.3, 0.11, 0.16)]):
        potted(coll, f"DeckPot{k}", x, y, 0.98, M, True, r, h)  # pots of mixed height on the deck


def deck_it(coll, f, full=True):
    M = mats(f)
    for i, x in enumerate((0.15, 1.85)):
        box(coll, f"Beam{i}", (x - 0.07, 0.0, 0.0), (x + 0.07, 2.0, 0.12), M["metal"])  # ground I-beams
        for j, y in enumerate((0.15, 1.0, 1.85) if full else (0.15,)):
            box(coll, f"Column{i}_{j}", (x - 0.06, y - 0.06, 0.12), (x + 0.06, y + 0.06, 0.88), M["paint"])
    if not full:
        return
    box(coll, "Deck", (0.0, 0.0, 0.88), (2.0, 2.0, 0.96), M["metal"])
    for k in range(5):  # grate ribs
        y = 0.2 + k * 0.4
        box(coll, f"Rib{k}", (0.02, y - 0.02, 0.96), (1.98, y + 0.02, 0.98), M["wood"])
    rivets(coll, "Rivet", [(0.15, 0.15), (1.85, 0.15), (0.15, 1.85), (1.85, 1.85)], 0.97, M["metal"])
    for i, (x, y) in enumerate([(0.15, 0.6), (1.85, 1.4)]):  # hanging planter boxes on the columns
        box(coll, f"Hang{i}", (x - 0.15, y - 0.12, 0.45), (x + 0.15, y + 0.12, 0.62), M["plank"])
        box(coll, f"HangArm{i}", (x - 0.02, min(y, 1.0) - 0.02, 0.62), (x + 0.02, max(y, 1.0) + 0.02, 0.66), M["metal"])  # nothing floats: reaches the ground through touching parts
        leaf_cube(coll, f"HangLeaf{i}", (x - 0.12, y - 0.1, 0.62), (x + 0.12, y + 0.1, 0.78), M["leaf"])
    for k, (x, y, r, h) in enumerate([(0.35, 1.7, 0.14, 0.22), (0.6, 1.72, 0.1, 0.14), (1.7, 1.7, 0.15, 0.24), (1.72, 0.3, 0.11, 0.16)]):
        potted(coll, f"DeckPot{k}", x, y, 0.98, M, False, r, h)


# --- Berry stall (2x2 stand, consumes Berries, 3 standing customers) ---
def stall(coll, f, full=True):
    M = mats(f)
    posts = [(0.1, 1.15), (1.9, 1.15), (0.1, 1.9), (1.9, 1.9)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        box(coll, f"Post{i}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, 1.3), M["wood"])
    box(coll, "Counter", (0.1, 1.05, 0), (1.9, 1.35, 0.55), M["plank"])
    if not full:
        return
    box(coll, "CounterTop", (0.05, 1.0, 0.55), (1.95, 1.4, 0.6), M["woodlight"])
    slant_roof(coll, "Thatch", -0.05, 2.05, 0.85, 2.05, 1.25, 1.55, M["thatch"])
    for i, x in enumerate((0.45, 1.0, 1.55)):  # baskets of berries on the counter
        cone(coll, f"Basket{i}", (x, 1.2), 0.12, 0.16, 0.6, 0.75, M["thatch"], 8)
        blob(coll, f"Berries{i}", (x, 1.2, 0.76), (0.13, 0.13, 0.06), M["cap"], 70 + i)
    box(coll, "Shelf", (0.2, 1.7, 0.6), (1.8, 1.9, 0.66), M["wood"])
    for k, x in enumerate((0.25, 1.75)):  # nothing floats: reaches the ground through touching parts
        box(coll, f"ShelfLeg{k}", (x - 0.04, 1.76, 0.0), (x + 0.04, 1.84, 0.6), M["wood"])
    for i, x in enumerate((0.4, 0.9, 1.4)):
        box(coll, f"Jar{i}", (x, 1.74, 0.66), (x + 0.12, 1.86, 0.82), M["plaster"])
    blob(coll, "Bush", (1.75, 0.25, 0.0), (0.2, 0.2, 0.3), M["leaf"], 75)  # inside the 2x2 footprint
    for i, (x, y) in enumerate([(0.4, 0.75), (0.8, 0.75), (1.2, 0.75), (1.6, 0.75), (1.0, 0.4), (1.4, 0.4)]):
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.0), (x, 1.2, 0))  # second row waits behind the counter queue: 6 = capacity
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def stall_it(coll, f, full=True):
    M = mats(f)
    box(coll, "Kiosk", (0.1, 1.2, 0), (1.9, 1.95, 0.6), M["metal"])
    if not full:
        return
    box(coll, "Counter", (0.05, 1.1, 0.6), (1.95, 1.45, 0.66), M["paint"])
    box(coll, "BackWall", (0.1, 1.85, 0.66), (1.9, 1.95, 1.4), M["plank"])
    for i, x in enumerate((0.12, 1.88)):
        box(coll, f"Pole{i}", (x - 0.04, 1.15, 0.66), (x + 0.04, 1.23, 1.35), M["metal"])
    slant_roof(coll, "Roof", -0.05, 2.05, 0.95, 2.05, 1.3, 1.5, M["thatch"])
    box(coll, "Sign", (0.6, 1.88, 1.45), (1.4, 1.95, 1.75), M["paint"])
    for i, x in enumerate((0.35, 0.85, 1.35)):  # crates of berries
        box(coll, f"Crate{i}", (x, 1.18, 0.66), (x + 0.28, 1.4, 0.8), M["plank"])
        box(coll, f"Load{i}", (x + 0.03, 1.21, 0.8), (x + 0.25, 1.37, 0.86), M["cap"])
    box(coll, "Scale", (1.7, 1.2, 0.66), (1.85, 1.35, 0.85), M["metal"])
    for i, (x, y) in enumerate([(0.4, 0.75), (0.8, 0.75), (1.2, 0.75), (1.6, 0.75), (1.0, 0.4), (1.4, 0.4)]):
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.0), (x, 1.2, 0))  # second row waits behind the counter queue: 6 = capacity
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


# --- Flower arch (1x1, posts on the corners so a path can run through; Shrub aura) ---
def potted(coll, name, x, y, z, M, ft, r=0.12, h=0.16):
    """Small planter with a shrub that laps over its rim: round clay pot (Folktails), square painted tub (Iron Teeth)."""
    if ft:
        cone(coll, f"{name}Pot", (x, y), r * 0.8, r, z, z + h, M["cap"], 8)
    else:
        box(coll, f"{name}Pot", (x - r, y - r, z), (x + r, y + r, z + h), M["paint"])
    blob(coll, f"{name}Leaf", (x, y, z + h + 0.03), (r * 1.25, r * 1.25, r * 1.4), M["leaf"], int(x * 131 + y * 71) & 0xffff)


def arch(coll, f, full=True):
    M = mats(f)
    for i, x in enumerate((0.08, 0.92)):
        cylinder(coll, f"Branch{i}", (x, 0.5), 0.05, 0, 1.55 if full else 0.8, M["wooddark"], 6)
    if not full:
        return
    for k in range(7):  # bent willow top as short segments on a half circle
        a0, a1 = math.pi * k / 7, math.pi * (k + 1) / 7
        x0, z0 = 0.5 - 0.42 * math.cos(a0), 1.55 + 0.3 * math.sin(a0)
        x1, z1 = 0.5 - 0.42 * math.cos(a1), 1.55 + 0.3 * math.sin(a1)
        box(coll, f"Bend{k}", (min(x0, x1) - 0.04, 0.46, min(z0, z1) - 0.04), (max(x0, x1) + 0.04, 0.54, max(z0, z1) + 0.04), M["wooddark"])
    # a continuous garland along the bent top and down both posts, flowers in it
    for k in range(9):
        a = math.pi * k / 8
        x, z = 0.5 - 0.42 * math.cos(a), 1.5 + 0.3 * math.sin(a)
        blob(coll, f"Garland{k}", (x, 0.5, z), (0.13, 0.12, 0.1), M["leaf"], 80 + k)
        if k % 2:
            blob(coll, f"Bloom{k}", (x, 0.38, z + 0.06), (0.05, 0.04, 0.05), M["cap"], 90 + k)
    for i, x in enumerate((0.08, 0.92)):
        for k, z in enumerate((0.55, 1.0)):
            blob(coll, f"PostVine{i}_{k}", (x, 0.5, z), (0.1, 0.1, 0.16), M["leaf"], 100 + 2 * i + k)
        blob(coll, f"BaseShrub{i}", (x, 0.5, 0.0), (0.16, 0.16, 0.24), M["leaf"], 110 + i)


def arch_it(coll, f, full=True):
    M = mats(f)
    for i, x in enumerate((0.07, 0.93)):
        box(coll, f"Post{i}", (x - 0.05, 0.45, 0), (x + 0.05, 0.55, 1.75 if full else 0.8), M["metal"])
    if not full:
        return
    box(coll, "Lintel", (0.0, 0.44, 1.7), (1.0, 0.56, 1.82), M["paint"])
    box(coll, "Sign", (0.25, 0.42, 1.5), (0.75, 0.47, 1.7), M["plank"])  # nothing floats
    for i, x in enumerate((0.07, 0.93)):  # hanging planters on chains
        box(coll, f"Chain{i}", (x - 0.01, 0.58, 1.2), (x + 0.01, 0.6, 1.7), M["metal"])
        box(coll, f"Pot{i}", (x - 0.08, 0.52, 1.05), (x + 0.08, 0.68, 1.2), M["paint"])
        leaf_cube(coll, f"PotLeaf{i}", (x - 0.07, 0.53, 1.2), (x + 0.07, 0.67, 1.3), M["leaf"])
    rivets(coll, "Rivet", [(0.07, 0.44), (0.93, 0.44)], 1.76, M["metal"])
    for k, x in enumerate((0.17, 0.5, 0.83)):  # clipped garland boxes along the lintel (review 2026-12-20)
        leaf_cube(coll, f"Garland{k}", (x - 0.15, 0.4, 1.82), (x + 0.15, 0.6, 1.98), M["leaf"])
    for i, x in enumerate((0.07, 0.93)):
        potted(coll, f"Base{i}", x, 0.25, 0.0, M, False, 0.1, 0.18)


# --- Mushroom ring (2x2 flat nature decor; Shrub aura) ---
def mushrooms(coll, f, full=True):
    M = mats(f)
    cylinder(coll, "Moss", (1.0, 1.0), 0.95, 0, 0.03, M["leaf"], 12)
    spots = [(0.45, 0.5, 0.55), (1.5, 0.45, 0.4), (1.6, 1.4, 0.7), (0.55, 1.55, 0.45), (1.05, 1.0, 0.9), (1.0, 0.35, 0.3)]
    for i, (x, y, h) in enumerate(spots if full else spots[:2]):
        cylinder(coll, f"Stem{i}", (x, y), 0.05 + h * 0.05, 0.03, h, M["plaster"], 8)
        if full:
            cone(coll, f"Cap{i}", (x, y), 0.14 + h * 0.18, 0.04, h - 0.04, h + 0.12 + h * 0.08, M["cap"], 10)
    if full:
        box(coll, "Log", (0.2, 0.95, 0.03), (0.9, 1.15, 0.2), M["wooddark"])


def mushrooms_it(coll, f, full=True):
    """Iron Teeth: a tidy mushroom bed in a riveted frame, flat-topped caps grown on purpose."""
    M = mats(f)
    box(coll, "Frame", (0.08, 0.08, 0), (1.92, 1.92, 0.12), M["metal"])
    box(coll, "Bed", (0.14, 0.14, 0.02), (1.86, 1.86, 0.1), M["dirt"])
    if not full:
        return
    rivets(coll, "Rivet", [(0.08, 0.08), (1.92, 0.08), (0.08, 1.92), (1.92, 1.92)], 0.12, M["metal"])
    for r in range(3):
        for c in range(3):
            x, y = 0.45 + c * 0.55, 0.45 + r * 0.55
            h = 0.3 + 0.12 * ((r + c) % 3)
            cylinder(coll, f"Stem{r}{c}", (x, y), 0.05, 0.1, h, M["plaster"], 6)
            cylinder(coll, f"Cap{r}{c}", (x, y), 0.17, h, h + 0.08, M["cap"], 8)
    box(coll, "Sprinkler", (0.95, 0.04, 0.1), (1.05, 0.12, 0.7), M["metal"])


# ================= Animated: wind chime (WindRotationAnimatorSpec spins '#...' nodes with the wind) =================
def node(coll, name, parts, pivot):
    """Join `parts` into one object named `name` with its origin at `pivot` (tile coords). Names starting with '#'
    are kept as separate nodes by the Timbermesh exporter, so the game can rotate them."""
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    if len(parts) > 1:
        bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = name
    pv = to_blender(pivot)
    o.data.transform(Matrix.Translation(-pv))
    o.location = pv
    return o


def parent_keep(child, parent):
    child.parent = parent
    child.matrix_parent_inverse = parent.matrix_world.inverted()


def wind_chime(coll, f, full=True):
    M = mats(f)
    box(coll, "Base", (0.25, 0.25, 0), (0.75, 0.75, 0.1), M["woodlight"])
    cylinder(coll, "Pole", (0.5, 0.5), 0.05, 0.1, 1.55 if full else 0.9, M["wood"], 6)
    if not full:
        return
    blob(coll, "Flowers", (0.5, 0.5, 0.12), (0.22, 0.22, 0.14), M["leaf"], 90)
    top = 1.6
    # tower: turns to face the wind (vertical axis) and carries the tail fin and the chimes
    tower_parts = [box(coll, "Arm", (0.45, 0.2, top - 0.03), (0.55, 0.95, top + 0.03), M["wooddark"]),
                   box(coll, "Fin", (0.48, 0.8, top - 0.12), (0.52, 1.0, top + 0.18), M["plank"]),
                   cylinder(coll, "Hub", (0.5, 0.5), 0.07, top - 0.08, top + 0.06, M["wooddark"], 8)]
    for k, (x, y) in enumerate([(0.42, 0.45), (0.58, 0.45), (0.5, 0.6)]):
        tower_parts.append(box(coll, f"String{k}", (x - 0.005, y - 0.005, top - 0.3), (x + 0.005, y + 0.005, top - 0.05), M["thatch"]))
        tower_parts.append(cylinder(coll, f"Chime{k}", (x, y), 0.025, top - 0.55 + k * 0.05, top - 0.3, M["metal"], 6))
    tower = node(coll, "#WindChimeTowerMisc", tower_parts, (0.5, 0.5, top))
    # rotor: pinwheel at the front of the arm, spins around the arm's axis
    rotor_parts = [cylinder(coll, "RotorHub", (0.5, 0.18), 0.04, top - 0.04, top + 0.04, M["wooddark"], 6)]
    for k in range(4):
        a = k * math.pi / 2
        cx, cz = 0.5 + math.cos(a) * 0.14, top + math.sin(a) * 0.14
        rotor_parts.append(box(coll, f"Blade{k}", (cx - 0.1 if k % 2 == 0 else cx - 0.04, 0.16, cz - 0.04 if k % 2 == 0 else cz - 0.1),
                               (cx + 0.1 if k % 2 == 0 else cx + 0.04, 0.18, cz + 0.04 if k % 2 == 0 else cz + 0.1),
                               M["cap"] if k % 2 else M["plaster"]))
    rotor = node(coll, "#WindChimeRotorMisc", rotor_parts, (0.5, 0.17, top))
    parent_keep(rotor, tower)


def wind_chime_it(coll, f, full=True):
    """Iron Teeth: a metal mast with a cup anemometer that spins around the vertical axis and rattles pipe chimes."""
    M = mats(f)
    box(coll, "Base", (0.2, 0.2, 0), (0.8, 0.8, 0.12), M["metal"])
    box(coll, "Mast", (0.46, 0.46, 0.12), (0.54, 0.54, 1.5 if full else 0.8), M["paint"])
    if not full:
        return
    rivets(coll, "Rivet", [(0.2, 0.2), (0.8, 0.2), (0.2, 0.8), (0.8, 0.8)], 0.12, M["metal"])
    box(coll, "Gauge", (0.4, 0.4, 0.7), (0.6, 0.45, 0.9), M["plaster"])
    top = 1.55
    tower_parts = [box(coll, "Housing", (0.42, 0.42, top - 0.08), (0.58, 0.58, top + 0.06), M["metal"]),
                   box(coll, "TailArm", (0.48, 0.55, top - 0.02), (0.52, 0.9, top + 0.02), M["metal"]),
                   box(coll, "TailFin", (0.49, 0.8, top - 0.12), (0.51, 0.95, top + 0.12), M["paint"])]
    for k, x in enumerate((0.36, 0.44, 0.56, 0.64)):  # pipe chimes hang under the housing
        tower_parts.append(cylinder(coll, f"Pipe{k}", (x, 0.4), 0.018, top - 0.5 + (k % 2) * 0.08, top - 0.1, M["metal"], 6))
    tower = node(coll, "#WindChimeTowerMisc", tower_parts, (0.5, 0.5, top))
    rotor_parts = [cylinder(coll, "Shaft", (0.5, 0.5), 0.02, top + 0.06, top + 0.25, M["metal"], 6)]
    for k in range(3):
        a = k * 2 * math.pi / 3
        ex, ey = 0.5 + math.cos(a) * 0.2, 0.5 + math.sin(a) * 0.2
        rotor_parts.append(box(coll, f"Spoke{k}", (min(0.5, ex) - 0.01, min(0.5, ey) - 0.01, top + 0.2),
                               (max(0.5, ex) + 0.01, max(0.5, ey) + 0.01, top + 0.22), M["metal"]))
        rotor_parts.append(cone(coll, f"Cup{k}", (ex, ey), 0.03, 0.07, top + 0.16, top + 0.26, M["cap"], 8))
    rotor = node(coll, "#WindChimeRotorMisc", rotor_parts, (0.5, 0.5, top + 0.2))
    parent_keep(rotor, tower)


# ================= Two floors: Lookout (seats up and down, beavers walk the stairs) =================
def walk_slot(coll, name, start, end):
    """Patrolling slot: the game moves the beaver between the children '#MiscStart' and '#MiscEnd'
    (names found in Timberborn.SlotSystem.dll). Duplicate names get '.001' in Blender; fix_names() strips it."""
    s = slot(coll, name, start, end)
    for child, pos in (("#MiscStart", start), ("#MiscEnd", end)):
        e = bpy.data.objects.new(child, None)
        e.location = to_blender(pos)
        coll.objects.link(e)
        parent_keep(e, s)
        e.rotation_euler = s.rotation_euler
    return s


def stairs(coll, name, x0, x1, y0, y1, z_top, n, mat):
    """Steps rising along +x from x0 (ground) to x1 (z_top)."""
    step = (x1 - x0) / n
    for k in range(n):
        box(coll, f"{name}{k}", (x0 + k * step, y0, 0), (x0 + (k + 1) * step, y1, z_top * (k + 1) / n), mat)


def lookout(coll, f, full=True):
    M = mats(f)
    deck_z = 1.05
    stilts = [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85), (2.85, 0.15)]
    for i, (x, y) in enumerate(stilts if full else stilts[:3]):
        cylinder(coll, f"Stilt{i}", (x, y), 0.1, 0, deck_z if full else 0.7, M["wood"], 8)
    if not full:
        return
    # upper deck over the back two rows plus a landing at the front right
    for k in range(8):
        y = 1.0 + k * 0.25 + 0.125
        box(coll, f"Deck{k}", (0.0, y - 0.115, deck_z - 0.08), (3.0, y + 0.115, deck_z), M["plank"])
    box(coll, "Landing", (2.3, 0.0, deck_z - 0.08), (3.0, 1.0, deck_z), M["plank"])
    stairs(coll, "Step", 0.3, 2.3, 0.35, 0.95, deck_z, 8, M["woodlight"])
    # railings along the open edges of the deck
    for i, (mn, mx) in enumerate([((0.0, 2.92), (3.0, 3.0)), ((0.0, 1.0), (0.08, 3.0)), ((2.92, 0.0), (3.0, 3.0)),
                                  ((0.0, 0.98), (2.3, 1.04))]):
        box(coll, f"Rail{i}", (mn[0], mn[1], deck_z + 0.35), (mx[0], mx[1], deck_z + 0.42), M["wooddark"])
    for i, (x, y) in enumerate([(0.04, 1.02), (0.04, 2.96), (1.5, 2.96), (2.96, 2.96), (2.96, 0.04), (1.15, 1.02)]):
        box(coll, f"Baluster{i}", (x - 0.04, y - 0.04, deck_z), (x + 0.04, y + 0.04, deck_z + 0.42), M["wooddark"])
    # roof over the back of the deck: thatch on two tall posts
    for i, x in enumerate((0.15, 2.85)):
        cylinder(coll, f"RoofPost{i}", (x, 2.85), 0.06, deck_z, 1.95, M["wood"], 6)
    slant_roof(coll, "Roof", -0.1, 3.1, 1.7, 3.15, 1.75, 1.98, M["thatch"])
    # seats: three stumps upstairs, two logs in the shade below
    up = [(0.8, 2.45), (1.4, 2.55), (2.4, 2.45)]  # in the gaps of the front bench, so nobody stares at a back
    for i, p in enumerate(up):
        cylinder(coll, f"UpStool{i}", p, 0.13, deck_z, deck_z + 0.22, M["wooddark"], 8)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], deck_z + 0.22), (p[0], 0.0, deck_z))  # look out over the front
    # front bench along the rail: three more seats with the best view (capacity 12 = 10 seats + 2 walkers)
    box(coll, "FrontBench", (0.25, 1.2, deck_z + 0.16), (1.95, 1.42, deck_z + 0.22), M["woodlight"])
    for j, x in enumerate((0.35, 1.85)):
        box(coll, f"FrontBenchLeg{j}", (x - 0.04, 1.27, deck_z), (x + 0.04, 1.35, deck_z + 0.16), M["wooddark"])
    for j, x in enumerate((0.5, 1.1, 1.7)):
        slot(coll, f"#Slot#Seat_{5 + j}", (x, 1.31, deck_z + 0.22), (x, 0.0, deck_z))
    down = [(0.8, 1.9), (2.0, 1.9)]
    for i, p in enumerate(down):
        log_seat(coll, f"DownLog{i}", p, 0.6, 0.0, M["woodlight"])
        for j, dx in enumerate((-0.17, 0.17)):  # two beavers share each log
            slot(coll, f"#Slot#Seat_{3 + i if j == 0 else 8 + i}", (p[0] + dx, p[1], 0.28), (p[0] + dx, 1.0, 0.28))
    # two beavers walking up and down the stairs
    walk_slot(coll, "#Slot#Walk_0", (0.15, 0.55, 0.0), (2.55, 0.55, deck_z))
    walk_slot(coll, "#Slot#Walk_1", (0.15, 0.78, 0.0), (2.6, 0.78, deck_z))
    for i, (x, y) in enumerate(stilts[:4]):
        blob(coll, f"Ivy{i}", (x, y, 0.3), (0.15, 0.15, 0.3), M["leaf"], 100 + i)
    blob(coll, "RoofMoss", (0.7, 2.6, 1.95), (0.35, 0.25, 0.08), M["leaf"], 105)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def lookout_it(coll, f, full=True):
    M = mats(f)
    deck_z = 1.05
    cols = [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85), (2.85, 0.15)]
    for i, (x, y) in enumerate(cols if full else cols[:3]):
        box(coll, f"Column{i}", (x - 0.07, y - 0.07, 0), (x + 0.07, y + 0.07, deck_z if full else 0.7), M["paint"])
    if not full:
        return
    for i, y in enumerate((1.05, 2.85)):  # cross bracing between columns
        box(coll, f"Brace{i}", (0.15, y - 0.03, 0.45), (2.85, y + 0.03, 0.52), M["metal"])
    box(coll, "Deck", (0.0, 0.98, deck_z - 0.08), (3.0, 3.0, deck_z), M["metal"])
    box(coll, "Landing", (2.3, 0.0, deck_z - 0.08), (3.0, 1.0, deck_z), M["metal"])
    for k in range(6):
        y = 1.15 + k * 0.32
        box(coll, f"Rib{k}", (0.02, y - 0.02, deck_z), (2.98, y + 0.02, deck_z + 0.02), M["wood"])
    stairs(coll, "Step", 0.3, 2.3, 0.35, 0.95, deck_z, 7, M["metal"])
    box(coll, "StairRail", (0.3, 0.3, 0.55), (2.3, 0.34, 0.6), M["paint"])  # handrail (drawn flat; follows the steps in spirit)
    for i, (mn, mx) in enumerate([((0.0, 2.95), (3.0, 3.0)), ((0.0, 1.0), (0.05, 3.0)), ((2.95, 0.0), (3.0, 3.0))]):
        box(coll, f"Rail{i}", (mn[0], mn[1], deck_z + 0.38), (mx[0], mx[1], deck_z + 0.44), M["metal"])
    rivets(coll, "Rivet", [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85)], deck_z - 0.04, M["metal"])
    box(coll, "FrontRail", (0.0, 0.98, deck_z + 0.38), (2.3, 1.03, deck_z + 0.44), M["metal"])  # guards the front crates
    # signal mast with lamp and a flag plate on the back corner
    box(coll, "Mast", (2.78, 2.78, deck_z), (2.92, 2.92, 1.98), M["metal"])
    box(coll, "Lamp", (2.72, 2.72, 1.78), (2.98, 2.98, 1.92), M["cap"])
    box(coll, "Flag", (2.3, 2.83, 1.55), (2.78, 2.87, 1.85), M["paint"])
    up = [(0.8, 2.45), (1.4, 2.55), (2.3, 2.45)]
    for i, p in enumerate(up):
        box(coll, f"UpCrate{i}", (p[0] - 0.13, p[1] - 0.13, deck_z), (p[0] + 0.13, p[1] + 0.13, deck_z + 0.22), M["plank"])
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], deck_z + 0.22), (p[0], 0.0, deck_z))
    # front row of three crates along the rail (capacity 12 = 10 seats + 2 walkers)
    for j, x in enumerate((0.5, 1.1, 1.7)):
        box(coll, f"FrontCrate{j}", (x - 0.12, 1.19, deck_z), (x + 0.12, 1.43, deck_z + 0.22), M["plank"])
        slot(coll, f"#Slot#Seat_{5 + j}", (x, 1.31, deck_z + 0.22), (x, 0.0, deck_z))
    down = [(0.8, 1.9), (2.0, 1.9)]
    for i, p in enumerate(down):
        box(coll, f"Bench{i}", (p[0] - 0.3, p[1] - 0.12, 0.22), (p[0] + 0.3, p[1] + 0.12, 0.28), M["wood"])
        for j, dx in enumerate((-0.25, 0.25)):
            box(coll, f"BenchLeg{i}_{j}", (p[0] + dx - 0.03, p[1] - 0.03, 0), (p[0] + dx + 0.03, p[1] + 0.03, 0.22), M["metal"])
        for j, dx in enumerate((-0.17, 0.17)):  # two beavers per bench
            slot(coll, f"#Slot#Seat_{3 + i if j == 0 else 8 + i}", (p[0] + dx, p[1], 0.28), (p[0] + dx, 1.0, 0.28))
    walk_slot(coll, "#Slot#Walk_0", (0.15, 0.55, 0.0), (2.55, 0.55, deck_z))
    walk_slot(coll, "#Slot#Walk_1", (0.15, 0.78, 0.0), (2.6, 0.78, deck_z))
    leaf_cube(coll, "Planter", (0.2, 2.6, deck_z), (0.5, 2.9, deck_z + 0.3), M["leaf"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


# ================= Polish: bases and props (applied after the building function, full model only) =================
def plinth(coll, f, x0, y0, x1, y1, h=0.07):
    """Low base the stock buildings stand on: dark timber for Folktails, grey slab with dark skirting for Iron Teeth."""
    M = mats(f)
    if f == "Folktails":
        box(coll, "Base", (x0, y0, 0), (x1, y1, h), M["wooddark"])
    else:
        box(coll, "BaseSkirt", (x0, y0, 0), (x1, y1, h * 0.6), M["wood"])
        box(coll, "Base", (x0 + 0.04, y0 + 0.04, 0), (x1 - 0.04, y1 - 0.04, h), M["woodlight"])


def barrel(coll, name, p, M, z=0.0):
    cylinder(coll, name, p, 0.13, z, z + 0.34, M["wood"], 10)
    for k, zz in enumerate((0.07, 0.25)):
        cylinder(coll, f"{name}Band{k}", p, 0.137, z + zz, z + zz + 0.03, M["metal"], 10)


def crate(coll, name, p, M, z=0.0, s=0.24):
    box(coll, name, (p[0] - s / 2, p[1] - s / 2, z), (p[0] + s / 2, p[1] + s / 2, z + s), M["plank"])
    box(coll, name + "Lid", (p[0] - s / 2 - 0.01, p[1] - s / 2 - 0.01, z + s - 0.03),
        (p[0] + s / 2 + 0.01, p[1] + s / 2 + 0.01, z + s + 0.01), M["wood"])


def polish(name, coll, f):
    M = mats(f)
    ft = f == "Folktails"
    if name == "Pergola":
        plinth(coll, f, 0.02, 0.02, 1.98, 1.98)
        if ft:
            barrel(coll, "Barrel", (1.75, 1.6), M, 0.07)
        else:
            crate(coll, "Crate", (1.7, 1.65), M, 0.07)
    elif name == "Topiary":
        plinth(coll, f, 0.08, 0.08, 0.92, 0.92)
    elif name == "BerryStall":
        plinth(coll, f, 0.02, 1.0, 1.98, 1.98)
        if ft:
            barrel(coll, "Barrel", (0.2, 0.75), M)
    elif name == "Lookout":
        if ft:
            barrel(coll, "Barrel", (2.6, 2.6), M)
            crate(coll, "Crate", (0.35, 2.6), M)
            crate(coll, "Crate2", (0.6, 2.65), M, 0.0, 0.18)
            barrel(coll, "DeckBarrel", (2.7, 0.35), M, 1.05)
        else:
            crate(coll, "Crate", (0.35, 2.6), M)
            crate(coll, "DeckCrate", (2.7, 0.3), M, 1.05)
    elif name == "StoryCircle" and ft:
        barrel(coll, "Barrel", (2.75, 2.7), M)
    elif name == "MushroomRing" and ft:
        blob(coll, "Moss", (1.0, 1.0, 0.0), (0.5, 0.5, 0.04), M["leaf"], 90)


# ================= Supply stores: every building that consumes goods shows where each good is kept =================
# Rule: the model has one store per consumed good. The container is always drawn; the goods inside
# are split into 3 fill steps, one node per good and step ('#Supply{good}Fill{k}Misc'). DecorAndLeisureSupplyLevels
# (visuals mod) shows 1-3 steps from the real stock. Positions are tile coords (x, y, floor z) chosen clear of slots.
MEDICINE = {"Folktails": "Antidote", "IronTeeth": "Extract"}
SUPPLY_STORES = {
    "Bathhouse": [("Water", (2.0, 0.3, 0.1)), ("Log", (2.6, 0.3, 0.1))],
    "HotSpring": [("Water", (0.2, 0.22, 0.0))],
    "MudSpa": [("Dirt", (1.7, 0.2, 0.07)), ("Water", (0.15, 1.0, 0.07))],
    "MudRing": [("Dirt", (2.5, 0.45, 0.0))],
    "SaunaCabin": [("Log", (1.25, 0.25, 0.07))],
    "BonfireHall": [("Log", (2.55, 0.45, 0.05))],
    "MusicPavilion": {"IronTeeth": [("Water", (0.25, 0.25, 0.0))]},
    "AromaLounge": [("Extract", (0.45, 1.85, 0.1))],
    "TonicBar": [("Extract", (1.8, 0.5, 0.0))],
    "Hospital": [("Medicine", (0.95, 0.3, 0.1))],  # on the porch: the closed ward hides its inside
    "OpenWard": [("Medicine", (1.0, 2.72, 0.1))],
    "Gym": [("Extract", (1.1, 2.15, 0.09))],
    "BerryStall": [("Berries", (1.75, 0.8, 0.0))],
}


def supply_store(coll, good, p, M, ft, tag):
    """Draw the container for `good` at p=(x, y, z) and return the goods objects in 3 steps: [step1, step2, step3]."""
    x, y, z = p
    if good == "Log":  # rack: sill and two pairs of stakes, logs stacked between them
        box(coll, f"{tag}Sill", (x - 0.3, y - 0.15, z), (x + 0.3, y + 0.15, z + 0.04), M["wooddark"])
        for k, sx in enumerate((-0.27, 0.27)):
            for j, sy in enumerate((-0.12, 0.12)):
                box(coll, f"{tag}Stake{k}{j}", (x + sx - 0.025, y + sy - 0.025, z), (x + sx + 0.025, y + sy + 0.025, z + 0.38),
                    M["wooddark"] if ft else M["metal"])
        logs = [rod(coll, f"{tag}Log{i}", x - 0.24, x + 0.24, y + dy, z + dz, 0.065, M["wood"])
                for i, (dy, dz) in enumerate([(-0.065, 0.105), (0.065, 0.105), (0.0, 0.215)])]
        ends = [box(coll, f"{tag}LogEnd{i}", (x + 0.24, y + dy - 0.05, z + dz - 0.05), (x + 0.25, y + dy + 0.05, z + dz + 0.05),
                    M["cap"]) for i, (dy, dz) in enumerate([(-0.065, 0.105), (0.065, 0.105), (0.0, 0.215)])]
        return [[logs[i], ends[i]] for i in range(3)]
    if good == "Water":  # open barrel (Folktails) or riveted drum (Iron Teeth); the water is its top surface
        tube(coll, f"{tag}Barrel", (x, y), 0.15, 0.12, z, z + 0.34, M["wood"] if ft else M["paint"], 12)
        cylinder(coll, f"{tag}Floor", (x, y), 0.125, z, z + 0.04, M["wood"] if ft else M["paint"], 12)
        for k, zz in enumerate((0.06, 0.26)):
            cylinder(coll, f"{tag}Band{k}", (x, y), 0.157, z + zz, z + zz + 0.03, M["metal"], 12)
        tube(coll, f"{tag}Rim", (x, y), 0.16, 0.12, z + 0.34, z + 0.37, M["wooddark"] if ft else M["metal"], 12)
        return [[cylinder(coll, f"{tag}Water{k}", (x, y), 0.118, z + h, z + h + 0.02, M["water"], 12)]
                for k, h in enumerate((0.10, 0.20, 0.31))]
    if good == "Dirt":  # low plank bin with a mound of dirt
        box(coll, f"{tag}Bin", (x - 0.2, y - 0.15, z), (x + 0.2, y + 0.15, z + 0.14), M["plank"] if ft else M["metal"])
        return [[blob(coll, f"{tag}Dirt{k}", (x, y, z + 0.14), (0.17 * s, 0.12 * s, 0.09 * s), M["dirt"], 900 + int(x * 10 + y) + k)]
                for k, s in enumerate((0.55, 0.78, 1.0))]
    if good in ("Extract", "Antidote"):  # open crate of jars: amber extract, green antidote
        box(coll, f"{tag}Crate", (x - 0.13, y - 0.13, z), (x + 0.13, y + 0.13, z + 0.12), M["plank"] if ft else M["paint"])
        col = M["cap"] if good == "Extract" else M["leaf"]
        jars = [cylinder(coll, f"{tag}Jar{i}", (x + dx, y + dy), 0.045, z + 0.04, z + 0.24, col, 8)
                for i, (dx, dy) in enumerate([(-0.06, -0.06), (0.06, -0.06), (-0.06, 0.06), (0.06, 0.06)])]
        return [[jars[0]], [jars[1]], [jars[2], jars[3]]]
    if good == "Berries":  # woven basket heaped with berries
        cone(coll, f"{tag}Basket", (x, y), 0.11, 0.15, z, z + 0.18, M["thatch"], 10)
        return [[blob(coll, f"{tag}Berries{k}", (x, y, z + 0.18), (0.13 * s, 0.13 * s, 0.06 * s), M["cap"], 910 + k)]
                for k, s in enumerate((0.55, 0.78, 1.0))]
    raise ValueError(f"no supply store for {good}")


def add_supply_stores(name, coll, f):
    spots = SUPPLY_STORES.get(name)
    if isinstance(spots, dict):
        spots = spots.get(f)
    if not spots:
        return
    M, groups = mats(f), {}  # good -> (position of its first store, [step1 parts, step2 parts, step3 parts])
    for i, (good, p) in enumerate(spots):
        good = MEDICINE[f] if good == "Medicine" else good
        steps = supply_store(coll, good, p, M, f == "Folktails", f"Supply{i}")
        if good not in groups:
            groups[good] = (p, [[], [], []])
        for k in range(3):
            groups[good][1][k] += steps[k]  # two stores of one good in one building: merge their steps
    for good, (p, parts) in groups.items():
        for k in range(3):
            node(coll, f"#Supply{good}Fill{k + 1}Misc", parts[k], p)


# Roof parts move into one '#RoofMisc' node; the blueprint's UncoveredModelSwitcherSpec hides it while the player views
# this building's floors (stock Tunnel mechanism). Value: lowest height (tiles) of a roof part. Keep in step with build_blueprints ROOF_SPLIT.
ROOF_SPLIT = {"Bathhouse": 1.74, "MudSpa": 1.25, "SaunaCabin": 1.05, "BonfireHall": 1.5, "MusicPavilion": 1.38,
              "AromaLounge": 1.15, "TonicBar": 1.3, "Hospital": 1.4, "BerryStall": 1.2, "Lookout": 1.7}


def split_roof(name, coll, f):
    z = ROOF_SPLIT.get(name)
    if z is None or (name == "Lookout" and f != "Folktails"):  # the Iron Teeth lookout is an open platform: no roof
        return
    parts = [o for o in coll.objects if o.type == "MESH" and not o.name.startswith("#")
             and min((o.matrix_world @ Vector(c)).z for c in o.bound_box) >= z - 1e-4]
    print("ROOF", name, f, sorted(o.name for o in parts))
    assert parts, f"no roof parts above {z} in {name}"
    node(coll, "#RoofMisc", parts, (0.0, 0.0, 0.0))


def _box_into(bm, c, hp, hq, ht):
    """Append an axis-aligned box to bm; c and half sizes in wall-local coords (p, q, t), see _wall_map."""
    vs = [bm.verts.new((c[0] + sx * hp, c[1] + sy * hq, c[2] + sz * ht)) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    for fc in [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]:
        bm.faces.new([vs[i] for i in fc])


def _wall_map(bm, center, n, ang=0.0):
    """Wall-local (p, q, t) -> tile coords: p along the in-plane horizontal axis, q up, t along the wall normal n
    (0 = x, 1 = y). ang turns (p, q) about the normal. Tile coords in, add_obj converts to Blender."""
    c, s = math.cos(ang), math.sin(ang)
    for v in bm.verts:
        p, q, t = v.co
        p, q = c * p - s * q, s * p + c * q
        vec = [0.0, 0.0, 0.0]
        vec[1 - n], vec[2], vec[n] = p, q, t
        v.co = Vector((center[0] + vec[0], center[1] + vec[1], center[2] + vec[2]))


def disc_on_wall(coll, name, center, n, r_out, r_in, depth, mat, segs=16):
    """Round disc facing the wall normal n (r_in = 0) or a ring r_in..r_out, thickness depth, centered at center (tile)."""
    bm = bmesh.new()
    if r_in <= 0:
        bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r_out, radius2=r_out, depth=depth)
    else:
        rings = []
        for r, t in ((r_out, -depth / 2), (r_out, depth / 2), (r_in, depth / 2), (r_in, -depth / 2)):
            rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), t))
                          for i in range(segs)])
        for j in range(4):  # same closed ring shell as tube()
            a, b = rings[j], rings[(j + 1) % 4]
            for i in range(segs):
                bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i]))
    _wall_map(bm, center, n)
    return add_obj(coll, name, bm, mat)


def stock_windows(name, coll, f):
    """Swap every flat glass pane for a base-game style window: Folktails round porthole with a cross bar in a dark
    wood ring, Iron Teeth small tilted square pane in a metal frame (stock Lodge / Rowhouse, checked 2026-12-27)."""
    M = mats(f)
    ft = f == "Folktails"
    glass = M["glass"]
    objs = [o for o in coll.objects if o.type == "MESH"]
    bb = {}
    for o in objs:  # tile coords: x_t = -X, y_t = -Y, z_t = Z
        pts = [(-w.x, -w.y, w.z) for w in (o.matrix_world @ Vector(c) for c in o.bound_box)]
        bb[o.name] = ([min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)])
    fc = [sum((bb[o.name][0][i] + bb[o.name][1][i]) / 2 for o in objs) / len(objs) for i in range(3)]
    cands = []
    for o in objs:
        if o.name.startswith("#") or [m.name for m in o.data.materials] != [glass.name]:
            continue
        lo, hi = bb[o.name]
        ext = [hi[i] - lo[i] for i in range(3)]
        thin = [i for i in range(3) if ext[i] <= 0.06]
        if len(thin) != 1 or any(ext[i] < 0.18 for i in range(3) if i != thin[0]):
            continue
        cands.append((o, thin[0], lo, hi))
    count_replaced = count_skipped = 0
    glass_objs = []
    for i, (o, n, lo, hi) in enumerate(cands):
        if n == 2:  # skylight (horizontal pane): stays
            count_skipped += 1
            continue
        c = [(lo[k] + hi[k]) / 2 for k in range(3)]
        w, h = hi[1 - n] - lo[1 - n], hi[2] - lo[2]
        out = 1 if c[n] > fc[n] else -1  # which side of the footprint the pane faces
        bpy.data.objects.remove(o, do_unlink=True)
        count_replaced += 1
        k = max(1, round(w / (h * 1.1)))
        cw = w / k
        for j in range(k):
            cc = list(c)
            cc[1 - n] = lo[1 - n] + (j + 0.5) * cw
            if ft:
                d = min(max(0.85 * min(cw, h), 0.18), 0.42)
                pc = list(cc)
                pc[n] += 0.01 * out
                glass_objs.append(disc_on_wall(coll, f"WinGlass{i}_{j}", pc, n, d * 0.38, 0, 0.02, glass))
                disc_on_wall(coll, f"WinFrame{i}_{j}", pc, n, d * 0.5, d * 0.38, 0.08, M["wooddark"])
                bm = bmesh.new()  # vertical and horizontal cross bars, 0.025 x 0.03, 0.012 proud of the glass
                _box_into(bm, (0, 0, 0.017 * out), 0.0125, d * 0.38, 0.015)
                _wall_map(bm, cc, n)
                add_obj(coll, f"WinBarV{i}_{j}", bm, M["wooddark"])
                bm = bmesh.new()
                _box_into(bm, (0, 0, 0.017 * out), d * 0.38, 0.0125, 0.015)
                _wall_map(bm, cc, n)
                add_obj(coll, f"WinBarH{i}_{j}", bm, M["wooddark"])
            else:
                s = min(max(0.7 * min(cw, h), 0.18), 0.36)
                ang = math.radians(15)
                tc = 0.01 * out
                bm = bmesh.new()
                _box_into(bm, (0, 0, tc), s * 0.36, s * 0.36, 0.01)
                _wall_map(bm, cc, n, ang)
                glass_objs.append(add_obj(coll, f"WinGlass{i}_{j}", bm, glass))
                bw = s * 0.14
                bm = bmesh.new()  # square frame: 4 bars around outer side s
                _box_into(bm, (0, s / 2 - bw / 2, tc), s / 2, bw / 2, 0.035)
                _box_into(bm, (0, -(s / 2 - bw / 2), tc), s / 2, bw / 2, 0.035)
                _box_into(bm, (s / 2 - bw / 2, 0, tc), bw / 2, s / 2 - bw, 0.035)
                _box_into(bm, (-(s / 2 - bw / 2), 0, tc), bw / 2, s / 2 - bw, 0.035)
                _wall_map(bm, cc, n, ang)
                add_obj(coll, f"WinFrame{i}_{j}", bm, M["metal"])
    for g in glass_objs:  # self-check: new glass must carry the WindowsAtlas material (lit-glass UVs)
        assert g.data.materials[0].name.startswith("WindowsAtlas"), g.name
    print("WINDOWS", name, f, count_replaced, count_skipped)


# ================= Batch 4: vines, path lamp, banner pole, swings, pillar, bench row, rooftop pieces, dam pieces =================
def vine(coll, f, full=True):
    """Climbing vine on a trellis along the back edge; tiny footprint, Shrub aura."""
    M = mats(f)
    box(coll, "Trough", (0.1, 0.72, 0), (0.9, 0.95, 0.18), M["plank"])
    if f == "Folktails":
        for i, x in enumerate((0.14, 0.86)):
            box(coll, f"Post{i}", (x - 0.04, 0.8, 0), (x + 0.04, 0.88, 0.95 if full else 0.5), M["wood"])
        if not full:
            return
        for k in range(4):  # lattice
            z = 0.3 + k * 0.2
            box(coll, f"Lath{k}", (0.1, 0.82, z), (0.9, 0.86, z + 0.03), M["woodlight"])
        for k, x in enumerate((0.3, 0.5, 0.7)):
            box(coll, f"Upright{k}", (x - 0.015, 0.82, 0.18), (x + 0.015, 0.86, 0.95), M["woodlight"])
        for k, x in enumerate((0.3, 0.5, 0.7)):  # stems from the trough up the lattice
            cylinder(coll, f"Stem{k}", (x, 0.79), 0.015, 0.16, 0.85, M["wooddark"], 4)
        for k, (x, z, r) in enumerate([(0.25, 0.3, 0.17), (0.5, 0.32, 0.19), (0.75, 0.3, 0.17), (0.35, 0.55, 0.18),
                                       (0.63, 0.58, 0.19), (0.45, 0.8, 0.16), (0.75, 0.82, 0.13), (0.2, 0.75, 0.12)]):
            blob(coll, f"Ivy{k}", (x, 0.78, z), (r, 0.08, r * 0.9), M["leaf"], 300 + k)  # overlapping: one green mass
        blob(coll, "Soil", (0.5, 0.83, 0.16), (0.36, 0.08, 0.04), M["dirt"], 310)
    else:
        for i, x in enumerate((0.14, 0.86)):
            box(coll, f"Post{i}", (x - 0.07, 0.78, 0), (x + 0.07, 0.92, 1.0 if full else 0.5), M["metal"])
        if not full:
            return
        box(coll, "TopBar", (0.07, 0.8, 0.92), (0.93, 0.9, 1.0), M["metal"])
        for k, x in enumerate((0.3, 0.5, 0.7)):  # chains with moss clumps
            for j in range(4):
                z = 0.3 + j * 0.15
                box(coll, f"Link{k}_{j}", (x - 0.015, 0.83, z - 0.04), (x + 0.015, 0.87, z + 0.15), M["paint"])  # nothing floats
            leaf_cube(coll, f"Moss{k}", (x - 0.08, 0.78, 0.45 + k * 0.1), (x + 0.08, 0.92, 0.62 + k * 0.1), M["leaf"])
        leaf_cube(coll, "Bed", (0.14, 0.75, 0.18), (0.86, 0.92, 0.26), M["leaf"])


def path_lamp(coll, f, full=True):
    """Lamp post on the back-left corner with an arm over the path, so beavers walk underneath."""
    M = mats(f)
    ft = f == "Folktails"
    w = 0.06 if ft else 0.08
    box(coll, "Post", (0.06 - w / 2 + 0.03, 0.9 - w / 2, 0), (0.06 + w / 2 + 0.03, 0.9 + w / 2, 1.75 if full else 0.8),
        M["wood"] if ft else M["metal"])
    if not full:
        return
    box(coll, "Foot", (0.0, 0.82, 0), (0.18, 0.98, 0.1), M["woodlight"] if ft else M["paint"])
    box(coll, "Arm", (0.06, 0.87, 1.65), (0.55, 0.93, 1.71), M["wooddark"] if ft else M["metal"])
    box(coll, "Hanger", (0.49, 0.89, 1.5), (0.51, 0.91, 1.65), M["metal"])
    if ft:
        box(coll, "LampCap", (0.4, 0.8, 1.42), (0.6, 1.0, 1.5), M["wooddark"])
        box(coll, "LampGlow", (0.43, 0.83, 1.22), (0.57, 0.97, 1.42), M["glass"])
        box(coll, "LampFloor", (0.41, 0.81, 1.18), (0.59, 0.99, 1.22), M["wooddark"])
        blob(coll, "Ivy", (0.09, 0.9, 0.5), (0.08, 0.08, 0.35), M["leaf"], 320)
    else:
        box(coll, "LampHood", (0.38, 0.78, 1.42), (0.62, 1.02, 1.5), M["paint"])
        box(coll, "LampGlow", (0.43, 0.83, 1.22), (0.57, 0.97, 1.42), M["glass"])
        rivets(coll, "Rivet", [(0.04, 0.84), (0.16, 0.84), (0.04, 0.96), (0.16, 0.96)], 0.1, M["metal"])


def banner_pole(coll, f, full=True):
    """Pole with a banner that turns to face the wind (Tower) and a spinning finial (rotor)."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Base", (0.25, 0.25, 0), (0.75, 0.75, 0.1), M["woodlight"] if ft else M["metal"])
    if ft:
        cylinder(coll, "Pole", (0.5, 0.5), 0.05, 0.1, 1.7 if full else 0.9, M["wood"], 6)
    else:
        box(coll, "Pole", (0.43, 0.43, 0.1), (0.57, 0.57, 1.7 if full else 0.9), M["paint"])
    if not full:
        return
    top = 1.62
    cloth = M["plaster"] if ft else M["paint"]
    tower_parts = [box(coll, "Bar", (0.48, 0.5, top - 0.03), (0.52, 1.1, top + 0.03), M["wooddark"] if ft else M["metal"]),
                   box(coll, "Cloth", (0.49, 0.55, top - 0.55), (0.51, 1.05, top - 0.03), cloth),
                   box(coll, "Stripe", (0.485, 0.55, top - 0.35), (0.515, 1.05, top - 0.25), M["cap"])]
    if ft:
        tower_parts.append(box(coll, "Tail", (0.49, 0.8, top - 0.7), (0.51, 1.05, top - 0.55), cloth))
    tower = node(coll, "#BannerTowerMisc", tower_parts, (0.5, 0.5, top))
    rotor_parts = [cylinder(coll, "Finial", (0.5, 0.5), 0.025, top + 0.05, top + 0.2, M["metal"], 6)]
    for k in range(4):
        a = k * math.pi / 2
        ex, ey = 0.5 + math.cos(a) * 0.09, 0.5 + math.sin(a) * 0.09
        rotor_parts.append(box(coll, f"Vane{k}", (min(0.5, ex) - 0.01, min(0.5, ey) - 0.01, top + 0.14),
                               (max(0.5, ex) + 0.01, max(0.5, ey) + 0.01, top + 0.17), M["cap"]))
    rotor = node(coll, "#BannerRotorMisc", rotor_parts, (0.5, 0.5, top + 0.15))
    parent_keep(rotor, tower)


def swings(coll, f, full=True):
    """Swing set (2x2): three swings hanging from a top beam; beavers use the Swinging animation (stock Hammock)."""
    M = mats(f)
    ft = f == "Folktails"
    top = 1.25
    legs = [(0.12, 1.0), (1.88, 1.0)]
    for i, (x, y) in enumerate(legs):
        for j, dy in enumerate((-0.35, 0.35)):  # A-frame legs leaning in to carry the top beam (it floated before)
            h = top + 0.06 if full else 0.6
            yt = y + dy * (1 - h / (top + 0.06))  # meets the beam's middle at the top
            w = 0.06 if j == 0 else 0.054  # slightly thinner partner: the pair shares no side face
            bm = bmesh.new()
            vs = [bm.verts.new(p) for p in ((x - w, y + dy - 0.06, 0), (x + w, y + dy - 0.06, 0), (x + w, y + dy + 0.06, 0),
                                            (x - w, y + dy + 0.06, 0), (x - w, yt - 0.06, h), (x + w, yt - 0.06, h),
                                            (x + w, yt + 0.06, h), (x - w, yt + 0.06, h))]
            for fc in [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]:
                bm.faces.new([vs[n] for n in fc])
            add_obj(coll, f"Leg{i}_{j}", bm, M["wood"] if ft else M["metal"])
    if not full:
        return
    box(coll, "TopBeam", (0.02, 0.92, top - 0.05), (1.98, 1.08, top + 0.07), M["wooddark"] if ft else M["paint"])
    for i, (x, y) in enumerate(legs):
        box(coll, f"Brace{i}", (x - 0.04, y - 0.26, 0.5), (x + 0.04, y + 0.26, 0.57), M["woodlight"] if ft else M["metal"])
    for k, x in enumerate((0.5, 1.0, 1.5)):
        for j, dx in enumerate((-0.12, 0.12)):
            cylinder(coll, f"Rope{k}_{j}", (x + dx, 1.0), 0.012, 0.4, top - 0.05, M["thatch"] if ft else M["metal"], 5)
        box(coll, f"Seat{k}", (x - 0.16, 0.92, 0.36), (x + 0.16, 1.08, 0.41), M["plank"])
        slot(coll, f"#Slot#Spot_{k}", (x, 1.0, 0.41), (x, 0.0, 0.41))
    if ft:
        blob(coll, "Bush", (1.85, 0.3, 0), (0.13, 0.12, 0.3), M["leaf"], 330)  # inside the footprint  # clear of the swings
    else:
        crate(coll, "Crate", (1.8, 1.75), M)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def street_pillar(coll, f, full=True):
    """Tall pillar on the back-left corner, path stays free (frames streets)."""
    M = mats(f)
    ft = f == "Folktails"
    x0, y0, s = 0.0, 0.78, 0.22
    box(coll, "Plinth", (x0, y0 - 0.02, 0), (x0 + s + 0.02, y0 + s, 0.15), M["wooddark"] if ft else M["metal"])
    box(coll, "Shaft", (x0 + 0.03, y0 + 0.01, 0.15), (x0 + s - 0.01, y0 + s - 0.03, 1.6 if full else 0.7),
        M["wood"] if ft else M["plaster"])
    if not full:
        return
    box(coll, "Capital", (x0, y0 - 0.02, 1.6), (x0 + s + 0.02, y0 + s, 1.72), M["wooddark"] if ft else M["metal"])
    if ft:
        for k in range(3):
            box(coll, f"Carve{k}", (x0 + 0.02, y0, 0.45 + k * 0.35), (x0 + s, y0 + s - 0.02, 0.5 + k * 0.35), M["woodlight"])
        blob(coll, "Crown", (x0 + 0.11, y0 + 0.1, 1.74), (0.14, 0.14, 0.12), M["leaf"], 340)
    else:
        for k in range(3):
            box(coll, f"Band{k}", (x0 + 0.01, y0 - 0.01, 0.45 + k * 0.35), (x0 + s + 0.01, y0 + s - 0.01, 0.5 + k * 0.35), M["paint"])
        box(coll, "Lamp", (x0 + 0.05, y0 + 0.03, 1.72), (x0 + s - 0.03, y0 + s - 0.05, 1.86), M["cap"])


def bench_row(coll, f, full=True):
    """Long bench along a path (2x1): four seats, rest place like the stock Bench."""
    M = mats(f)
    ft = f == "Folktails"
    for i, x in enumerate((0.15, 1.0, 1.85)):
        box(coll, f"Leg{i}", (x - 0.06, 0.45, 0), (x + 0.06, 0.8, 0.3), M["wood"] if ft else M["metal"])
    if not full:
        return
    box(coll, "Seat", (0.05, 0.4, 0.3), (1.95, 0.85, 0.36), M["plank"])
    box(coll, "Back", (0.05, 0.8, 0.36), (1.95, 0.88, 0.72), M["plank"] if ft else M["metal"])
    box(coll, "BackRail", (0.03, 0.78, 0.7), (1.97, 0.9, 0.76), M["wooddark"] if ft else M["paint"])
    if ft:
        blob(coll, "BushL", (0.05, 0.95, 0), (0.15, 0.1, 0.35), M["leaf"], 350)
        barrel(coll, "Barrel", (1.9, 0.95), M)
    else:
        rivets(coll, "Rivet", [(0.15, 0.6), (1.0, 0.6), (1.85, 0.6)], 0.36, M["metal"])
    for k, x in enumerate((0.3, 0.77, 1.23, 1.7)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.6, 0.36), (x, 0.0, 0.36))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def window_planter(coll, f, full=True):
    """Rooftop flower box for house tops."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Box", (0.1, 0.3, 0), (0.9, 0.7, 0.25), M["plank"] if ft else M["metal"])
    if not full:
        return
    box(coll, "Rim", (0.08, 0.28, 0.22), (0.92, 0.72, 0.28), M["wooddark"] if ft else M["paint"])
    box(coll, "Soil", (0.14, 0.34, 0.15), (0.86, 0.66, 0.24), M["dirt"])
    if ft:
        for k, x in enumerate((0.25, 0.5, 0.75)):
            blob(coll, f"Flowers{k}", (x, 0.5, 0.25), (0.14, 0.14, 0.14 + 0.03 * k), M["leaf"], 360 + k)
            blob(coll, f"Bloom{k}", (x + 0.03, 0.45, 0.36 + 0.03 * k), (0.05, 0.05, 0.04), M["cap"], 365 + k)
    else:
        for k, x in enumerate((0.25, 0.5, 0.75)):
            leaf_cube(coll, f"Sprout{k}", (x - 0.1, 0.38, 0.24), (x + 0.1, 0.62, 0.36 + 0.04 * k), M["leaf"])


def chimney(coll, f, full=True):
    """Rooftop chimney stack."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        box(coll, "Stack", (0.3, 0.3, 0), (0.7, 0.7, 0.8 if full else 0.4), M["plaster"])
        if not full:
            return
        box(coll, "Band", (0.27, 0.27, 0.55), (0.73, 0.73, 0.62), M["wooddark"])
        box(coll, "Crown", (0.25, 0.25, 0.8), (0.75, 0.75, 0.9), M["wooddark"])
        for k, (x, y) in enumerate([(0.4, 0.4), (0.6, 0.55)]):
            cylinder(coll, f"Pot{k}", (x, y), 0.07, 0.9, 1.05, M["cap"], 8)
        blob(coll, "Moss", (0.35, 0.3, 0.4), (0.08, 0.05, 0.15), M["leaf"], 370)
    else:
        box(coll, "Stack", (0.32, 0.32, 0), (0.68, 0.68, 0.5 if full else 0.3), M["metal"])
        if not full:
            return
        cylinder(coll, "Pipe", (0.5, 0.5), 0.12, 0.5, 1.1, M["paint"], 10)
        cylinder(coll, "PipeRing", (0.5, 0.5), 0.14, 0.85, 0.9, M["metal"], 10)
        box(coll, "Hat", (0.34, 0.34, 1.15), (0.66, 0.66, 1.2), M["metal"])
        for k, (x, y) in enumerate([(0.38, 0.38), (0.62, 0.62)]):
            box(coll, f"HatLeg{k}", (x - 0.015, y - 0.015, 1.1), (x + 0.015, y + 0.015, 1.15), M["metal"])
        rivets(coll, "Rivet", [(0.34, 0.34), (0.66, 0.34), (0.34, 0.66), (0.66, 0.66)], 0.5, M["metal"])


def carved_dam(coll, f, full=True):
    """Working dam (0.65 high like the stock Dam) with a decorated face."""
    M = mats(f)
    ft = f == "Folktails"
    h = 0.65
    if ft:
        box(coll, "Core", (0.0, 0.05, 0), (1.0, 0.95, h if full else 0.3), M["wood"])
        if not full:
            return
        for k in range(3):  # log courses on both faces
            z = 0.05 + k * 0.2
            for j, y in enumerate((0.05, 0.95)):
                rod(coll, f"Log{k}_{j}", 0.0, 1.0, y, z + 0.08, 0.08, M["woodlight"] if k % 2 else M["wood"])
        box(coll, "Cap", (-0.01, 0.0, h - 0.02), (1.01, 1.0, h + 0.05), M["wooddark"])
        box(coll, "Carving", (0.38, -0.02, 0.2), (0.62, 0.02, 0.5), M["cap"])
        blob(coll, "Moss", (0.2, 0.02, 0.1), (0.12, 0.04, 0.08), M["leaf"], 380)
    else:
        box(coll, "Core", (0.0, 0.05, 0), (1.0, 0.95, h if full else 0.3), M["plaster"])
        if not full:
            return
        for j, y in enumerate((0.03, 0.97)):
            box(coll, f"Rib{j}", (0.0, y - 0.03, 0.0), (1.0, y + 0.03, 0.1), M["metal"])
            for k, x in enumerate((0.1, 0.9)):
                box(coll, f"Pier{j}_{k}", (x - 0.07, y - 0.04, 0), (x + 0.07, y + 0.04, h), M["metal"])
        box(coll, "Cap", (-0.01, 0.0, h - 0.02), (1.01, 1.0, h + 0.05), M["metal"])
        box(coll, "Stripe", (0.2, -0.02, 0.35), (0.8, 0.02, 0.45), M["paint"])
        rivets(coll, "Rivet", [(0.3, 0.0), (0.5, 0.0), (0.7, 0.0)], h, M["metal"])


def dam_wall(coll, f, full=True):
    """Full-height wall (1.0 like the stock Levee) with a walkway rail look."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Core", (0.0, 0.03, 0), (1.0, 0.97, 0.95 if full else 0.4), M["wood"] if ft else M["plaster"])
    if not full:
        return
    if ft:
        for k in range(4):
            z = 0.12 + k * 0.23
            for j, y in enumerate((0.03, 0.97)):
                rod(coll, f"Log{k}_{j}", 0.004, 0.996, y, z, 0.09, M["woodlight"] if (k + j) % 2 else M["wood"])  # log ends off the core end faces (0.37.0)
        box(coll, "Walk", (0.0, 0.0, 0.92), (1.0, 1.0, 1.0), M["plank"])
        for k, x in enumerate((0.1, 0.9)):
            box(coll, f"Stake{k}", (x - 0.05, -0.03, 0), (x + 0.05, 0.07, 1.08), M["wooddark"])
        blob(coll, "Moss", (0.6, 0.0, 0.08), (0.15, 0.05, 0.1), M["leaf"], 390)
    else:
        for j, y in enumerate((0.02, 0.98)):
            for k, z in enumerate((0.2, 0.55)):
                box(coll, f"Band{j}_{k}", (0.14 if j == 0 else 0.0, y - 0.03, z), (0.86 if j == 0 else 1.0, y + 0.03, z + 0.08), M["metal"])  # front bands run between the piers (0.37.0)
        box(coll, "Walk", (0.0, 0.0, 0.92), (1.0, 1.0, 1.0), M["metal"])
        for k, x in enumerate((0.07, 0.93)):
            box(coll, f"Pier{k}", (x - 0.07, -0.03, 0), (x + 0.07, 0.07, 1.0), M["paint"])
        rivets(coll, "Rivet", [(0.25, 0.02), (0.5, 0.02), (0.75, 0.02)], 0.95, M["metal"])


# ================= Batch 5: more dams, lanterns, a lit arch, benches =================
def lamp_head(coll, name, x, y, z, M, ft, hang=True):
    """Lantern head with a glowing body (cap material) centred at (x, y), bottom at z."""
    if ft:
        box(coll, name + "Floor", (x - 0.09, y - 0.09, z), (x + 0.09, y + 0.09, z + 0.04), M["wooddark"])
        box(coll, name + "Glow", (x - 0.07, y - 0.07, z + 0.04), (x + 0.07, y + 0.07, z + 0.22), M["glass"])
        box(coll, name + "Cap", (x - 0.1, y - 0.1, z + 0.22), (x + 0.1, y + 0.1, z + 0.29), M["wooddark"])
    else:
        box(coll, name + "Glow", (x - 0.07, y - 0.07, z), (x + 0.07, y + 0.07, z + 0.2), M["glass"])
        box(coll, name + "Hood", (x - 0.11, y - 0.11, z + 0.2), (x + 0.11, y + 0.11, z + 0.27), M["paint"])
        box(coll, name + "Cage", (x - 0.08, y - 0.08, z - 0.03), (x + 0.08, y + 0.08, z), M["metal"])


def stone_lantern(coll, f, full=True):
    """Low garden lantern on a stone-like plinth."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Plinth", (0.3, 0.3, 0), (0.7, 0.7, 0.12), M["plaster"] if ft else M["metal"])
    box(coll, "Column", (0.42, 0.42, 0.12), (0.58, 0.58, 0.55 if full else 0.3), M["plaster"] if ft else M["woodlight"])
    if not full:
        return
    lamp_head(coll, "Head", 0.5, 0.5, 0.55, M, ft)
    if ft:
        blob(coll, "Moss", (0.35, 0.4, 0.1), (0.1, 0.1, 0.08), M["leaf"], 400)
        cone(coll, "Roof", (0.5, 0.5), 0.17, 0.02, 0.84, 0.98, M["thatch"], 8)


def twin_lamp(coll, f, full=True):
    """Tall post with two lanterns on a crossbar."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        cylinder(coll, "Post", (0.5, 0.5), 0.06, 0, 1.6 if full else 0.8, M["wood"], 8)
    else:
        box(coll, "Post", (0.43, 0.43, 0), (0.57, 0.57, 1.6 if full else 0.8), M["metal"])
    if not full:
        return
    box(coll, "Foot", (0.35, 0.35, 0), (0.65, 0.65, 0.1), M["wooddark"] if ft else M["paint"])
    box(coll, "Cross", (0.12, 0.46, 1.5), (0.88, 0.54, 1.56), M["wooddark"] if ft else M["metal"])
    for k, x in enumerate((0.2, 0.8)):
        box(coll, f"Hook{k}", (x - 0.01, 0.49, 1.36), (x + 0.01, 0.51, 1.5), M["metal"])
        lamp_head(coll, f"Lamp{k}", x, 0.5, 1.07, M, ft)


def roof_lantern(coll, f, full=True):
    """Lantern for the top of houses and other buildings."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Base", (0.35, 0.35, 0), (0.65, 0.65, 0.08), M["wooddark"] if ft else M["metal"])
    box(coll, "Stem", (0.46, 0.46, 0.08), (0.54, 0.54, 0.5 if full else 0.25), M["wood"] if ft else M["paint"])
    if not full:
        return
    lamp_head(coll, "Head", 0.5, 0.5, 0.5, M, ft)


def string_lights(coll, f, full=True):
    """Two corner posts with a string of small lamps between them; the path stays free."""
    M = mats(f)
    ft = f == "Folktails"
    for k, x in enumerate((0.06, 0.94)):
        if ft:
            cylinder(coll, f"Post{k}", (x, 0.92), 0.05, 0, 1.55 if full else 0.7, M["wood"], 6)
        else:
            box(coll, f"Post{k}", (x - 0.06, 0.86, 0), (x + 0.06, 0.98, 1.55 if full else 0.7), M["metal"])
    if not full:
        return
    n = 7
    for i in range(n):  # sagging string, built as short segments
        t0, t1 = i / n, (i + 1) / n
        x0, x1 = 0.06 + 0.88 * t0, 0.06 + 0.88 * t1
        z0 = 1.5 - 0.25 * math.sin(math.pi * t0)
        z1 = 1.5 - 0.25 * math.sin(math.pi * t1)
        box(coll, f"Wire{i}", (x0, 0.915, min(z0, z1) - 0.008), (x1, 0.925, max(z0, z1) + 0.008), M["wooddark"])
        if 0 < i:
            cylinder(coll, f"Bulb{i}", (x0, 0.92), 0.035, z0 - 0.09, z0 - 0.01, M["glass"], 6)


def lantern_arch(coll, f, full=True):
    """Arch over a path with a lantern hanging in the middle and two on the posts."""
    M = mats(f)
    ft = f == "Folktails"
    for k, x in enumerate((0.07, 0.93)):
        box(coll, f"Post{k}", (x - 0.07, 0.43, 0), (x + 0.07, 0.57, 1.7 if full else 0.8), M["wood"] if ft else M["metal"])
    if not full:
        return
    box(coll, "Lintel", (-0.02, 0.4, 1.7), (1.02, 0.6, 1.84), M["wooddark"] if ft else M["paint"])
    if ft:
        slant_roof(coll, "Cap", -0.05, 1.05, 0.3, 0.5, 1.84, 1.98, M["thatch"])
        slant_roof(coll, "CapB", -0.05, 1.05, 0.7, 0.5, 1.84, 1.98, M["thatch"])
        for k, x in enumerate((0.07, 0.93)):
            blob(coll, f"Ivy{k}", (x, 0.5, 0.6 + 0.3 * k), (0.1, 0.1, 0.35), M["leaf"], 410 + k)
    else:
        rivets(coll, "Rivet", [(0.07, 0.43), (0.93, 0.43)], 1.7, M["metal"])
        box(coll, "Sign", (0.3, 0.38, 1.84), (0.7, 0.42, 2.0), M["plaster"])
    box(coll, "Chain", (0.49, 0.49, 1.45), (0.51, 0.51, 1.7), M["metal"])
    lamp_head(coll, "Mid", 0.5, 0.5, 1.16, M, ft)
    for k, x in enumerate((0.07, 0.93)):
        lamp_head(coll, f"Side{k}", x, 0.3, 1.3, M, ft)


def dam_planter(coll, f, full=True):
    """Dam (0.65) with a flower bed on top."""
    M = mats(f)
    ft = f == "Folktails"
    h = 0.65
    box(coll, "Core", (0.0, 0.05, 0), (1.0, 0.95, h if full else 0.3), M["plank"] if ft else M["metal"])
    if not full:
        return
    for j, y in enumerate((0.03, 0.97)):
        box(coll, f"Lip{j}", (0.0, y - 0.03, h - 0.05), (1.0, y + 0.03, h + 0.12), M["wooddark"] if ft else M["paint"])
    box(coll, "Soil", (0.03, 0.08, h - 0.02), (0.97, 0.92, h + 0.08), M["dirt"])
    if ft:
        for k, x in enumerate((0.2, 0.5, 0.8)):
            blob(coll, f"Flowers{k}", (x, 0.5, h + 0.08), (0.15, 0.3, 0.12), M["leaf"], 420 + k)
    else:
        for k, x in enumerate((0.2, 0.5, 0.8)):
            leaf_cube(coll, f"Hedge{k}", (x - 0.12, 0.2, h + 0.08), (x + 0.12, 0.8, h + 0.24), M["leaf"])


def stone_dam(coll, f, full=True):
    """Dam (0.65) built from offset blocks with a light trim."""
    M = mats(f)
    ft = f == "Folktails"
    h = 0.65
    blk = M["plaster"] if ft else M["stone"]  # Iron Teeth: stone blocks, not grey wood (review 2026-12-20)
    rows = 3 if full else 1
    for r in range(rows):
        z0 = r * h / 3
        off = 0.25 if r % 2 else 0.0
        xs = [0.0, 0.5 - off, 1.0] if off else [0.0, 0.5, 1.0]
        for k in range(len(xs) - 1):
            box(coll, f"Block{r}_{k}", (xs[k] + 0.01, 0.04, z0), (xs[k + 1] - 0.01, 0.96, z0 + h / 3 - 0.01), blk)
    if not full:
        return
    box(coll, "Cap", (-0.01, 0.0, h - 0.02), (1.01, 1.0, h + 0.05), M["wooddark"] if ft else M["metal"])
    if ft:
        blob(coll, "Moss", (0.7, 0.03, 0.1), (0.15, 0.05, 0.1), M["leaf"], 430)


def spillway_wall(coll, f, full=True):
    """Full-height wall (Levee) with buttresses and a lamp on top."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Core", (0.0, 0.08, 0), (1.0, 0.92, 0.95 if full else 0.4), M["plank"] if ft else M["plaster"])
    if not full:
        return
    for j, y in enumerate((0.0, 0.92)):
        for k, x in enumerate((0.0, 0.8)):
            box(coll, f"Buttress{j}_{k}", (x, y, 0), (x + 0.2, y + 0.08, 0.8), M["wood"] if ft else M["metal"])
    box(coll, "Walk", (0.0, 0.0, 0.92), (1.0, 1.0, 1.0), M["wooddark"] if ft else M["metal"])
    box(coll, "LampPost", (0.45, 0.02, 1.0), (0.55, 0.12, 1.3), M["wood"] if ft else M["paint"])
    lamp_head(coll, "Lamp", 0.5, 0.07, 1.3, M, ft)


def log_bench(coll, f, full=True):
    """Single bench for two (1x1)."""
    M = mats(f)
    ft = f == "Folktails"
    for k, x in enumerate((0.15, 0.85)):
        if ft:
            cylinder(coll, f"Stump{k}", (x, 0.55), 0.1, 0, 0.28, M["wood"], 8)
        else:
            box(coll, f"Leg{k}", (x - 0.06, 0.45, 0), (x + 0.06, 0.65, 0.28), M["metal"])
    if not full:
        return
    if ft:
        rod(coll, "SeatLog", 0.05, 0.95, 0.55, 0.32, 0.1, M["woodlight"])
    else:
        box(coll, "Seat", (0.05, 0.42, 0.28), (0.95, 0.68, 0.34), M["plank"])
        box(coll, "Back", (0.05, 0.64, 0.34), (0.95, 0.7, 0.66), M["paint"])
    for k, x in enumerate((0.3, 0.7)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.55, 0.36), (x, 0.0, 0.36))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def picnic_table(coll, f, full=True):
    """Table with two benches (2x2): four seats facing the table."""
    M = mats(f)
    ft = f == "Folktails"
    for k, (x, y) in enumerate([(0.3, 0.7), (1.7, 0.7), (0.3, 1.3), (1.7, 1.3)]):
        box(coll, f"Leg{k}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, 0.5), M["wood"] if ft else M["metal"])
    if not full:
        return
    box(coll, "Top", (0.15, 0.6, 0.5), (1.85, 1.4, 0.57), M["plank"])
    for j, y in enumerate((0.3, 1.7)):
        # the picnic table keeps its full front bench; beavers step over it (check exception)
        box(coll, f"Bench{j}", (0.2, y - 0.13, 0.28), (1.8, y + 0.13, 0.33), M["woodlight"] if ft else M["plank"])
        for k, x in enumerate((0.35, 1.65)):
            box(coll, f"BenchLeg{j}_{k}", (x - 0.04, y - 0.04, 0), (x + 0.04, y + 0.04, 0.28), M["wood"] if ft else M["metal"])
    if ft:
        cylinder(coll, "Pot", (1.0, 1.0), 0.09, 0.57, 0.72, M["cap"], 8)
        blob(coll, "Berries", (0.55, 1.0, 0.57), (0.1, 0.1, 0.05), M["leaf"], 440)
    else:
        box(coll, "Lamp", (0.92, 0.92, 0.57), (1.08, 1.08, 0.75), M["cap"])
    for k, x in enumerate((0.6, 1.4)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.3, 0.35), (x, 1.0, 0.35))
        slot(coll, f"#Slot#Bench_{k + 2}", (x, 1.7, 0.35), (x, 1.0, 0.35))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def porch_swing(coll, f, full=True):
    """Hanging bench seat under a small frame; beavers rest with the Swinging animation."""
    M = mats(f)
    ft = f == "Folktails"
    top = 1.2
    for k, x in enumerate((0.06, 0.94)):
        box(coll, f"Post{k}", (x - 0.06, 0.62, 0), (x + 0.06, 0.74, top if full else 0.6), M["wood"] if ft else M["metal"])
    if not full:
        return
    box(coll, "Beam", (0.0, 0.6, top), (1.0, 0.76, top + 0.1), M["wooddark"] if ft else M["paint"])
    if ft:
        slant_roof(coll, "Roof", -0.05, 1.05, 0.25, 0.95, top + 0.1, top + 0.3, M["thatch"])
    else:
        slant_roof(coll, "Roof", -0.05, 1.05, 0.25, 0.95, top + 0.1, top + 0.25, M["thatch"])
    for k, x in enumerate((0.2, 0.8)):
        cylinder(coll, f"Rope{k}", (x, 0.68), 0.012, 0.4, top, M["thatch"] if ft else M["metal"], 5)
    box(coll, "Seat", (0.15, 0.5, 0.36), (0.85, 0.82, 0.42), M["plank"])
    box(coll, "Back", (0.15, 0.78, 0.42), (0.85, 0.82, 0.7), M["plank"])
    slot(coll, "#Slot#Spot_0", (0.5, 0.62, 0.42), (0.5, 0.0, 0.42))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def planter_bench(coll, f, full=True):
    """Bench for two between two planters (2x1); also gives the Shrub aura."""
    M = mats(f)
    ft = f == "Folktails"
    for k, x0 in enumerate((0.05, 1.55)):
        box(coll, f"Planter{k}", (x0, 0.35, 0), (x0 + 0.4, 0.85, 0.4), M["plank"] if ft else M["metal"])
    if not full:
        return
    for k, x0 in enumerate((0.05, 1.55)):
        box(coll, f"Soil{k}", (x0 + 0.04, 0.39, 0.3), (x0 + 0.36, 0.81, 0.38), M["dirt"])
        if ft:
            blob(coll, f"Bush{k}", (x0 + 0.2, 0.6, 0.38), (0.2, 0.22, 0.3), M["leaf"], 450 + k)
        else:
            leaf_cube(coll, f"Hedge{k}", (x0 + 0.06, 0.5, 0.38), (x0 + 0.34, 0.8, 0.68), M["leaf"])  # off the path
    box(coll, "Seat", (0.45, 0.4, 0.3), (1.55, 0.8, 0.36), M["woodlight"] if ft else M["plank"])
    box(coll, "Back", (0.45, 0.76, 0.36), (1.55, 0.82, 0.66), M["wooddark"] if ft else M["paint"])
    for k, x in enumerate((0.75, 1.25)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.6, 0.36), (x, 0.0, 0.36))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))

# ================= Batch 6: leisure buildings that use resources =================
# Water and Mud are the stock material names the game's own pumps, water wheels and mud baths use.
def ring_of(n, c, r, z, a0=0.0):
    return [(c[0] + math.cos(a0 + 2 * math.pi * k / n) * r, c[1] + math.sin(a0 + 2 * math.pi * k / n) * r, z)
            for k in range(n)]


def gable_roof(coll, name, x0, x1, y0, y1, z_eave, z_ridge, M, ft):
    """Pitched roof, ridge along x (stock roofs: thick thatch with a rolled ridge for Folktails, plank roof with a
    trimmed ridge for Iron Teeth)."""
    t = 0.12 if ft else 0.08
    ym = (y0 + y1) / 2
    prof = [(y0, z_eave), (ym, z_ridge), (y1, z_eave), (y1, z_eave + t), (ym, z_ridge + t), (y0, z_eave + t)]
    bm = bmesh.new()
    a = [bm.verts.new((x0, y, z)) for y, z in prof]
    b = [bm.verts.new((x1, y, z)) for y, z in prof]
    bm.faces.new(a[::-1])
    bm.faces.new(b)
    for i in range(6):
        j = (i + 1) % 6
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    add_obj(coll, name, bm, M["thatch"])
    if ft:
        rod(coll, name + "Ridge", x0 - 0.03, x1 + 0.03, ym, z_ridge + t, 0.08, M["thatch"])
        for k, y in enumerate((y0, y1)):
            rod(coll, f"{name}Roll{k}", x0 - 0.02, x1 + 0.02, y, z_eave + 0.05, 0.08, M["thatch"])
    else:
        box(coll, name + "Ridge", (x0 - 0.03, ym - 0.06, z_ridge + t - 0.02), (x1 + 0.03, ym + 0.06, z_ridge + t + 0.05),
            M["metal"])
        for k, y in enumerate((y0, y1)):
            box(coll, f"{name}Trim{k}", (x0 - 0.02, y - 0.04, z_eave - 0.03), (x1 + 0.02, y + 0.04, z_eave + t), M["accent"])


def braces(coll, name, posts, z_top, M, ft, size=0.25):
    """Knee braces from each post up into the beam above, both directions (stock timber frames)."""
    mat = M["wooddark"] if ft else M["metal"]
    for i, (x, y) in enumerate(posts):
        for k, (dx, dy) in enumerate(((1, 0), (0, 1))):
            for sgn in (-1, 1):
                ex, ey = x + sgn * dx * size, y + sgn * dy * size
                bm = bmesh.new()
                bmesh.ops.create_cube(bm, size=1.0)
                L = math.hypot(size, size)
                for v in bm.verts:
                    v.co = Vector((v.co[0] * L, v.co[1] * 0.05, v.co[2] * 0.05))
                bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(-math.pi / 4, 3, "Y"))
                bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0),
                                 matrix=Matrix.Rotation(math.atan2(ey - y, ex - x), 3, "Z"))
                for v in bm.verts:
                    v.co += Vector(((x + ex) / 2, (y + ey) / 2, z_top - size / 2))
                add_obj(coll, f"{name}{i}_{k}_{sgn}", bm, mat)


def frame_beams(coll, name, x0, y0, x1, y1, z, M, ft, w=0.1):
    mat = M["wooddark"] if ft else M["accent"]
    for i, (mn, mx) in enumerate([((x0, y0), (x1, y0 + w)), ((x0, y1 - w), (x1, y1)), ((x0, y0 + w), (x0 + w, y1 - w)),
                                  ((x1 - w, y0 + w), (x1, y1 - w))]):  # side beams end at the front and back beams: no shared faces (0.37.0)
        box(coll, f"{name}{i}", (mn[0], mn[1], z - 0.12), (mx[0], mx[1], z), mat)


def bathhouse(coll, f, full=True):
    """3x3x2. Back two rows: closed steam room with a powered boiler. Front row: porch with a warm tub.
    Flat plank roof at z=2.0 (stackable, like the stock Barrack); nothing pokes above it."""
    M = mats(f)
    ft = f == "Folktails"
    wall = M["plaster"] if ft else M["accent"]
    frame = M["wood"] if ft else M["paint"]
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.1)
    for i, (x, y) in enumerate([(0.08, 0.08), (2.92, 0.08), (0.08, 2.92), (2.92, 2.92), (0.08, 1.0), (2.92, 1.0)]):
        box(coll, f"Post{i}", (x - 0.09, y - 0.09, 0.1), (x + 0.09, y + 0.09, 1.88 if full else 0.9), frame)  # proud of the walls
    if not full:
        return
    # steam room walls (y 1.0-3.0) with a doorway in the front wall and a strip of lit windows
    box(coll, "WallBack", (0.0, 2.88, 0.1), (3.0, 3.0, 1.88), wall)
    box(coll, "WallL", (0.0, 1.06, 0.1), (0.12, 2.88, 1.88), wall)  # butt against WallBack and the front wall
    box(coll, "WallR", (2.88, 1.06, 0.1), (3.0, 2.88, 1.88), wall)
    box(coll, "WallFrontL", (0.0, 0.96, 0.1), (1.2, 1.06, 1.88), wall)
    box(coll, "WallFrontR", (1.8, 0.96, 0.1), (3.0, 1.06, 1.88), wall)
    box(coll, "Lintel", (1.2, 0.96, 1.3), (1.8, 1.06, 1.88), wall)
    for i, x in enumerate((0.25, 2.15)):
        box(coll, f"Window{i}", (x, 0.93, 0.9), (x + 0.6, 0.96, 1.2), M["glass"])
        box(coll, f"WindowSill{i}", (x - 0.03, 0.9, 0.86), (x + 0.63, 0.97, 0.9), frame)
    for i, y in enumerate((1.4, 2.3)):
        box(coll, f"SideWindow{i}", (2.99, y, 0.9), (3.02, y + 0.4, 1.2), M["glass"])
    # timber framing over the walls (Folktails half-timbering, Iron Teeth plaster panels between metal ribs)
    rib = M["wooddark"] if ft else M["metal"]
    for i, x in enumerate((0.6, 1.0, 2.0, 2.4)):
        box(coll, f"StudBack{i}", (x - 0.04, 3.0, 0.1), (x + 0.04, 3.03, 1.86), rib)
    for i, y in enumerate((1.5, 2.0, 2.5)):
        for k, x in enumerate((-0.03, 3.0)):
            box(coll, f"StudSide{i}_{k}", (x, y - 0.04, 0.1), (x + 0.03, y + 0.04, 1.86), rib)
    for i, (mn, mx) in enumerate([((0.0, 3.0), (3.0, 3.03)), ((-0.03, 1.0), (0.0, 3.0)), ((3.0, 1.0), (3.03, 3.0))]):
        box(coll, f"Rail{i}", (mn[0], mn[1], 0.8), (mx[0], mx[1], 0.86), rib)
    if not ft:
        for i, x in enumerate((0.15, 1.85)):
            box(coll, f"Panel{i}", (x, 0.94, 0.15), (x + 1.0, 0.96, 0.75), M["plaster"])
    # flat roof deck with a cornice and a low rim (the rooftop others can build on)
    box(coll, "Cornice", (-0.08, -0.08, 1.74), (3.08, 3.08, 1.86), M["wooddark"] if ft else M["paint"])
    box(coll, "RoofDeck", (-0.04, -0.04, 1.86), (3.04, 3.04, 1.96), M["plank"])
    for i, (mn, mx) in enumerate([((-0.06, -0.06), (3.06, 0.04)), ((-0.06, 2.96), (3.06, 3.06)),
                                  ((-0.06, -0.06), (0.04, 3.06)), ((2.96, -0.06), (3.06, 3.06))]):
        box(coll, f"RoofRim{i}", (mn[0], mn[1], 1.9), (mx[0], mx[1], 2.0), frame)
    # porch: warm tub with water and floating spots, a bench along the wall
    if ft:
        cylinder(coll, "Tub", (0.75, 0.5), 0.42, 0.1, 0.5, M["woodlight"], 12)
        for k, zz in enumerate((0.2, 0.42)):
            cylinder(coll, f"TubBand{k}", (0.75, 0.5), 0.43, zz, zz + 0.03, M["metal"], 12)
    else:
        box(coll, "Tub", (0.3, 0.1, 0.1), (1.2, 0.9, 0.5), M["metal"])
        rivets(coll, "TubRivet", [(0.3, 0.1), (1.2, 0.1), (0.3, 0.9), (1.2, 0.9)], 0.48, M["paint"])
    cylinder(coll, "TubWater", (0.75, 0.5), 0.36, 0.38, 0.46, M["water"], 12) if ft else \
        box(coll, "TubWater", (0.36, 0.16, 0.38), (1.14, 0.84, 0.46), M["water"])
    for i, (x, y) in enumerate([(0.61, 0.36), (0.89, 0.36), (0.61, 0.64), (0.89, 0.64)]):  # 4 floats + 8 seats = 12
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.42), (0.75, 0.5, 0.42))  # face each other across the tub
    box(coll, "PorchBench", (1.9, 0.7, 0.3), (2.85, 0.9, 0.36), M["woodlight"] if ft else M["plank"])
    for k, x in enumerate((2.0, 2.75)):
        box(coll, f"PorchBenchLeg{k}", (x - 0.03, 0.75, 0.1), (x + 0.03, 0.85, 0.3), frame)
    for i, x in enumerate((2.15, 2.6)):
        slot(coll, f"#Slot#Seat_{i}", (x, 0.8, 0.36), (x, 0.0, 0.36))
    # steam room: two tiers of benches (beavers inside are hidden by the walls, like the stock Sauna)
    for t, (y0, z) in enumerate([(2.2, 0.45), (2.55, 0.75)]):
        box(coll, f"Tier{t}", (0.15, y0, z - 0.06), (2.85, y0 + 0.33, z), M["woodlight"] if ft else M["plank"])
    for i, (x, y, z) in enumerate([(0.6, 2.35, 0.45), (1.5, 2.35, 0.45), (2.4, 2.35, 0.45), (1.0, 2.7, 0.75),
                                   (2.0, 2.7, 0.75), (2.65, 2.7, 0.75)]):
        slot(coll, f"#Slot#Seat_{2 + i}", (x, y, z), (x, 1.0, z))
    # sauna stove: a stone stove with a basket of hot rocks; the steam rises
    # from it (SaunaSmoke attachment at 0.45, 1.6). Power still heats it: a pipe and gauge on the side.
    if ft:
        box(coll, "Stove", (0.2, 1.35, 0.1), (0.7, 1.85, 0.62), M["stone"])
    else:
        box(coll, "Stove", (0.2, 1.35, 0.1), (0.7, 1.85, 0.62), M["metal"])
        rivets(coll, "StoveRivet", [(0.2, 1.35), (0.7, 1.35), (0.2, 1.85), (0.7, 1.85)], 0.6, M["paint"])
    box(coll, "StoveRim", (0.17, 1.32, 0.62), (0.73, 1.88, 0.68), M["metal"])
    for i, (x, y) in enumerate([(0.32, 1.48), (0.56, 1.5), (0.44, 1.72), (0.6, 1.74), (0.3, 1.73)]):
        blob(coll, f"HotRock{i}", (x, y, 0.66), (0.09, 0.08, 0.07), M["stone"], 660 + i)
    box(coll, "StoveDoor", (0.35, 1.32, 0.2), (0.55, 1.35, 0.4), M["glass"])
    box(coll, "Pipe", (0.12, 1.55, 0.3), (0.2, 1.65, 0.36), M["metal"])
    box(coll, "Gauge", (0.12, 1.45, 0.4), (0.15, 1.6, 0.52), M["glass"])
    # water bucket and ladle beside the stove
    cylinder(coll, "SteamBucket", (0.95, 1.5), 0.12, 0.1, 0.34, M["wood"] if ft else M["metal"], 10)
    cylinder(coll, "SteamBucketWater", (0.95, 1.5), 0.1, 0.3, 0.32, M["water"], 10)
    box(coll, "Ladle", (0.93, 1.46, 0.32), (0.97, 1.54, 0.58), M["wooddark"] if ft else M["metal"])
    # towels and buckets
    box(coll, "Towel", (0.95, 0.93, 0.6), (1.15, 0.96, 1.0), M["cap"] if ft else M["plaster"])  # nothing floats
    cylinder(coll, "Bucket", (2.6, 0.3), 0.1, 0.1, 0.3, M["wood"] if ft else M["metal"], 8)  # clear of the door
    if ft:
        blob(coll, "RoofMoss", (0.5, 2.5, 1.96), (0.35, 0.3, 0.04), M["leaf"], 601)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def hot_spring(coll, f, full=True):
    """3x3x1 warm pool among rocks with a bathing deck at the front."""
    M = mats(f)
    ft = f == "Folktails"
    rim = M["woodlight"] if ft else M["metal"]
    import math
    # a closed ring: the water must read as held in; a gap at the front for the entry steps
    # Folktails rocks are stone, close enough to overlap, so no ground shows between them (design check 2026-12-22)
    rocks = [p for p in ring_of(20 if ft else 16, (1.5, 1.7), 1.12, 0.0, 0.3) if not (p[1] < 0.75 and abs(p[0] - 1.5) < 0.45)]
    for i, (x, y, _) in enumerate(rocks if full else rocks[:8]):
        if ft:
            blob(coll, f"Rock{i}", (x, y, 0.0), (0.26, 0.23, 0.34), M["stone"], 610 + i)
        else:
            box(coll, f"Block{i}", (x - 0.22, y - 0.22, 0), (x + 0.22, y + 0.22, 0.32), M["woodlight"])
    if not full:
        return
    # An outdoor hot spring sits in a raised ring of stone, so it stays above ground
    # (the ground stays free for cisterns) but reads as sunken: a 0.30 stone rim with the water 0.09 below it, a
    # submerged seat ledge, two steps through the rim at the front and a stone spout at the back where water enters.
    cylinder(coll, "PoolBed", (1.5, 1.7), 1.0, 0.0, 0.06, M["dirt"], 24)
    cylinder(coll, "Ledge", (1.5, 1.7), 0.84, 0.06, 0.12, M["stone"], 24)
    cylinder(coll, "Deep", (1.5, 1.7), 0.72, 0.0, 0.065, M["dirt"], 24)  # darker centre shows through the water
    cylinder(coll, "Water", (1.5, 1.7), 0.98, 0.06, 0.21, M["water"], 24)
    for k in range(40):  # overlapping stone blocks make a closed rim round the pool, open only at the steps
        am = math.tau * k / 40
        cx, cy = 1.5 + 1.06 * math.cos(am), 1.7 + 1.06 * math.sin(am)
        if cy < 0.75 and abs(cx - 1.5) < 0.2:
            continue
        box(coll, f"Lip{k}", (cx - 0.09, cy - 0.09, 0.0), (cx + 0.09, cy + 0.09, 0.30), M["stone"])
    for k, (y0, z) in enumerate([(0.52, 0.10), (0.66, 0.20)]):  # entry steps down into the water
        box(coll, f"Step{k}", (1.3, y0, 0.0), (1.7, y0 + 0.14, z), M["stone"])
    # inflow: a stone spout on the back rim with a pipe stub and valve at its foot, like the cistern covers
    box(coll, "SpoutPier", (1.38, 2.72, 0.0), (1.62, 2.9, 0.48), M["stone"])
    box(coll, "Spout", (1.45, 2.5, 0.38), (1.55, 2.76, 0.44), M["metal"] if not ft else M["woodlight"])
    box(coll, "Pour", (1.47, 2.48, 0.21), (1.53, 2.52, 0.4), M["water"])
    cylinder(coll, "PipeStub", (1.5, 2.95), 0.05, 0.0, 0.12, M["metal"], 8)
    cylinder(coll, "PipeValve", (1.5, 2.95), 0.08, 0.12, 0.15, M["paint"], 10)
    box(coll, "Deck", (0.6, 0.0, 0.0), (2.4, 0.55, 0.12), M["plank"])
    box(coll, "DeckEdge", (0.6, 0.5, 0.0), (2.4, 0.58, 0.16), rim)
    for k in range(9):  # privacy screen along the back
        x = 0.25 + k * 0.31
        if ft:
            cylinder(coll, f"Screen{k}", (x, 2.93), 0.06, 0, 0.78 + 0.04 * (k % 3), M["wooddark"], 6)  # low dark wattle
        else:
            box(coll, f"Screen{k}", (x - 0.14, 2.9, 0), (x + 0.14, 2.97, 0.9), M["accent"] if k % 2 else M["metal"])
    box(coll, "ScreenRail", (0.15, 2.88, 0.7), (2.85, 2.96, 0.76), M["wooddark"] if ft else M["paint"])
    for i, x in enumerate((0.4, 2.6)):
        box(coll, f"LanternPost{i}", (x - 0.04, 0.1, 0), (x + 0.04, 0.18, 0.75), M["wood"] if ft else M["paint"])
        box(coll, f"Lantern{i}", (x - 0.08, 0.06, 0.6), (x + 0.08, 0.22, 0.78), M["glass"])
    for i, (x, y, _) in enumerate(ring_of(6, (1.5, 1.75), 0.6, 0.2, 0.5)):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.2), (1.5, 1.75, 0.2))
    for i, x in enumerate((0.9, 2.1)):
        slot(coll, f"#Slot#Seat_{i}", (x, 0.35, 0.12), (x, 1.5, 0.12))
    if ft:
        for i, p in enumerate([(0.3, 2.7), (2.75, 2.6), (0.25, 0.6)]):
            blob(coll, f"Fern{i}", (p[0], p[1], 0.2), (0.22, 0.22, 0.3), M["leaf"], 630 + i)
        box(coll, "Bucket", (2.55, 0.1, 0.0), (2.8, 0.35, 0.25), M["wood"])
    else:
        for i, p in enumerate([(0.25, 2.75), (2.75, 2.75)]):
            box(coll, f"Vent{i}", (p[0] - 0.1, p[1] - 0.1, 0), (p[0] + 0.1, p[1] + 0.1, 0.6), M["paint"])
            box(coll, f"VentCap{i}", (p[0] - 0.13, p[1] - 0.13, 0.6), (p[0] + 0.13, p[1] + 0.13, 0.66), M["metal"])
        box(coll, "Lamp", (2.6, 0.1, 0.0), (2.8, 0.3, 0.5), M["glass"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def mud_spa(coll, f, full=True):
    """2x2x1 covered mud tub for four."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wood"] if ft else M["paint"]
    for i, (x, y) in enumerate([(0.1, 0.1), (1.9, 0.1), (0.1, 1.9), (1.9, 1.9)]):
        box(coll, f"Post{i}", (x - 0.06, y - 0.06, 0), (x + 0.06, y + 0.06, 1.35 if full else 0.7), frame)
    if not full:
        return
    plinth(coll, f, 0.0, 0.0, 2.0, 2.0)
    # open tub: four walls and a lip frame round the mud (a solid lid hid the mud up to 0.37.1)
    tub, lip = (M["plank"] if ft else M["accent"]), (M["wooddark"] if ft else M["metal"])
    for nm, mn, mx in (("Front", (0.25, 0.35), (1.75, 0.43)), ("Back", (0.25, 1.67), (1.75, 1.75)),
                       ("L", (0.25, 0.43), (0.33, 1.67)), ("R", (1.67, 0.43), (1.75, 1.67))):
        box(coll, f"Tub{nm}", (*mn, 0.07), (*mx, 0.5), tub)
    for nm, mn, mx in (("Front", (0.2, 0.3), (1.8, 0.44)), ("Back", (0.2, 1.66), (1.8, 1.8)),  # lip a little proud of the walls
                       ("L", (0.2, 0.44), (0.34, 1.66)), ("R", (1.66, 0.44), (1.8, 1.66))):
        box(coll, f"TubLip{nm}", (*mn, 0.45), (*mx, 0.52), lip)
    box(coll, "Mud", (0.335, 0.435, 0.3), (1.665, 1.665, 0.44), M["mud"])
    for i, (x, y) in enumerate([(0.65, 0.8), (1.35, 0.8), (0.65, 1.35), (1.35, 1.35)]):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.42), (1.0, 1.05, 0.42))  # Beaver Kit: 0.36 hid the wallowing beaver
    box(coll, "Step", (0.6, 0.12, 0), (1.4, 0.35, 0.2), M["woodlight"] if ft else M["plank"])
    frame_beams(coll, "Beam", 0.0, 0.0, 2.0, 2.0, 1.35, M, ft)
    braces(coll, "Brace", [(0.1, 0.1), (1.9, 0.1), (0.1, 1.9), (1.9, 1.9)], 1.23, M, ft, 0.22)
    gable_roof(coll, "Roof", -0.12, 2.12, -0.15, 2.15, 1.3, 1.85, M, ft)
    if ft:
        barrel(coll, "MudBarrel", (1.85, 1.0), M, 0.07)
        blob(coll, "Lily", (1.0, 1.9, 0.0), (0.2, 0.12, 0.25), M["leaf"], 640)
    else:
        box(coll, "Pipe", (1.75, 0.6, 0.35), (1.95, 0.7, 0.42), M["metal"])
        box(coll, "Pump", (1.75, 0.4, 0), (1.98, 0.65, 0.55), M["paint"])
        box(coll, "PumpLight", (1.8, 0.38, 0.4), (1.9, 0.4, 0.5), M["glass"])
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def mud_ring(coll, f, full=True):
    """3x3x1 roped ring with a mud floor; spectators on two benches, two beavers wade round in the mud."""
    M = mats(f)
    ft = f == "Folktails"
    post = M["wood"] if ft else M["paint"]
    corners = [(0.55, 1.05), (2.45, 1.05), (0.55, 2.85), (2.45, 2.85)]
    for i, (x, y) in enumerate(corners):
        box(coll, f"Post{i}", (x - 0.06, y - 0.06, 0), (x + 0.06, y + 0.06, 0.75 if full else 0.4), post)
    if not full:
        return
    plinth(coll, f, 0.0, 0.85, 3.0, 3.0, 0.05)
    box(coll, "Mud", (0.55, 1.05, 0.0), (2.45, 2.85, 0.2), M["mud"])  # deeper, so floating beavers sit in it
    for i, (x, y) in enumerate(corners):
        box(coll, f"PostCap{i}", (x - 0.09, y - 0.09, 0.75), (x + 0.09, y + 0.09, 0.82), M["cap"] if ft else M["accent"])
    # a board wall all round, its top above the mud, so the mud reads as held in the ring
    kerb = M["woodlight"] if ft else M["metal"]
    for n, (lo, hi) in {"KerbF": ((0.47, 0.98), (2.53, 1.06)), "KerbB": ((0.47, 2.84), (2.53, 2.92)),
                        "KerbL": ((0.47, 1.06), (0.55, 2.84)), "KerbR": ((2.45, 1.06), (2.53, 2.84))}.items():
        box(coll, n, (lo[0], lo[1], 0.0), (hi[0], hi[1], 0.27), kerb)
    rope = M["thatch"] if ft else M["metal"]
    for k, z in enumerate((0.4, 0.65)):
        rod(coll, f"RopeF{k}", 0.55, 2.45, 1.05, z, 0.02, rope, 5)
        rod(coll, f"RopeB{k}", 0.55, 2.45, 2.85, z, 0.02, rope, 5)
        box(coll, f"RopeL{k}", (0.54, 1.05, z - 0.02), (0.57, 2.85, z + 0.02), rope)
        box(coll, f"RopeR{k}", (2.43, 1.05, z - 0.02), (2.46, 2.85, z + 0.02), rope)
    for i, x in enumerate((0.25, 2.75)):
        box(coll, f"Bench{i}", (x - 0.12, 1.2, 0.26), (x + 0.12, 2.7, 0.32), M["woodlight"] if ft else M["plank"])
        for k, y in enumerate((1.3, 2.6)):
            box(coll, f"BenchLeg{i}_{k}", (x - 0.04, y - 0.04, 0), (x + 0.04, y + 0.04, 0.26), post)
        for k, y in enumerate((1.6, 2.3)):
            slot(coll, f"#Slot#Seat_{2 * i + k}", (x, y, 0.32), (1.5, y, 0.32))
    # fixed spots in the mud instead of beavers walking to and fro
    for i, (x, y) in enumerate([(1.05, 1.55), (1.95, 1.55), (1.05, 2.35), (1.95, 2.35)]):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.15), (1.5, 1.95, 0.15))
    # rinse post by the entrance: a raised bucket on a post, the beaver showers under it
    box(coll, "RinsePost", (0.12, 0.62, 0.0), (0.2, 0.7, 1.15), post)
    box(coll, "RinseArm", (0.12, 0.42, 1.08), (0.2, 0.7, 1.14), post)
    cylinder(coll, "RinseBucket", (0.16, 0.42), 0.1, 0.86, 1.08, M["wood"] if ft else M["metal"], 10)
    box(coll, "RinseBoard", (0.0, 0.2, 0.0), (0.5, 0.6, 0.04), M["plank"])
    slot(coll, "#Slot#Rinse_0", (0.3, 0.4, 0.04), (1.5, 0.4, 0.04))
    if ft:
        box(coll, "Sign", (1.2, 2.88, 0.75), (1.8, 2.92, 1.05), M["plaster"])
        box(coll, "SignPost", (1.47, 2.88, 0), (1.53, 2.92, 0.75), post)
    else:
        box(coll, "Bell", (1.4, 0.4, 0.0), (1.6, 0.6, 0.6), M["paint"])
        cylinder(coll, "BellTop", (1.5, 0.5), 0.12, 0.6, 0.72, M["cap"], 10)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def sauna_cabin(coll, f, full=True):
    """2x2x1 small log cabin with a wood stove; open front so the benches show."""
    M = mats(f)
    ft = f == "Folktails"
    wall = M["woodlight"] if ft else M["accent"]
    plinth(coll, f, 0.0, 0.0, 2.0, 2.0)
    for k in range(5 if full else 2):
        z = 0.05 + k * 0.22
        if ft:
            rod(coll, f"LogBack{k}", 0.05, 1.95, 1.9, z + 0.1, 0.11, wall)
            for i, x in enumerate((0.1, 1.9)):
                box(coll, f"LogSide{i}_{k}", (x - 0.1, 0.5, z), (x + 0.1, 1.95, z + 0.2), wall)
        else:
            box(coll, f"PanelBack{k}", (0.05, 1.82, z), (1.95, 1.98, z + 0.2), wall)
            for i, x in enumerate((0.1, 1.9)):
                box(coll, f"PanelSide{i}_{k}", (x - 0.08, 0.5, z), (x + 0.08, 1.95, z + 0.2), wall)
    if not full:
        return
    box(coll, "Floor", (0.2, 0.5, 0), (1.8, 1.85, 0.08), M["plank"])
    for k, x in enumerate((0.05, 1.95)):  # gable ends
        gable_slab(coll, f"Gable{k}", x, 1 if x < 1.5 else -1, ((0.5, 1.15), (2.0, 1.15), (1.25, 1.65)), M["plank"] if ft else M["metal"])
    gable_roof(coll, "Roof", -0.12, 2.12, 0.3, 2.2, 1.1, 1.7, M, ft)
    box(coll, "Bench", (0.25, 1.45, 0.34), (1.75, 1.8, 0.4), M["wood"])
    for i, x in enumerate((0.5, 1.0, 1.5)):
        slot(coll, f"#Slot#Seat_{i}", (x, 1.6, 0.4), (x, 0.0, 0.4))
    box(coll, "LowBench", (0.25, 0.95, 0.22), (0.8, 1.2, 0.28), M["wood"])
    for k, x in enumerate((0.32, 0.73)):  # nothing floats
        box(coll, f"LowBenchLeg{k}", (x - 0.03, 1.04, 0.08), (x + 0.03, 1.11, 0.22), M["wood"])
    slot(coll, "#Slot#Seat_3", (0.5, 1.07, 0.28), (0.5, 0.0, 0.28))
    # stove with glowing door and a pipe through the roof
    box(coll, "Stove", (1.3, 0.85, 0.08), (1.7, 1.25, 0.6), M["metal"] if ft else M["paint"])
    box(coll, "StoveDoor", (1.4, 0.83, 0.18), (1.6, 0.85, 0.36), M["glass"])
    cylinder(coll, "StovePipe", (1.5, 1.05), 0.06, 0.6, 1.85, M["metal"], 8)
    cylinder(coll, "StoveCap", (1.5, 1.05), 0.1, 1.85, 1.9, M["metal"], 8)
    box(coll, "Bucket", (1.55, 0.15, 0), (1.8, 0.4, 0.22), M["wood"] if ft else M["metal"])
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def bonfire_hall(coll, f, full=True):
    """3x3x2 open hall: four posts, a pyramid roof with a smoke hole, a fire pit and benches all around."""
    M = mats(f)
    ft = f == "Folktails"
    post = M["wood"] if ft else M["paint"]
    for i, (x, y) in enumerate([(0.15, 0.15), (2.85, 0.15), (0.15, 2.85), (2.85, 2.85)]):
        if ft:
            cylinder(coll, f"Post{i}", (x, y), 0.11, 0, 1.55 if full else 0.8, post, 8)
        else:
            box(coll, f"Post{i}", (x - 0.08, y - 0.08, 0), (x + 0.08, y + 0.08, 1.55 if full else 0.8), post)
    if not full:
        return
    for i, (mn, mx) in enumerate([((0.05, 0.05), (2.95, 0.25)), ((0.05, 2.75), (2.95, 2.95)),
                                  ((0.05, 0.25), (0.25, 2.75)), ((2.75, 0.25), (2.95, 2.75))]):  # side beams end at the front and back beams: no shared faces (0.37.0)
        box(coll, f"Beam{i}", (mn[0], mn[1], 1.45), (mx[0], mx[1], 1.6), M["wooddark"] if ft else M["metal"])
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.05)
    braces(coll, "Brace", [(0.15, 0.15), (2.85, 0.15), (0.15, 2.85), (2.85, 2.85)], 1.45, M, ft, 0.35)
    roof = cone(coll, "Roof", (1.5, 1.5), 2.25, 0.75, 1.55, 2.2, M["thatch"], 4)  # wide smoke hole: the fire shows from above
    roof.data.transform(Matrix.Translation(to_blender((1.5, 1.5, 0))) @ Matrix.Rotation(math.pi / 4, 4, "Z")
                        @ Matrix.Translation(-to_blender((1.5, 1.5, 0))))  # square to the posts, not a diamond
    for i, (x, y) in enumerate([(1.0, 1.0), (2.0, 1.0), (1.0, 2.0), (2.0, 2.0)]):  # hood posts over the hole
        box(coll, f"HoodPost{i}", (x - 0.03, y - 0.03, 2.1), (x + 0.03, y + 0.03, 2.45), M["wooddark"] if ft else M["metal"])
    roofcap = cone(coll, "SmokeHood", (1.5, 1.5), 0.85, 0.15, 2.45, 2.65, M["thatch"], 4)
    roofcap.data.transform(Matrix.Translation(to_blender((1.5, 1.5, 0))) @ Matrix.Rotation(math.pi / 4, 4, "Z")
                           @ Matrix.Translation(-to_blender((1.5, 1.5, 0))))
    # fire pit
    for i, (x, y, _) in enumerate(ring_of(8, (1.5, 1.5), 0.42, 0)):
        if ft:
            blob(coll, f"PitStone{i}", (x, y, 0.0), (0.12, 0.12, 0.14), M["wooddark"], 650 + i)
        else:
            box(coll, f"PitBlock{i}", (x - 0.1, y - 0.1, 0), (x + 0.1, y + 0.1, 0.2), M["metal"])
    for i in range(3):
        a = i * math.pi / 3
        log_seat(coll, f"FireLog{i}", (1.5, 1.5), 0.55, a, M["wood"])
    blob(coll, "Embers", (1.5, 1.5, 0.15), (0.22, 0.22, 0.12), M["glass"], 660)
    # benches on three sides, entrance at the front
    seats = []
    for i, (cx, cy, ang) in enumerate([(1.5, 2.55, 0.0), (0.45, 1.5, math.pi / 2), (2.55, 1.5, math.pi / 2)]):
        if ft:
            log_seat(coll, f"BenchLog{i}", (cx, cy), 1.4, ang, M["woodlight"])
        else:
            dx, dy = (0.7, 0.13) if ang == 0 else (0.13, 0.7)
            box(coll, f"Bench{i}", (cx - dx, cy - dy, 0.22), (cx + dx, cy + dy, 0.28), M["plank"])
            box(coll, f"BenchBase{i}", (cx - dx + 0.1, cy - dy + 0.04, 0), (cx + dx - 0.1, cy + dy - 0.04, 0.22), M["metal"])
        for k in (-0.54, -0.18, 0.18, 0.54):  # four per bench, 12 = capacity
            seats.append((cx + (k if ang == 0 else 0), cy + (0 if ang == 0 else k)))
    for i, (x, y) in enumerate(seats):
        slot(coll, f"#Slot#Seat_{i}", (x, y, 0.28), (1.5, 1.5, 0.28))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def ferris_wheel(coll, f, full=True):
    """3x2x3 wheel on two A-frames; the wheel (#FerrisRotorMisc) spins with power like the stock Carousel (baked node animation).
    The tower node is only the round hub, so turning it to face the wind does not show."""
    M = mats(f)
    ft = f == "Folktails"
    leg = M["wood"] if ft else M["accent"]
    c = (1.5, 1.0, 1.6)
    for j, y in enumerate((0.55, 1.45)):
        for k, x in enumerate((0.35, 2.65)):
            # A-frame legs leaning in to the hub
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            top = (c[0], y, c[2]) if full else ((x + c[0]) / 2, y, 0.8)
            L = math.dist((x, y, 0), top)
            for v in bm.verts:
                v.co = Vector((v.co[0] * 0.1, v.co[1] * (0.1 if k == 0 else 0.088), (v.co[2] + 0.5) * L))  # no shared side faces
            ang = math.atan2(top[0] - x, top[2])
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(ang, 3, "Y"))
            for v in bm.verts:
                v.co += Vector((x, y, 0))
            add_obj(coll, f"Leg{j}_{k}", bm, leg)
    if not full:
        return
    box(coll, "Platform", (0.5, 0.0, 0), (2.5, 0.45, 0.15), M["plank"])
    box(coll, "Base", (0.2, 0.45, 0), (2.8, 1.55, 0.1), M["wooddark"] if ft else M["metal"])
    node(coll, "#FerrisTowerMisc", [cylinder(coll, "Hub", (c[0], 1.0), 0.12, c[2] - 0.12, c[2] + 0.12,
                                                       M["cap"], 10)], c)
    parts = []
    R, n = 1.25, 8
    rim = M["woodlight"] if ft else M["metal"]
    for side, y in enumerate((0.75, 1.25)):
        for k in range(n):  # rim as n straight segments plus spokes, in the x-z plane
            a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
            p0 = (c[0] + R * math.cos(a0), c[2] + R * math.sin(a0))
            p1 = (c[0] + R * math.cos(a1), c[2] + R * math.sin(a1))
            for nm, q0, q1, w in ((f"Rim{side}_{k}", p0, p1, 0.06), (f"Spoke{side}_{k}", (c[0], c[2]), p0, 0.035)):
                bm = bmesh.new()
                bmesh.ops.create_cube(bm, size=1.0)
                L = math.dist(q0, q1)
                for v in bm.verts:
                    v.co = Vector((v.co[0] * L, v.co[1] * 0.05, v.co[2] * w))
                bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0),
                                 matrix=Matrix.Rotation(-math.atan2(q1[1] - q0[1], q1[0] - q0[0]), 3, "Y"))
                for v in bm.verts:
                    v.co += Vector(((q0[0] + q1[0]) / 2, y, (q0[1] + q1[1]) / 2))
                parts.append(add_obj(coll, nm, bm, rim))
    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        gx, gz = c[0] + (R - 0.05) * math.cos(a), c[2] + (R - 0.05) * math.sin(a)
        parts.append(box(coll, f"Gondola{k}", (gx - 0.14, 0.82, gz - 0.2), (gx + 0.14, 1.18, gz + 0.02),
                         M["paint"] if k % 2 else M["cap"]))
        parts.append(box(coll, f"GondolaRoof{k}", (gx - 0.16, 0.8, gz + 0.02), (gx + 0.16, 1.2, gz + 0.06),
                         M["wooddark"] if ft else M["metal"]))
    rotor = node(coll, "#FerrisRotorMisc", parts, c)  # not parented to the tower: the wheel turns only on its own axis
    # one full turn baked as a looping node animation; the game's MechanicalNodeAnimator plays it only with power
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 0, 239
    rotor.rotation_mode = "XYZ"
    for fr, ang in ((0, 0.0), (240, 2 * math.pi)):
        rotor.rotation_euler = (0.0, ang, 0.0)
        rotor.keyframe_insert(data_path="rotation_euler", frame=fr)
    for fc in rotor.animation_data.action.fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    # queue: beavers wait and watch on the boarding platform
    for k, (x0, x1) in enumerate(((0.55, 1.15), (1.85, 2.45))):  # gap at the entrance (design check 2026-12-22)
        box(coll, f"QueueBench{k}", (x0, 0.1, 0.3), (x1, 0.3, 0.36), M["woodlight"] if ft else M["plank"])
    for k, x in enumerate((0.65, 1.05, 1.95, 2.35)):
        box(coll, f"QueueBenchLeg{k}", (x - 0.03, 0.17, 0.15), (x + 0.03, 0.23, 0.3), M["wooddark"] if ft else M["metal"])
    for i, x in enumerate((0.75, 1.05, 1.35, 1.65, 1.95, 2.25)):  # 6 seats = capacity
        # the two end seats would look into the A-frame legs: turn them to the wheel centre
        slot(coll, f"#Slot#Seat_{i}", (x, 0.2, 0.36), (1.5, 1.0, 0.36) if i in (0, 5) else (x, 1.0, 0.36))
    box(coll, "Motor", (2.55, 1.3, 0.1), (2.9, 1.7, 0.5), M["metal"] if ft else M["paint"])
    box(coll, "MotorLight", (2.6, 1.28, 0.35), (2.7, 1.3, 0.45), M["glass"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.0, 0))


def music_pavilion(coll, f, full=True):
    """3x3x2 round stage under a domed roof; a powered music box (gramophone horn / loudspeakers)."""
    M = mats(f)
    ft = f == "Folktails"
    cylinder(coll, "Stage", (1.5, 1.5), 1.45, 0, 0.16, M["plank"], 16)
    cols = ring_of(6, (1.5, 1.5), 1.3, 0, 0.0)  # a0=0 keeps a column off the entrance axis (design check 2026-12-22)
    for i, (x, y, _) in enumerate(cols if full else cols[:3]):
        cylinder(coll, f"Column{i}", (x, y), 0.07, 0.16, 1.55 if full else 0.8, M["wood"] if ft else M["paint"], 8)
    if not full:
        return
    cylinder(coll, "Eave", (1.5, 1.5), 1.5, 1.5, 1.6, M["wooddark"] if ft else M["metal"], 16)
    cone(coll, "Dome", (1.5, 1.5), 1.5, 0.15, 1.6, 2.25, M["thatch"], 16)
    cylinder(coll, "Finial", (1.5, 1.5), 0.05, 2.25, 2.5, M["cap"], 6)
    if ft:
        box(coll, "MusicBox", (1.3, 2.3, 0.16), (1.7, 2.6, 0.5), M["wood"])
        cone(coll, "Horn", (1.5, 2.45), 0.05, 0.3, 0.5, 0.95, M["cap"], 10)
    else:
        for i, x in enumerate((0.8, 2.2)):
            box(coll, f"Speaker{i}", (x - 0.15, 2.3, 0.16), (x + 0.15, 2.6, 0.75), M["paint"])
            cylinder(coll, f"Cone{i}", (x, 2.29), 0.09, 0.45, 0.47, M["metal"], 10)
    pts = ring_of(6, (1.5, 1.5), 1.3, 0, 0.0)
    for k in range(6):
        (xa, ya, _), (xb, yb, _) = pts[k], pts[(k + 1) % 6]
        if ya < 0.6 and yb < 0.6:
            continue  # leave the front open
        for nm, z, w in (("Railing", 0.55, 0.05), ("Bunting", 1.42, 0.02)):
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            L = math.dist((xa, ya), (xb, yb))
            for v in bm.verts:
                v.co = Vector((v.co[0] * L, v.co[1] * w, v.co[2] * (0.05 if nm == "Railing" else 0.12)))
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.atan2(yb - ya, xb - xa), 3, "Z"))
            for v in bm.verts:
                v.co += Vector(((xa + xb) / 2, (ya + yb) / 2, z))
            add_obj(coll, f"{nm}{k}", bm, M["wooddark"] if nm == "Railing" else (M["cap"] if k % 2 else M["accent"]))
    for i, (x, y, _) in enumerate(ring_of(6, (1.5, 1.4), 0.7, 0.16, 0.3)):
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.16), (1.5, 1.4, 0.16))
    for i, (x, y, _) in enumerate(ring_of(6, (1.5, 1.5), 1.45, 1.5, math.pi / 6)):
        box(coll, f"Lamp{i}", (x - 0.06, y - 0.06, 1.38), (x + 0.06, y + 0.06, 1.5), M["glass"])
    box(coll, "Step", (1.1, 0.0, 0), (1.9, 0.2, 0.08), M["woodlight"] if ft else M["metal"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def aroma_lounge(coll, f, full=True):
    """2x2x1 low cushions under an awning with hanging plants and extract burners."""
    M = mats(f)
    ft = f == "Folktails"
    for i, (x, y) in enumerate([(0.1, 1.9), (1.9, 1.9), (0.1, 0.4), (1.9, 0.4)]):
        box(coll, f"Post{i}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, 1.25 if full else 0.7),
            M["wood"] if ft else M["paint"])
    if not full:
        return
    plinth(coll, f, 0.0, 0.25, 2.0, 2.0)
    box(coll, "Floor", (0.05, 0.3, 0.07), (1.95, 1.95, 0.1), M["plank"])
    frame_beams(coll, "Beam", 0.0, 0.3, 2.0, 2.0, 1.25, M, ft)
    braces(coll, "Brace", [(0.1, 1.9), (1.9, 1.9), (0.1, 0.4), (1.9, 0.4)], 1.13, M, ft, 0.2)
    gable_roof(coll, "Roof", -0.12, 2.12, 0.1, 2.2, 1.2, 1.75, M, ft)
    for k in range(5):  # fabric valance at the front
        box(coll, f"Valance{k}", (0.05 + k * 0.39, 0.27, 1.02), (0.4 + k * 0.39, 0.3, 1.14), M["cap"] if k % 2 else M["accent"])
    for i, (x, y) in enumerate([(0.5, 1.5), (1.5, 1.5), (0.5, 0.9), (1.5, 0.9)]):
        box(coll, f"Cushion{i}", (x - 0.22, y - 0.2, 0.1), (x + 0.22, y + 0.2, 0.22),
            M["accent"] if i % 2 else M["cap"])
        slot(coll, f"#Slot#Seat_{i}", (x, y, 0.22), (1.0, 1.2, 0.22))
    for i, (x, y) in enumerate([(1.0, 1.2), (1.0, 1.85)]):
        cylinder(coll, f"Burner{i}", (x, y), 0.08, 0.08, 0.3, M["metal"], 8)
        cylinder(coll, f"BurnerGlow{i}", (x, y), 0.05, 0.3, 0.36, M["glass"], 8)
    for i, x in enumerate((0.3, 1.0, 1.7)):
        cylinder(coll, f"Hanger{i}", (x, 1.9), 0.01, 0.95, 1.14, M["thatch"] if ft else M["metal"], 4)
        if ft:
            blob(coll, f"HangingPlant{i}", (x, 1.9, 0.8), (0.14, 0.14, 0.16), M["leaf"], 670 + i)
        else:
            leaf_cube(coll, f"HangingPlant{i}", (x - 0.1, 1.8, 0.75), (x + 0.1, 2.0, 0.95), M["leaf"])
    for k, (x, y) in enumerate([(1.8, 0.55), (0.2, 1.72)]):  # corner pots by the seating (review 2026-12-20)
        potted(coll, f"CornerPot{k}", x, y, 0.0, M, ft, 0.13, 0.2)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def tonic_bar(coll, f, full=True):
    """2x2x1 counter with stools and bottles under a slanted roof."""
    M = mats(f)
    ft = f == "Folktails"
    for i, (x, y) in enumerate([(0.1, 1.9), (1.9, 1.9)]):
        box(coll, f"Post{i}", (x - 0.06, y - 0.06, 0), (x + 0.06, y + 0.06, 1.45 if full else 0.7),
            M["wood"] if ft else M["paint"])
    box(coll, "Counter", (0.15, 1.2, 0), (1.85, 1.6, 0.8 if full else 0.4), M["plank"] if ft else M["accent"])
    if not full:
        return
    plinth(coll, f, 0.0, 1.05, 2.0, 2.0)
    for k in range(4):
        box(coll, f"CounterPanel{k}", (0.25 + k * 0.4, 1.18, 0.15), (0.55 + k * 0.4, 1.2, 0.65),
            M["wooddark"] if ft else M["plaster"])
    box(coll, "Beam", (0.0, 1.84, 1.33), (2.0, 1.96, 1.45), M["wooddark"] if ft else M["accent"])
    braces(coll, "Brace", [(0.1, 1.9), (1.9, 1.9)], 1.33, M, ft, 0.22)
    box(coll, "Sign", (0.6, 0.62, 1.32), (1.4, 0.66, 1.52), M["cap"] if ft else M["paint"])
    box(coll, "CounterTop", (0.1, 1.15, 0.8), (1.9, 1.65, 0.86), M["woodlight"] if ft else M["paint"])
    box(coll, "Shelf", (0.2, 1.85, 0.9), (1.8, 1.97, 0.95), M["wood"])
    for i in range(7):
        x = 0.3 + i * 0.22
        cylinder(coll, f"Bottle{i}", (x, 1.91), 0.04, 0.95, 1.15, M["glass"] if i % 2 else M["paint"], 6)
    for i in range(3):
        x = 0.5 + i * 0.5
        cylinder(coll, f"Glass{i}", (x, 1.35), 0.035, 0.86, 0.98, M["glass"], 6)
    gable_roof(coll, "Roof", -0.12, 2.12, 0.6, 2.2, 1.35, 1.8, M, ft)
    for i, x in enumerate((0.5, 1.0, 1.5)):
        cylinder(coll, f"Stool{i}", (x, 0.95), 0.12, 0.0, 0.42, M["wooddark"] if ft else M["metal"], 8)
        slot(coll, f"#Slot#Seat_{i}", (x, 0.95, 0.42), (x, 2.0, 0.42))
    if ft:
        barrel(coll, "Keg", (0.2, 0.6), M)
    else:
        box(coll, "Tank", (0.05, 0.4, 0), (0.35, 0.8, 0.7), M["paint"])
        box(coll, "TankLight", (0.1, 0.38, 0.5), (0.2, 0.4, 0.6), M["glass"])
        # powered mixer (0.26.0, PowerInput 50): a shaft from the floor into a gearbox that turns the churn on the tank,
        # so the power the building takes has a visible mechanism
        cylinder(coll, "MixerShaft", (0.2, 0.6), 0.04, 0.7, 0.95, M["metal"], 6)
        box(coll, "Gearbox", (0.08, 0.48, 0.95), (0.32, 0.72, 1.08), M["metal"])
        cylinder(coll, "Flywheel", (0.2, 0.6), 0.16, 1.08, 1.13, M["paint"], 10)
        box(coll, "PowerStub", (0.0, 0.55, 0.0), (0.06, 0.65, 0.12), M["metal"])
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def hospital_walls(coll, f, M, ft, wall):
    """Walls, windows, door, framing and pitched roof of the closed Hospital."""
    post = M["wood"] if ft else M["paint"]
    box(coll, "WallBack", (0.0, 2.87, 0.1), (3.0, 2.99, 1.45), wall)  # 0.01 inside the frame beams: no z-fight
    for i, x in enumerate((0.01, 2.87)):
        box(coll, f"WallSide{i}", (x, 0.55, 0.1), (x + 0.12, 2.87, 1.45), wall)  # butt against WallBack
        for k, y in enumerate((1.1, 2.1)):
            box(coll, f"SideWindow{i}_{k}", (x - 0.02 if i == 0 else x + 0.12, y, 0.75),
                (x if i == 0 else x + 0.14, y + 0.5, 1.15), M["glass"])
    for i, (x0, x1) in enumerate(((0.12, 1.2), (1.8, 2.88))):
        box(coll, f"FrontWall{i}", (x0, 0.55, 0.1), (x1, 0.65, 1.45), wall)
        box(coll, f"FrontWindow{i}", (x0 + 0.2, 0.53, 0.75), (x1 - 0.2, 0.55, 1.15), M["glass"])
    box(coll, "DoorFrame", (1.2, 0.53, 0.1), (1.8, 0.67, 1.2), M["wooddark"] if ft else M["metal"])
    box(coll, "Door", (1.28, 0.55, 0.1), (1.72, 0.6, 1.12), M["woodlight"] if ft else M["plank"])
    frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 1.5, M, ft)
    braces(coll, "Brace", [(0.08, 0.08), (2.92, 0.08)], 1.38, M, ft, 0.22)
    gable_roof(coll, "Roof", -0.15, 3.15, -0.2, 3.2, 1.45, 2.3, M, ft)
    for k, x in enumerate((-0.1, 3.1)):  # gable ends
        gable_slab(coll, f"Gable{k}", x, 1 if x < 1.5 else -1, ((0.0, 1.48), (3.0, 1.48), (1.5, 2.25)), wall)


def hospital(coll, f, full=True, walls=True):
    """3x3x2 ward with six beds; the next step after the stock Medical Bed. Open porch at the front, beds in two rows
    under a pitched roof, a medicine cabinet and a herb garden. The sign is a leaf, not a cross."""
    M = mats(f)
    ft = f == "Folktails"
    wall = M["plaster"] if ft else M["accent"]
    post = M["wood"] if ft else M["paint"]
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.1)
    for i, (x, y) in enumerate([(0.08, 0.08), (2.92, 0.08), (0.08, 2.92), (2.92, 2.92), (1.5, 2.92)]):  # door clear
        box(coll, f"Post{i}", (x - 0.09, y - 0.09, 0.1), (x + 0.09, y + 0.09, (1.45 if walls else 1.98) if full else 0.8), post)  # proud of the walls
    if not full:
        return
    if walls:
        hospital_walls(coll, f, M, ft, wall)
    else:
        # open ward: low railings instead of walls, and one cloth awning per bed over the head end only,
        # like the stock Medical Bed tent, so the camera sees the patients
        for k, (y0, y1) in enumerate(((0.55, 3.0), (0.55, 3.0))):
            x = 0.0 if k == 0 else 2.9
            box(coll, f"Rail{k}", (x, y0, 0.45), (x + 0.1, y1, 0.52), post)
        box(coll, "RailBack", (0.0, 2.9, 0.45), (3.0, 3.0, 0.52), post)
        frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 2.0, M, ft)
        for k, x in enumerate((0.0, 2.9)):  # rail the awning edges hang from (review 2026-12-20)
            box(coll, f"AwningRail{k}", (x, 0.8, 1.15), (x + 0.1, 2.7, 1.23), post)
        for i, (x, y) in enumerate([(0.55, 1.15), (0.55, 1.75), (0.55, 2.35), (2.45, 1.15), (2.45, 1.75), (2.45, 2.35)]):
            edge = 0.02 if x < 1.5 else 2.98
            inner = x - 0.05 if x < 1.5 else x + 0.05
            # closed slab with explicit faces: solidify left mixed winding and the awning showed see-through (2026-12-22)
            bm = bmesh.new()
            pts = ((edge, y - 0.27, 1.2), (edge, y + 0.27, 1.2), (inner, y + 0.27, 0.95), (inner, y - 0.27, 0.95))
            vs = [bm.verts.new(p) for p in pts] + [bm.verts.new((p[0], p[1], p[2] + 0.03)) for p in pts]
            for fc in [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]:
                bm.faces.new([vs[j] for j in fc])
            add_obj(coll, f"Awning{i}", bm, M["plaster"] if ft else M["accent"])
            for j, dy in enumerate((-0.25, 0.25)):  # poles under the inner edge
                box(coll, f"AwningPole{i}_{j}", (inner - 0.02, y + dy - 0.02, 0.32), (inner + 0.02, y + dy + 0.02, 0.96), post)
        box(coll, "SignPost", (2.57, 0.12, 0.1), (2.63, 0.18, 1.3), post)  # beside the door, not in it
    # six beds in two rows facing the middle aisle
    for i, (x, y) in enumerate([(0.55, 1.15), (0.55, 1.75), (0.55, 2.35), (2.45, 1.15), (2.45, 1.75), (2.45, 2.35)]):
        box(coll, f"Bed{i}", (x - 0.35, y - 0.2, 0.1), (x + 0.35, y + 0.2, 0.32), M["woodlight"] if ft else M["metal"])
        box(coll, f"Mattress{i}", (x - 0.32, y - 0.17, 0.32), (x + 0.32, y + 0.17, 0.4), M["plaster"])
        px = x - 0.22 if x < 1.5 else x + 0.22
        box(coll, f"Pillow{i}", (px - 0.08, y - 0.13, 0.4), (px + 0.08, y + 0.13, 0.46), M["cap"] if ft else M["plaster"])
        box(coll, f"Blanket{i}", (min(x, px + 0.1) - 0.15 if x < 1.5 else x - 0.32, y - 0.18, 0.4),
            (x + 0.32 if x < 1.5 else max(x, px - 0.1) + 0.15, y + 0.18, 0.43), M["accent"] if not ft else M["paint"])
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.42), (1.5, y, 0.42))
    # aisle: medicine cabinet at the back, lamp, herb garden on the porch
    box(coll, "Cabinet", (1.2, 2.6, 0.1), (1.8, 2.86, 1.0), M["wood"] if ft else M["paint"])
    for k in range(3):
        cylinder(coll, f"Jar{k}", (1.3 + k * 0.2, 2.73), 0.05, 1.0, 1.15, M["glass"], 6)
    box(coll, "Lamp", (1.42, 1.7, 1.2), (1.58, 1.86, 1.36), M["glass"])
    box(coll, "LampCord", (1.49, 1.77, 1.36), (1.51, 1.79, 2.0 if walls else 1.88), M["metal"])  # nothing floats: reaches the ground through touching parts
    if not walls:  # the open ward has no roof deck over the aisle: a tie beam carries the lamp
        box(coll, "LampBeam", (0.1, 1.72, 1.88), (2.9, 1.84, 2.0), M["wooddark"] if ft else M["accent"])
    for k, x in enumerate((0.45, 2.55)):
        box(coll, f"HerbBed{k}", (x - 0.3, 0.12, 0.1), (x + 0.3, 0.42, 0.3), M["plank"])
        if ft:
            blob(coll, f"Herbs{k}", (x, 0.27, 0.3), (0.25, 0.12, 0.16), M["leaf"], 700 + k)
        else:
            leaf_cube(coll, f"Herbs{k}", (x - 0.26, 0.15, 0.3), (x + 0.26, 0.39, 0.45), M["leaf"])
    # sign over the door: a green leaf on a light board
    if walls:  # on the front wall
        box(coll, "SignBoard", (1.25, 0.5, 1.25), (1.75, 0.53, 1.45), M["plaster"] if ft else M["metal"])
        blob(coll, "SignLeaf", (1.5, 0.49, 1.35), (0.09, 0.02, 0.07), M["leaf"], 710)
    else:  # hangs from the front beam on two cords  # nothing floats: reaches the ground through touching parts
        box(coll, "SignBoard", (1.25, 0.1, 1.6), (1.75, 0.13, 1.8), M["plaster"] if ft else M["metal"])
        blob(coll, "SignLeaf", (1.5, 0.09, 1.7), (0.09, 0.02, 0.07), M["leaf"], 710)
        for k, x in enumerate((1.32, 1.68)):
            box(coll, f"SignCord{k}", (x - 0.01, 0.11, 1.8), (x + 0.01, 0.12, 1.88), M["metal"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def gym(coll, f, full=True):
    """3x3x2 open gym hall: two teeth grindstones, scratching posts, a tail-painting chair with a decal board
    (#GymDecalIcon, the renderer DecalSupplierBuildingIconSpec paints), and a jogging lane along the back.
    Folktails rest on a bench; Iron Teeth get a weight area for the Exercising animation."""
    M = mats(f)
    ft = f == "Folktails"
    post = M["wood"] if ft else M["paint"]
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.06)
    cols = [(0.1, 0.1), (2.9, 0.1), (0.1, 2.9), (2.9, 2.9), (1.5, 2.9)]
    for i, (x, y) in enumerate(cols if full else cols[:3]):
        box(coll, f"Post{i}", (x - 0.08, y - 0.08, 0.06), (x + 0.08, y + 0.08, 1.98 if full else 0.8), post)
    if not full:
        return
    box(coll, "Mat", (0.2, 0.2, 0.06), (2.8, 2.35, 0.09), M["accent"] if not ft else M["plank"])
    # no roof of its own: a beam frame with rafters at z=2.0, stackable, so any roof piece (or nothing) goes on top
    frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 2.0, M, ft)
    for k, x in enumerate((0.75, 1.5, 2.25)):
        box(coll, f"Rafter{k}", (x - 0.04, 0.0, 1.9), (x + 0.04, 3.0, 1.98), M["wooddark"] if ft else M["metal"])
    braces(coll, "Brace", [(0.1, 0.1), (2.9, 0.1), (0.1, 2.9), (2.9, 2.9)], 1.88, M, ft, 0.25)
    # two grindstones (front left): stone wheel on a frame, a step for the beaver
    for i, x in enumerate((0.45, 1.0)):
        box(coll, f"GrindFrame{i}", (x - 0.12, 0.55, 0.09), (x + 0.12, 0.75, 0.45), M["wooddark"] if ft else M["metal"])
        wheel = cylinder(coll, f"GrindWheel{i}", (0.0, 0.0), 0.2, -0.04, 0.04, M["plaster"], 12)
        wheel.data.transform(Matrix.Rotation(math.pi / 2, 4, "Y"))
        wheel.location = to_blender((x, 0.65, 0.55))
        slot(coll, f"#Slot#Sharpen_{i}", (x, 0.35, 0.09), (x, 0.65, 0.09))
    # scratching posts (right side)
    n_scratch = 3 if ft else 2
    for i in range(n_scratch):
        y = 0.7 + i * 0.55
        cylinder(coll, f"ScratchPost{i}", (2.65, y), 0.09, 0.09, 1.25, M["woodlight"] if ft else M["metal"], 8)
        box(coll, f"ScratchPad{i}", (2.55, y - 0.1, 0.3), (2.58, y + 0.1, 1.0), M["thatch"] if ft else M["accent"])
        slot(coll, f"#Slot#Scratch_{i}", (2.4, y, 0.09), (2.65, y, 0.09))
    # tail-painting chair with paint pots and the decal board
    box(coll, "PaintChair", (1.3, 1.25, 0.09), (1.7, 1.6, 0.35), M["wood"] if ft else M["paint"])
    box(coll, "PaintChairBack", (1.3, 1.55, 0.35), (1.7, 1.62, 0.75), M["wood"] if ft else M["paint"])
    for k, (x, c) in enumerate(((1.1, "cap"), (1.9, "accent"), (1.95, "leaf"))):
        cylinder(coll, f"PaintPot{k}", (x, 1.35 + 0.1 * k), 0.06, 0.09, 0.22, M[c], 8)
    node(coll, "#GymDecalIcon", [box(coll, "DecalBoard", (1.25, 1.66, 0.85), (1.75, 1.7, 1.25), M["plaster"])],
         (1.5, 1.68, 1.05))
    slot(coll, "#Slot#Detail_0", (1.5, 1.4, 0.35), (1.5, 0.0, 0.35))
    # faction extra: Folktails rest bench; Iron Teeth weight area (barbells and a punching bag)
    if ft:
        box(coll, "RestBench", (0.25, 1.6, 0.3), (0.95, 1.85, 0.36), M["woodlight"])
        for k, x in enumerate((0.32, 0.88)):  # nothing floats
            box(coll, f"RestBenchLeg{k}", (x - 0.03, 1.69, 0.0), (x + 0.03, 1.76, 0.3), M["wooddark"])
        for k, x in enumerate((0.45, 0.75)):
            slot(coll, f"#Slot#Seat_{k}", (x, 1.72, 0.36), (x, 0.0, 0.36))
    else:
        for k, (x, y) in enumerate(((0.4, 1.4), (0.85, 1.4), (0.6, 1.9))):
            rod(coll, f"Barbell{k}", x - 0.2, x + 0.2, y, 0.13, 0.015, M["metal"], 6)
            for sx in (-0.18, 0.18):
                cylinder(coll, f"Plate{k}_{sx}", (x + sx, y), 0.06, 0.09, 0.17, M["paint"], 8)
            slot(coll, f"#Slot#Exercise_{k}", (x, y + 0.2, 0.09), (x, 0.0, 0.09))
        cylinder(coll, "PunchBag", (2.25, 0.5), 0.12, 0.55, 1.2, M["accent"], 10)  # under Rafter2
        cylinder(coll, "PunchChain", (2.25, 0.5), 0.01, 1.2, 1.9, M["metal"], 4)  # nothing floats: reaches the ground through touching parts
    # jogging lane along the back
    box(coll, "Lane", (0.2, 2.4, 0.06), (2.8, 2.8, 0.08), M["wooddark"] if ft else M["metal"])
    walk_slot(coll, "#Slot#Jog_0", (0.3, 2.5, 0.08), (2.5, 2.5, 0.08))
    walk_slot(coll, "#Slot#Jog_1", (2.5, 2.7, 0.08), (0.3, 2.7, 0.08))
    box(coll, "WaterBarrel", (0.15, 2.0, 0.06), (0.4, 2.3, 0.4), M["wood"] if ft else M["paint"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))



# ---- roof kit: 3x3x1 pieces that stack on any roof-ready building (Gym, Open-Air Ward, Bathhouse, stock Barrack).
# Local z=0 is the top of the building below; every piece starts with an eave frame so it reads as one building.
def roof_base(coll, f, M, ft, full):
    frame_beams(coll, "Eave", -0.05, -0.05, 3.05, 3.05, 0.1, M, ft)
    if not full:
        for i, (x, y) in enumerate(((0.1, 0.1), (2.9, 0.1), (0.1, 2.9), (2.9, 2.9))):
            box(coll, f"Stub{i}", (x - 0.06, y - 0.06, 0.0), (x + 0.06, y + 0.06, 0.4), M["wood"] if ft else M["paint"])
    return full


def roof_gable(coll, f, full=True):
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    gable_roof(coll, "Roof", -0.15, 3.15, -0.2, 3.2, 0.08, 0.9, M, ft)
    for k, x in enumerate((0.0, 3.0)):
        gable_slab(coll, f"Gable{k}", x, 1 if x < 1.5 else -1, ((0.0, 0.1), (3.0, 0.1), (1.5, 0.86)), M["plaster"] if ft else M["accent"])
    box(coll, "GableWindow", (-0.02, 1.35, 0.3), (-0.005, 1.65, 0.55), M["glass"])  # proud of the gable: no z-fight


def roof_hip(coll, f, full=True):
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    roof = cone(coll, "Roof", (1.5, 1.5), 2.3, 0.12, 0.08, 1.0, M["thatch"], 4)
    roof.data.transform(Matrix.Translation(to_blender((1.5, 1.5, 0))) @ Matrix.Rotation(math.pi / 4, 4, "Z")
                        @ Matrix.Translation(-to_blender((1.5, 1.5, 0))))  # square to the building, not a diamond
    cylinder(coll, "Finial", (1.5, 1.5), 0.06, 0.95, 1.2, M["cap"] if ft else M["metal"], 6)


def roof_tent(coll, f, full=True):
    """Round pointed canvas roof on a short drum, like a big market tent."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    cylinder(coll, "Drum", (1.5, 1.5), 1.45, 0.06, 0.19, M["wooddark"] if ft else M["metal"], 12)
    cone(coll, "Canvas", (1.5, 1.5), 1.65, 0.05, 0.2, 1.1, M["plaster"] if ft else M["accent"], 12)
    cylinder(coll, "Valance", (1.5, 1.5), 1.64, 0.1, 0.2, M["cap"] if ft else M["plaster"], 12)  # hangs from the canvas edge
    for i, (x, y, _) in enumerate(ring_of(12, (1.5, 1.5), 1.5, 0)):  # ties from the drum up to the eave
        box(coll, f"Tie{i}", (x - 0.025, y - 0.025, 0.06), (x + 0.025, y + 0.025, 0.24), M["wooddark"] if ft else M["metal"])
    rod(coll, "FlagPole", 1.49, 1.51, 1.5, 1.05, 0.02, M["wooddark"], 4)
    cylinder(coll, "Pole", (1.5, 1.5), 0.02, 1.05, 1.45, M["wooddark"], 4)
    box(coll, "Flag", (1.52, 1.49, 1.25), (1.82, 1.51, 1.42), M["cap"] if ft else M["accent"])


def roof_sawtooth(coll, f, full=True):
    """Three sloped strips with glass on the steep side, like a workshop roof."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    for k in range(3):
        y0, y1 = k * 1.0, k * 1.0 + 1.0
        slant_roof(coll, f"Tooth{k}", -0.1, 3.1, y0, y1, 0.1, 0.65, M["thatch"])
        box(coll, f"Glass{k}", (0.1, y1 + 0.005, 0.27), (2.9, y1 + 0.025, 0.6), M["glass"])  # on the rib's steep face, above the next strip's edge
        box(coll, f"Rib{k}", (-0.1, y1 - 0.06, 0.1), (3.1, y1 + 0.005, 0.68), M["wooddark"] if ft else M["metal"])  # proud of the strip: no z-fight


def roof_garden(coll, f, full=True):
    """Flat roof with a planted bed, shrubs and a bench: a garden on top of the building."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    box(coll, "Deck", (0.0, 0.0, 0.0), (3.0, 3.0, 0.12), M["plank"])
    box(coll, "Soil", (0.2, 0.2, 0.12), (2.8, 2.8, 0.16), M["dirt"])
    for i, (x0, y0, x1, y1) in enumerate(((0.0, 0.0, 3.0, 0.12), (0.0, 2.88, 3.0, 3.0), (0.0, 0.0, 0.12, 3.0),
                                         (2.88, 0.0, 3.0, 3.0))):
        box(coll, f"Rim{i}", (x0, y0, 0.12), (x1, y1, 0.32), M["wood"] if ft else M["paint"])
    for i, (x, y) in enumerate(((0.6, 0.6), (2.4, 0.6), (0.6, 2.4), (2.4, 2.4), (1.5, 2.2))):
        if ft:
            blob(coll, f"Shrub{i}", (x, y, 0.16), (0.32, 0.32, 0.3), M["leaf"], 800 + i)
        else:
            leaf_cube(coll, f"Shrub{i}", (x - 0.28, y - 0.28, 0.16), (x + 0.28, y + 0.28, 0.5), M["leaf"])
    box(coll, "Bench", (1.05, 1.0, 0.3), (1.95, 1.25, 0.36), M["woodlight"])
    for k, x in enumerate((1.12, 1.88)):  # nothing floats
        box(coll, f"BenchLeg{k}", (x - 0.03, 1.09, 0.12), (x + 0.03, 1.16, 0.3), M["wooddark"])



# ---- wall kit: 1x1x2 panels along the front edge of a tile (rotate to pick the side). They occupy only "Top", so they
# can go inside the tiles of the Beaver Gym and the Open-Air Ward, whose blocks leave "Top" free, or on open ground.
def wall_frame(coll, f, M, ft, full, name="Frame"):
    post = M["wood"] if ft else M["paint"]
    for k, x in enumerate((0.0, 0.88)):
        box(coll, f"{name}Post{k}", (x, 0.0, 0.08 if full else 0.0), (x + 0.12, 0.12, 1.86 if full else 0.8), post)  # between sill and top: no shared faces (0.37.0)
    if full:
        box(coll, f"{name}Top", (0.0, 0.0, 1.86), (1.0, 0.12, 1.98), M["wooddark"] if ft else M["accent"])
        box(coll, f"{name}Sill", (0.0, 0.0, 0.0), (1.0, 0.12, 0.08), M["wooddark"] if ft else M["metal"])
    return full


def panel(coll, name, x0, x1, z0, z1, M, ft):
    box(coll, name, (x0, 0.03, z0), (x1, 0.09, z1), M["plank"] if ft else M["accent"])


def wall_plank(coll, f, full=True):
    M = mats(f)
    ft = f == "Folktails"
    if not wall_frame(coll, f, M, ft, full):
        return
    panel(coll, "Panel", 0.12, 0.88, 0.08, 1.86, M, ft)
    box(coll, "MidRail", (0.12, 0.0, 0.9), (0.88, 0.12, 0.98), M["wooddark"] if ft else M["metal"])


def wall_window(coll, f, full=True):
    M = mats(f)
    ft = f == "Folktails"
    if not wall_frame(coll, f, M, ft, full):
        return
    panel(coll, "Lower", 0.12, 0.88, 0.08, 0.8, M, ft)
    panel(coll, "Upper", 0.12, 0.88, 1.55, 1.86, M, ft)
    box(coll, "Glass", (0.2, 0.05, 0.85), (0.8, 0.07, 1.5), M["glass"])
    box(coll, "Mullion", (0.47, 0.0, 0.8), (0.53, 0.12, 1.55), M["wooddark"] if ft else M["metal"])
    box(coll, "WindowSill", (0.12, -0.06, 0.76), (0.88, 0.14, 0.82), M["wooddark"] if ft else M["metal"])
    if ft:
        box(coll, "FlowerBox", (0.2, -0.16, 0.6), (0.8, -0.02, 0.76), M["plank"])
        blob(coll, "Flowers", (0.5, -0.09, 0.76), (0.28, 0.07, 0.08), M["leaf"], 900)


def wall_door(coll, f, full=True):
    M = mats(f)
    ft = f == "Folktails"
    if not wall_frame(coll, f, M, ft, full):
        return
    panel(coll, "Above", 0.12, 0.88, 1.35, 1.86, M, ft)
    box(coll, "Door", (0.18, 0.04, 0.08), (0.82, 0.08, 1.3), M["woodlight"] if ft else M["plank"])
    for k, z in enumerate((0.3, 1.05)):
        box(coll, f"Hinge{k}", (0.2, 0.0, z), (0.45, 0.04, z + 0.05), M["metal"])
    cylinder(coll, "Knob", (0.72, -0.01), 0.03, 0.62, 0.68, M["metal"], 6)
    box(coll, "DoorLamp", (0.85, -0.12, 1.4), (0.97, 0.0, 1.55), M["glass"])


def wall_arch(coll, f, full=True):
    """Open archway: a beam frame with curved corner pieces, nothing in the middle."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_frame(coll, f, M, ft, full):
        return
    panel(coll, "Above", 0.12, 0.88, 1.5, 1.86, M, ft)
    for k, (x, sgn) in enumerate(((0.12, 1), (0.88, -1))):
        for i in range(4):
            a = i * math.pi / 8
            w = 0.22 * (1 - math.cos(a))
            box(coll, f"Arch{k}_{i}", (min(x - (0.01 + 0.003 * i) * sgn, x + sgn * (0.22 - w)), 0.03 - 0.003 * (i + 1), 1.5 - 0.22 * math.sin(a + math.pi / 8)),
                (max(x - (0.01 + 0.003 * i) * sgn, x + sgn * (0.22 - w)), 0.09 + 0.003 * (i + 1), 1.52 + 0.003 * i), M["wooddark"] if ft else M["metal"])


def wall_banner(coll, f, full=True):
    """Panel with a picture the player chooses (stock Banners decal). The '#WallBanner' quad copies the stock
    SquareBanner '#display' quad: 5 vertices, Paper material, UVs in the u 0.5-1, v 0-0.5 quarter."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_frame(coll, f, M, ft, full):
        return
    panel(coll, "Panel", 0.12, 0.88, 0.08, 1.86, M, ft)
    bm = bmesh.new()
    corners = [(0.15, -0.01, 1.75), (0.85, -0.01, 1.75), (0.5, -0.01, 1.05), (0.15, -0.01, 0.35), (0.85, -0.01, 0.35)]
    vs = [bm.verts.new(c) for c in corners]
    for a, b, c in ((0, 1, 2), (1, 4, 2), (4, 3, 2), (3, 0, 2)):
        bm.faces.new((vs[a], vs[b], vs[c]))
    o = add_obj(coll, "#WallBanner", bm, M["paper"])
    uv = o.data.uv_layers.active.data
    for poly in o.data.polygons:
        for li in poly.loop_indices:
            vi = o.data.loops[li].vertex_index
            x, _, z = corners[vi]
            uv[li].uv = (0.5 + (x - 0.15) / 0.7 * 0.5, (z - 0.35) / 1.4 * 0.5)
    box(coll, "BannerRod", (0.1, -0.06, 1.76), (0.9, -0.02, 1.8), M["wooddark"] if ft else M["metal"])


def wall_trellis(coll, f, full=True):
    """Lattice with climbing vines: a see-through green wall."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_frame(coll, f, M, ft, full):
        return
    for i in range(4):
        z = 0.3 + i * 0.4
        box(coll, f"Lath{i}", (0.12, 0.05, z), (0.88, 0.08, z + 0.04), M["woodlight"])
    for i in range(3):
        x = 0.3 + i * 0.2
        box(coll, f"Stile{i}", (x, 0.05, 0.08), (x + 0.04, 0.08, 1.86), M["woodlight"])
    if ft:  # stems from the ground and one climbing mass that thins upward (review 2026-12-20)
        for k, x in enumerate((0.25, 0.6)):
            cylinder(coll, f"Stem{k}", (x, 0.04), 0.015, 0.0, 1.5, M["wooddark"], 4)
        for i, (x, z, r) in enumerate(((0.25, 0.15, 0.2), (0.55, 0.2, 0.2), (0.78, 0.25, 0.16), (0.3, 0.55, 0.19),
                                       (0.62, 0.65, 0.18), (0.4, 0.95, 0.16), (0.7, 1.1, 0.14), (0.35, 1.35, 0.12),
                                       (0.62, 1.5, 0.1))):
            blob(coll, f"Vine{i}", (x, 0.07, z), (r, 0.06, r), M["leaf"], 910 + i)
    else:  # espalier: a clipped green band along every lath
        for i in range(4):
            z = 0.3 + i * 0.4
            leaf_cube(coll, f"Vine{i}", (0.14, 0.02, z - 0.06), (0.86, 0.11, z + 0.1), M["leaf"])


def supply_tank(coll, f, full=True):
    """2x2x1 open-top supply vat; the game draws the liquid plane inside (StockpilePlaneVisualizerSpec, Liquid 2x2)."""
    M = mats(f)
    ft = f == "Folktails"
    stave = M["plank"] if ft else M["metal"]
    hoop = M["metal"] if ft else M["paint"]
    for i, (x, y) in enumerate([(0.08, 0.08), (1.92, 0.08), (0.08, 1.92), (1.92, 1.92)]):
        box(coll, f"Post{i}", (x - 0.07, y - 0.07, 0), (x + 0.07, y + 0.07, 0.92 if full else 0.45), M["wooddark"])
    if not full:
        return
    plinth(coll, f, 0.0, 0.0, 2.0, 2.0)
    box(coll, "Floor", (0.1, 0.1, 0.07), (1.9, 1.9, 0.12), M["wooddark"])
    for n, (a, b) in {"WallS": ((0.06, 0.02), (1.94, 0.1)), "WallN": ((0.06, 1.9), (1.94, 1.98)),
                      "WallW": ((0.02, 0.06), (0.1, 1.94)), "WallE": ((1.9, 0.06), (1.98, 1.94))}.items():
        box(coll, n, (a[0], a[1], 0.07), (b[0], b[1], 0.88), stave)
    for k, z in enumerate((0.25, 0.65)):
        box(coll, f"HoopS{k}", (0.0, 0.0, z), (2.0, 0.03, z + 0.05), hoop)
        box(coll, f"HoopN{k}", (0.0, 1.97, z), (2.0, 2.0, z + 0.05), hoop)
        box(coll, f"HoopW{k}", (0.0, 0.0, z), (0.03, 2.0, z + 0.05), hoop)
        box(coll, f"HoopE{k}", (1.97, 0.0, z), (2.0, 2.0, z + 0.05), hoop)
    box(coll, "Tap", (0.9, 0.0, 0.18), (1.1, 0.06, 0.3), M["metal"])
    if not ft:
        box(coll, "Gauge", (1.5, 0.0, 0.3), (1.62, 0.04, 0.8), M["glass"])


def supply_shed(coll, f, full=True):
    """2x2x1 fenced pile yard with a corner awning; the game draws the piles (StockpileGoodPileVisualizerSpec)."""
    M = mats(f)
    ft = f == "Folktails"
    post = M["wood"] if ft else M["paint"]
    pts = [(0.06, 0.06), (1.94, 0.06), (0.06, 1.94), (1.94, 1.94), (0.06, 1.0), (1.94, 1.0)]
    for i, (x, y) in enumerate(pts):
        box(coll, f"Post{i}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, 0.55 if full else 0.3), post)
    if not full:
        return
    plinth(coll, f, 0.0, 0.0, 2.0, 2.0, 0.05)
    for k, z in enumerate((0.22, 0.46)):
        box(coll, f"RailN{k}", (0.02, 1.9, z), (1.98, 1.98, z + 0.06), M["plank"])
        box(coll, f"RailW{k}", (0.02, 0.02, z), (0.1, 1.98, z + 0.06), M["plank"])
        box(coll, f"RailE{k}", (1.9, 0.02, z), (1.98, 1.98, z + 0.06), M["plank"])
    box(coll, "SignPost", (0.15, 0.0, 0.0), (0.21, 0.06, 0.75), post)
    box(coll, "Sign", (0.05, 0.0, 0.62), (0.45, 0.04, 0.8), M["paper"] if ft else M["accent"])


def fix_names(path):
    """Strip Blender's '.001' suffixes from '#' node names inside an exported .timbermesh (zlib + protobuf)."""
    import zlib
    from timbermesh_blender_plugin import model_pb2
    m = model_pb2.Model()
    with open(path, "rb") as fh:
        m.ParseFromString(zlib.decompress(fh.read()))
    changed = False
    for n in m.nodes:
        if n.name.startswith("#"):
            base = re.sub(r"\.\d{3}$", "", n.name)
            if base != n.name:
                n.name, changed = base, True
    if changed:
        with open(path, "wb") as fh:
            fh.write(zlib.compress(m.SerializeToString()))


def by_faction(ft, it):
    return lambda coll, f, full=True: (it if f == "IronTeeth" else ft)(coll, f, full)


def underground_store(coll, f, full=True, kind="Cistern"):
    """1x1 underground water cistern (water only, an aqueduct door on top). A stone-lined shaft one tile
    deep, styled after the stock UndergroundPile pit; on top a stone curb, a grated cover over the water and, on the front
    edge where haulers reach in, an arched aqueduct portal with a sluice gate and its hand wheel. Kept low (<= 0.32) so it
    fits under the building it feeds."""
    M = mats(f)
    ft = f == "Folktails"
    for n, (a, b) in {"CurbS": ((0.0, 0.0), (1.0, 0.08)), "CurbN": ((0.0, 0.92), (1.0, 1.0)),
                      "CurbW": ((0.0, 0.08), (0.08, 0.92)), "CurbE": ((0.92, 0.08), (1.0, 0.92))}.items():
        box(coll, n, (a[0], a[1], -0.2 if full else -0.1), (b[0], b[1], (0.015 if kind == "Valve" else 0.08) if full else 0.04), M["stone"])
    if not full:
        return
    box(coll, "Floor", (0.04, 0.04, -1.0), (0.96, 0.96, -0.95), M["stone"])
    for n, (a, b) in {"WallS": ((0.04, 0.0), (0.96, 0.05)), "WallN": ((0.04, 0.95), (0.96, 1.0)),
                      "WallW": ((0.0, 0.04), (0.05, 0.96)), "WallE": ((0.95, 0.04), (1.0, 0.96))}.items():
        box(coll, n, (a[0], a[1], -0.96), (b[0], b[1], -0.2), M["stone"])
    frame = M["wooddark"] if ft else M["metal"]  # faction frame on the cover, so Folktails and Iron Teeth tell apart from above
    for n, (a, b) in {"FrameS": ((0.0, 0.0), (1.0, 0.06)), "FrameN": ((0.0, 0.94), (1.0, 1.0)),
                      "FrameW": ((0.0, 0.06), (0.06, 0.94)), "FrameE": ((0.94, 0.06), (1.0, 0.94))}.items():
        box(coll, n, (a[0], a[1], 0.015 if kind != "Cistern" else 0.08), (b[0], b[1], 0.035 if kind != "Cistern" else 0.1), frame)
    if not ft:
        box(coll, "Stripe", (0.06, 0.0, 0.03 if kind != "Cistern" else 0.1), (0.94, 0.03, 0.035 if kind != "Cistern" else 0.105), M["paint"])
    if kind in ("Larder", "Bin"):  # dry stores: goods on the floor, a flat trapdoor that covers the tile to the corners
        if kind == "Larder":
            for k, (x, y) in enumerate([(0.08, 0.08), (0.5, 0.1), (0.1, 0.5)]):
                store_crate(coll, f"Crate{k}", x, y, -0.95, 0.38, 0.32, M, ft)
            sack(coll, "Sack", (0.72, 0.7, -0.95), 0.16, M, 561)
        else:
            for k in range(6):
                rod(coll, f"Log{k}", 0.08, 0.92, 0.18 + (k % 3) * 0.3, -0.84 + (k // 3) * 0.2, 0.11, M["wood"], 10)
        box(coll, "Deck", (0.0, 0.0, -0.2), (1.0, 1.0, 0.0), M["stone"])
        boards = M["plank"] if ft else M["woodlight"]
        if kind == "Larder":  # one trapdoor, boards front to back, two straps and a ring
            for k in (0, 1, 3, 4):  # one board left out: the sacks below show through the gap
                box(coll, f"Board{k}", (0.02 + k * 0.193, 0.02, 0.0), (0.19 + k * 0.193, 0.98, 0.02), boards)
            for k, y in enumerate((0.3, 0.7)):
                sack(coll, f"GapSack{k}", (0.5, y, -0.25), 0.1, M, 590 + k)
            for k, y in enumerate((0.18, 0.82)):
                box(coll, f"Strap{k}", (0.02, y - 0.04, 0.02), (0.98, y + 0.04, 0.03), M["metal"])
            cylinder(coll, "Ring", (0.5, 0.5), 0.07, 0.02, 0.03, M["metal"], 10)
        else:  # two-leaf cellar doors, boards side to side, a centre seam and a ring on each leaf
            for k in range(5):
                box(coll, f"Board{k}", (0.02, 0.02 + k * 0.193, 0.0), (0.98, 0.19 + k * 0.193, 0.02), M["wooddark"] if ft else M["wood"])
            box(coll, "Seam", (0.485, 0.02, 0.02), (0.515, 0.98, 0.03), M["metal"])
            for k, x in enumerate((0.1, 0.9)):
                box(coll, f"Hinge{k}", (x - 0.06, 0.1, 0.02), (x + 0.06, 0.9, 0.03), M["metal"])
            for k, x in enumerate((0.4, 0.6)):
                cylinder(coll, f"Ring{k}", (x, 0.5), 0.05, 0.02, 0.03, M["metal"], 10)
        return
    box(coll, "Water", (0.05, 0.05, -0.95), (0.95, 0.95, -0.12), M["water"])
    if kind == "Valve":  # flat round valve cover flush with the ground, like a water-main connection
        # Everything stays under 0.035 so it never shows through the building on top; a square plate covers the
        # whole tile to the corners, with the round valve drawn on it as a slightly raised inlay.
        import math
        box(coll, "Plate", (0.0, 0.0, -0.2), (1.0, 1.0, 0.015), M["stone"])
        cylinder(coll, "Flange", (0.5, 0.5), 0.42, 0.015, 0.025, M["metal"], 24)
        cylinder(coll, "Cover", (0.5, 0.5), 0.34, 0.025, 0.03, M["metal"], 24)
        for k in range(8):  # bolts round the flange
            a = math.tau * k / 8
            cylinder(coll, f"Bolt{k}", (0.5 + 0.38 * math.cos(a), 0.5 + 0.38 * math.sin(a)), 0.025, 0.025, 0.035, M["wooddark"], 6)
        for k in range(16):  # hand wheel rim, laid flat
            a = math.tau * k / 16
            cylinder(coll, f"Rim{k}", (0.5 + 0.2 * math.cos(a), 0.5 + 0.2 * math.sin(a)), 0.03, 0.03, 0.035, M["paint"], 6)
        box(coll, "Spoke0", (0.3, 0.48, 0.03), (0.7, 0.52, 0.035), M["paint"])
        box(coll, "Spoke1", (0.48, 0.3, 0.03), (0.52, 0.7, 0.035), M["paint"])
        cylinder(coll, "Hub", (0.5, 0.5), 0.05, 0.03, 0.035, M["metal"], 10)
        return
    # grated cover over the back of the shaft: the water shows between the bars
    for k in range(5):
        box(coll, f"Bar{k}", (0.12 + k * 0.17, 0.4, 0.02), (0.18 + k * 0.17, 0.9, 0.06), M["metal"])
    box(coll, "BarFrame", (0.08, 0.36, 0.0), (0.92, 0.42, 0.07), M["metal"])
    # aqueduct portal on the front edge: two piers, a stone arch, a sluice gate and its wheel
    box(coll, "PierL", (0.12, 0.04, 0.0), (0.26, 0.34, 0.2), M["stone"])
    box(coll, "PierR", (0.74, 0.04, 0.0), (0.88, 0.34, 0.2), M["stone"])
    import math
    for k in range(7):  # voussoirs of a half arch spanning the piers
        a0, a1 = math.pi * k / 7, math.pi * (k + 1) / 7
        cx, cz = 0.5 - 0.3 * math.cos((a0 + a1) / 2), 0.2 + 0.1 * math.sin((a0 + a1) / 2)
        box(coll, f"Arch{k}", (cx - 0.055, 0.04, cz - 0.04), (cx + 0.055, 0.34, cz + 0.05), M["stone"])
    box(coll, "Keystone", (0.45, 0.02, 0.27), (0.55, 0.36, 0.33), M["stone"])
    box(coll, "Gate", (0.27, 0.16, 0.0), (0.73, 0.2, 0.22), M["plank"] if ft else M["paint"])
    for k, z in enumerate((0.06, 0.15)):
        box(coll, f"GateBand{k}", (0.27, 0.15, z), (0.73, 0.21, z + 0.025), M["metal"])
    box(coll, "Spindle", (0.48, 0.17, 0.22), (0.52, 0.21, 0.31), M["metal"])
    cylinder(coll, "Wheel", (0.5, 0.19), 0.07, 0.31, 0.33, M["metal"], 10)


def underground_cap(coll, f, kind="Cistern"):
    """Cap the game shows in the underground layer view, in the stock UndergroundPile.Underground style (a dark frame with
    slats on DirtUnderground), with water in the middle so the cistern is easy to spot and click there."""
    M = mats(f)
    for n, (a, b) in {"RimS": ((0.0, 0.0), (1.0, 0.08)), "RimN": ((0.0, 0.92), (1.0, 1.0)),
                      "RimW": ((0.0, 0.08), (0.08, 0.92)), "RimE": ((0.92, 0.08), (1.0, 0.92))}.items():
        box(coll, n, (a[0], a[1], -0.17), (b[0], b[1], -0.13), M["ugdirt"])
    for k, y in enumerate((0.25, 0.75)):
        box(coll, f"Slat{k}", (0.08, y - 0.04, -0.17), (0.92, y + 0.04, -0.14), M["ugdirt"])
    box(coll, "Mark", (0.2, 0.34, -0.17), (0.8, 0.66, -0.14), M["water"] if kind in ("Cistern", "Valve") else M["plank"])


def roof_cistern(coll, f, full=True):
    """1x1 rooftop water tank (cisterns can also sit on top of the building they feed). Folktails: a
    hooped wooden vat on a timber stand with a lid; Iron Teeth: a riveted metal drum on a steel frame with a cone cap.
    Both have a downpipe on the front corner that drops to the roof, the way the water reaches the building."""
    M = mats(f)
    ft = f == "Folktails"
    for k, (x, y) in enumerate([(0.18, 0.18), (0.82, 0.18), (0.18, 0.82), (0.82, 0.82)]):
        box(coll, f"Leg{k}", (x - 0.04, y - 0.04, 0), (x + 0.04, y + 0.04, 0.3 if full else 0.15), M["wood" if ft else "metal"])
    if not full:
        return
    box(coll, "Deck", (0.12, 0.12, 0.26), (0.88, 0.88, 0.32), M["wood" if ft else "metal"])
    for k, (a, b) in enumerate([((0.14, 0.17), (0.86, 0.19)), ((0.14, 0.81), (0.86, 0.83))]):
        box(coll, f"Brace{k}", (a[0], a[1], 0.12), (b[0], b[1], 0.16), M["wood" if ft else "metal"])
    if ft:
        cylinder(coll, "Vat", (0.5, 0.5), 0.34, 0.32, 0.8, M["plank"], 16)
        for k, z in enumerate((0.38, 0.56, 0.74)):
            cylinder(coll, f"Hoop{k}", (0.5, 0.5), 0.355, z, z + 0.035, M["metal"], 16)
        cylinder(coll, "Lid", (0.5, 0.5), 0.37, 0.8, 0.85, M["wooddark"], 16)
        cylinder(coll, "Knob", (0.5, 0.5), 0.05, 0.85, 0.9, M["cap"], 8)
    else:
        cylinder(coll, "Drum", (0.5, 0.5), 0.34, 0.32, 0.78, M["paint"], 16)
        for k, z in enumerate((0.34, 0.55, 0.76)):
            cylinder(coll, f"Band{k}", (0.5, 0.5), 0.355, z - 0.02, z + 0.02, M["metal"], 16)
        cone(coll, "Cap", (0.5, 0.5), 0.36, 0.08, 0.78, 0.92, M["metal"], 16)
        rivets(coll, "Rivet", [p[:2] for p in ring_of(8, (0.5, 0.5), 0.36, 0)], 0.65, M["metal"])
    # downpipe from the tank to the roof on the front-right corner
    cylinder(coll, "Pipe", (0.8, 0.2), 0.035, 0.0, 0.5, M["metal"], 8)
    box(coll, "Spout", (0.62, 0.17, 0.44), (0.8, 0.23, 0.5), M["metal"])


def side_cistern(coll, f, full=True):
    """1x1x2 side tank in the shape of a pet water bottle hung on a cage: a tall round
    tank held to a back board by two straps, a domed cap, a sight strip that shows the water inside, and at the
    bottom a tapered neck with a feed pipe that turns into the wall behind it (local +Y)."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wood" if ft else "metal"]
    box(coll, "Board", (0.12, 0.9, 0), (0.88, 1.0, 1.9 if full else 0.6), frame)
    box(coll, "Plinth", (0.15, 0.2, 0), (0.85, 0.9, 0.12), M["stone"] if ft else M["metal"])
    if not full:
        return
    c, r = (0.5, 0.56), 0.33
    body = M["plank"] if ft else M["paint"]
    cone(coll, "Neck", c, 0.12, r, 0.3, 0.5, body, 16)  # bottle neck, wide side up
    cylinder(coll, "Body", c, r, 0.5, 1.65, body, 16)
    cone(coll, "Shoulder", c, r, 0.2, 1.65, 1.78, body, 16)
    cylinder(coll, "Cap", c, 0.2, 1.78, 1.86, M["wooddark" if ft else "metal"], 12)
    cylinder(coll, "CapKnob", c, 0.06, 1.86, 1.92, M["cap"], 8)
    # sight strip: the "see-through" part of the bottle, showing the water level
    box(coll, "Sight", (c[0] - 0.05, c[1] - r - 0.015, 0.62), (c[0] + 0.05, c[1] - r + 0.03, 1.5), M["water"])
    box(coll, "SightFrame", (c[0] - 0.07, c[1] - r - 0.02, 1.5), (c[0] + 0.07, c[1] - r + 0.03, 1.54), M["metal"])
    box(coll, "SightFrame2", (c[0] - 0.07, c[1] - r - 0.02, 0.58), (c[0] + 0.07, c[1] - r + 0.03, 0.62), M["metal"])
    for k, z in enumerate((0.62, 1.12, 1.55) if ft else (0.7, 1.45)):
        cylinder(coll, f"Hoop{k}", c, r + 0.02, z - 0.025, z + 0.025, M["metal"], 16)
    for k, z in enumerate((0.85, 1.4)):  # straps from the tank to the board
        box(coll, f"StrapL{k}", (0.15, 0.6, z - 0.04), (0.2, 0.92, z + 0.04), M["metal"])
        box(coll, f"StrapR{k}", (0.8, 0.6, z - 0.04), (0.85, 0.92, z + 0.04), M["metal"])
    if not ft:
        rivets(coll, "Rivet", [p[:2] for p in ring_of(8, c, r + 0.025, 0)], 1.1, M["metal"])
    # feed pipe: down from the neck, then back into the wall behind
    cylinder(coll, "Pipe", c, 0.05, 0.16, 0.32, M["metal"], 8)
    box(coll, "PipeRun", (c[0] - 0.05, c[1] - 0.05, 0.14), (c[0] + 0.05, 1.0, 0.22), M["metal"])
    cylinder(coll, "Valve", (c[0], 0.8), 0.07, 0.22, 0.25, M["cap"], 8)


def store_crate(coll, name, x0, y0, z0, s, h, M, ft):
    """Plank crate: a body, edge battens on the four upright corners and a band round the top, like stock crates."""
    body, trim = (M["plank"], M["wooddark"]) if ft else (M["woodlight"], M["metal"])
    box(coll, name, (x0, y0, z0), (x0 + s, y0 + s, z0 + h), body)
    for k, (x, y) in enumerate([(x0, y0), (x0 + s - 0.04, y0), (x0, y0 + s - 0.04), (x0 + s - 0.04, y0 + s - 0.04)]):
        box(coll, f"{name}Post{k}", (x - 0.01, y - 0.01, z0), (x + 0.05, y + 0.05, z0 + h), trim)
    box(coll, f"{name}Band", (x0 - 0.01, y0 - 0.01, z0 + h - 0.05), (x0 + s + 0.01, y0 + s + 0.01, z0 + h), trim)
    box(coll, f"{name}Mid", (x0 - 0.005, y0 - 0.005, z0 + h * 0.45), (x0 + s + 0.005, y0 + s + 0.005, z0 + h * 0.55), trim)


def sack(coll, name, c, r, M, seed):
    """A tied grain sack: a squat body, a pinched neck and a tie."""
    burlap = M["cap"] if "Folktails" in M["cap"].name else M["dirt"]  # tan sackcloth, not white paper
    blob(coll, name, (c[0], c[1], c[2] + r * 0.8), (r, r * 0.9, r * 0.8), burlap, seed)
    cone(coll, f"{name}Neck", (c[0], c[1]), r * 0.35, r * 0.18, c[2] + r * 1.45, c[2] + r * 1.8, burlap, 8)
    cylinder(coll, f"{name}Tie", (c[0], c[1]), r * 0.22, c[2] + r * 1.5, c[2] + r * 1.58, M["wooddark"], 8)


def pallet(coll, name, z0, M, ft):
    wood = M["woodlight"] if ft else M["wood"]
    for k, y in enumerate((0.1, 0.45, 0.8)):
        box(coll, f"{name}Block{k}", (0.08, y, z0), (0.92, y + 0.1, z0 + 0.07), M["wooddark"])
    for k in range(5):
        x = 0.06 + k * 0.18
        box(coll, f"{name}Deck{k}", (x, 0.06, z0 + 0.07), (x + 0.15, 0.94, z0 + 0.11), wood)


def crate_stack(coll, f, full=True):
    """1x1 pile of three crates (boxes for pileable goods)."""
    M = mats(f)
    ft = f == "Folktails"
    pallet(coll, "Pallet", 0.0, M, ft)
    if not full:
        return
    store_crate(coll, "CrateA", 0.07, 0.08, 0.11, 0.42, 0.34, M, ft)
    store_crate(coll, "CrateB", 0.52, 0.1, 0.11, 0.4, 0.3, M, ft)
    store_crate(coll, "CrateC", 0.12, 0.5, 0.11, 0.44, 0.36, M, ft)
    store_crate(coll, "CrateTop", 0.25, 0.25, 0.47, 0.42, 0.34, M, ft)
    sack(coll, "Sack", (0.75, 0.72, 0.11), 0.14, M, 501)


def pallet_load(coll, f, full=True):
    """1x1 pallet of sacks and a crate, roped down (pallets)."""
    M = mats(f)
    ft = f == "Folktails"
    pallet(coll, "Pallet", 0.0, M, ft)
    if not full:
        return
    for k, (x, y) in enumerate([(0.28, 0.28), (0.72, 0.28), (0.28, 0.72)]):
        sack(coll, f"Sack{k}", (x, y, 0.11), 0.17, M, 520 + k)
    sack(coll, "SackTop", (0.42, 0.45, 0.33), 0.15, M, 530)
    store_crate(coll, "Crate", 0.55, 0.55, 0.11, 0.36, 0.3, M, ft)
    for k, x in enumerate((0.3, 0.7)):  # rope over the load
        box(coll, f"Rope{k}", (x - 0.015, 0.06, 0.11), (x + 0.015, 0.94, 0.13), M["paper"])
        box(coll, f"RopeUp{k}", (x - 0.015, 0.05, 0.11), (x + 0.015, 0.07, 0.42), M["paper"])


def lean_to_rack(coll, f, full=True):
    """1x1x2 roofed rack leaning on a wall, like a firewood lean-to. Back on the north edge."""
    M = mats(f)
    ft = f == "Folktails"
    post = M["wood"] if ft else M["metal"]
    for k, (x, y) in enumerate([(0.06, 0.1), (0.88, 0.1), (0.06, 0.9), (0.88, 0.9)]):
        box(coll, f"Post{k}", (x, y, 0), (x + 0.06, y + 0.06, (1.45 if y < 0.5 else 1.75) if full else 0.6), post)
    if not full:
        return
    box(coll, "Back", (0.06, 0.94, 0.05), (0.94, 1.0, 1.75), M["plank"] if ft else M["woodlight"])
    for k, z in enumerate((0.05, 0.75)):
        box(coll, f"Shelf{k}", (0.06, 0.1, z), (0.94, 0.96, z + 0.06), M["woodlight"] if ft else M["wood"])
    slant_roof(coll, "Roof", -0.02, 1.02, 0.0, 1.0, 1.45, 1.78, M["thatch"])
    log_stack(coll, "Logs", 0.11, M)
    for k in range(4):  # plank bundle on the top shelf
        box(coll, f"Plank{k}", (0.1, 0.2 + k * 0.17, 0.81), (0.9, 0.34 + k * 0.17, 0.87), M["plank"] if ft else M["woodlight"])
        box(coll, f"Plank{k}b", (0.1, 0.24 + k * 0.17, 0.87), (0.9, 0.36 + k * 0.17, 0.93), M["plank"] if ft else M["woodlight"])
    box(coll, "PlankTie", (0.48, 0.18, 0.81), (0.52, 0.9, 0.95), M["metal"])


def log_stack(coll, name, z0, M):
    """Two rows of logs and one on top, with cut ends facing the front."""
    for k, (y, z) in enumerate([(0.25, 0), (0.5, 0), (0.75, 0), (0.37, 1), (0.62, 1)]):
        r = 0.11
        rod(coll, f"{name}{k}", 0.08, 0.92, y, z0 + r + z * 0.19, r, M["wood"], 10)


def roof_log_rack(coll, f, full=True):
    """1x1 rooftop log rack: logs and a plank bundle between timber chocks on skids."""
    M = mats(f)
    ft = f == "Folktails"
    for k, x in enumerate((0.14, 0.78)):
        box(coll, f"Skid{k}", (x, 0.06, 0), (x + 0.08, 0.94, 0.08), M["wooddark"])
    if not full:
        return
    for k, (x, y) in enumerate([(0.2, 0.08), (0.74, 0.08), (0.2, 0.86), (0.74, 0.86)]):  # stakes that keep the logs from rolling
        box(coll, f"Stake{k}", (x, y, 0.08), (x + 0.06, y + 0.06, 0.55), M["wooddark"] if ft else M["metal"])
    log_stack(coll, "Logs", 0.08, M)


def roof_crate(coll, f, full=True):
    """1x1 lidded crate on a skid for the roof (boxes on top of buildings)."""
    M = mats(f)
    ft = f == "Folktails"
    for k, x in enumerate((0.14, 0.78)):
        box(coll, f"Skid{k}", (x, 0.08, 0), (x + 0.08, 0.92, 0.08), M["wooddark"])
    if not full:
        return
    store_crate(coll, "Bin", 0.12, 0.14, 0.08, 0.76, 0.48, M, ft)
    box(coll, "Lid", (0.1, 0.12, 0.56), (0.9, 0.92, 0.62), M["wooddark"] if ft else M["paint"])
    box(coll, "Handle", (0.42, 0.1, 0.5), (0.58, 0.13, 0.54), M["metal"])
    for k, x in enumerate((0.2, 0.8)):
        box(coll, f"Hinge{k}", (x - 0.04, 0.9, 0.52), (x + 0.04, 0.94, 0.6), M["metal"])


def sized_store(coll, f, full, kind, X, Y, Z):
    """Sized storage module X x Y x Z. Tank: square footprints get one big round tank, rows and
    towers one tank per tile joined by a pipe. Crate: crates stacked two per level on pallets. Rack: a timber frame
    with a shelf per level, logs below and plank bundles above."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wood"] if ft else M["metal"]
    box(coll, "Base", (0.04, 0.04, 0), (X - 0.04, Y - 0.04, 0.06), M["stone"] if kind == "Tank" else M["wooddark"])
    if not full:
        return
    top = Z - 0.08
    if kind == "Tank":
        body = M["plank"] if ft else M["paint"]
        tanks = [((X / 2, Y / 2), min(X, Y) * 0.44)] if X == Y else \
                [((i + 0.5, j + 0.5), 0.4) for i in range(X) for j in range(Y)]
        for n, (c, r) in enumerate(tanks):
            cylinder(coll, f"Tank{n}", c, r, 0.06, top - 0.06, body, 20)
            cone(coll, f"Roof{n}", c, r + 0.03, r * 0.2, top - 0.06, top, M["wooddark"] if ft else M["metal"], 20)
            for h in range(1, max(2, int(Z * 3))):
                z = 0.06 + (top - 0.12) * h / max(2, int(Z * 3))
                cylinder(coll, f"Hoop{n}_{h}", c, r + 0.015, z - 0.02, z + 0.02, M["metal"], 20)
            box(coll, f"Sight{n}", (c[0] - 0.04, c[1] - r - 0.02, 0.15), (c[0] + 0.04, c[1] - r + 0.03, top - 0.2), M["glass"])
        for n in range(len(tanks) - 1):  # pipes joining neighbouring tanks low down
            (a, _), (b, _) = tanks[n], tanks[n + 1]
            box(coll, f"Pipe{n}", (min(a[0], b[0]) - 0.04, min(a[1], b[1]) - 0.04, 0.12),
                (max(a[0], b[0]) + 0.04, max(a[1], b[1]) + 0.04, 0.2), M["metal"])
        cylinder(coll, "Valve", (tanks[0][0][0], 0.06), 0.06, 0.08, 0.2, M["cap"], 8)
    elif kind == "Crate":
        levels = max(1, round(top / 0.45))
        h = top / levels
        for i in range(X):
            for j in range(Y):
                for l in range(levels):
                    inset = 0.08 if (i + j + l) % 2 else 0.05
                    store_crate(coll, f"C{i}{j}{l}", i + inset, j + inset, 0.06 + l * h, 1 - 2 * inset, h - 0.03, M, ft)
                if (i + j) % 2 and Z == 1:
                    sack(coll, f"S{i}{j}", (i + 0.5, j + 0.5, top), 0.14, M, 700 + i * 7 + j)
    else:  # Rack
        posts = [(i, j) for i in range(X + 1) for j in (0, Y)] if X >= Y else [(i, j) for i in (0, X) for j in range(Y + 1)]
        for n, (i, j) in enumerate(posts):
            px, py = min(max(i, 0.04), X - 0.1), min(max(j, 0.04), Y - 0.1)
            box(coll, f"Post{n}", (px, py, 0.06), (px + 0.07, py + 0.07, top), frame)
        levels = max(1, Z)
        for l in range(levels):
            z0 = 0.06 + l * (top - 0.06) / levels
            if l:
                box(coll, f"Shelf{l}", (0.04, 0.04, z0 - 0.05), (X - 0.04, Y - 0.04, z0), M["woodlight"] if ft else M["wood"])
            along_x = X >= Y
            # logs along the long side, three per tile across, two rows high (or a plank bundle on upper levels)
            across = (Y if along_x else X)
            for a in range(across * 3):
                o = (a + 0.5) / 3
                rr = 0.13
                for row in range(2 if (l == 0 or Z == 1) else 1):
                    zc = z0 + rr + row * 0.24
                    if l == 0 or Z == 1:
                        if along_x:
                            rod(coll, f"Log{l}_{a}_{row}", 0.08, X - 0.08, o + (0.08 if row else 0), zc, rr, M["wood"], 10)
                        else:
                            rod(coll, f"Log{l}_{a}_{row}", 0.08, Y - 0.08, o + (0.08 if row else 0), zc, rr, M["wood"], 10, along_y=True)
                    else:
                        lo, hi = (0.08, X - 0.08) if along_x else (o - 0.15, o + 0.15)
                        lo2, hi2 = (o - 0.15, o + 0.15) if along_x else (0.08, Y - 0.08)
                        box(coll, f"Planks{l}_{a}", (lo, lo2, z0), (hi, hi2, z0 + 0.18), M["plank"] if ft else M["woodlight"])
        if Z > 1:  # a roof board on tall racks; one-level ones stay open so the logs show from above
            box(coll, "Cap", (0.0, 0.0, top), (X, Y, top + 0.06), M["wooddark"] if ft else M["paint"])


UNDERGROUND = {"UndergroundCistern": "Cistern", "UndergroundValve": "Valve", "UndergroundLarder": "Larder", "UndergroundBin": "Bin"}  # water only; the pit and cellar were dropped

SIZED = [(1, 1, 2), (1, 1, 3), (1, 2, 1), (1, 2, 2), (2, 2, 1), (3, 1, 1), (3, 1, 3), (3, 3, 1)]  # = build_blueprints.SIZED_STORES
# --- Plant pack (0.28.0): six shrub options from the stock Shrub/Hedge comparison and the ideas
# search (cloud pruning, hedges with cloud tops, topiary balls, spirals, flowering shrubs, loose "blobbery" drifts).
# Every leaf part goes through shrub(): Folktails loose tiers, Iron Teeth clipped square tiers.
def plant_base(coll, name, x0, y0, x1, y1, h, M, ft):
    """Low planter: plank box with dark corner posts (Folktails) or painted steel tub on feet (Iron Teeth)."""
    box(coll, name, (x0, y0, 0.0), (x1, y1, h), M["plank"] if ft else M["paint"])
    box(coll, f"{name}Soil", (x0 + 0.04, y0 + 0.04, h - 0.03), (x1 - 0.04, y1 - 0.04, h + 0.01), M["dirt"])
    for k, (x, y) in enumerate([(x0, y0), (x1 - 0.05, y0), (x0, y1 - 0.05), (x1 - 0.05, y1 - 0.05)]):
        box(coll, f"{name}Corner{k}", (x - 0.01, y - 0.01, 0.0), (x + 0.06, y + 0.06, h + 0.02), M["wooddark"] if ft else M["metal"])


def cloud_pine(coll, f, full=True):
    """1x1x2 niwaki: a leaning trunk with side branches, each ending in a flat cloud pad."""
    M = mats(f)
    ft = f == "Folktails"
    plant_base(coll, "Bed", 0.12, 0.12, 0.88, 0.88, 0.18, M, ft)
    # Folktails trunk leans; Iron Teeth is straight with mirrored pads
    pts = ([(0.5, 0.5, 0.18), (0.45, 0.52, 0.6), (0.55, 0.48, 1.0), (0.5, 0.5, 1.4)] if ft else
           [(0.5, 0.5, 0.18), (0.5, 0.5, 0.6), (0.5, 0.5, 1.0), (0.5, 0.5, 1.4)])
    pts[-1] = (pts[-1][0], pts[-1][1], 1.5)  # nothing floats: reaches the ground through touching parts
    for k in range(len(pts) - 1 if full else 1):
        cylinder(coll, f"Trunk{k}", (pts[k][0], pts[k][1]), 0.07 - 0.01 * k, pts[k][2], pts[k + 1][2], M["wooddark"], 6)
    if not full:
        return
    pads = ([(0.28, 0.5, 0.62, 0.22), (0.72, 0.45, 0.95, 0.22), (0.32, 0.6, 1.25, 0.2), (0.5, 0.5, 1.55, 0.24)] if ft else
            [(0.3, 0.5, 0.75, 0.2), (0.7, 0.5, 0.75, 0.2), (0.5, 0.5, 1.5, 0.24)])  # fuller pads, kept inside the tile
    for k, (x, y, z, r) in enumerate(pads):
        box(coll, f"Branch{k}", (min(x, 0.5) - 0.03, y - 0.03, z - 0.07), (max(x, 0.5) + 0.03, y + 0.03, z - 0.01), M["wooddark"])
        if ft:
            blob(coll, f"Pad{k}", (x, y, z), (r, r * 0.9, 0.08), M["leaf"], 1200 + k)
        else:
            leaf_cube(coll, f"Pad{k}", (x - r * 0.75, y - r * 0.75, z - 0.02), (x + r * 0.75, y + r * 0.75, z + 0.1), M["leaf"], fringe=False)
    for k, (x, y) in enumerate([(0.25, 0.25), (0.78, 0.72)]):  # ground cover in the bed
        blob(coll, f"Ground{k}", (x, y, 0.16), (0.08, 0.08, 0.06), M["leaf"], 1210 + k)


def hedge_row(coll, f, full=True):
    """1x1x1 hedge segment for lines: a clipped hedge body with two or three cloud domes on top, like stock Hedge."""
    M = mats(f)
    ft = f == "Folktails"
    plant_base(coll, "Bed", 0.02, 0.18, 0.98, 0.82, 0.12, M, ft)
    if not full:
        return
    if ft:  # rx 0.4: eave and jitter reach about 0.5, so a line joins without overflowing the tile
        blob(coll, "Body", (0.5, 0.5, 0.15), (0.4, 0.34, 0.22), M["leaf"], 1210)
    else:  # square body runs edge to edge so a line has no gaps
        leaf_cube(coll, "Body", (0.05, 0.2, 0.12), (0.95, 0.8, 0.5), M["leaf"], fringe=False)
    for k, (x, r) in enumerate([(0.18, 0.18), (0.5, 0.2), (0.82, 0.18)] if ft else [(0.25, 0.18), (0.5, 0.18), (0.75, 0.18)]):
        blob(coll, f"Cloud{k}", (x, 0.5, 0.42 if ft else 0.55), (r, 0.22, 0.14 if ft else 0.16), M["leaf"], 1220 + k)


def boxwood_balls(coll, f, full=True):
    """1x1x1 trough with three clipped balls (cubes for Iron Teeth) of different sizes."""
    M = mats(f)
    ft = f == "Folktails"
    plant_base(coll, "Trough", 0.08, 0.2, 0.92, 0.8, 0.16, M, ft)
    if not full:
        return
    for k, (x, r) in enumerate([(0.28, 0.21), (0.58, 0.14), (0.8, 0.1)]):  # smooth balls, cubes for Iron Teeth
        if ft:
            blob(coll, f"Ball{k}", (x, 0.5, 0.1 + r), (r, r, r), M["leaf"], 1230 + k, smooth=True)  # sits in the soil
        else:
            leaf_cube(coll, f"Ball{k}", (x - r * 0.85, 0.5 - r * 0.85, 0.17), (x + r * 0.85, 0.5 + r * 0.85, 0.17 + 1.7 * r), M["leaf"], fringe=False)


def spiral_topiary(coll, f, full=True):
    """1x1x2 spiral: tiers that step round the stem as they rise, in a tall pot."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        cone(coll, "Pot", (0.5, 0.5), 0.2, 0.26, 0.0, 0.45, M["cap"], 8)
    else:
        box(coll, "Pot", (0.25, 0.25, 0.0), (0.75, 0.75, 0.45), M["paint"])
        box(coll, "PotBand", (0.24, 0.24, 0.36), (0.76, 0.76, 0.4), M["metal"])
    cylinder(coll, "Stem", (0.5, 0.5), 0.035, 0.45, 1.6 if full else 0.8, M["wooddark"], 6)
    if not full:
        return
    for k in range(10):  # thin pads stepping round the stem
        a = k * 1.25
        r = 0.22 - 0.013 * k
        x, y, z = 0.5 + 0.16 * math.cos(a), 0.5 + 0.16 * math.sin(a), 0.55 + k * 0.085  # nothing floats
        if ft:
            blob(coll, f"Turn{k}", (x, y, z), (r, r, 0.05), M["leaf"], 1240 + k)
        else:
            h = 0.15 * (r / 0.22)
            leaf_cube(coll, f"Turn{k}", (x - h, y - h, z), (x + h, y + h, z + 0.06), M["leaf"], fringe=False)
    blob(coll, "Ground", (0.5, 0.5, 0.45), (0.16, 0.16, 0.06), M["leaf"], 1255)  # moss in the pot; no bed, so nothing on the ground


def flower_shrub(coll, f, full=True):
    """1x1x1 flowering shrub: a round leafy mound dotted with blooms, in a woven basket (Folktails) or tub."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        cylinder(coll, "Basket", (0.5, 0.5), 0.34, 0.0, 0.26, M["woodlight"], 10)
        for k in range(2):
            cylinder(coll, f"Weave{k}", (0.5, 0.5), 0.35, 0.05 + 0.08 * k, 0.08 + 0.08 * k, M["wooddark"], 10)
    else:
        box(coll, "Basket", (0.18, 0.18, 0.0), (0.82, 0.82, 0.26), M["paint"])
    if not full:
        return
    blob(coll, "Mound", (0.5, 0.5, 0.3), (0.3, 0.3, 0.34), M["leaf"], 1250)
    bloom = M["cap"] if ft else M["plaster"]
    rnd = random.Random(1251)
    if ft:  # loose flattened flower heads
        for k in range(16):
            lo = k < 10
            a = k * 2 * math.pi / 10 + rnd.uniform(-0.25, 0.25) if lo else (k - 10) * math.pi / 3 + 0.5
            rr, z = (0.3, 0.42) if lo else (0.18, 0.58)
            blob(coll, f"Bloom{k}", (0.5 + rr * math.cos(a), 0.5 + rr * math.sin(a), z + rnd.uniform(-0.03, 0.03)),
                 (0.06, 0.06, 0.035), bloom, 1270 + k)
    else:  # clipped Iron Teeth shrub with small plaster-white blooms
        for k in range(11):
            lo = k < 7
            a = k * 2 * math.pi / 7 if lo else (k - 7) * math.pi / 2 + 0.4
            rr, z = (0.3, 0.4) if lo else (0.2, 0.55)
            box(coll, f"Bloom{k}", (0.5 + rr * math.cos(a) - 0.035, 0.5 + rr * math.sin(a) - 0.035, z),
                (0.5 + rr * math.cos(a) + 0.035, 0.5 + rr * math.sin(a) + 0.035, z + 0.06), bloom)
        box(coll, "BloomTop", (0.465, 0.465, 0.66), (0.535, 0.535, 0.72), bloom)


def shrub_drift(coll, f, full=True):
    """2x2x1 garden bed: a loose drift of mixed domes with a stepping-stone path (Folktails), or a clipped
    grid of square bushes in a steel-edged bed (Iron Teeth)."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        cylinder(coll, "Bed", (1.0, 1.0), 0.95, 0.0, 0.06, M["dirt"], 12)
    else:
        box(coll, "Bed", (0.05, 0.05, 0.0), (1.95, 1.95, 0.06), M["dirt"])
        for n, (a, b) in {"EdgeS": ((0.0, 0.0), (2.0, 0.06)), "EdgeN": ((0.0, 1.94), (2.0, 2.0)),
                          "EdgeW": ((0.0, 0.06), (0.06, 1.94)), "EdgeE": ((1.94, 0.06), (2.0, 1.94))}.items():
            box(coll, n, (a[0], a[1], 0.0), (b[0], b[1], 0.12), M["metal"])
    if not full:
        return
    if ft:
        for k, (x, y, r, h) in enumerate([(0.55, 1.45, 0.34, 0.42), (1.05, 1.6, 0.26, 0.32), (1.5, 1.35, 0.3, 0.38),
                                          (0.45, 0.85, 0.22, 0.26), (1.55, 0.75, 0.24, 0.3), (1.35, 1.05, 0.16, 0.2),
                                          (0.3, 1.15, 0.2, 0.24), (1.7, 1.1, 0.2, 0.26), (1.0, 1.85, 0.2, 0.22)]):
            blob(coll, f"Dome{k}", (x, y, 0.06), (r, r * 0.9, h), M["leaf"], 1260 + k)
        for k, (x, y) in enumerate([(1.0, 0.25), (0.95, 0.55), (1.05, 0.85), (1.0, 1.15)]):
            cylinder(coll, f"Stone{k}", (x, y), 0.15, 0.04, 0.08, M["stone"], 7)  # sits 0.02 above the soil
    else:
        for i in range(3):
            for j in range(3):
                if (i, j) == (1, 0):
                    continue  # visual gap at the front only: the collider covers the bed
                h = 0.3 if (i + j) % 2 else 0.42
                leaf_cube(coll, f"Bush{i}{j}", (0.2 + i * 0.6, 0.2 + j * 0.6, 0.06), (0.6 + i * 0.6, 0.6 + j * 0.6, 0.06 + h), M["leaf"], fringe=False)


# --- Great trees (0.29.0): the higher plant tier. Big, tall landmark trees from famous
# ancient-tree shapes: oak, baobab, banyan, Lebanon cedar, weeping willow, giant redwood. Folktails trees grow
# wild; Iron Teeth trees are clipped into square pads and held up by painted steel props and bands.
def limb(coll, name, p0, p1, r0, r1, mat, segs=6):
    """Tapered branch from p0 to p1 (radius r0 at p0, r1 at p1)."""
    d = Vector(p1) - Vector(p0)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r0, radius2=r1, depth=d.length)
    rot = Vector((0, 0, 1)).rotation_difference(d.normalized()).to_matrix()
    mid = (Vector(p0) + Vector(p1)) / 2
    for v in bm.verts:
        v.co = mid + rot @ v.co
    return add_obj(coll, name, bm, mat)


def canopy(coll, name, x, y, z, r, rz, M, ft, seed):
    """One crown mass: loose tiered blob (Folktails) or a crisp clipped square pad (Iron Teeth)."""
    if ft:
        return blob(coll, name, (x, y, z), (r, r * 0.92, rz), M["leaf"], seed)
    h = r * 0.72
    return leaf_cube(coll, name, (x - h, y - h, z), (x + h, y + h, z + rz * 1.3), M["leaf"], fringe=False)


def tree_bed(coll, cx, cy, r, M, ft):
    """Ground ring round the trunk: a mossy dirt ring with stones (Folktails), a steel-edged square (Iron Teeth)."""
    if ft:
        cylinder(coll, "Bed", (cx, cy), r, 0.0, 0.05, M["dirt"], 12)
        for k in range(6):
            a = k * math.pi / 3 + 0.3
            cylinder(coll, f"BedStone{k}", (cx + r * math.cos(a), cy + r * math.sin(a)), 0.1, 0.0, 0.09, M["stone"], 6)
    else:
        box(coll, "Bed", (cx - r + 0.06, cy - r + 0.06, 0.0), (cx + r - 0.06, cy + r - 0.06, 0.05), M["dirt"])  # inside the edges
        for n, (a, b) in {"EdgeS": ((-r, -r), (r, -r + 0.06)), "EdgeN": ((-r, r - 0.06), (r, r)),
                          "EdgeW": ((-r, -r), (-r + 0.06, r)), "EdgeE": ((r - 0.06, -r), (r, r))}.items():
            box(coll, n, (cx + a[0], cy + a[1], 0.0), (cx + b[0], cy + b[1], 0.12), M["metal"])


def steel_prop(coll, name, base, top, M):
    """Iron Teeth crutch under a heavy limb: painted strut with a foot plate and a top saddle."""
    limb(coll, name, base, top, 0.05, 0.05, M["paint"], 4)
    box(coll, f"{name}Foot", (base[0] - 0.1, base[1] - 0.1, 0.0), (base[0] + 0.1, base[1] + 0.1, 0.07), M["metal"])  # above the bed: no z-fight
    box(coll, f"{name}Saddle", (top[0] - 0.08, top[1] - 0.08, top[2] - 0.05), (top[0] + 0.08, top[1] + 0.08, top[2] + 0.03), M["metal"])


def trunk_bands(coll, name, cx, cy, r, zs, M):
    for k, z in enumerate(zs):
        cylinder(coll, f"{name}{k}", (cx, cy), r, z, z + 0.06, M["metal"], 8)


def ancient_oak(coll, f, full=True):
    """3x3x5 ancient oak: thick gnarled trunk, buttress roots, wide spreading limbs, a layered crown."""
    M = mats(f)
    ft = f == "Folktails"
    tree_bed(coll, 1.5, 1.5, 1.2, M, ft)
    bark = M["bark"]
    limb(coll, "Trunk", (1.5, 1.5, 0.0), (1.45, 1.55, 2.0), 0.55, 0.38, bark, 8)
    if not full:
        return
    for k in range(5):  # buttress roots
        a = k * 2 * math.pi / 5 + 0.2
        limb(coll, f"Root{k}", (1.5 + 0.2 * math.cos(a), 1.5 + 0.2 * math.sin(a), 0.5),
             (1.5 + 0.85 * math.cos(a), 1.5 + 0.85 * math.sin(a), 0.0), 0.16, 0.05, bark, 5)
    ends = [(0.8, 0.8, 2.9), (2.2, 0.8, 3.0), (2.2, 2.2, 3.2), (0.8, 2.2, 3.1), (1.5, 1.5, 3.6)]  # pads stay inside 3x3
    for k, e in enumerate(ends):
        limb(coll, f"Limb{k}", (1.45, 1.55, 1.8), e, 0.18, 0.07, bark, 6)
    crown = [(0.8, 0.8, 2.8, 0.6, 0.45), (2.2, 0.8, 2.9, 0.6, 0.45), (2.2, 2.2, 3.1, 0.6, 0.45),
             (0.8, 2.2, 3.0, 0.6, 0.45), (1.5, 1.5, 3.5, 0.8, 0.6), (1.5, 0.6, 3.3, 0.45, 0.35),
             (1.5, 2.45, 3.4, 0.45, 0.35)]
    for k, (x, y, z, r, rz) in enumerate(crown):
        canopy(coll, f"Crown{k}", x, y, z, r, rz, M, ft, 1400 + k)
    if not ft:
        steel_prop(coll, "Prop0", (0.4, 0.5, 0.0), (0.6, 0.7, 2.6), M)
        steel_prop(coll, "Prop1", (2.6, 0.5, 0.0), (2.4, 0.75, 2.7), M)
        trunk_bands(coll, "Band", 1.48, 1.52, 0.53, (0.6, 1.4), M)
        box(coll, "Plaque", (1.3, 0.3, 0.05), (1.7, 0.36, 0.35), M["plank"])
    else:
        for k, x in enumerate((2.0, 2.4)):  # rope swing under the east limb
            cylinder(coll, f"Rope{k}", (x, 0.8), 0.015, 0.45, 2.6, M["wooddark"], 4)
        box(coll, "SwingSeat", (1.98, 0.74, 0.41), (2.42, 0.86, 0.45), M["plank"])
        blob(coll, "Moss", (1.5, 1.5, 0.05), (0.7, 0.7, 0.12), M["leaf"], 1410)


def baobab(coll, f, full=True):
    """2x2x5 baobab: a huge bottle trunk with a small flat crown of stubby branches on top."""
    M = mats(f)
    ft = f == "Folktails"
    tree_bed(coll, 1.0, 1.0, 0.95, M, ft)
    bark = M["barkpale"]
    cone(coll, "TrunkLow", (1.0, 1.0), 0.78, 0.9, 0.0, 1.4, bark, 10)  # bottle: widest low, narrow neck
    cone(coll, "TrunkMid", (1.0, 1.0), 0.9, 0.75, 1.4, 2.8, bark, 10)
    cone(coll, "TrunkTop", (1.0, 1.0), 0.75, 0.5, 2.8, 4.0, bark, 10)
    if not full:
        return
    for k in range(6):
        a = k * math.pi / 3 + 0.4
        reach = 0.8 if not ft else 0.62  # Folktails pads reach 1.23r: 0.62 + 0.52 stays inside 2x2
        e = (1.0 + reach * math.cos(a), 1.0 + reach * math.sin(a), 4.5 + 0.15 * (k % 2))
        limb(coll, f"Branch{k}", (1.0, 1.0, 3.9), e, 0.12, 0.05, bark, 5)
        canopy(coll, f"Crown{k}", e[0], e[1], e[2] - 0.05, 0.42 if not ft else 0.3, 0.18, M, ft, 1420 + k)
    canopy(coll, "CrownTop", 1.0, 1.0, 4.35, 0.6, 0.22, M, ft, 1430)
    if ft:  # a door-like hollow in the trunk, a little shrine
        box(coll, "Hollow", (0.8, 0.18, 0.0), (1.2, 0.26, 0.7), M["wooddark"])
        cylinder(coll, "ShrineStone", (1.0, 0.12), 0.09, 0.0, 0.18, M["stone"], 6)
    if not ft:
        trunk_bands(coll, "Band", 1.0, 1.0, 0.92, (1.15,), M)
        trunk_bands(coll, "BandHi", 1.0, 1.0, 0.85, (2.0,), M)
        box(coll, "Plaque", (0.6, 0.06, 0.7), (1.0, 0.12, 1.0), M["plank"])


def banyan(coll, f, full=True):
    """3x3x4 banyan: a broad flat canopy held up by a central trunk and a ring of aerial-root pillars."""
    M = mats(f)
    ft = f == "Folktails"
    tree_bed(coll, 1.5, 1.5, 1.35, M, ft)
    bark = M["bark"]
    limb(coll, "Trunk", (1.5, 1.5, 0.0), (1.5, 1.5, 2.6), 0.34, 0.26, bark, 8)
    if not full:
        return
    pillars = [(0.3, 0.3), (2.7, 0.35), (2.7, 2.7), (0.35, 2.65), (1.5, 0.2), (2.8, 1.5), (1.5, 2.8), (0.2, 1.5)]
    for k, (x, y) in enumerate(pillars):  # aerial roots that thickened into pillars
        r = 0.09 if k < 4 else 0.06
        if ft:
            limb(coll, f"Root{k}", (x, y, 0.0), (x + (1.5 - x) * 0.08, y + (1.5 - y) * 0.08, 2.8), r, r * 0.7, bark, 5)
        else:  # Iron Teeth train the roots down steel columns
            cylinder(coll, f"Root{k}", (x, y), r, 0.0, 2.8, bark, 6)
            trunk_bands(coll, f"Root{k}Band", x, y, r + 0.02, (0.4, 1.6), M)
    for k, (x, y) in enumerate(pillars[:4]):
        limb(coll, f"Limb{k}", (1.5, 1.5, 2.6), (x, y, 2.9), 0.14, 0.08, bark, 5)
    for k, (x, y, r) in enumerate([(1.5, 1.5, 0.85), (0.75, 0.75, 0.6), (2.25, 0.75, 0.6), (2.25, 2.25, 0.6), (0.75, 2.25, 0.6),
                                   (1.5, 0.62, 0.5), (2.38, 1.5, 0.5), (1.5, 2.38, 0.5), (0.62, 1.5, 0.5)]):
        canopy(coll, f"Crown{k}", x, y, 2.9 + (0.3 if k == 0 else 0.0), r, 0.4, M, ft, 1440 + k)
    if ft:  # log stools in a ring under the canopy: a plaza tree
        for k in range(6):
            a = k * math.pi / 3
            cylinder(coll, f"Stool{k}", (1.5 + 0.75 * math.cos(a), 1.5 + 0.75 * math.sin(a)), 0.12, 0.0, 0.25, M["wood"], 6)
    else:  # plank benches square round the trunk
        for k, (mn, mx) in enumerate([((1.05, 0.6, 0.0), (1.95, 0.8, 0.3)), ((1.05, 2.2, 0.0), (1.95, 2.4, 0.3)),
                                      ((0.6, 1.05, 0.0), (0.8, 1.95, 0.3)), ((2.2, 1.05, 0.0), (2.4, 1.95, 0.3))]):
            box(coll, f"Bench{k}", mn, mx, M["plank"])
    if ft:  # a few hanging root strands still on their way down
        for k, (x, y) in enumerate([(0.9, 0.5), (2.1, 2.5), (2.5, 1.0), (0.5, 2.0)]):
            cylinder(coll, f"Strand{k}", (x, y), 0.02, 1.5, 2.9, bark, 4)


def great_cedar(coll, f, full=True):
    """2x2x6 Lebanon cedar: a tall straight trunk with flat horizontal foliage plates in tiers."""
    M = mats(f)
    ft = f == "Folktails"
    tree_bed(coll, 1.0, 1.0, 0.9, M, ft)
    bark = M["bark"]
    limb(coll, "Trunk", (1.0, 1.0, 0.0), (1.0, 1.0, 5.4), 0.36, 0.12, bark, 8)
    if not full:
        return
    # Lebanon cedar: wide flat plates of almost equal width, not a tapering fir
    zs = (1.0, 1.9, 2.8, 3.6, 4.4, 5.1)
    rs = (0.92, 0.92, 0.88, 0.8, 0.65, 0.45) if ft else (1.1, 1.1, 1.05, 1.0, 0.85, 0.6)
    for k, (z, r) in enumerate(zip(zs, rs)):
        rr = min(0.9, r)
        a = k * 1.3
        dx, dy = 0.08 * math.cos(a), 0.08 * math.sin(a)  # tiers drift a little round the trunk, as cedars do
        if ft:
            for j in range(2):
                b = a + j * math.pi
                limb(coll, f"Bough{k}_{j}", (1.0, 1.0, z - 0.1), (1.0 + rr * math.cos(b), 1.0 + rr * math.sin(b), z),
                     0.06, 0.03, bark, 4)
            blob(coll, f"Plate{k}", (1.0 + dx, 1.0 + dy, z), (r, r * 0.95, 0.12), M["leaf"], 1450 + k, smooth=True)  # 0.92 + 0.08 drift: just inside 2x2
        else:
            h = r * 0.78  # leaf_cube reaches 1.1h, so 1.1 * 0.78 * 1.1 = 0.94 inside the 2x2
            leaf_cube(coll, f"Plate{k}", (1.0 - h, 1.0 - h, z), (1.0 + h, 1.0 + h, z + 0.16), M["leaf"], fringe=False)
    if not ft:
        trunk_bands(coll, "Band", 1.0, 1.0, 0.35, (0.5,), M)
        box(coll, "Plaque", (0.8, 0.06, 0.05), (1.2, 0.12, 0.35), M["plank"])
        for k, (x, y) in enumerate([(0.2, 0.2), (1.8, 0.2), (1.8, 1.8), (0.2, 1.8)]):  # guy wires to the ground
            limb(coll, f"Guy{k}", (x, y, 0.05), (1.0, 1.0, 3.2), 0.03, 0.03, M["metal"], 4)
            box(coll, f"Anchor{k}", (x - 0.06, y - 0.06, 0.0), (x + 0.06, y + 0.06, 0.08), M["metal"])


def weeping_willow(coll, f, full=True):
    """3x3x4 weeping willow: a leaning trunk and a dome crown with long curtains of leaves hanging to the ground."""
    M = mats(f)
    ft = f == "Folktails"
    tree_bed(coll, 1.5, 1.5, 1.2, M, ft)
    bark = M["bark"]
    limb(coll, "Trunk", (1.5, 1.5, 0.0), (1.35, 1.6, 2.2), 0.3, 0.2, bark, 8)
    if not full:
        return
    for k, e in enumerate([(0.7, 1.0, 3.0), (2.3, 1.1, 3.0), (1.8, 2.3, 3.1), (0.9, 2.2, 3.0)]):
        limb(coll, f"Limb{k}", (1.35, 1.6, 2.0), e, 0.13, 0.06, bark, 5)
    canopy(coll, "Crown", 1.45, 1.6, 2.8, 0.95, 0.55, M, ft, 1460)
    n = 14 if ft else 12
    for k in range(n):  # curtains of hanging leaves round the crown edge, overlapping into one skirt
        a = k * 2 * math.pi / n
        x, y = 1.45 + 1.15 * math.cos(a), 1.6 + 1.1 * math.sin(a)
        lo = 0.36  # curtains reach about 0.35 past their center
        x, y = min(3 - lo, max(lo, x)), min(3 - lo, max(lo, y))
        if ft:  # smooth drops, not tiered cones
            top, bottom = 2.9 - 0.15 * (k % 3), 0.5 + 0.35 * (k % 3)
            rz = (top - bottom) / 1.3
            blob(coll, f"Curtain{k}", (x, y, bottom + 0.3 * rz), (0.3, 0.3, rz), M["leaf"], 1470 + k, smooth=True)
        else:  # Iron Teeth clip the curtain into straight slabs with two alternating hem heights
            h = 0.22
            leaf_cube(coll, f"Curtain{k}", (x - h, y - h, 1.0 + 0.3 * (k % 2)), (x + h, y + h, 2.9), M["leaf"], fringe=False)
    if not ft:  # steel hoop the curtain hangs from
        for k in range(8):
            a = k * math.pi / 4
            x, y = 1.45 + 1.15 * math.cos(a), 1.6 + 1.1 * math.sin(a)
            box(coll, f"Hoop{k}", (x - 0.2, y - 0.2, 2.85), (x + 0.2, y + 0.2, 2.9), M["metal"])
            limb(coll, f"HoopArm{k}", (1.45, 1.6, 2.86 + 0.003 * k), (x, y, 2.86 + 0.003 * k), 0.02, 0.02, M["metal"], 4)  # a rod, not a plate; opposite arms 12 mm apart (0.37.0)  # nothing floats: reaches the ground through touching parts
    if not ft:
        steel_prop(coll, "Prop0", (0.6, 1.7, 0.0), (1.2, 1.65, 1.6), M)


def giant_redwood(coll, f, full=True):
    """2x2x7 giant redwood: the tallest tree, a massive flared column of red bark with a narrow crown on top."""
    M = mats(f)
    ft = f == "Folktails"
    tree_bed(coll, 1.0, 1.0, 0.95, M, ft)
    bark = M["barkred"]
    cone(coll, "Flare", (1.0, 1.0), 0.92, 0.6, 0.0, 0.7, bark, 10)
    cone(coll, "Trunk", (1.0, 1.0), 0.6, 0.4, 0.7, 6.4, bark, 10)
    if not full:
        return
    # bare column, crown only high up, so it reads apart from the cedar
    for k, (z, r) in enumerate([(4.4, 0.62), (5.1, 0.58), (5.8, 0.42), (6.4, 0.22)]):
        a = k * 1.7
        r = r if ft else r * 0.9 / 0.7
        if ft:
            blob(coll, f"Crown{k}", (1.0 + 0.18 * math.cos(a), 1.0 + 0.18 * math.sin(a), z), (r, r, 0.3), M["leaf"], 1490 + k)
        else:
            h = r * 0.75
            leaf_cube(coll, f"Crown{k}", (1.0 - h, 1.0 - h, z), (1.0 + h, 1.0 + h, z + 0.35), M["leaf"], fringe=False)
    for k in range(4):  # a fire scar hollow at the base and a few bark ridges
        a = k * math.pi / 2 + 0.4
        limb(coll, f"Ridge{k}", (1.0 + 0.6 * math.cos(a), 1.0 + 0.6 * math.sin(a), 0.0),
             (1.0 + 0.3 * math.cos(a), 1.0 + 0.3 * math.sin(a), 2.5), 0.08, 0.04, bark, 4)
    if ft:
        box(coll, "Hollow", (0.75, 0.36, 0.0), (1.25, 0.42, 0.55), M["wooddark"])
    else:
        trunk_bands(coll, "Band", 1.0, 1.0, 0.45, (1.2, 2.6), M)
        box(coll, "Ladder", (0.92, 0.36, 0.0), (1.08, 0.4, 3.4), M["metal"])
        box(coll, "Plaque", (0.3, 0.06, 0.05), (0.7, 0.12, 0.35), M["plank"])


BUILDINGS = {"PlanterBox": (by_faction(planter, planter_it), 1), "Pergola": (by_faction(pergola, pergola_it), 2),
             "Topiary": (by_faction(topiary, topiary_it), 1), "CloudPine": (cloud_pine, 1), "HedgeRow": (hedge_row, 1), "BoxwoodBalls": (boxwood_balls, 1),
             "SpiralTopiary": (spiral_topiary, 1), "FlowerShrub": (flower_shrub, 1), "ShrubDrift": (shrub_drift, 2), "AncientOak": (ancient_oak, 3), "Baobab": (baobab, 2), "GreatBanyan": (banyan, 3),
             "GreatCedar": (great_cedar, 2), "WeepingWillow": (weeping_willow, 3), "GiantRedwood": (giant_redwood, 2), "CarvedTotem": (by_faction(totem, totem_it), 1),
             "StoryCircle": (by_faction(story_circle, story_circle_it), 3),
             "ScratchingPost": (by_faction(scratcher, scratcher_it), 1),
             "RooftopGarden": (by_faction(rooftop_garden, roof_garden_it), 2),
             "GardenDeck": (by_faction(deck, deck_it), 2), "BerryStall": (by_faction(stall, stall_it), 2),
             "FlowerArch": (by_faction(arch, arch_it), 1), "MushroomRing": (by_faction(mushrooms, mushrooms_it), 2),
             "WindChime": (by_faction(wind_chime, wind_chime_it), 1), "Lookout": (by_faction(lookout, lookout_it), 3),
             "ClimbingVine": (vine, 1), "PathLamp": (path_lamp, 1), "BannerPole": (banner_pole, 1),
             "SwingSet": (swings, 2), "StreetPillar": (street_pillar, 1), "BenchRow": (bench_row, 2),
             "WindowPlanter": (window_planter, 1), "Chimney": (chimney, 1), "RoofCistern": (roof_cistern, 1), "SideCistern": (side_cistern, 1), "CrateStack": (crate_stack, 1),
             "PalletLoad": (pallet_load, 1), "LeanToRack": (lean_to_rack, 1), "RoofCrate": (roof_crate, 1), "RoofLogRack": (roof_log_rack, 1), "CarvedDam": (carved_dam, 1),
             "DamWall": (dam_wall, 1),
             "StoneLantern": (stone_lantern, 1), "TwinLamp": (twin_lamp, 1), "RoofLantern": (roof_lantern, 1),
             "StringLights": (string_lights, 1), "LanternArch": (lantern_arch, 1), "DamPlanter": (dam_planter, 1),
             "StoneDam": (stone_dam, 1), "LampWall": (spillway_wall, 1), "LogBench": (log_bench, 1),
             "PicnicTable": (picnic_table, 2), "PorchSwing": (porch_swing, 1), "PlanterBench": (planter_bench, 2),
             "Bathhouse": (bathhouse, 3), "HotSpring": (hot_spring, 3), "MudSpa": (mud_spa, 2),
             "MudRing": (mud_ring, 3), "SaunaCabin": (sauna_cabin, 2), "BonfireHall": (bonfire_hall, 3),
             "FerrisWheel": (ferris_wheel, 3), "MusicPavilion": (music_pavilion, 3), "AromaLounge": (aroma_lounge, 2),
             "TonicBar": (tonic_bar, 2), "Hospital": (hospital, 3), "OpenWard": (lambda c, f, full=True: hospital(c, f, full, walls=False), 3), "Gym": (gym, 3),
             "RoofGable": (roof_gable, 3), "RoofHip": (roof_hip, 3), "RoofTent": (roof_tent, 3),
             "RoofSawtooth": (roof_sawtooth, 3), "RoofGarden": (roof_garden, 3),
             "WallPlank": (wall_plank, 1), "WallWindow": (wall_window, 1), "WallDoor": (wall_door, 1),
             "WallArch": (wall_arch, 1), "WallBanner": (wall_banner, 1), "WallTrellis": (wall_trellis, 1),
             "SupplyTank": (supply_tank, 2), "SupplyShed": (supply_shed, 2),
             **{n: (lambda c, f, full=True, k=k: underground_store(c, f, full, k), 1) for n, k in UNDERGROUND.items()},
             **{f"{k}Store{x}x{y}x{z}": (lambda c, f, full=True, k=k, x=x, y=y, z=z: sized_store(c, f, full, k, x, y, z), max(x, y, z))
                for k in ("Tank", "Crate", "Rack") for x, y, z in SIZED}}
FOLDER = {"StoryCircle": "Wellbeing", "ScratchingPost": "Wellbeing", "RooftopGarden": "Wellbeing",
          "BerryStall": "Wellbeing", "GardenDeck": "Paths", "Lookout": "Wellbeing", "SwingSet": "Wellbeing", "CarvedDam": "Landscaping", "DamWall": "Landscaping", "DamPlanter": "Landscaping", "StoneDam": "Landscaping", "LampWall": "Landscaping",
          **{n: "Wellbeing" for n in ("Bathhouse", "HotSpring", "MudSpa", "MudRing", "SaunaCabin", "BonfireHall",
                                      "FerrisWheel", "MusicPavilion", "AromaLounge", "TonicBar", "Hospital", "Gym", "OpenWard")},
          **{n: "Roofs" for n in ("RoofGable", "RoofHip", "RoofTent", "RoofSawtooth", "RoofGarden")},
          **{n: "Walls" for n in ("WallPlank", "WallWindow", "WallDoor", "WallArch", "WallBanner", "WallTrellis")},
          "SupplyTank": "Storage", "SupplyShed": "Storage", "RoofCistern": "Storage", "SideCistern": "Storage", **{n: "Storage" for n in ("CrateStack", "PalletLoad", "LeanToRack", "RoofCrate", "RoofLogRack")}, **{n: "Storage" for n in UNDERGROUND},
          **{f"{k}Store{x}x{y}x{z}": "Storage" for k in ("Tank", "Crate", "Rack") for x, y, z in SIZED}}


def render_icon(coll, path, size_tiles, res=112):
    scene = bpy.context.scene
    for c in scene.collection.children:
        c.hide_render = c != coll
    for o in coll.objects:  # underground parts stay out of the toolbar icon
        o.hide_render = o.type == "MESH" and max(v[2] for v in o.bound_box) <= 0.001 and not coll.name.startswith("Underground")
    cam_data = bpy.data.cameras.new("IconCam")
    cam_data.type = "ORTHO"
    h = max((max(v[2] for v in o.bound_box) for o in coll.objects if o.type == "MESH"), default=1.0)
    h = max(h, 0.6)
    cam_data.ortho_scale = 1.25 * max(size_tiles * 1.3, h) + 0.3
    cam = bpy.data.objects.new("IconCam", cam_data)
    scene.collection.objects.link(cam)
    c = Vector((-size_tiles / 2, -size_tiles / 2, h / 2))
    if coll.name.startswith("Wall"):  # thin wall panels: frame the panel itself so each one's detail reads (no look-alike icons)
        pts = [o.matrix_world @ Vector(v) for o in coll.objects if o.type == "MESH" for v in o.bound_box]
        lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
        c = (lo + hi) / 2
        cam_data.ortho_scale = 1.05 * max(hi - lo)
    cam.location = c + Vector((0.7, 1.0, 0.85)).normalized() * 10  # from the game-front (entrance) side  # 3/4 view
    cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_shadows = True
    scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = res
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    # id map for the stock-style line sketch (sketch_icons.py): a random colour per part, 4x size, no shadows
    scene.display.shading.light = "STUDIO"  # face shading gives the inner edges, random colour the part borders
    scene.display.shading.color_type = "RANDOM"
    scene.display.shading.show_shadows = False
    scene.render.resolution_x = scene.render.resolution_y = res * 4
    scene.render.filepath = path.replace("Icon.png", "Ids.png")
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam)


def main():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    CLASH = {"PicnicTable", "FlowerArch", "LogBench", "StoneDam", "StoneLantern", "FerrisWheel", "Chimney", "WallBanner"}  # keep in step with build_blueprints.py
    only = sys.argv[sys.argv.index("--") + 2:]  # optional building names to rebuild
    settings = timbermesh_exporter.ExportSettings(bpy.context, True, True, False)
    for name, (fn, size) in BUILDINGS.items():
        if only and name not in only:
            continue
        if FOLDER.get(name) == "Storage" and os.environ.get("DECOR_BUILD_STORAGE") != "1":
            continue  # moved to Attached Storage (2026-12-20); DECOR_BUILD_STORAGE=1 still exports them for that mod
        # own folder for names that Folktails Village Decor also uses (CLASH in build_blueprints.py)
        out = os.path.join(ROOT, "Buildings", FOLDER.get(name, "Decoration"), ("DL" + name) if name in CLASH else name)
        os.makedirs(out, exist_ok=True)
        for f in FACTIONS:
            stages = [("Model", True), ("ConstructionStage0.Model", False)] + ([("Underground", None)] if name in UNDERGROUND else [])
            for stage, full in stages:
                cname = f"{('DL' + name) if name in CLASH else name}.{f}.{stage}"  # own file and root node name
                coll = new_collection(cname)
                if full is None:
                    underground_cap(coll, f, UNDERGROUND[name])
                else:
                    fn(coll, f, full)
                if full:
                    polish(name, coll, f)
                    add_supply_stores(name, coll, f)
                    split_roof(name, coll, f)
                    stock_windows(name, coll, f)
                timbermesh_exporter.Exporter.export_collection(coll, os.path.join(out, cname + ".timbermesh"), settings)
                fix_names(os.path.join(out, cname + ".timbermesh"))
                if full:  # visitor slots per model: build_blueprints keeps capacity at or below this (a save with more
                    # visitors than slots crashes on load: FixedSlotManager.ValidateSlots, Lookout 7 slots vs 12, 2026-12-20)
                    sp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "slot_counts.json")
                    sc = json.load(open(sp)) if os.path.exists(sp) else {}
                    sc[f"{name}.{f}"] = sum(1 for o in coll.objects if o.name.startswith("#Slot#") and "Entrance" not in o.name)
                    json.dump(sc, open(sp, "w"), indent=0, sort_keys=True)
                for o in coll.objects:  # free '#' names so the next faction does not get Blender's '.001' suffix
                    if o.name.startswith("#"):
                        o.name = "done" + o.name
                print("EXPORTED", cname)
                if full:
                    # unstamped render; build_blueprints stamps the mod marker into the mod folder (stamp_marker.py)
                    render_icon(coll, os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon_raw", f"{name}{f}Icon.png"), size)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.dirname(os.path.abspath(__file__)), "decor_models.blend"))


main()
