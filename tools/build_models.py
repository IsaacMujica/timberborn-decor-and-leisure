"""Build the Decor & Leisure models and icons in Blender (headless) and export .timbermesh.

Run: blender -b --factory-startup -noaudio --python build_models.py -- <mod_root>
Needs the Timbermesh Blender plugin in ~/Tools/blender-user-scripts/addons. Works in Blender 5.3 and 4.3.
Geometry is original; game materials are referenced by exact name only (the game resolves them at load time).
Tile coords: x in [0, W], y in [0, D] (game X/Z), z up. Blender output is rotated 180 deg so it spans [-W,0] x [-D,0],
matching the official JamStove example.
"""
import bpy, bmesh, json, math, os, random, re, sys
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.join(os.path.expanduser("~"), "Tools", "blender-user-scripts", "addons"))  # one copy for every Blender version
from timbermesh_blender_plugin import timbermesh_exporter

ROOT = sys.argv[sys.argv.index("--") + 1]
UV_SCALE = 0.25
COLORS = {  # only for icon renders (workbench); the game uses its own material
    "wood": (0.55, 0.36, 0.2, 1), "woodlight": (0.72, 0.52, 0.3, 1), "wooddark": (0.35, 0.24, 0.16, 1),
    "plank": (0.62, 0.44, 0.26, 1), "leaf": (0.3, 0.55, 0.2, 1), "dirt": (0.3, 0.2, 0.12, 1),
    "metal": (0.45, 0.45, 0.48, 1), "paint": (0.75, 0.35, 0.2, 1),
    "ugdirt": (0.22, 0.16, 0.11, 1), "lining": (0.45, 0.42, 0.28, 1), "stone": (0.6, 0.58, 0.52, 1),
    "thatch": (0.78, 0.66, 0.38, 1), "plaster": (0.9, 0.88, 0.82, 1), "cap": (0.85, 0.5, 0.2, 1), "glass": (1.0, 0.85, 0.45, 1), "berry": (0.3, 0.35, 0.7, 1), "paper": (0.92, 0.9, 0.8, 1),
    "water": (0.3, 0.55, 0.75, 1), "mud": (0.35, 0.25, 0.15, 1), "accent": (0.3, 0.35, 0.55, 1),
    "bark": (0.33, 0.25, 0.17, 1), "barkred": (0.45, 0.25, 0.14, 1), "barkpale": (0.55, 0.5, 0.4, 1),
}
FACTIONS = {
    "Folktails": {"wood": "BaseWood_Brown.Folktails", "woodlight": "BaseWood_LightBrown.Folktails",
                  "plank": "IrregularPlanks_Yellow.Folktails", "leaf": "Shrub.Folktails", "dirt": "DirtCommon",
                  "metal": "BaseMetal.Folktails", "wooddark": "BaseWood_Brown.Folktails",
                  "paint": "PaintedMetal.Folktails", "thatch": "ThatchedRoof.Folktails",
                  "plaster": "Plaster_White.Folktails", "cap": "BaseWood_Yellow.Folktails", "berry": "Blueberry",
                  "glass": "WindowsAtlas.Folktails", "water": "Water", "mud": "Mud", "paper": "Paper.Folktails",
                  "accent": "BaseWood_White.Folktails",
                  "ugdirt": "DirtUnderground", "lining": "IrregularPlanks_Mossy.Folktails", "stone": "Ruins",
                  "bark": "Oak", "barkred": "Pine", "barkpale": "Maple"},  # Mangrove is Iron Teeth only
    "IronTeeth": {"wood": "BaseWood_DarkBrown.IronTeeth", "woodlight": "BaseWood_Grey.IronTeeth",
                  "plank": "IrregularPlanks_Grey.IronTeeth", "leaf": "Shrub.IronTeeth", "dirt": "DirtCommon",
                  "metal": "BaseMetal.IronTeeth", "wooddark": "BaseWood_DarkBrown.IronTeeth",
                  "paint": "PaintedMetal.IronTeeth", "thatch": "RoofPlanks.IronTeeth",
                  "plaster": "Plaster_White.IronTeeth", "cap": "Plaster_Orange.IronTeeth", "berry": "Blueberry",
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
# ---------- Garden pergola: 2x2x1, reuses the Roof need ----------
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
# ---------- Carved totem: 1x1x2, reuses the BeaverStatue need ----------
# ---------- Story circle: 3x3 attraction, reuses the Campfire need (sitting, cap 6) ----------
SEATS = 6


# ================= Iron Teeth designs: riveted metal, square and industrial =================
def rivets(coll, name, pts, z, mat):
    for i, (x, y) in enumerate(pts):
        box(coll, f"{name}{i}", (x - 0.025, y - 0.025, z - 0.025), (x + 0.025, y + 0.025, z + 0.025), mat)


def leaf_cube(coll, name, mn, mx, mat, fringe=True):
    # Iron Teeth gardeners clip everything square: stacked square tiers like the stock Shrub.IronTeeth, filling the box
    rz = (mx[2] - mn[2]) / 1.3
    return shrub(coll, name, ((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2] + 0.3 * rz),
                 ((mx[0] - mn[0]) / 2 * 1.41, (mx[1] - mn[1]) / 2 * 1.41, rz), mat, int(mn[0] * 97 + mn[1] * 31) & 0xffff, fringe)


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
# --- Rooftop garden (2x2 attraction, only on roofs/platforms, 4 seats) ---
# --- Garden deck (2x2, you can build on top; small Shrub aura) ---
# --- Berry stall (2x2 stand, consumes Berries, 3 standing customers) ---
# --- Flower arch (1x1, posts on the corners so a path can run through; Shrub aura) ---
def potted(coll, name, x, y, z, M, ft, r=0.12, h=0.16):
    """Small planter with a shrub that laps over its rim: round clay pot (Folktails), square painted tub (Iron Teeth)."""
    if ft:
        cone(coll, f"{name}Pot", (x, y), r * 0.8, r, z, z + h, M["cap"], 8)
    else:
        box(coll, f"{name}Pot", (x - r, y - r, z), (x + r, y + r, z + h), M["paint"])
    blob(coll, f"{name}Leaf", (x, y, z + h + 0.03), (r * 1.25, r * 1.25, r * 1.4), M["leaf"], int(x * 131 + y * 71) & 0xffff)


# --- Mushroom ring (2x2 flat nature decor; Shrub aura) ---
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


# ================= Polish: bases and props (applied after the building function, full model only) =================
def plinth(coll, f, x0, y0, x1, y1, h=0.07):
    """Low base the stock buildings stand on: dark timber for Folktails, grey slab with dark skirting for Iron Teeth."""
    M = mats(f)
    if f == "Folktails":
        box(coll, "Base", (x0, y0, 0), (x1, y1, h), M["wooddark"])
    else:
        box(coll, "BaseSkirt", (x0, y0, 0), (x1, y1, h * 0.6), M["wood"])
        box(coll, "Base", (x0 + 0.04, y0 + 0.04, 0), (x1 - 0.04, y1 - 0.04, h), M["woodlight"])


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
            barrel(coll, "DeckBarrel", (2.7, 1.3), M, 1.05)
        else:
            crate(coll, "Crate", (0.35, 2.6), M)
            crate(coll, "DeckCrate", (2.7, 1.3), M, 1.05)
    elif name == "StoryCircle" and ft:
        barrel(coll, "Barrel", (2.75, 2.7), M)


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
    "TonicBar": [("Extract", (1.8, 0.5, 0.0)), ("Water", (1.32, 0.34, 0.0))],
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
    soften_trees(name, coll)
    interior_extras(name, coll, f)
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
              "AromaLounge": 1.15, "TonicBar": 1.03, "Hospital": 1.4, "BerryStall": 1.2, "Lookout": 1.7}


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


# --- Hot Spring v2: parts with hand-placed UVs, so boards keep their grain, posts show rings and rocks show cracks ---
PLAIN = (0.78, 0.97, 0.03, 0.22)   # BaseWood atlas: bare pale wood, used on chamfers as the worn edge stock models have
RINGS = (0.633, 0.742, 0.133, 0.240)  # BaseWood atlas: cut log end


def _emit(coll, name, bm, mat, uvf):
    """Close a part: outward faces, then uvf(face, vert) gives each corner its atlas position. Tile coords in, Blender out."""
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bm.normal_update()
    uv = bm.loops.layers.uv.verify()
    for fc in bm.faces:
        for l in fc.loops:
            l[uv].uv = uvf(fc, l.vert)
    _open_uvs(bm, uv)
    for v in bm.verts:
        v.co = to_blender(v.co)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    return o


def _lerp(r, a, b):
    return (r[0] + (r[1] - r[0]) * min(max(a, 0), 1), r[2] + (r[3] - r[2]) * min(max(b, 0), 1))


def _patch(co, ax, span, region):
    """Planar map of a point along the two axes other than `ax`, at one size for every face, kept inside `region`."""
    a, b = [(1, 2), (0, 2), (0, 1)][ax]
    return _lerp(region, co[a] / span % 1.0 if span > 9 else co[a] / span, co[b] / span)


def timber(coll, name, mn, mx, mat, grain, cols=1, seed=0, bevel=0.018, rot=None, at=None):
    """Chamfered board. `grain` is the long axis, `cols` how many painted boards run across it. rot/at turn it in place."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    d = [mx[i] - mn[i] for i in range(3)]
    for v in bm.verts:
        v.co = Vector([mn[i] + (v.co[i] + 0.5) * d[i] for i in range(3)])
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, 0.25 * min(d)), segments=1, affect="EDGES", profile=0.5)
    k0 = random.Random(name + str(seed)).randrange(0, 9 - cols)
    vs = min(0.31, 0.46 / d[grain])
    v0 = random.Random(name).uniform(0.015, 0.485 - vs * d[grain])
    metal = "Metal" in mat.name
    pre = {}
    bm.normal_update()
    uv = bm.loops.layers.uv.verify()
    for fc in bm.faces:
        n = fc.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for l in fc.loops:
            c = l.vert.co
            t = [(c[i] - mn[i]) / d[i] for i in range(3)]
            a, b = [i for i in range(3) if i != ax]
            if metal:
                l[uv].uv = (0.03 + 0.25 * (c[a] - mn[a]) % 0.44, 0.53 + 0.25 * (c[b] - mn[b]) % 0.44)
            elif abs(n[ax]) < 0.95 or ax == grain:  # chamfers and board ends: bare wood
                l[uv].uv = _lerp(PLAIN, t[a], t[b])
            else:
                w = a if b == grain else b
                l[uv].uv = ((k0 + 0.07) / 16 + t[w] * (cols - 0.14) / 16, v0 + (c[grain] - mn[grain]) * vs)
    if rot:
        bmesh.ops.transform(bm, matrix=Matrix.Translation(at) @ rot.to_4x4() @ Matrix.Translation(-Vector(at)), verts=bm.verts)
    return _emit_keep(coll, name, bm, mat)


def _open_uvs(bm, uv):
    """Faces whose map collapsed to a line or a point get a small flat patch at the same spot (the game needs an area
    to light a face from its normal map)."""
    for fc in bm.faces:
        p = [l[uv].uv.copy() for l in fc.loops]
        if abs(sum(p[i - 1].cross(p[i]) for i in range(len(p)))) > 2e-7:
            continue
        ax = max(range(3), key=lambda i: abs(fc.normal[i]))
        a, b = [i for i in range(3) if i != ax]
        mid, cen = sum(p, Vector((0, 0))) / len(p), fc.calc_center_median()
        for l in fc.loops:
            d = l.vert.co - cen
            l[uv].uv = (min(max(mid[0] + d[a] * 0.1, 0.002), 0.998), min(max(mid[1] + d[b] * 0.1, 0.002), 0.998))


def _emit_keep(coll, name, bm, mat):
    """_emit for parts that already carry their UVs."""
    uv = bm.loops.layers.uv.verify()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    _open_uvs(bm, uv)
    for v in bm.verts:
        v.co = to_blender(v.co)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    return o


def post(coll, name, c, r, z0, z1, mat, segs=7, tip=0.03, lean=(0, 0), bark=True):
    """Upright log: chamfered top with cut rings, bark or boards round the side."""
    bm = bmesh.new()
    a0 = random.Random(name).uniform(0, 1)
    rings = []
    for z, rr in ((z0, r * 1.06), (z1 - tip, r), (z1, r * 0.72)):
        h = (z - z0) / (z1 - z0)
        rings.append([bm.verts.new((c[0] + lean[0] * h + rr * math.cos(a0 + math.tau * i / segs),
                                    c[1] + lean[1] * h + rr * math.sin(a0 + math.tau * i / segs), z)) for i in range(segs)])
    uv = bm.loops.layers.uv.verify()
    for j in (0, 1):
        for i in range(segs):
            q = (rings[j][i], rings[j][(i + 1) % segs], rings[j + 1][(i + 1) % segs], rings[j + 1][i])
            fc = bm.faces.new(q)
            for l, (di, dj) in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                if j == 1:
                    l[uv].uv = _lerp(PLAIN, (i + di) / segs, dj)
                else:
                    top = 0.95 - 0.35 * (1 - dj) * min(1.0, z1 - z0)
                    l[uv].uv = (0.02 + 0.44 * (i + di) / segs, top)
    for ring, reg in ((rings[2], RINGS), (rings[0], PLAIN)):
        fc = bm.faces.new(ring)
        for i, l in enumerate(fc.loops):
            l[uv].uv = _lerp(reg, 0.5 + 0.5 * math.cos(math.tau * i / segs), 0.5 + 0.5 * math.sin(math.tau * i / segs))
    return _emit_keep(coll, name, bm, mat)


ROCK = (0.15, 0.47, 0.884, 0.927)  # Ruins atlas: one cracked stone block (the right half of that sheet is rust)


def rock(coll, name, c, rad, mat, seed, turn=0.0, flat=0.0):
    """Faceted boulder: hull of jittered points with worn edges, flat underside on the ground. `flat` squares off the top."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    n = 15
    for i in range(n):  # even spread over the sphere, then jitter
        z = 1 - 2 * (i + 0.5) / n
        a = i * 2.39996 + rnd.uniform(-0.35, 0.35)
        s = math.sqrt(1 - z * z) ** 0.7 * rnd.uniform(0.86, 1.08)
        x, y = s * math.cos(a) * rad[0], s * math.sin(a) * rad[1]
        z = min(z * rnd.uniform(0.9, 1.05), 1 - flat)
        bm.verts.new((c[0] + x * math.cos(turn) - y * math.sin(turn), c[1] + x * math.sin(turn) + y * math.cos(turn),
                      max(c[2], c[2] + rad[2] * (0.38 + 0.62 * z))))
    for i in range(6):  # wide foot so neighbours meet at the ground
        a = math.tau * i / 6 + rnd.uniform(-0.2, 0.2)
        x, y = 0.92 * math.cos(a) * rad[0], 0.92 * math.sin(a) * rad[1]
        bm.verts.new((c[0] + x * math.cos(turn) - y * math.sin(turn), c[1] + x * math.sin(turn) + y * math.cos(turn), c[2]))
    h = bmesh.ops.convex_hull(bm, input=bm.verts)
    bmesh.ops.delete(bm, geom=list({e for e in h["geom_interior"] + h["geom_unused"] if isinstance(e, bmesh.types.BMVert)}), context="VERTS")
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(14), verts=bm.verts, edges=bm.edges)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.016, segments=1, affect="EDGES", profile=0.5, clamp_overlap=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0015)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    ou = rnd.uniform(0.0, 0.5)
    cen = Vector(c)

    def uvf(fc, v):
        ax = max(range(3), key=lambda i: abs(fc.normal[i]))
        a, b = [(1, 2), (0, 2), (0, 1)][ax]
        p = v.co - cen
        if "Plaster" in mat.name:  # pale sandstone, as on the stock Campfire ring
            return _lerp((0.03, 0.97, 0.03, 0.97), ou + (p[a] + 0.4) * 0.4, ou + (p[b] + 0.4) * 0.4)
        lo = -0.05 if b == 2 else -rad[1] * 1.1
        return _lerp(ROCK, ou + (p[a] + rad[0]) / 3.2, (p[b] - lo) / max(0.42, 2.2 * rad[b]))
    return _emit(coll, name, bm, mat, uvf)


def sweep(coll, name, pts, r, mat, segs=6, region=(0.03, 0.47, 0.53, 0.97), per=0.5):
    """Round bar along a polyline (pipes, handles, slack ropes), closed at both ends."""
    pts = [Vector(p) for p in pts]
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    rings, dist, up = [], [0.0], None
    for i, p in enumerate(pts):
        t = ((pts[i] - pts[i - 1]).normalized() if i else Vector()) + ((pts[i + 1] - pts[i]).normalized() if i < len(pts) - 1 else Vector())
        t.normalize()
        up = (Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0.3, 0))) if up is None else up
        s = t.cross(up).normalized()
        up = s.cross(t).normalized()
        k = 1.0
        if 0 < i < len(pts) - 1:
            k = 1 / max(0.5, (pts[i] - pts[i - 1]).normalized().dot(t))
        rings.append([bm.verts.new(p + (s * math.cos(math.tau * j / segs) + up * math.sin(math.tau * j / segs)) * r * (1 + (k - 1) * 0.6))
                      for j in range(segs)])
        if i:
            dist.append(dist[-1] + (pts[i] - pts[i - 1]).length)
    f = lambda j, i: _lerp(region, j / segs, abs((dist[i] / per + 1) % 2 - 1))
    for i in range(len(pts) - 1):
        for j in range(segs):
            fc = bm.faces.new((rings[i][j], rings[i][(j + 1) % segs], rings[i + 1][(j + 1) % segs], rings[i + 1][j]))
            for l, (dj, di) in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                l[uv].uv = f(j + dj, i + di)
    for ring in (rings[0], rings[-1]):
        for l in bm.faces.new(ring).loops:
            l[uv].uv = _lerp(region, 0.5, 0.5)
    return _emit_keep(coll, name, bm, mat)


def slack(a, b, sag, n=5):
    """Points of a rope hanging between a and b."""
    return [tuple(a[k] + (b[k] - a[k]) * i / n - (sag * 4 * (i / n) * (1 - i / n) if k == 2 else 0) for k in range(3)) for i in range(n + 1)]


def segment(coll, name, c, r_in, r_out, a0, a1, z0, z1, mat, cols=1, upright=False, bevel=0.018):
    """Mitred piece of a many-sided ring (r = to the corner). Grain runs along the side, or up it with upright=True."""
    bm = bmesh.new()
    P = lambda r, a, z: bm.verts.new((c[0] + r * math.cos(a), c[1] + r * math.sin(a), z))
    lo = [P(r_in, a0, z0), P(r_out, a0, z0), P(r_out, a1, z0), P(r_in, a1, z0)]
    hi = [P(r_in, a0, z1), P(r_out, a0, z1), P(r_out, a1, z1), P(r_in, a1, z1)]
    bm.faces.new(lo), bm.faces.new(hi)
    for i in range(4):
        bm.faces.new((lo[i], lo[(i + 1) % 4], hi[(i + 1) % 4], hi[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bevel:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=1, affect="EDGES", profile=0.5)
    am = (a0 + a1) / 2
    out, side = Vector((math.cos(am), math.sin(am), 0)), Vector((-math.sin(am), math.cos(am), 0))
    half, r0, r1 = r_out * math.sin((a1 - a0) / 2), r_in * math.cos((a1 - a0) / 2), r_out * math.cos((a1 - a0) / 2)
    k0, cen = random.Random(name).randrange(0, 9 - cols), Vector((c[0], c[1], 0))
    kind = "metal" if "Metal" in mat.name else "plaster" if "Plaster" in mat.name else "wood"

    def uvf(fc, v):
        p = v.co - cen
        s, h, w = (p.dot(side) + half) / (2 * half), (p.z - z0) / (z1 - z0), (p.dot(out) - r0) / (r1 - r0)
        no, ns, nz = abs(fc.normal.dot(out)), abs(fc.normal.dot(side)), abs(fc.normal.z)
        if kind == "metal":
            return _lerp((0.03, 0.47, 0.53, 0.97), s * half, h * 0.3 if no > 0.7 else w * 0.3)
        if kind == "plaster":
            return _lerp((0.05, 0.95, 0.05, 0.95), s * half, h * 0.3 if no > 0.7 else w * 0.3)
        if max(no, nz) < 0.95:
            return _lerp(PLAIN, s, h)
        if upright and no > 0.95:
            return ((k0 + 0.05) / 16 + s * (cols - 0.1) / 16, 0.05 + 0.31 * (p.z - z0) * 1.2)
        return ((k0 + 0.07) / 16 + (h if no > 0.95 else w) * (cols - 0.14) / 16, 0.02 + 0.46 * s)
    return _emit(coll, name, bm, mat, uvf)


def bush(coll, name, c, r, h, mat, seed):
    """Low round shrub that wears the painted leaf cluster of the stock Shrub sheet as one clump, not as scraps."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    segs, rings = 9, []
    a0 = rnd.uniform(0, 1)
    for z, k in ((0.0, 0.72), (0.28, 1.0), (0.66, 0.8), (0.93, 0.42)):
        rings.append([bm.verts.new((c[0] + r * k * j * math.cos(a), c[1] + r * k * j * math.sin(a), c[2] + h * (z + (rnd.uniform(-0.07, 0.07) if z else 0))))
                      for i in range(segs) for a, j in [(a0 + math.tau * (i + 0.5 * (len(rings) % 2)) / segs, 1.14 if (i + len(rings)) % 2 else 0.88)]])
    top = bm.verts.new((c[0], c[1], c[2] + h))
    for a, b in zip(rings, rings[1:]):
        for i in range(segs):
            bm.faces.new((a[i], a[(i + 1) % segs], b[i])), bm.faces.new((a[(i + 1) % segs], b[(i + 1) % segs], b[i]))
    for i in range(segs):
        bm.faces.new((rings[-1][i], rings[-1][(i + 1) % segs], top))
    bm.faces.new(rings[0])

    def uvf(fc, v):  # unroll the dome from its top, so leaves stay leaf-sized down the sides
        d = v.co - Vector(c)
        t = 0.205 * min(1.0, 1.05 - 0.85 * max(0.0, d.z) / h)
        a = math.atan2(d.y, d.x)
        return (0.752 + t * math.cos(a) * (d.xy.length > 1e-4), 0.752 + t * math.sin(a) * (d.xy.length > 1e-4))
    return _emit(coll, name, bm, mat, uvf)


def bath_lamp(coll, name, x, y, z, M, ft):
    """Lantern in the shape of the stock ones: base, lit body, cap. Round for Folktails, square and tapered for Iron Teeth."""
    segs = 6 if ft else 4
    frame = M["wood"] if ft else M["accent"]
    a0 = 0 if ft else math.pi / 4

    def drum(nm, prof, mat, lit=False):
        bm = bmesh.new()
        R = [[bm.verts.new((x + r * math.cos(a0 + math.tau * i / segs), y + r * math.sin(a0 + math.tau * i / segs), zz)) for i in range(segs)] for zz, r in prof]
        for a, b in zip(R, R[1:]):
            for i in range(segs):
                bm.faces.new((a[i], a[(i + 1) % segs], b[(i + 1) % segs], b[i]))
        bm.faces.new(R[0]), bm.faces.new(R[-1])
        z0, z1 = prof[0][0], prof[-1][0]
        reg = (0.78, 0.86, 0.08, 0.20) if lit else PLAIN if ft else (0.02, 0.2, 0.52, 0.7)
        return _emit(coll, nm, bm, mat, lambda fc, v: _lerp(reg, 0.5 + (v.co.x + v.co.y - x - y) * 3, (v.co.z - z0) / (z1 - z0)))
    k = 1.0 if ft else 1.15
    drum(name + "Base", [(z, 0.078 * k), (z + 0.03, 0.078 * k)], frame)
    drum(name + "Glass", [(z + 0.03, 0.058 * k), (z + 0.09, 0.07 * k if ft else 0.056 * k), (z + 0.15, 0.052 * k)], M["glass"], True)
    drum(name + "Cap", [(z + 0.15, 0.076 * k), (z + 0.175, 0.07 * k), (z + 0.205, 0.03 * k)], frame)


def hot_spring(coll, f, full=True):
    """3x3x1. Folktails (0.38.4): a natural rock spring that spills down an outcrop, with a rope-railed deck. Iron Teeth
    (0.38.5): an eight-sided boarded tub fed by a riveted boiler. Same slot names, water level (0.21) and footprint; the float spots are turned so that none
    sits under the falling water."""
    (hot_spring_ft if f == "Folktails" else hot_spring_it)(coll, mats(f), full)
    if not full:
        return
    for i, (x, y, _) in enumerate(ring_of(6, (1.5, 1.7), 0.6, 0.2, 0.0)):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.2), (1.5, 1.7, 0.2))
    for i, x in enumerate((0.9, 2.1)):
        slot(coll, f"#Slot#Seat_{i}", (x, 0.35, 0.12), (x, 1.5, 0.12))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def bath_deck(coll, M, top, trim, full=True):
    """Boards front to back on two bearers, with a front fascia. Top at 0.12, where the seat slots are."""
    for k, y in enumerate((0.1, 0.42)):
        timber(coll, f"Bearer{k}", (0.64, y, 0.0), (2.36, y + 0.08, 0.065), trim, 0)
    if not full:
        return
    timber(coll, "Fascia", (0.58, 0.005, 0.0), (2.42, 0.055, 0.105), trim, 0)
    n, w = 9, 1.8 / 9
    for k in range(n):
        dz = random.Random(k + 5).uniform(-0.004, 0.004)
        timber(coll, f"Board{k}", (0.6 + k * w + 0.004, 0.0 + 0.012 * (k % 2), 0.065 + dz), (0.6 + (k + 1) * w - 0.004, 0.545, 0.12 + dz), top, 1, seed=k)


def hot_spring_ft(coll, M, full):
    c = (1.5, 1.66)
    rope = material("Details.Folktails", "thatch")
    ROPE = (0.758, 0.806, 0.51, 0.99)
    # one closed ring under the boulders holds the water, so nothing can show through between two rocks
    seg = 16
    for k in range(seg):
        rock_ring(coll, f"Rim{k}", c, 0.93, 1.2, math.tau * k / seg, math.tau * (k + 1) / seg, 0.0, 0.235, M["stone"])
    # boulders: big and tall at the back, low at the sides, open at the entry
    N, front = 15, math.radians(-90)
    for k in range(N):
        a = front + math.tau * (k + 0.5) / N
        back = 0.5 + 0.5 * math.sin(a)  # 0 at the deck, 1 at the back
        if abs(math.cos(a)) < 0.34 and math.sin(a) < 0:
            continue
        if not full and k % 2:
            continue
        rnd = random.Random(700 + k)
        big = rnd.uniform(0.85, 1.15)
        rr = 1.12 + rnd.uniform(-0.015, 0.03)
        rock(coll, f"Boulder{k}", (c[0] + rr * math.cos(a), c[1] + rr * math.sin(a), 0.0),
             (0.215 * big, 0.265, (0.3 + 0.12 * back) * big), M["plaster"], 720 + k, turn=a, flat=0.12)
    bath_deck(coll, M, M["woodlight"], M["wood"], full)
    if not full:
        return
    cylinder(coll, "PoolBed", c, 0.97, 0.0, 0.05, M["stone"], 24)
    cylinder(coll, "Water", c, 0.985, 0.05, 0.21, M["water"], 24)
    # entry: a flat stone over the rim, then one under the water
    arc_stone(coll, "EntryStone", c, 0.94, 1.225, front, 0.34, 0.1, 0.275, M["plaster"])
    # outcrop with the spring: three ledges, water sheets from one to the next
    rock(coll, "Crag0", (1.5, 2.77, 0.0), (0.4, 0.24, 0.62), M["plaster"], 770, flat=0.3)
    rock(coll, "Crag1", (1.17, 2.72, 0.0), (0.26, 0.25, 0.86), M["plaster"], 771, flat=0.1)
    rock(coll, "Crag2", (1.86, 2.74, 0.0), (0.25, 0.23, 0.72), M["plaster"], 772, flat=0.1)
    rock(coll, "Crag3", (1.5, 2.83, 0.0), (0.27, 0.14, 0.98), M["plaster"], 773, flat=0.15)
    fall(coll, "Fall", [(2.77, 0.60), (2.61, 0.585), (2.52, 0.53), (2.485, 0.38), (2.47, 0.2)], 1.5, (0.085, 0.10, 0.11, 0.12, 0.14), M["water"])
    # stake screen in two wings that step down away from the outcrop
    wing = [(0.98 - 0.125 * k, 2.93) for k in range(7)] + [(0.09, 2.86 - 0.125 * k) for k in range(5)]
    for s, mir in enumerate((False, True)):
        for k, (x, y) in enumerate(wing):
            h = 0.86 - 0.035 * k + random.Random(k + 40 * s).uniform(-0.05, 0.05)
            post(coll, f"Stake{s}_{k}", (3 - x if mir else x, y), 0.066, 0.0, h, M["wood"], 6, lean=(0, random.Random(k + 9 * s).uniform(-0.012, 0.012)))
        for z in (0.2, 0.44):  # rope lashings in front of the stakes
            q = [(1.0, 2.93, z + 0.06), (1.03, 2.857, z + 0.06), (0.6, 2.857, z + 0.03), (0.165, 2.857, z), (0.165, 2.37, z - 0.03), (0.1, 2.35, z - 0.03)]
            sweep(coll, f"Lash{s}{int(z * 10)}", [((3 - p[0]) if mir else p[0], p[1], p[2]) for p in q], 0.018, rope, 5, ROPE, 0.6)
    for i, (x, y, r, h) in enumerate([(0.36, 2.62, 0.21, 0.36), (2.66, 2.64, 0.2, 0.32), (0.2, 0.74, 0.17, 0.26), (2.8, 0.78, 0.19, 0.3), (2.62, 0.62, 0.12, 0.17)]):
        bush(coll, f"Bush{i}", (x, y, 0.0), r, h, M["leaf"], 640 + i)
    # deck rail: lantern posts at the front, short posts by the pool, slack rope between
    for i, x in enumerate((0.5, 2.5)):
        post(coll, f"LampPost{i}", (x, 0.09), 0.065, 0.0, 0.56, M["wood"], 7)
        post(coll, f"RailPost{i}", (x, 0.5), 0.055, 0.0, 0.42, M["wood"], 7)
        bath_lamp(coll, f"Lantern{i}", x, 0.09, 0.56, M, True)
        sweep(coll, f"Rail{i}", slack((x, 0.14, 0.42), (x, 0.46, 0.33), 0.05), 0.018, rope, 5, ROPE, 0.6)
        for nm, y, z, r in (("A", 0.09, 0.42, 0.074), ("B", 0.5, 0.33, 0.064)):
            sweep(coll, f"Knot{nm}{i}", [(x, y, z - 0.025), (x, y, z + 0.025)], r, rope, 7, ROPE, 0.6)
    post(coll, "Stool", (2.78, 0.28), 0.15, 0.0, 0.2, M["wood"], 9)


def rock_ring(coll, name, c, r_in, r_out, a0, a1, z0, z1, mat):
    """Piece of the stone kerb under the boulders."""
    bm = bmesh.new()
    P = lambda r, a, z: bm.verts.new((c[0] + r * math.cos(a), c[1] + r * math.sin(a), z))
    lo = [P(r_in, a0, z0), P(r_out, a0, z0), P(r_out, a1, z0), P(r_in, a1, z0)]
    hi = [P(r_in, a0, z1), P(r_out - 0.06, a0, z1), P(r_out - 0.06, a1, z1), P(r_in, a1, z1)]
    bm.faces.new(lo), bm.faces.new(hi)
    for i in range(4):
        bm.faces.new((lo[i], lo[(i + 1) % 4], hi[(i + 1) % 4], hi[i]))
    am = (a0 + a1) / 2

    def uvf(fc, v):
        d = v.co - Vector((c[0], c[1], 0))
        s = (math.atan2(d.y, d.x) - am + math.pi) % math.tau - math.pi
        return _lerp(ROCK, 0.5 + s, (v.co.z / 0.3 if abs(fc.normal.z) < 0.7 else (d.xy.length - r_in) / 0.3))
    return _emit(coll, name, bm, mat, uvf)


def arc_stone(coll, name, c, r_in, r_out, a, half, z0, z1, mat, n=6):
    """One flat stone that follows the round kerb."""
    bm = bmesh.new()
    pts = [(r_out, a - half + 2 * half * k / n) for k in range(n + 1)] + [(r_in, a + half - 2 * half * k / n) for k in range(n + 1)]
    lo, hi = ([bm.verts.new((c[0] + r * math.cos(t), c[1] + r * math.sin(t), z)) for r, t in pts] for z in (z0, z1))
    bm.faces.new(lo), bm.faces.new(hi)
    for i in range(len(pts)):
        j = (i + 1) % len(pts)
        bm.faces.new((lo[i], lo[j], hi[j], hi[i]))
    return _emit(coll, name, bm, mat, lambda fc, v: (0.5 + (v.co.x - c[0]) * 0.45, 0.5 + (v.co.y - c[1] + (v.co.z if abs(fc.normal.z) < 0.7 else 0)) * 0.45))


def fall(coll, name, path, x, half, mat, t=0.02):
    """Closed sheet of water that follows a (y, z) path down a rock face and widens as it falls."""
    bm = bmesh.new()
    rows = [[bm.verts.new((x + s * w, y - dy, z + dz)) for s, dy, dz in ((-1, 0, 0), (1, 0, 0), (1, t, t), (-1, t, t))] for (y, z), w in zip(path, half)]
    for a, b in zip(rows, rows[1:]):
        for i in range(4):
            bm.faces.new((a[i], a[(i + 1) % 4], b[(i + 1) % 4], b[i]))
    bm.faces.new(rows[0]), bm.faces.new(rows[-1])
    return _emit(coll, name, bm, mat, lambda fc, v: _lerp((0.1, 0.9, 0.1, 0.9), 0.5 + (v.co.x - x) * 1.2, (v.co.z + path[0][0] - v.co.y) * 0.6))


def prism(coll, name, c, r, a0, z0, z1, mat, n=8):
    """n-sided disc turned by a0, planar UVs (cylinder() can't turn its corners to match the tub)."""
    bm = bmesh.new()
    lo, hi = ([bm.verts.new((c[0] + r * math.cos(a0 + math.tau * k / n), c[1] + r * math.sin(a0 + math.tau * k / n), z)) for k in range(n)] for z in (z0, z1))
    bm.faces.new(lo), bm.faces.new(hi)
    for i in range(n):
        bm.faces.new((lo[i], lo[(i + 1) % n], hi[(i + 1) % n], hi[i]))
    return _emit(coll, name, bm, mat, lambda fc, v: (0.5 + (v.co.x - c[0]) * 0.25, 0.5 + (v.co.y - c[1]) * 0.25))


def glow(coll, name, mn, mx, mat):
    """Small lit pane; UVs stay on the glowing glass of the windows sheet."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector([mn[i] + (v.co[i] + 0.5) * (mx[i] - mn[i]) for i in range(3)])
    return _emit(coll, name, bm, mat, lambda fc, v: _lerp((0.78, 0.86, 0.08, 0.20), (v.co.x - mn[0]) / (mx[0] - mn[0]), (v.co.z - mn[2]) / (mx[2] - mn[2])))


def hot_spring_it(coll, M, full):
    c, n, h = (1.5, 1.7), 8, math.radians(22.5)
    R = lambda flat: flat / math.cos(h)  # distance to the side -> distance to the corner
    A = lambda k: h + math.tau * k / n
    grey, dark = M["woodlight"], M["accent"]
    for k in range(n):
        if not full and k in (1, 2, 3):
            continue
        segment(coll, f"Sill{k}", c, R(1.0), R(1.175), A(k), A(k + 1), 0.0, 0.07, grey)
        segment(coll, f"Wall{k}", c, R(1.01), R(1.145), A(k), A(k + 1), 0.07, 0.29, dark, 7, True, 0.0)
        if full:
            segment(coll, f"Coping{k}", c, R(0.985), R(1.18), A(k), A(k + 1), 0.29, 0.35, grey, 1)
            a, r = A(k), R(1.165)  # corner stiles
            timber(coll, f"Stile{k}", (c[0] + r * math.cos(a) - 0.05, c[1] + r * math.sin(a) - 0.05, 0.0),
                   (c[0] + r * math.cos(a) + 0.05, c[1] + r * math.sin(a) + 0.05, 0.385), grey, 2, rot=Matrix.Rotation(a, 3, "Z"),
                   at=(c[0] + r * math.cos(a), c[1] + r * math.sin(a), 0))
    bath_deck(coll, M, grey, dark, full)
    if not full:
        return
    cylinder(coll, "PoolBed", c, 1.03, 0.0, 0.05, M["plaster"], 8)
    prism(coll, "Water", c, R(1.005), h, 0.05, 0.21, M["water"])
    timber(coll, "Step", (1.16, 0.38, 0.12), (1.84, 0.53, 0.235), grey, 0)
    for i, x in enumerate((1.2, 1.8)):  # grab rails over the coping
        sweep(coll, f"Grab{i}", [(x, 0.45, 0.235), (x, 0.45, 0.5), (x, 0.51, 0.57), (x, 0.72, 0.57), (x, 0.78, 0.5), (x, 0.78, 0.12)], 0.024, M["metal"], 6)
    # boiler in the back left corner: drum with hoops, fire door, flue; hot pipe pours into the tub, cold pipe returns low
    b = (0.4, 2.74)
    sweep(coll, "BoilerFoot", [(*b, 0.0), (*b, 0.06)], 0.235, M["metal"], 10)
    sweep(coll, "Boiler", [(*b, 0.05), (*b, 0.66)], 0.205, M["metal"], 10)
    sweep(coll, "BoilerDome", [(*b, 0.66), (*b, 0.72)], 0.165, M["metal"], 10)
    for i, z in enumerate((0.14, 0.38, 0.6)):
        sweep(coll, f"Hoop{i}", [(*b, z), (*b, z + 0.045)], 0.222, M["paint"], 10, (0.1, 0.16, 0.1, 0.9))
    sweep(coll, "Flue", [(*b, 0.72), (*b, 0.93)], 0.06, M["metal"], 8)
    sweep(coll, "FlueCap", [(*b, 0.93), (*b, 0.97)], 0.095, M["paint"], 8, (0.1, 0.16, 0.1, 0.9))
    timber(coll, "FireDoor", (b[0] - 0.09, b[1] - 0.245, 0.2), (b[0] + 0.09, b[1] - 0.18, 0.36), dark, 2)
    glow(coll, "FireGlass", (b[0] - 0.055, b[1] - 0.26, 0.235), (b[0] + 0.055, b[1] - 0.24, 0.325), M["glass"])
    u = Vector((1, -1, 0)).normalized()
    p = lambda d, z: (b[0] + u.x * d, b[1] + u.y * d, z)
    sweep(coll, "HotPipe", [p(0.15, 0.52), p(0.49, 0.52), p(0.56, 0.49), p(0.58, 0.42)], 0.042, M["metal"], 8)
    sweep(coll, "HotFlange", [p(0.2, 0.52), p(0.235, 0.52)], 0.07, M["paint"], 8, (0.1, 0.16, 0.1, 0.9))
    sweep(coll, "Pour", [p(0.58, 0.43), p(0.585, 0.2)], 0.028, M["water"], 6)
    wheel = p(0.33, 0.6)
    sweep(coll, "ValveStem", [(wheel[0], wheel[1], 0.54), (wheel[0], wheel[1], 0.615)], 0.016, M["metal"], 6)
    sweep(coll, "ValveWheel", [(wheel[0], wheel[1], 0.605), (wheel[0], wheel[1], 0.63)], 0.06, M["paint"], 8, (0.1, 0.16, 0.1, 0.9))
    # boarded screen along the back, two framed bays with a brace each like the stock pool
    y0, y1, zt = 2.92, 2.98, 0.8
    xs = (0.84, 1.86, 2.88)
    for i, x in enumerate(xs):
        timber(coll, f"ScreenPost{i}", (x - 0.06, y0 - 0.03, 0.0), (x + 0.06, y1 + 0.015, zt + 0.07), grey, 2)
    for i in range(2):
        a, e = xs[i] + 0.06, xs[i + 1] - 0.06
        timber(coll, f"ScreenPanel{i}", (a, y0 + 0.02, 0.07), (e, y1 - 0.01, zt - 0.07), dark, 2, 8, bevel=0.004)
        timber(coll, f"ScreenTop{i}", (a, y0, zt - 0.07), (e, y1, zt), grey, 0)
        timber(coll, f"ScreenLow{i}", (a, y0, 0.0), (e, y1, 0.07), grey, 0)
        L, ang = e - a, math.atan2(zt - 0.14, e - a) * (1 if i else -1)
        cx, cz = (a + e) / 2, zt / 2
        timber(coll, f"ScreenBrace{i}", (cx - L * 0.56, y0 + 0.005, cz - 0.035), (cx + L * 0.56, y0 + 0.03, cz + 0.035), grey, 0,
               rot=Matrix.Rotation(-ang, 3, "Y"), at=(cx, y0, cz))
    # lamps: two at the deck, one on the middle and one on the end screen post
    for i, x in enumerate((0.5, 2.5)):
        timber(coll, f"LampPost{i}", (x - 0.065, 0.025, 0.0), (x + 0.065, 0.155, 0.5), dark, 2)
        bath_lamp(coll, f"Lantern{i}", x, 0.09, 0.5, M, False)
    timber(coll, "Locker", (2.6, 0.08, 0.0), (2.92, 0.36, 0.2), dark, 0, 2)
    timber(coll, "LockerLid", (2.58, 0.06, 0.2), (2.94, 0.38, 0.245), grey, 0, 2)
    timber(coll, "ShelfBox", (2.52, 2.62, 0.0), (2.84, 2.88, 0.3), dark, 2, 3)
    timber(coll, "ShelfLid", (2.5, 2.6, 0.3), (2.86, 2.885, 0.345), grey, 0, 2)


# ---- roof kit: 3x3x1 pieces that stack on any roof-ready building (Gym, Open-Air Ward, Bathhouse, stock Barrack).
# Local z=0 is the top of the building below; every piece starts with an eave frame so it reads as one building.
def roof_base(coll, f, M, ft, full):
    frame_beams(coll, "Eave", -0.05, -0.05, 3.05, 3.05, 0.1, M, ft)
    if not full:
        for i, (x, y) in enumerate(((0.1, 0.1), (2.9, 0.1), (0.1, 2.9), (2.9, 2.9))):
            box(coll, f"Stub{i}", (x - 0.06, y - 0.06, 0.0), (x + 0.06, y + 0.06, 0.4), M["wood"] if ft else M["paint"])
    return full


# ---- wall kit: 1x1x2 panels along the front edge of a tile (rotate to pick the side). They occupy only "Top", so they
# can go inside the tiles of the Beaver Gym and the Open-Air Ward, whose blocks leave "Top" free, or on open ground.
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


# ---------- 0.38.5: ten redrawn buildings (drafts: tools/sculta drafts of 2026-12-30). Slots, footprints and heights as before ----------
def _reg(mat):
    if mat.name == "Blueberry":  # one berry of the stock bush sheet
        return (0.268, 0.298, 0.892, 0.922)
    return (0.03, 0.47, 0.53, 0.97) if "Metal" in mat.name else PLAIN if "Wood" in mat.name else (0.05, 0.95, 0.05, 0.95)


def spin(a):
    return Matrix.Rotation(a, 3, "Z")


def strut(coll, name, a, b, w, d, mat, cols=1):
    """Squared timber from point a to point b, w by d thick."""
    a, b = Vector(a), Vector(b)
    n = (b - a).length
    q = Vector((0, 0, 1)).rotation_difference(b - a).to_matrix()
    return timber(coll, name, (a.x - w / 2, a.y - d / 2, a.z), (a.x + w / 2, a.y + d / 2, a.z + n), mat, 2, cols, rot=q, at=tuple(a))


def pole(coll, name, a, b, r, mat, segs=8, r2=None, rings=RINGS):
    """Round log from a to b, chamfered at both ends, cut rings on the ends (wood) or plain metal."""
    a, b = Vector(a), Vector(b)
    r2 = r if r2 is None else r2
    n = (b - a).length
    q = Vector((0, 0, 1)).rotation_difference(b - a).to_matrix()
    tip = min(0.025, r * 0.3)
    bm = bmesh.new()
    R = [[bm.verts.new(a + q @ Vector((rr * math.cos(math.tau * i / segs), rr * math.sin(math.tau * i / segs), z))) for i in range(segs)]
         for z, rr in ((0, r - tip), (tip, r), (n - tip, r2), (n, r2 - tip))]
    uv = bm.loops.layers.uv.verify()
    metal = "Metal" in mat.name
    for j in range(3):
        for i in range(segs):
            fc = bm.faces.new((R[j][i], R[j][(i + 1) % segs], R[j + 1][(i + 1) % segs], R[j + 1][i]))
            for l, (di, dj) in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                if metal:
                    l[uv].uv = _lerp(_reg(mat), (i + di) / segs, (j + dj) / 3)
                elif j == 1:
                    l[uv].uv = (0.02 + 0.44 * (i + di) / segs, 0.95 - 0.38 * dj * min(1.0, n))
                else:
                    l[uv].uv = _lerp(PLAIN, (i + di) / segs, dj)
    for ring in (R[0], R[3]):
        for i, l in enumerate(bm.faces.new(ring).loops):
            l[uv].uv = _lerp(_reg(mat) if metal else rings, 0.5 + 0.5 * math.cos(math.tau * i / segs), 0.5 + 0.5 * math.sin(math.tau * i / segs))
    return _emit_keep(coll, name, bm, mat)


def turned(coll, name, c, prof, mat, segs=10, a0=0.0):
    """Lathe shape: prof = [(z, r), ...] from bottom to top; r 0 closes to a point."""
    bm = bmesh.new()
    R = [[bm.verts.new((c[0], c[1], z))] if r == 0 else
         [bm.verts.new((c[0] + r * math.cos(a0 + math.tau * i / segs), c[1] + r * math.sin(a0 + math.tau * i / segs), z)) for i in range(segs)] for z, r in prof]
    for a, b in zip(R, R[1:]):
        for i in range(segs):
            j = (i + 1) % segs
            bm.faces.new([a[0], b[j], b[i]] if len(a) == 1 else [a[i], a[j], b[0]] if len(b) == 1 else [a[i], a[j], b[j], b[i]])
    for ring in (R[0], R[-1]):
        if len(ring) > 1:
            bm.faces.new(ring)
    rm, z0, z1 = max(r for _, r in prof), prof[0][0], prof[-1][0]
    return _emit(coll, name, bm, mat, lambda fc, v: _lerp(_reg(mat), 0.5 + 0.5 * (v.co.x - c[0]) / rm, 0.5 + 0.5 * (v.co.y - c[1]) / rm)
                 if abs(fc.normal.z) > 0.5 else _lerp(_reg(mat), 0.5 + 0.5 * (v.co.x - c[0] + v.co.y - c[1]) / rm / 1.42, (v.co.z - z0) / (z1 - z0)))


def ball(coll, name, c, rad, mat, sub=1):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
    for v in bm.verts:
        v.co = Vector([c[i] + v.co[i] * rad[i] for i in range(3)])
    return _emit(coll, name, bm, mat, lambda fc, v: _lerp(_reg(mat), 0.5 + 0.5 * (v.co.x - c[0]) / rad[0], 0.5 + 0.5 * (v.co.z - c[2]) / rad[2]))


def slab(coll, name, pts, y0, y1, mat):
    """Flat board cut to an outline in x/z."""
    bm = bmesh.new()
    A, B = ([bm.verts.new((x, y, z)) for x, z in pts] for y in (y0, y1))
    bm.faces.new(A), bm.faces.new(B)
    for i in range(len(pts)):
        j = (i + 1) % len(pts)
        bm.faces.new((A[i], A[j], B[j], B[i]))
    bmesh.ops.bevel(bm, geom=[e for e in bm.edges if len({round(v.co.y, 4) for v in e.verts}) == 1], offset=0.012, segments=1, affect="EDGES")
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return _emit(coll, name, bm, mat, lambda fc, v: (0.02 + 0.4 * (v.co.x - min(xs)) / (max(xs) - min(xs)) * 0.31, 0.05 + 0.35 * (v.co.z - min(zs))))


def block(coll, name, mn, mx, mat, seed, jit=0.016, bevel=0.03):
    """Rough-cut stone: worn edges, corners a little off square, inside mn..mx."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector([mn[i] + (v.co[i] + 0.5) * (mx[i] - mn[i]) - (1 if v.co[i] > 0 else -1) * rnd.uniform(0, jit) for i in range(3)])
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=1, affect="EDGES", profile=0.5)
    ou = rnd.uniform(0, 0.4)

    def uvf(fc, v):
        ax = max(range(3), key=lambda i: abs(fc.normal[i]))
        a, b = [i for i in range(3) if i != ax]
        return _lerp((0.03, 0.97, 0.03, 0.97), ou + (v.co[a] - mn[a]) * 0.5, ou + (v.co[b] - mn[b]) * 0.5)
    return _emit(coll, name, bm, mat, uvf)


def story_circle(coll, f, full=True):
    """Fireside ring: five split-log benches with backs, a stone-ringed stump with the book and the lantern."""
    M, c = mats(f), (1.5, 1.5)
    cylinder(coll, "Ground", c, 1.4, 0, 0.03, M["dirt"], 16)
    for i in range(1, SEATS) if full else (2, 3):
        a = math.tau * i / SEATS - math.pi / 2
        s = spin(a - math.pi / 2)
        at = (1.5, 1.5, 0)
        place = lambda x, y, z: tuple(Vector(at) + s @ Vector((x, y, z)))
        for k, dx in enumerate((-0.26, 0.26)):
            pole(coll, f"Stub{i}_{k}", place(dx, 0.88, 0.11), place(dx, 1.16, 0.11), 0.095, M["wood"], 7)
        if not full:
            continue
        timber(coll, f"Bench{i}", (1.09, 2.35, 0.19), (1.91, 2.66, 0.28), M["woodlight"], 0, 2, i, 0.025, s, at)
        timber(coll, f"Back{i}", (1.07, 2.685, 0.38), (1.93, 2.74, 0.56), M["woodlight"], 0, 1, i, 0.018, s, at)
        for k, x in enumerate((1.2, 1.8)):
            timber(coll, f"Stake{i}_{k}", (x - 0.035, 2.74, 0.02), (x + 0.035, 2.8, 0.62), M["wood"], 2, 1, i, 0.015, s, at)
    if full:
        for k in range(9):
            a = k * math.tau / 9 + 0.1
            rock(coll, f"Hearth{k}", (1.5 + 0.43 * math.cos(a), 1.5 + 0.43 * math.sin(a), 0.02), (0.14, 0.12, 0.14 + 0.03 * (k % 3)), M["plaster"], 900 + k, a + math.pi / 2)
        post(coll, "Stump", c, 0.25, 0.02, 0.43, M["wooddark"], 9)
        bath_lamp(coll, "StoryLamp", 1.42, 1.54, 0.43, M, True)
        timber(coll, "Book", (1.51, 1.38, 0.43), (1.66, 1.52, 0.465), M["plaster"], 0, 1, 0, 0.008, spin(0.3), (1.58, 1.45, 0.43))
        for i in range(SEATS):
            a = math.tau * i / SEATS - math.pi / 2  # first seat faces the entrance side
            slot(coll, f"#Slot#Seat_{i}", (1.5 + math.cos(a), 1.5 + math.sin(a), 0.28 if i else 0.03), (1.5, 1.5, 0.2))
        slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def story_circle_it(coll, f, full=True):
    """Square deck, three benches with board backs, a banded drum in the middle and lamp posts at the entrance."""
    M = mats(f)
    grey, dark = M["woodlight"], M["accent"]
    for k in range(8) if full else (0, 1, 2):
        timber(coll, f"Floor{k}", (0.1 + k * 0.35, 0.1, 0), (0.44 + k * 0.35, 2.9, 0.045), grey, 1, 2, k)
    benches = [((0.5, 2.35), (2.5, 2.65), 0, (0.5, 2.67), (2.5, 2.74)), ((0.35, 0.6), (0.65, 2.2), 1, (0.26, 0.6), (0.33, 2.2)), ((2.35, 0.6), (2.65, 2.2), 1, (2.67, 0.6), (2.74, 2.2))]
    for i, (mn, mx, g, bn, bx) in enumerate(benches):
        n = 3 if g == 0 else 2
        for j in range(n):
            t = 0.12 + (mx[g] - mn[g] - 0.24) * j / (n - 1) + mn[g]
            lo, hi = [min(mn[0], bn[0]), min(mn[1], bn[1])], [max(mx[0], bx[0]), max(mx[1], bx[1])]
            lo[g], hi[g] = t - 0.05, t + 0.05
            timber(coll, f"Leg{i}_{j}", (*lo, 0.0), (*hi, 0.27), M["metal"], 1 - g)
            if full:
                o = 1 - g
                e, h = list(bn), list(bx)
                e[g], h[g] = t - 0.045, t + 0.045
                e[o], h[o] = (bx[o] - 0.005, bx[o] + 0.05) if i != 1 else (bn[o] - 0.05, bn[o] + 0.005)
                timber(coll, f"BackPost{i}_{j}", (*e, 0.02), (*h, 0.82), grey, 2)
        if full:
            timber(coll, f"Seat{i}", (*mn, 0.27), (*mx, 0.34), grey, g, 2, i)
            timber(coll, f"Back{i}", (*bn, 0.44), (*bx, 0.76), dark, g, 3, i)
    if not full:
        return
    for k, (z0, z1, r, m) in enumerate(((0.04, 0.1, 0.31, "metal"), (0.1, 0.46, 0.28, "paint"), (0.25, 0.31, 0.3, "metal"), (0.46, 0.54, 0.31, "metal"))):
        cylinder(coll, f"Drum{k}", (1.5, 1.5), r, z0, z1, M[m], 10)
    bath_lamp(coll, "StoryLamp", 1.5, 1.5, 0.54, M, False)
    for i, x in enumerate((0.17, 2.83)):
        timber(coll, f"Post{i}", (x - 0.07, 0.1, 0), (x + 0.07, 0.24, 0.9), dark, 2, 2)
        bath_lamp(coll, f"PostLamp{i}", x, 0.17, 0.9, M, False)
    for i, p in enumerate([(1.0, 2.5), (2.0, 2.5), (0.5, 1.0), (0.5, 1.9), (2.5, 1.0), (2.5, 1.9)]):
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.34), (1.5, 1.5, 0.3))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def mud_ring(coll, f, full=True):
    """3x3x1 roped ring with a mud floor. Folktails: stacked logs, slack ropes, a painted board. Iron Teeth: boarded wall,
    steel cables, a bell. Two benches for the watchers and a rinse bucket by the entrance."""
    M = mats(f)
    ft = f == "Folktails"
    X, Y = (0.5, 2.5), (1.0, 2.9)
    for i, (x, y) in enumerate([(x, y) for y in Y for x in X]):
        top = 0.86 if full else 0.45
        if ft:
            post(coll, f"Post{i}", (x, y), 0.095, 0, top, M["wood"], 8)
        else:
            timber(coll, f"Post{i}", (x - 0.08, y - 0.08, 0), (x + 0.08, y + 0.08, top), M["accent"], 2, 2, i)
            if full:
                turned(coll, f"PostCap{i}", (x, y), [(top, 0.13), (top + 0.04, 0.13), (top + 0.09, 0.04)], M["metal"], 4, math.pi / 4)
    for k, y in enumerate(Y) if full else ((1, Y[1]),):
        if ft:
            for j in range(2):
                pole(coll, f"Log{k}_{j}", (0.36 + 0.03 * j, y, 0.075 + j * 0.13), (2.64 - 0.04 * j, y, 0.075 + j * 0.13), 0.075, M["woodlight"], 8)
        else:
            timber(coll, f"Wall{k}", (0.5, y - 0.045, 0), (2.5, y + 0.045, 0.24), M["wood"], 0, 3, k)
            timber(coll, f"Coping{k}", (0.44, y - 0.075, 0.24), (2.56, y + 0.075, 0.29), M["woodlight"], 0, 1, k)
    if not full:
        return
    for k, x in enumerate(X):
        if ft:
            for j in range(2):
                pole(coll, f"SideLog{k}_{j}", (x, 1.05, 0.08 + j * 0.13), (x, 2.85, 0.08 + j * 0.13), 0.075, M["woodlight"], 8)
        else:
            timber(coll, f"SideWall{k}", (x - 0.04, 1.03, 0), (x + 0.04, 2.87, 0.235), M["wood"], 1, 3, k)
            timber(coll, f"SideCoping{k}", (x - 0.07, 1.06, 0.235), (x + 0.07, 2.84, 0.285), M["woodlight"], 1, 1, k)
    box(coll, "Mud", (0.53, 1.03, 0.0), (2.47, 2.87, 0.2), M["mud"])  # deep, so floating beavers sit in it
    for i in range(5):  # lumps pushed up against the boards
        x, y = ((0.66, 1.2), (2.3, 1.18), (2.34, 2.7), (0.72, 2.72), (1.5, 2.76))[i]
        turned(coll, f"Lump{i}", (x, y), [(0.17, 0.13), (0.23, 0.1), (0.255, 0.04)], M["mud"], 7, i)
    rope, r, sag = (M["thatch"], 0.024, 0.05) if ft else (M["metal"], 0.018, 0.015)
    for k, z in enumerate((0.46, 0.7)):
        for j, (a, b) in enumerate([((X[0], Y[0]), (X[1], Y[0])), ((X[1], Y[0]), (X[1], Y[1])), ((X[1], Y[1]), (X[0], Y[1])), ((X[0], Y[1]), (X[0], Y[0]))]):
            sweep(coll, f"Rope{k}_{j}", slack((*a, z), (*b, z), sag, 6), r, rope, 5)
        if ft:
            for i, (x, y) in enumerate([(x, y) for y in Y for x in X]):
                turned(coll, f"Knot{k}_{i}", (x, y), [(z - 0.035, 0.108), (z + 0.035, 0.106)], rope, 8)
    for i, x in enumerate((0.25, 2.75)):
        if ft:
            for k, y in enumerate((1.36, 2.54)):
                pole(coll, f"BenchStub{i}_{k}", (x - 0.13, y, 0.12), (x + 0.13, y, 0.12), 0.12, M["wood"], 8)
        else:
            for k, y in enumerate((1.36, 2.54)):
                timber(coll, f"BenchLeg{i}_{k}", (x - 0.12, y - 0.045, 0), (x + 0.12, y + 0.045, 0.25), M["metal"], 0)
        timber(coll, f"Bench{i}", (x - 0.14, 1.2, 0.235), (x + 0.14, 2.7, 0.32), M["woodlight"], 1, 2, i, 0.022)
        for k, y in enumerate((1.6, 2.3)):
            slot(coll, f"#Slot#Seat_{2 * i + k}", (x, y, 0.32), (1.5, y, 0.32))
    # fixed spots in the mud instead of beavers walking to and fro
    for i, (x, y) in enumerate([(1.05, 1.55), (1.95, 1.55), (1.05, 2.35), (1.95, 2.35)]):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.15), (1.5, 1.95, 0.15))
    # rinse post by the entrance: a raised bucket on an arm, the beaver showers under it
    if ft:
        post(coll, "RinsePost", (0.16, 0.7), 0.055, 0, 1.26, M["wood"], 7)
        pole(coll, "RinseArm", (0.16, 0.82, 1.17), (0.16, 0.28, 1.17), 0.035, M["woodlight"], 6)
    else:
        timber(coll, "RinsePost", (0.1, 0.64, 0), (0.22, 0.76, 1.24), M["accent"], 2)
        timber(coll, "RinseArm", (0.12, 0.28, 1.12), (0.2, 0.66, 1.19), M["metal"], 1)
    strut(coll, "RinseBrace", (0.16, 0.69, 0.9), (0.16, 0.48, 1.14), 0.045, 0.045, M["woodlight"])
    turned(coll, "RinseBucket", (0.16, 0.38), [(0.82, 0.085), (1.03, 0.115)], M["woodlight"] if ft else M["paint"], 10)
    turned(coll, "RinseHoop", (0.16, 0.38), [(0.94, 0.113), (0.975, 0.118)], M["metal"], 10)
    for k, dy in enumerate((-0.09, 0.09)):
        sweep(coll, f"RinseRope{k}", [(0.16, 0.38 + dy, 1.0), (0.16, 0.38 + dy * 0.2, 1.16)], 0.012, rope, 4)
    for k in range(3):
        timber(coll, f"RinseBoard{k}", (0.03 + k * 0.155, 0.2, 0), (0.175 + k * 0.155, 0.61, 0.045), M["woodlight"], 1, 1, k)
    slot(coll, "#Slot#Rinse_0", (0.3, 0.4, 0.04), (1.5, 0.4, 0.04))
    if ft:
        for k, x in enumerate((1.16, 1.84)):
            timber(coll, f"SignPost{k}", (x - 0.04, 2.93, 0), (x + 0.04, 2.99, 1.12), M["wood"], 2, 1, k)
        timber(coll, "Sign", (1.08, 2.885, 0.82), (1.92, 2.93, 1.08), M["woodlight"], 0, 3, 1, 0.018, Matrix.Rotation(0.04, 3, "Y"), (1.5, 2.9, 0.95))
        for k, x in enumerate((1.3, 1.7)):  # two mud paw prints
            ball(coll, f"Paw{k}", (x, 2.885, 0.93), (0.05, 0.012, 0.045), M["mud"])
            for j in range(3):
                ball(coll, f"Toe{k}_{j}", (x - 0.045 + j * 0.045, 2.885, 0.995 + 0.012 * (j == 1)), (0.017, 0.01, 0.02), M["mud"])
    else:
        for k, x in enumerate((1.3, 1.7)):
            timber(coll, f"BellPost{k}", (x - 0.05, 2.9, 0), (x + 0.05, 2.99, 1.05), M["accent"], 2, 1, k)
        timber(coll, "BellBeam", (1.2, 2.88, 1.05), (1.8, 3.0, 1.13), M["woodlight"], 0, 1)
        turned(coll, "Bell", (1.5, 2.94), [(0.8, 0.12), (0.83, 0.115), (0.93, 0.075), (0.99, 0.045), (1.06, 0.03)], M["paint"], 10)
        turned(coll, "BellRim", (1.5, 2.94), [(0.785, 0.128), (0.815, 0.128)], M["metal"], 10)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def mushrooms(coll, f, full=True):
    """Wild toadstools round a fallen log on a mossy mound."""
    M = mats(f)
    turned(coll, "Mound", (1.0, 1.0), [(0, 0.95), (0.03, 0.93), (0.055, 0.6)], M["dirt"], 14)
    spots = [(0.45, 0.6, 0.5, 0.25), (1.55, 0.52, 0.36, 0.2), (1.5, 1.28, 0.62, 0.3), (0.42, 1.38, 0.38, 0.21), (0.98, 1.1, 0.8, 0.36), (1.0, 0.38, 0.22, 0.15)]
    if not full:
        for i, (x, y, h, r) in enumerate(spots[:2]):
            turned(coll, f"Stem{i}", (x, y), [(0.02, 0.1), (h, 0.06)], M["plaster"], 8)
        return
    for i, (x, y, h, r) in enumerate(spots):
        toadstool(coll, i, x, y, h, r, M)
    pole(coll, "Log", (0.55, 1.68, 0.15), (1.42, 1.72, 0.13), 0.13, M["wooddark"], 9, 0.11)
    pole(coll, "LogStub", (1.05, 1.68, 0.2), (1.1, 1.6, 0.36), 0.05, M["wooddark"], 6)
    for i, (x, y) in enumerate([(0.2, 1.0), (1.74, 0.92)]):
        rock(coll, f"Rock{i}", (x, y, 0.0), (0.14, 0.11, 0.17), M["plaster"], 930 + i, i)
    for i, (x, y, r, h) in enumerate([(0.68, 0.3, 0.13, 0.15), (1.36, 0.86, 0.12, 0.13), (0.3, 1.66, 0.12, 0.16), (1.66, 1.62, 0.14, 0.18), (0.72, 0.88, 0.11, 0.1)]):
        bush(coll, f"Moss{i}", (x, y, 0.02), r, h, M["leaf"], 940 + i)


def mushrooms_it(coll, f, full=True):
    """Iron Teeth mushroom farm: two boarded terraces, toadstools in rows, a sprinkler pipe over them."""
    M = mats(f)
    dark, grey = M["accent"], M["woodlight"]
    timber(coll, "Front", (0.12, 0.06, 0), (1.88, 0.14, 0.24), dark, 0, 3)
    timber(coll, "Back", (0.12, 1.86, 0), (1.88, 1.94, 0.42), dark, 0, 4)
    for k, x in enumerate((0.06, 1.86)):
        timber(coll, f"SideLow{k}", (x, 0.1, 0), (x + 0.08, 1.02, 0.235), dark, 1, 3, k)
        timber(coll, f"SideHigh{k}", (x, 1.02, 0), (x + 0.08, 1.9, 0.415), dark, 1, 4, k)
    for i, (x, y, z) in enumerate([(0.1, 0.1, 0.3), (1.9, 0.1, 0.3), (0.1, 1.9, 0.48), (1.9, 1.9, 0.48), (0.1, 1.02, 0.48), (1.9, 1.02, 0.48)]):
        timber(coll, f"Stile{i}", (x - 0.07, y - 0.07, 0), (x + 0.07, y + 0.07, z), grey, 2, 1, i)
    if not full:
        return
    timber(coll, "Mid", (0.12, 0.98, 0), (1.88, 1.06, 0.4), dark, 0, 4)
    box(coll, "BedLow", (0.12, 0.12, 0.02), (1.88, 1.0, 0.17), M["dirt"])
    box(coll, "BedHigh", (0.12, 1.04, 0.02), (1.88, 1.88, 0.35), M["dirt"])
    n = 0
    for z, rows in ((0.17, ((0.36, (0.45, 1.0, 1.55)), (0.72, (0.72, 1.28)))), (0.35, ((1.28, (0.45, 1.0, 1.55)), (1.62, (0.72, 1.28))))):
        for y, xs in rows:
            for x in xs:
                h, r = z + 0.2 + 0.05 * (n % 3), 0.17 + 0.012 * (n % 2)
                turned(coll, f"Stem{n}", (x, y), [(z - 0.02, 0.075), (h, 0.05)], M["plaster"], 7)
                turned(coll, f"Gill{n}", (x, y), [(h - 0.035, 0.05), (h - 0.005, r * 0.9)], M["plaster"], 9)
                turned(coll, f"Cap{n}", (x, y), [(h - 0.01, r * 0.93), (h + 0.02, r), (h + 0.075, r * 0.8), (h + 0.12, r * 0.4), (h + 0.13, 0)], M["cap"], 9)
                n += 1
    sweep(coll, "Pipe", [(0.1, 1.02, 0.46), (0.1, 1.02, 0.96), (0.2, 1.02, 1.05), (1.8, 1.02, 1.05), (1.9, 1.02, 0.96), (1.9, 1.02, 0.46)], 0.035, M["metal"], 7)
    for k, x in enumerate((0.5, 1.0, 1.5)):
        turned(coll, f"Nozzle{k}", (x, 1.02), [(0.9, 0.085), (0.93, 0.085), (0.98, 0.03), (1.03, 0.03)], M["paint"], 8)
    turned(coll, "Valve", (0.1, 1.02), [(0.68, 0.075), (0.72, 0.075)], M["paint"], 8)


def rooftop_garden(coll, f, full=True):
    """Roof terrace: three planted boxes, a slat trellis, a round table and six log stools."""
    M = mats(f)
    for k in range(6) if full else (0, 1, 2):
        timber(coll, f"Floor{k}", (0.05 + k * 0.317, 0.05, 0), (0.36 + k * 0.317, 1.95, 0.05), M["woodlight"], 1, 2, k)
    beds = [((0.08, 1.52), (1.92, 1.9), 0, 0.36), ((0.08, 0.5), (0.4, 1.44), 1, 0.3), ((1.6, 0.5), (1.92, 1.44), 1, 0.3)]
    for i, (mn, mx, g, h) in enumerate(beds if full else beds[:1]):
        o = 1 - g
        for j in range(2):  # long sides, then ends between them
            lo, hi = list(mn), list(mx)
            lo[o], hi[o] = (mn[o], mn[o] + 0.05) if j == 0 else (mx[o] - 0.05, mx[o])
            timber(coll, f"Bed{i}Side{j}", (*lo, 0.045), (*hi, h), M["wood"], g, 3, i + j)
            lo, hi = [mn[0] + 0.05, mn[1] + 0.05], [mx[0] - 0.05, mx[1] - 0.05]
            lo[g], hi[g] = (mn[g] + 0.02, mn[g] + 0.065) if j == 0 else (mx[g] - 0.065, mx[g] - 0.02)
            timber(coll, f"Bed{i}End{j}", (*lo, 0.045), (*hi, h - 0.012), M["wood"], o, 3, i + j)
        if full:
            box(coll, f"Soil{i}", (mn[0] + 0.04, mn[1] + 0.04, 0.06), (mx[0] - 0.04, mx[1] - 0.04, h - 0.045), M["dirt"])
    if not full:
        return
    for i, (x, y, z, r, h) in enumerate([(0.32, 1.7, 0.31, 0.19, 0.3), (0.76, 1.72, 0.31, 0.17, 0.22), (1.22, 1.7, 0.31, 0.19, 0.28), (1.67, 1.71, 0.31, 0.18, 0.33),
                                         (0.24, 0.74, 0.25, 0.16, 0.2), (0.24, 1.18, 0.25, 0.17, 0.26), (1.76, 0.74, 0.25, 0.17, 0.25), (1.76, 1.18, 0.25, 0.16, 0.2)]):
        bush(coll, f"Plant{i}", (x, y, z), r, h, M["leaf"], 950 + i)
        for k in range(3 if i % 2 else 2):
            a = i + k * 2.1
            ball(coll, f"Bloom{i}_{k}", (x + r * 0.6 * math.cos(a), y + r * 0.6 * math.sin(a), z + h * 0.88), (0.036, 0.036, 0.028), M["cap"] if i % 3 else M["plaster"])
    for k, x in enumerate((0.12, 0.71, 1.29, 1.88)):
        timber(coll, f"TrellisPost{k}", (x - 0.03, 1.9, 0.04), (x + 0.03, 1.95, 0.98), M["wood"], 2, 1, k)
    for k, z in enumerate((0.6, 0.76, 0.91)):
        timber(coll, f"TrellisSlat{k}", (0.05, 1.872, z - 0.025), (1.95, 1.902, z + 0.025), M["woodlight"], 0, 1, k)
    for i, p in enumerate([(x, y) for y in (1.2, 0.6) for x in (0.6, 1.0, 1.4)]):  # 6 seats = capacity (seats added 2026-12-20)
        post(coll, f"Stool{i}", p, 0.115, 0.04, 0.25, M["woodlight"], 8)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.25), (1.0, 0.88, 0.25))
    post(coll, "TableLeg", (1.0, 0.9), 0.07, 0.04, 0.39, M["wood"], 7)
    turned(coll, "Table", (1.0, 0.9), [(0.37, 0.15), (0.39, 0.17), (0.42, 0.17), (0.435, 0.15)], M["woodlight"], 12)
    turned(coll, "Vase", (1.02, 0.9), [(0.435, 0.03), (0.47, 0.045), (0.51, 0.025)], M["cap"], 8)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def roof_garden_it(coll, f, full=True):
    """Roof terrace: one long painted trough with clipped hedges, pedestal stools and pipe railings."""
    M = mats(f)
    grey = M["woodlight"]
    for k in range(6) if full else (0, 1, 2):
        timber(coll, f"Floor{k}", (0.05 + k * 0.317, 0.05, 0), (0.36 + k * 0.317, 1.95, 0.045), grey, 1, 2, k)
    timber(coll, "TroughFront", (0.1, 1.54, 0.04), (1.9, 1.6, 0.36), M["accent"], 0, 4)
    timber(coll, "TroughBack", (0.1, 1.86, 0.04), (1.9, 1.92, 0.36), M["accent"], 0, 4, 1)
    if not full:
        return
    for k, x in enumerate((0.13, 1.81)):
        timber(coll, f"TroughEnd{k}", (x, 1.59, 0.04), (x + 0.06, 1.87, 0.35), M["accent"], 1, 4, k)
    for k, x in enumerate((0.12, 0.7, 1.3, 1.88)):
        timber(coll, f"TroughStrap{k}", (x - 0.045, 1.515, 0.04), (x + 0.045, 1.55, 0.4), M["metal"], 2)
    box(coll, "TroughSoil", (0.17, 1.58, 0.06), (1.83, 1.88, 0.32), M["dirt"])
    for k in range(4):
        leaf_cube(coll, f"Clip{k}", (0.21 + k * 0.41, 1.61, 0.31), (0.56 + k * 0.41, 1.85, 0.64 + 0.09 * (k % 2)), M["leaf"])
    for i, p in enumerate([(x, y) for y in (1.1, 0.55) for x in (0.45, 1.0, 1.55)]):  # 6 seats = capacity
        turned(coll, f"StoolLeg{i}", p, [(0.04, 0.1), (0.065, 0.1), (0.09, 0.045), (0.23, 0.045)], M["metal"], 8)
        timber(coll, f"Stool{i}", (p[0] - 0.13, p[1] - 0.13, 0.22), (p[0] + 0.13, p[1] + 0.13, 0.28), grey, 0, 2, i)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], 0.28), (1.0, 0.82, 0.28))
    turned(coll, "Drum", (1.0, 0.82), [(0.04, 0.12), (0.4, 0.12)], M["paint"], 10)
    turned(coll, "DrumTop", (1.0, 0.82), [(0.39, 0.18), (0.44, 0.18)], M["metal"], 8, 0.39)
    for i, x in enumerate((0.09, 1.91)):
        for k, y in enumerate((0.14, 0.8, 1.46)):
            timber(coll, f"RailPost{i}_{k}", (x - 0.04, y - 0.045, 0.04), (x + 0.04, y + 0.045, 0.58), M["accent"], 2, 1, k)
        sweep(coll, f"RailTop{i}", [(x, 0.07, 0.6), (x, 1.53, 0.6)], 0.032, M["metal"], 7)
        sweep(coll, f"RailMid{i}", [(x, 0.1, 0.33), (x, 1.5, 0.33)], 0.022, M["metal"], 6)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def scratcher(coll, f, full=True):
    """An old forked trunk set in stones, wound with rope where backs rub it."""
    M = mats(f)
    for k in range(4):
        timber(coll, f"Base{k}", (0.09 + 0.02 * (k % 2), 0.32 + k * 0.157, 0), (0.91 - 0.02 * (k // 2), 0.47 + k * 0.157, 0.06), M["woodlight"], 0, 1, k)
    pole(coll, "Trunk", (0.5, 0.74, 0.04), (0.5, 0.73, 1.1 if full else 0.6), 0.2, M["wooddark"], 9, 0.15 if full else 0.175)
    if not full:
        return
    pole(coll, "ForkR", (0.54, 0.73, 0.98), (0.74, 0.76, 1.36), 0.085, M["wooddark"], 7, 0.06)
    pole(coll, "ForkL", (0.45, 0.73, 0.96), (0.27, 0.7, 1.27), 0.075, M["wooddark"], 7, 0.055)
    n, turns = 48, 6
    sweep(coll, "Rope", [(0.5 + rr * math.cos(t), 0.735 + rr * math.sin(t), 0.3 + 0.44 * i / n)
                         for i in range(n + 1) for t, rr in [(math.tau * turns * i / n, 0.2 - 0.018 * i / n)]], 0.036, M["thatch"], 5)
    for i, (x, y, r, h) in enumerate([(0.27, 0.86, 0.1, 0.18), (0.74, 0.86, 0.11, 0.2), (0.5, 0.93, 0.1, 0.15)]):
        rock(coll, f"Rock{i}", (x, y - 0.02, 0.05), (r, 0.075, h), M["plaster"], 960 + i, 0)
    bush(coll, "TuftR", (0.74, 0.76, 1.32), 0.13, 0.13, M["leaf"], 962)
    bush(coll, "TuftL", (0.27, 0.7, 1.23), 0.1, 0.1, M["leaf"], 963)
    slot(coll, "#Slot#Spot", (0.5, 0.42, 0.08), (0.5, 0.75, 0.08))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 0.5, 0))


def scratcher_it(coll, f, full=True):
    """Back-scrubbing machine: three bristle rollers in a boarded frame."""
    M = mats(f)
    grey, dark = M["woodlight"], M["accent"]
    timber(coll, "Base", (0.1, 0.4, 0), (0.9, 0.94, 0.055), grey, 0, 3)
    for i, x in enumerate((0.16, 0.84)):
        timber(coll, f"Upright{i}", (x - 0.07, 0.66, 0.05), (x + 0.07, 0.8, 1.22 if full else 0.6), dark, 2, 2, i)
        if full:
            timber(coll, f"Foot{i}", (x - 0.055, 0.44, 0.05), (x + 0.055, 0.92, 0.14), grey, 1, 1, i)
            strut(coll, f"Brace{i}", (x, 0.9, 0.12), (x, 0.77, 0.52), 0.05, 0.05, grey)
    if not full:
        return
    timber(coll, "Crossbar", (0.05, 0.64, 1.22), (0.95, 0.82, 1.31), grey, 0, 1)
    for i, z in enumerate((0.33, 0.64, 0.95)):
        bm = bmesh.new()  # bristle roller: a star section reads as rows of bristles
        P = [(0.73 + r * math.cos(math.tau * k / 20), z + r * math.sin(math.tau * k / 20)) for k in range(20) for r in [0.135 if k % 2 else 0.1]]
        A, B = ([bm.verts.new((x, y, zz)) for y, zz in P] for x in (0.27, 0.73))
        bm.faces.new(A), bm.faces.new(B)
        for k in range(20):
            bm.faces.new((A[k], A[(k + 1) % 20], B[(k + 1) % 20], B[k]))
        _emit(coll, f"Bristle{i}", bm, M["thatch"], lambda fc, v, z=z: (0.05 + 0.4 * (v.co.x - 0.27), 0.1 + (math.atan2(v.co.z - z, v.co.y - 0.73) + math.pi) * 0.1))
        for k, (a, b) in enumerate(((0.225, 0.285), (0.715, 0.775))):
            pole(coll, f"Hub{i}_{k}", (a, 0.73, z), (b, 0.73, z), 0.095, M["metal"], 8)
        pole(coll, f"Axle{i}", (0.06, 0.73, z), (0.94, 0.73, z), 0.032, M["metal"], 6)
    slot(coll, "#Slot#Spot", (0.5, 0.42, 0.0), (0.5, 0.75, 0))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 0.5, 0))


def porch_swing(coll, f, full=True):
    """Hanging bench with slatted back and arms under a small gable roof; beavers rest with the Swinging animation."""
    M = mats(f)
    ft = f == "Folktails"
    frame, light = M["wood"] if ft else M["accent"], M["woodlight"]
    top = 1.22
    for k, x in enumerate((0.08, 0.92)):
        timber(coll, f"Foot{k}", (x - 0.065, 0.36, 0), (x + 0.065, 0.98, 0.09), light, 1, 1, k)
        if ft:
            post(coll, f"Post{k}", (x, 0.69), 0.065, 0.02, top if full else 0.6, frame, 7)
        else:
            timber(coll, f"Post{k}", (x - 0.07, 0.62, 0.02), (x + 0.07, 0.76, top if full else 0.6), frame, 2, 2, k)
        if full:
            strut(coll, f"Brace{k}", (x, 0.92, 0.06), (x, 0.72, 0.42), 0.055, 0.055, light)
            strut(coll, f"Brace{k}F", (x, 0.44, 0.06), (x, 0.66, 0.42), 0.055, 0.055, light)
    if not full:
        return
    timber(coll, "Beam", (-0.02, 0.63, top - 0.03), (1.02, 0.75, top + 0.09), light if ft else frame, 0, 1)
    gable_roof(coll, "Roof", -0.05, 1.05, 0.3, 1.08, top + 0.01, top + 0.24, M, ft)
    for k in range(3):
        timber(coll, f"Slat{k}", (0.17, 0.48 + k * 0.115, 0.37), (0.83, 0.585 + k * 0.115, 0.415), light, 0, 1, k)
        timber(coll, f"BackSlat{k}", (0.17, 0.82, 0.47 + k * 0.115), (0.83, 0.85, 0.57 + k * 0.115), light, 0, 1, k + 5, 0.012, Matrix.Rotation(-0.14, 3, "X"), (0.5, 0.83, 0.42))
    for k, x in enumerate((0.2, 0.8)):
        timber(coll, f"Bearer{k}", (x - 0.03, 0.47, 0.33), (x + 0.03, 0.85, 0.375), frame, 1, 1, k, 0.01)
        timber(coll, f"BackPost{k}", (x - 0.025, 0.845, 0.36), (x + 0.025, 0.885, 0.84), frame, 2, 1, k, 0.01, Matrix.Rotation(-0.14, 3, "X"), (0.5, 0.83, 0.42))
        timber(coll, f"ArmPost{k}", (x - 0.022, 0.5, 0.4), (x + 0.022, 0.545, 0.57), frame, 2, 1, k, 0.01)
        timber(coll, f"Arm{k}", (x - 0.035, 0.47, 0.565), (x + 0.035, 0.89, 0.6), light, 1, 1, k, 0.01)
        q = -1 if k == 0 else 1
        sweep(coll, f"Rope{k}", [(x + q * 0.035, 0.69, 0.35), (x + q * 0.035, 0.69, top)], 0.014, M["thatch"] if ft else M["metal"], 5)
    slot(coll, "#Slot#Spot_0", (0.5, 0.62, 0.42), (0.5, 0.0, 0.42))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def swings(coll, f, full=True):
    """Swing set (2x2): three swings on a beam between two A-frames; beavers use the Swinging animation (stock Hammock).
    Folktails lash round logs with rope, Iron Teeth bolt squared timber with plates."""
    M = mats(f)
    ft = f == "Folktails"
    top = 1.3
    rope = M["thatch"] if ft else M["metal"]
    for i, x in enumerate((0.15, 1.85)):
        for j, s in enumerate((-1, 1)):
            a, b = Vector((x, 1 + s * 0.42, 0)), Vector((x + (0.035 if ft else 0.0) * s, 1 - s * 0.03, top + 0.08))
            if not full:
                b = a.lerp(b, 0.45)
            if ft:
                pole(coll, f"Leg{i}_{j}", a, b, 0.075, M["wood"], 8, 0.062)
            else:
                strut(coll, f"Leg{i}_{j}", a, b, 0.12 - 0.012 * j, 0.12, M["accent"], 2)
        if full:
            timber(coll, f"Tie{i}", (x - 0.095, 0.7, 0.47), (x - 0.045, 1.3, 0.56), M["woodlight"], 1, 1, i)
            timber(coll, f"TieB{i}", (x + 0.045, 0.7, 0.47), (x + 0.095, 1.3, 0.56), M["woodlight"], 1, 1, i + 3)
    if not full:
        return
    if ft:
        pole(coll, "TopBeam", (0.0, 1, top), (2.0, 1, top), 0.078, M["woodlight"], 9)
        for i, x in enumerate((0.07, 0.235, 1.765, 1.93)):
            pole(coll, f"Lash{i}", (x - 0.035, 1, top), (x + 0.035, 1, top), 0.098, rope, 9)
    else:
        timber(coll, "TopBeam", (0.02, 0.92, top - 0.07), (1.98, 1.08, top + 0.07), M["woodlight"], 0, 2)
        for i, x in enumerate((0.15, 1.85)):
            timber(coll, f"Plate{i}", (x - 0.1, 0.895, top - 0.1), (x + 0.1, 1.105, top + 0.1), M["metal"], 0)
    for k, x in enumerate((0.5, 1.0, 1.5)):
        timber(coll, f"Seat{k}", (x - 0.18, 0.9, 0.37), (x + 0.18, 1.1, 0.41), M["woodlight"], 0, 1, k)
        for j, dx in enumerate((-0.14, 0.14)):
            sweep(coll, f"Rope{k}_{j}", [(x + dx, 1.0, 0.34), (x + dx, 1.0, top - 0.04)], 0.015, rope, 5)
            pole(coll, f"Ring{k}_{j}", (x + dx - 0.03, 1, top), (x + dx + 0.03, 1, top), 0.092 if ft else 0.03, rope, 8) if ft else \
                timber(coll, f"Ring{k}_{j}", (x + dx - 0.03, 0.91, top - 0.085), (x + dx + 0.03, 1.09, top - 0.055), rope, 0)
        if ft:
            turned(coll, f"Pad{k}", (x, 1.0), [(0, 0.21), (0.018, 0.19)], M["dirt"], 10, k)
        else:
            timber(coll, f"Pad{k}", (x - 0.21, 0.72, 0), (x + 0.21, 1.28, 0.03), M["woodlight"], 1, 3, k)
        slot(coll, f"#Slot#Spot_{k}", (x, 1.0, 0.41), (x, 0.0, 0.41))
    if ft:
        bush(coll, "BushA", (1.8, 0.24, 0), 0.15, 0.24, M["leaf"], 971)
        bush(coll, "BushB", (1.6, 0.16, 0), 0.1, 0.15, M["leaf"], 972)
        rock(coll, "Rock", (0.2, 1.82, 0), (0.14, 0.11, 0.16), M["plaster"], 973)
    else:
        crate(coll, "Crate", (1.8, 1.75), M)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def totem(coll, f, full=True):
    """Three carved beaver heads on one trunk, set in a ring of stones, a flat beaver tail standing on top."""
    M = mats(f)
    for k in range(7) if full else range(0, 7, 2):
        a = k * math.tau / 7 + 0.2
        rock(coll, f"Rock{k}", (0.5 + 0.3 * math.cos(a), 0.5 + 0.3 * math.sin(a), 0), (0.15, 0.13, 0.15 + 0.04 * (k % 2)), M["plaster"], 980 + k, a + math.pi / 2)
    pole(coll, "Trunk", (0.5, 0.5, 0.02), (0.5, 0.5, 1.6 if full else 0.8), 0.22, M["wood"], 10, 0.19 if full else 0.205)
    if not full:
        return
    for i, z in enumerate((0.4, 0.88, 1.33)):
        r = 0.215 - 0.02 * i
        fy = 0.5 - r
        turned(coll, f"Brow{i}", (0.5, 0.5), [(z + 0.16, r + 0.005), (z + 0.18, r + 0.035), (z + 0.225, r + 0.03), (z + 0.24, r)], M["woodlight"], 10)
        ball(coll, f"Snout{i}", (0.5, fy - 0.02, z), (0.145, 0.095, 0.082), M["woodlight"], 2)
        ball(coll, f"Nose{i}", (0.5, fy - 0.1, z + 0.045), (0.052, 0.034, 0.034), M["wooddark"])
        timber(coll, f"Teeth{i}", (0.45, fy - 0.07, z - 0.145), (0.55, fy + 0.01, z - 0.045), M["plaster"], 2, 1, i, 0.01)
        for k, s in enumerate((-1, 1)):
            ex, ey = 0.5 + s * 0.095, 0.5 - math.sqrt(r * r - 0.009)
            ball(coll, f"Eye{i}_{k}", (ex, ey, z + 0.105), (0.062, 0.042, 0.06), M["plaster"])
            ball(coll, f"Pupil{i}_{k}", (ex, ey - 0.032, z + 0.1), (0.032, 0.02, 0.034), M["wooddark"])
            ball(coll, f"Ear{i}_{k}", (0.5 + s * (r + 0.035), 0.5, z + 0.12), (0.055, 0.045, 0.07), M["wood"])
    for k, s in enumerate((-1, 1)):  # paws held on the belly of the middle beaver
        strut(coll, f"Arm{k}", (0.5 + s * 0.24, 0.46, 0.78), (0.5 + s * 0.12, 0.29, 0.62), 0.075, 0.075, M["woodlight"])
    tail = [(-0.075, 0), (0.075, 0), (0.15, 0.12), (0.17, 0.24), (0.13, 0.34), (0.0, 0.39), (-0.13, 0.34), (-0.17, 0.24), (-0.15, 0.12)]
    slab(coll, "Tail", [(0.5 + x, 1.57 + z) for x, z in tail], 0.46, 0.54, M["woodlight"])
    for k, z in enumerate((1.7, 1.78, 1.86)):
        timber(coll, f"TailGroove{k}", (0.4 - 0.02 * (k == 1), 0.448, z - 0.012), (0.6 + 0.02 * (k == 1), 0.465, z + 0.012), M["wooddark"], 0, 1, k, 0.004)


def cog(coll, name, c, r, z0, z1, mat, teeth=10, a0=0.0):
    """Gear wheel as one part: square teeth on a disc."""
    bm = bmesh.new()
    pts = [(rr, a0 + math.tau * (k + d) / teeth) for k in range(teeth) for rr, d in ((r, 0), (r * 1.2, 0.09), (r * 1.2, 0.41), (r, 0.5))]
    A, B = ([bm.verts.new((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a), z)) for rr, a in pts] for z in (z0, z1))
    bm.faces.new(A), bm.faces.new(B)
    for i in range(len(pts)):
        j = (i + 1) % len(pts)
        bm.faces.new((A[i], A[j], B[j], B[i]))
    return _emit(coll, name, bm, mat, lambda fc, v: _lerp(_reg(mat), 0.5 + (v.co.x - c[0]) * 1.2, 0.5 + (v.co.y - c[1] if abs(fc.normal.z) > 0.5 else v.co.z - z0) * 1.2))


def totem_it(coll, f, full=True):
    """Iron Teeth totem: three cog wheels on a timber core and a bot's head with a steel jaw and beaver teeth."""
    M = mats(f)
    grey, dark = M["woodlight"], M["accent"]
    timber(coll, "Plinth", (0.12, 0.12, 0), (0.88, 0.88, 0.09), grey, 0, 4)
    timber(coll, "PlinthTop", (0.22, 0.22, 0.085), (0.78, 0.78, 0.17), dark, 0, 3)
    timber(coll, "Core", (0.4, 0.4, 0.15), (0.6, 0.6, 1.28 if full else 0.7), grey, 2, 2)
    if not full:
        return
    for i, (z, r, m) in enumerate(((0.33, 0.28, "metal"), (0.66, 0.235, "paint"), (0.96, 0.2, "metal"))):
        cog(coll, f"Cog{i}", (0.5, 0.5), r, z - 0.065, z + 0.065, M[m], 10 - i, i * 0.35)
        turned(coll, f"Hub{i}", (0.5, 0.5), [(z - 0.1, 0.16), (z - 0.075, 0.175), (z + 0.075, 0.175), (z + 0.1, 0.16)], M["paint"] if m == "metal" else M["metal"], 8, 0.39)
    turned(coll, "Neck", (0.5, 0.5), [(1.1, 0.17), (1.14, 0.17), (1.17, 0.13), (1.27, 0.13)], M["metal"], 8, 0.39)
    timber(coll, "Head", (0.29, 0.33, 1.25), (0.71, 0.71, 1.65), M["paint"], 0, 1, 0, 0.04)
    timber(coll, "Jaw", (0.34, 0.265, 1.27), (0.66, 0.36, 1.4), M["metal"], 0, 1, 0, 0.025)
    for k, x in enumerate((0.455, 0.545)):
        timber(coll, f"Tooth{k}", (x - 0.04, 0.245, 1.17), (x + 0.04, 0.285, 1.31), M["plaster"], 2, 1, k, 0.01)
    timber(coll, "Brow", (0.31, 0.3, 1.585), (0.69, 0.35, 1.63), M["metal"], 0, 1, 0, 0.012)
    for k, x in enumerate((0.4, 0.6)):
        pole(coll, f"EyeRim{k}", (x, 0.35, 1.5), (x, 0.305, 1.5), 0.068, M["metal"], 8)
        glow(coll, f"Eye{k}", (x - 0.034, 0.295, 1.466), (x + 0.034, 0.32, 1.534), M["glass"])
    for k, (a, b) in enumerate(((0.3, 0.22), (0.7, 0.78))):
        pole(coll, f"Ear{k}", (a, 0.52, 1.5), (b, 0.52, 1.5), 0.1, M["metal"], 8, 0.075)
    turned(coll, "Antenna", (0.5, 0.52), [(1.64, 0.06), (1.67, 0.05), (1.685, 0.018), (1.86, 0.014)], M["metal"], 6)
    ball(coll, "AntennaTip", (0.5, 0.52, 1.89), (0.045, 0.045, 0.045), M["cap"])


def stone_dam(coll, f, full=True):
    """Dam (0.65) of rough-cut stone under a walkable board top. Few faces on purpose: players build these in long rows."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        rows = [(0.0, 0.215, (0, 0.38, 0.72, 1)), (0.2, 0.41, (0, 0.27, 0.64, 1)), (0.395, 0.6, (0, 0.42, 0.7, 1))]
    else:
        rows = [(0.0, 0.3, (0, 0.5, 1)), (0.29, 0.6, (0, 0.25, 0.75, 1))]
    for r, (z0, z1, xs) in enumerate(rows if full else rows[:1]):
        for k in range(len(xs) - 1):
            d = 0.025 * ((r + k) % 3) if ft else 0.0
            block(coll, f"Block{r}_{k}", (xs[k], 0.035 + d, z0), (xs[k + 1], 0.965 - d, z1), M["plaster"], r * 7 + k, 0.016 if ft else 0.0, 0.035 if ft else 0.02)
    if not full:
        return
    box(coll, "Core", (0.02, 0.12, 0.0), (0.98, 0.88, 0.57), M["dirt"] if ft else M["plaster"])
    for k in range(4):
        timber(coll, f"Cap{k}", (0.0, 0.004 + k * 0.249, 0.6), (1.0, 0.247 + k * 0.249, 0.7), M["wood"] if ft else M["woodlight"], 0, 1, k)
    if ft:
        for k, (x, y, z) in enumerate(((0.3, 0.07, 0.36), (0.76, 0.93, 0.18))):
            bush(coll, f"Moss{k}", (x, y, z), 0.09, 0.1, M["leaf"], 990 + k)
    else:
        for k, x in enumerate((0.12, 0.88)):
            timber(coll, f"Rib{k}", (x - 0.06, 0.006, 0), (x + 0.06, 0.994, 0.605), M["accent"], 2, 2, k)
        for k, (a, b) in enumerate(((0.012, 0.05), (0.95, 0.988))):
            timber(coll, f"Strap{k}", (0.0, a - 0.01, 0.27), (1.0, b + 0.01, 0.34), M["metal"], 0)


# ---------- 0.38.6: ten more redrawn buildings, benches, lamps, chimney, pillar, banner. Slots, node pivots, footprints and heights as before ----------
TILT = Matrix.Rotation(-0.14, 3, "X")


def lantern(coll, name, x, y, z, M, ft):
    """Lamp head, 0.36 high from z. Folktails: timber cage under a thatch hat. Iron Teeth: metal cage under a painted shade."""
    box(coll, name + "Glow", (x - 0.066, y - 0.066, z + 0.03), (x + 0.066, y + 0.066, z + 0.205), M["glass"])
    if ft:
        timber(coll, name + "Floor", (x - 0.1, y - 0.1, z), (x + 0.1, y + 0.1, z + 0.035), M["wood"], 0, 1, 0, 0.01)
        for k, (p, q) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            timber(coll, f"{name}Stile{k}", (x + p * 0.078 - 0.014, y + q * 0.078 - 0.014, z + 0.03), (x + p * 0.078 + 0.014, y + q * 0.078 + 0.014, z + 0.22), M["wood"], 2, 1, k, 0.004)
        turned(coll, name + "Hat", (x, y), [(z + 0.19, 0.165), (z + 0.215, 0.16), (z + 0.3, 0.075), (z + 0.345, 0.0)], M["thatch"], 8, math.pi / 8)
    else:
        turned(coll, name + "Floor", (x, y), [(z - 0.02, 0.06), (z, 0.105), (z + 0.035, 0.1)], M["metal"], 8, math.pi / 8)
        for k in range(4):
            a = k * math.pi / 2
            px, py = x + 0.083 * math.cos(a), y + 0.083 * math.sin(a)
            box(coll, f"{name}Bar{k}", (px - 0.012, py - 0.012, z + 0.03), (px + 0.012, py + 0.012, z + 0.215), M["metal"])
        turned(coll, name + "Shade", (x, y), [(z + 0.19, 0.155), (z + 0.215, 0.15), (z + 0.29, 0.06)], M["paint"], 8, math.pi / 8)
        turned(coll, name + "Knob", (x, y), [(z + 0.285, 0.045), (z + 0.33, 0.035), (z + 0.345, 0.0)], M["metal"], 6)


def rope_wrap(coll, name, c, z, r, n, M, segs=8):
    for k in range(n):
        turned(coll, f"{name}{k}", c, [(z + k * 0.034, r), (z + k * 0.034 + 0.017, r + 0.014), (z + k * 0.034 + 0.034, r)], M["thatch"], segs)


def ring_rocks(coll, c, r, n, size, M, seed, a0=0.0):
    for k in range(n):
        a = a0 + math.tau * k / n
        s = size * (0.9 + 0.12 * (k % 3))
        rock(coll, f"Rock{k}", (c[0] + r * math.cos(a), c[1] + r * math.sin(a), 0), (s, s * 0.85, s * 1.3), M["plaster"], seed + k, a + math.pi / 2)


def bench_frame(coll, k, x, M, arm=True, y0=0.4, back=0.76):
    """Iron Teeth cast bench end: foot bar, two uprights, seat bearer and arm rest."""
    timber(coll, f"Foot{k}", (x - 0.035, y0 - 0.03, 0), (x + 0.035, 0.87, 0.045), M["metal"], 1)
    timber(coll, f"Front{k}", (x - 0.028, y0, 0.04), (x + 0.028, y0 + 0.055, 0.5 if arm else 0.29), M["metal"], 2)
    timber(coll, f"Rear{k}", (x - 0.028, 0.785, 0.04), (x + 0.028, 0.84, back), M["metal"], 2)
    timber(coll, f"Bearer{k}", (x - 0.024, y0 + 0.05, 0.245), (x + 0.024, 0.79, 0.292), M["metal"], 1)
    if arm:
        timber(coll, f"Arm{k}", (x - 0.038, y0 - 0.02, 0.5), (x + 0.038, 0.79, 0.532), M["woodlight"], 1, 1, k, 0.01)


def bench_row(coll, f, full=True):
    """Long bench along a path (2x1): four seats, rest place like the stock Bench. Log trestles or cast frames, backs on posts."""
    M = mats(f)
    ft = f == "Folktails"
    light = M["woodlight"]
    for k, x in enumerate((0.18, 1.0, 1.82)):
        if ft:
            pole(coll, f"Sill{k}", (x, 0.36, 0.085), (x, 0.93, 0.085), 0.085, M["wood"], 7)
            if full:
                post(coll, f"Stub{k}", (x, 0.6), 0.09, 0.12, 0.3, M["wood"], 7)
                timber(coll, f"BackPost{k}", (x - 0.045, 0.875, 0.05), (x + 0.045, 0.94, 0.79), M["wood"], 2, 1, k, 0.015, TILT, (x, 0.9, 0.3))
        else:
            bench_frame(coll, k, x + (0.06 if x > 1 else -0.06 if x < 1 else 0), M, full, back=0.76 if full else 0.4)
    if not full:
        return
    if ft:
        for k in range(2):
            timber(coll, f"Seat{k}", (0.04, 0.39 + k * 0.235, 0.29), (1.96, 0.615 + k * 0.235, 0.36), light, 0, 2, k, 0.025)
        for k in range(2):
            for j, (a, b) in enumerate(((0.06, 0.99), (1.01, 1.94))):
                timber(coll, f"Back{k}_{j}", (a, 0.83, 0.44 + k * 0.15), (b, 0.874, 0.57 + k * 0.15), light, 0, 1, k * 2 + j, 0.015, TILT, (1.0, 0.9, 0.3))
        for k, x in enumerate((0.1, 1.9)):
            timber(coll, f"ArmPost{k}", (x - 0.03, 0.43, 0.35), (x + 0.03, 0.49, 0.535), M["wood"], 2, 1, k, 0.012)
            timber(coll, f"Arm{k}", (x - 0.045, 0.4, 0.53), (x + 0.045, 0.875, 0.57), light, 1, 1, k, 0.012)
        blob(coll, "BushL", (0.4, 0.93, 0.03), (0.13, 0.065, 0.17), M["leaf"], 350)
        rock(coll, "Rock", (1.42, 0.92, 0), (0.1, 0.065, 0.12), M["plaster"], 351)
    else:
        for k in range(3):
            timber(coll, f"Seat{k}", (0.04, 0.395 + k * 0.13, 0.29), (1.96, 0.515 + k * 0.13, 0.335), light, 0, 1, k, 0.012)
        for k in range(2):
            timber(coll, f"Back{k}", (0.04, 0.745, 0.42 + k * 0.155), (1.96, 0.785, 0.555 + k * 0.155), M["accent"], 0, 1, k, 0.012)
        slab(coll, "Plate", [(0.84, 0.59), (1.16, 0.59), (1.16, 0.7), (0.84, 0.7)], 0.725, 0.748, M["paint"])
        for k, x in enumerate((0.12, 1.88)):
            for j in range(2):
                ball(coll, f"Bolt{k}{j}", (x, 0.743, 0.4875 + j * 0.155), (0.018, 0.012, 0.018), M["metal"])
    for k, x in enumerate((0.3, 0.77, 1.23, 1.7)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.6, 0.36), (x, 0.0, 0.36))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def log_bench(coll, f, full=True):
    """Single bench for two (1x1): a split log on two cradle logs with a board back, or a cast frame with slats."""
    M = mats(f)
    ft = f == "Folktails"
    light = M["woodlight"]
    for k, x in enumerate((0.2, 0.8) if ft else (0.12, 0.88)):
        if ft:
            pole(coll, f"Sill{k}", (x, 0.3, 0.095), (x, 0.86, 0.095), 0.095, M["wood"], 8)
            if full:
                timber(coll, f"BackPost{k}", (x - 0.045, 0.765, 0.06), (x + 0.045, 0.83, 0.75), M["wood"], 2, 1, k, 0.015, TILT, (x, 0.8, 0.3))
        else:
            bench_frame(coll, k, x, M, full, back=0.72 if full else 0.4)
    if not full:
        return
    if ft:
        # split log: round belly, flat top
        bm = bmesh.new()
        prof = [(0.54 - 0.17 * math.cos(math.pi * i / 6), 0.34 - (0.045 + 0.125 * math.sin(math.pi * i / 6))) for i in range(7)]
        prof = [(0.37, 0.335)] + prof + [(0.71, 0.335), (0.69, 0.355), (0.39, 0.355)]
        A, B = ([bm.verts.new((x, y, z)) for y, z in prof] for x in (0.03, 0.97))
        bm.faces.new(A), bm.faces.new(B)
        for i in range(len(prof)):
            j = (i + 1) % len(prof)
            bm.faces.new((A[i], A[j], B[j], B[i]))
        _emit(coll, "SeatLog", bm, light, lambda fc, v: _lerp(RINGS, (v.co.y - 0.37) / 0.34, 0.5 + (v.co.z - 0.25) * 2.5) if abs(fc.normal.x) > 0.7
              else (0.02 + 0.44 * (v.co.y - 0.37) / 0.34, 0.55 + 0.38 * v.co.x))
        timber(coll, "Back", (0.04, 0.72, 0.5), (0.96, 0.765, 0.69), light, 0, 1, 1, 0.02, TILT, (0.5, 0.8, 0.3))
        blob(coll, "Moss", (0.5, 0.84, 0.02), (0.15, 0.09, 0.12), M["leaf"], 352)
        ball(coll, "Mushroom0", (0.63, 0.9, 0.09), (0.045, 0.045, 0.032), M["cap"])
        turned(coll, "MushStem", (0.63, 0.9), [(0, 0.022), (0.08, 0.016)], M["plaster"], 6)
    else:
        for k in range(3):
            timber(coll, f"Seat{k}", (0.03, 0.395 + k * 0.13, 0.29), (0.97, 0.515 + k * 0.13, 0.335), light, 0, 1, k, 0.012)
        for k in range(2):
            timber(coll, f"Back{k}", (0.03, 0.745, 0.4 + k * 0.15), (0.97, 0.785, 0.53 + k * 0.15), M["accent"], 0, 1, k, 0.012)
            for j, x in enumerate((0.12, 0.88)):
                ball(coll, f"Bolt{k}{j}", (x, 0.743, 0.465 + k * 0.15), (0.018, 0.012, 0.018), M["metal"])
    for k, x in enumerate((0.3, 0.7)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.55, 0.36), (x, 0.0, 0.36))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def planter_bench(coll, f, full=True):
    """Bench for two between two planters (2x1): half barrels with flowers, or plated boxes with clipped hedges."""
    M = mats(f)
    ft = f == "Folktails"
    light = M["woodlight"]
    for k, x in enumerate((0.27, 1.73)):
        c = (x, 0.62)
        if ft:
            turned(coll, f"Tub{k}", c, [(0, 0.19), (0.18, 0.225), (0.42, 0.235)] if full else [(0, 0.19), (0.18, 0.225)], light, 12)
            if full:
                turned(coll, f"HoopA{k}", c, [(0.07, 0.2), (0.075, 0.22), (0.11, 0.226), (0.115, 0.2)], M["metal"], 12)
                turned(coll, f"HoopB{k}", c, [(0.3, 0.21), (0.305, 0.245), (0.345, 0.246), (0.35, 0.21)], M["metal"], 12)
                turned(coll, f"Soil{k}", c, [(0.4, 0.2), (0.44, 0.19), (0.46, 0.0)], M["dirt"], 12)
                blob(coll, f"Bush{k}", (x, 0.63, 0.5), (0.2, 0.2, 0.3), M["leaf"], 450 + k)
                for j in range(5):
                    a = -2.9 + j * 0.62 + k * 0.3
                    r, z = (0.185, 0.55) if j % 2 else (0.15, 0.67)
                    ball(coll, f"Flower{k}{j}", (x + r * math.cos(a), 0.63 + r * math.sin(a), z), (0.036, 0.036, 0.034), M["cap"])
        else:
            box(coll, f"Panel{k}", (x - 0.2, 0.4, 0.03), (x + 0.2, 0.84, 0.4 if full else 0.2), M["metal"])
            for j, (p, q) in enumerate(((-1, 0), (1, 0), (-1, 1), (1, 1))):
                px, py = x + p * 0.195, 0.405 + q * 0.43
                timber(coll, f"Corner{k}{j}", (px - 0.033, py - 0.033, 0), (px + 0.033, py + 0.033, 0.45 if full else 0.25), M["accent"], 2, 1, j, 0.012)
            if full:
                for j, y in enumerate((0.385, 0.835)):
                    timber(coll, f"Rim{k}{j}", (x - 0.165, y - 0.01, 0.37), (x + 0.165, y + 0.03, 0.42), light, 0, 1, j, 0.01)
                box(coll, f"Soil{k}", (x - 0.18, 0.415, 0.39), (x + 0.18, 0.83, 0.41), M["dirt"])
                leaf_cube(coll, f"Hedge{k}", (x - 0.15, 0.48, 0.41), (x + 0.15, 0.79, 0.76), M["leaf"])
    if not full:
        return
    for k, x in enumerate((0.62, 1.38)):
        timber(coll, f"Leg{k}", (x - 0.045, 0.43, 0), (x + 0.045, 0.8, 0.29), M["wood"], 2, 2, k)
        timber(coll, f"BackPost{k}", (x - 0.035, 0.865, 0.02), (x + 0.035, 0.915, 0.72), M["wood"], 2, 1, k, 0.012, TILT, (x, 0.88, 0.3))
    for k in range(3):
        timber(coll, f"Seat{k}", (0.515, 0.4 + k * 0.145, 0.29), (1.485, 0.535 + k * 0.145, 0.345), light, 0, 1, k, 0.015)
    for k in range(2):
        timber(coll, f"Back{k}", (0.52, 0.825, 0.43 + k * 0.145), (1.48, 0.864, 0.555 + k * 0.145), light if ft else M["accent"], 0, 1, k, 0.012, TILT, (1.0, 0.88, 0.3))
    for k, x in enumerate((0.75, 1.25)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.6, 0.36), (x, 0.0, 0.36))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def stone_lantern(coll, f, full=True):
    """Low garden lantern: stacked field stones under a thatch hat, or a flanged pipe under a painted shade."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        tiers = [(0.215, 0, 0.14), (0.15, 0.135, 0.27), (0.125, 0.265, 0.4), (0.19, 0.395, 0.5)]
        for k, (r, a, b) in enumerate(tiers if full else tiers[:2]):
            block(coll, f"Tier{k}", (0.5 - r, 0.5 - r, a), (0.5 + r, 0.5 + r, b), M["plaster"], 400 + k, 0.014, 0.025)
        if not full:
            return
        rock(coll, "Rock0", (0.26, 0.42, 0), (0.09, 0.08, 0.13), M["plaster"], 410, 0.4)
        rock(coll, "Rock1", (0.73, 0.68, 0), (0.1, 0.075, 0.12), M["plaster"], 411, 1.1)
        blob(coll, "Moss", (0.72, 0.34, 0.07), (0.085, 0.08, 0.19), M["leaf"], 400)
    else:
        timber(coll, "Plate", (0.3, 0.3, 0), (0.7, 0.7, 0.06), M["metal"], 0)
        turned(coll, "Flange", (0.5, 0.5), [(0.055, 0.14), (0.1, 0.135), (0.125, 0.09)], M["metal"], 8, math.pi / 8)
        turned(coll, "Pipe", (0.5, 0.5), [(0.11, 0.075), (0.45 if full else 0.26, 0.075)], M["paint"], 8, math.pi / 8)
        if not full:
            return
        turned(coll, "Collar", (0.5, 0.5), [(0.26, 0.078), (0.27, 0.095), (0.3, 0.095), (0.31, 0.078)], M["metal"], 8, math.pi / 8)
        turned(coll, "Seat", (0.5, 0.5), [(0.42, 0.078), (0.46, 0.115), (0.5, 0.115)], M["metal"], 8, math.pi / 8)
        for k, (x, y) in enumerate(((0.35, 0.35), (0.65, 0.35), (0.35, 0.65), (0.65, 0.65))):
            turned(coll, f"Bolt{k}", (x, y), [(0.055, 0.026), (0.082, 0.024)], M["metal"], 6)
    lantern(coll, "Lamp", 0.5, 0.5, 0.497, M, ft)


def roof_lantern(coll, f, full=True):
    """Lantern for the top of houses: a post on a small log raft with struts, or a braced pipe on a bolted plate."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        for k, y in enumerate((0.36, 0.64)):
            pole(coll, f"Skid{k}", (0.27, y, 0.045), (0.73, y, 0.045), 0.045, M["wood"], 7)
        for k in range(3):
            timber(coll, f"Deck{k}", (0.32 + k * 0.123, 0.29, 0.085), (0.434 + k * 0.123, 0.71, 0.12), M["woodlight"], 1, 1, k, 0.012)
        post(coll, "Post", (0.5, 0.5), 0.05, 0.11, 0.455 if full else 0.26, M["wood"], 7)
        if full:
            for k, s in enumerate((-1, 1)):
                strut(coll, f"Brace{k}", (0.5 + s * 0.19, 0.5, 0.115), (0.5 + s * 0.03, 0.5, 0.35), 0.035, 0.035, M["woodlight"])
            rope_wrap(coll, "Lash", (0.5, 0.5), 0.33, 0.047, 2, M, 7)
    else:
        timber(coll, "Plate", (0.33, 0.33, 0), (0.67, 0.67, 0.05), M["metal"], 0)
        turned(coll, "Flange", (0.5, 0.5), [(0.045, 0.1), (0.09, 0.095), (0.11, 0.06)], M["metal"], 8, math.pi / 8)
        turned(coll, "Pipe", (0.5, 0.5), [(0.1, 0.05), (0.455 if full else 0.26, 0.05)], M["paint"], 8, math.pi / 8)
        if full:
            turned(coll, "Collar", (0.5, 0.5), [(0.26, 0.052), (0.27, 0.075), (0.31, 0.075), (0.32, 0.052)], M["metal"], 8, math.pi / 8)
            for k in range(4):
                a = math.pi / 4 + k * math.pi / 2
                ca, sa = math.cos(a), math.sin(a)
                sweep(coll, f"Stay{k}", [(0.5 + 0.19 * ca, 0.5 + 0.19 * sa, 0.045), (0.5 + 0.06 * ca, 0.5 + 0.06 * sa, 0.285)], 0.014, M["metal"], 5)
                turned(coll, f"Bolt{k}", (0.5 + 0.19 * ca, 0.5 + 0.19 * sa), [(0.045, 0.028), (0.07, 0.024)], M["metal"], 6)
    if full:
        lantern(coll, "Lamp", 0.5, 0.5, 0.45, M, ft)


def chimney(coll, f, full=True):
    """Rooftop chimney: a tapering stack of cut stones with clay pots, or a plated firebox with a hooded flue."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        n = 0
        for c, r in enumerate((0.23, 0.215, 0.2, 0.18) if full else (0.23, 0.215)):
            z, s = c * 0.19, (0.09, -0.06, 0.05, -0.03)[c]
            for lo, hi in ((0.5 - r, 0.5 + s), (0.5 + s, 0.5 + r)):
                mn, mx = [lo + (0.004 if lo > 0.4 else 0), 0.5 - r, z], [hi, 0.5 + r, z + 0.186]
                if c % 2:
                    mn[0], mn[1], mx[0], mx[1] = mn[1], mn[0], mx[1], mx[0]
                block(coll, f"Stone{n}", mn, mx, M["plaster"], 370 + n, 0.012, 0.022)
                n += 1
        if not full:
            return
        for k in range(3):
            timber(coll, f"Crown{k}", (0.25, 0.25 + k * 0.168, 0.755), (0.75, 0.414 + k * 0.168, 0.82), M["wood"], 0, 1, k, 0.018)
        for k, (x, y, h) in enumerate(((0.39, 0.42, 0.98), (0.61, 0.58, 1.0))):
            turned(coll, f"Pot{k}", (x, y), [(0.815, 0.092), (0.84, 0.092), (0.86, 0.078), (h - 0.03, 0.066), (h - 0.025, 0.08), (h, 0.078)], M["plaster"], 9)
            turned(coll, f"PotSoot{k}", (x, y), [(h - 0.002, 0.052), (h + 0.004, 0.05)], M["wood"], 9)
        for k in range(3):
            a = k * math.tau / 3
            px, py = 0.61 + 0.058 * math.cos(a), 0.58 + 0.058 * math.sin(a)
            box(coll, f"HatLeg{k}", (px - 0.009, py - 0.009, 0.98), (px + 0.009, py + 0.009, 1.09), M["wood"])
        turned(coll, "Hat", (0.61, 0.58), [(1.06, 0.135), (1.08, 0.13), (1.16, 0.0)], M["thatch"], 8)
        blob(coll, "Moss", (0.36, 0.3, 0.38), (0.08, 0.04, 0.05), M["leaf"], 370, True)
    else:
        box(coll, "Firebox", (0.3, 0.3, 0.02), (0.7, 0.7, 0.42 if full else 0.24), M["plaster"])
        for k, (x, y) in enumerate(((0.305, 0.305), (0.695, 0.305), (0.305, 0.695), (0.695, 0.695))):
            timber(coll, f"Corner{k}", (x - 0.038, y - 0.038, 0), (x + 0.038, y + 0.038, 0.43 if full else 0.28), M["metal"], 2)
        if not full:
            return
        timber(coll, "Lid", (0.255, 0.255, 0.425), (0.745, 0.745, 0.48), M["metal"], 0)
        slab(coll, "Hatch", [(0.41, 0.12), (0.59, 0.12), (0.59, 0.31), (0.41, 0.31)], 0.27, 0.305, M["paint"])
        ball(coll, "Handle", (0.56, 0.265, 0.21), (0.016, 0.02, 0.035), M["metal"])
        c = (0.45, 0.5)
        turned(coll, "Flue", c, [(0.47, 0.12), (1.04, 0.12)], M["paint"], 10)
        for k, z in enumerate((0.475, 0.74, 1.0)):
            turned(coll, f"Ring{k}", c, [(z, 0.122), (z + 0.008, 0.142), (z + 0.042, 0.142), (z + 0.05, 0.122)], M["metal"], 10)
        turned(coll, "FlueSoot", c, [(1.035, 0.1), (1.045, 0.098)], M["wood"], 10)
        for k in range(3):
            a = k * math.tau / 3 + 0.5
            px, py = c[0] + 0.105 * math.cos(a), c[1] + 0.105 * math.sin(a)
            box(coll, f"HatLeg{k}", (px - 0.011, py - 0.011, 1.03), (px + 0.011, py + 0.011, 1.13), M["metal"])
        turned(coll, "Hat", c, [(1.105, 0.185), (1.125, 0.18), (1.19, 0.04), (1.2, 0.0)], M["metal"], 10)
        turned(coll, "SideFlue", (0.665, 0.5), [(0.475, 0.046), (0.84, 0.046)], M["metal"], 8)
        turned(coll, "SideCap", (0.665, 0.5), [(0.82, 0.05), (0.835, 0.075), (0.9, 0.02), (0.905, 0.0)], M["metal"], 8)


def street_pillar(coll, f, full=True):
    """Tall pillar on the back-left corner, path stays free (frames streets). A sitting beaver on top: carved wood or welded plate."""
    M = mats(f)
    ft = f == "Folktails"
    x, y = 0.12, 0.88
    if ft:
        turned(coll, "Shaft", (x, y), [(0, 0.115), (0.12, 0.1), (1.38 if full else 0.7, 0.085)], M["wood"], 9)
        for k, (p, q) in enumerate(((-0.055, -0.07), (0.085, -0.065), (0.09, 0.055))):
            rock(coll, f"Rock{k}", (x + p, y + q, 0), (0.06, 0.05, 0.12), M["plaster"], 340 + k, k)
        if not full:
            return
        rope_wrap(coll, "RopeA", (x, y), 0.32, 0.096, 3, M, 9)
        rope_wrap(coll, "RopeB", (x, y), 1.12, 0.089, 3, M, 9)
        for k in range(3):  # carved chevrons on the street side
            z = 0.56 + k * 0.16
            for j, s in enumerate((-1, 1)):
                strut(coll, f"Carve{k}{j}", (x + s * 0.065, y - 0.083, z + 0.06), (x, y - 0.1, z), 0.03, 0.03, M["woodlight"])
        turned(coll, "Capital", (x, y), [(1.35, 0.088), (1.39, 0.12), (1.45, 0.12)], M["woodlight"], 9)
        w = M["woodlight"]
        ball(coll, "Body", (x, y + 0.01, 1.565), (0.088, 0.082, 0.135), w, 2)
        ball(coll, "Head", (x, y - 0.025, 1.735), (0.076, 0.076, 0.074), w, 2)
        ball(coll, "Muzzle", (x, y - 0.095, 1.715), (0.042, 0.03, 0.03), w)
        ball(coll, "Nose", (x, y - 0.122, 1.73), (0.017, 0.012, 0.013), M["wood"])
        box(coll, "Teeth", (x - 0.014, y - 0.115, 1.67), (x + 0.014, y - 0.1, 1.698), M["plaster"])
        for k, s in enumerate((-1, 1)):
            ball(coll, f"Ear{k}", (x + s * 0.056, y - 0.01, 1.8), (0.022, 0.016, 0.024), w)
            ball(coll, f"Eye{k}", (x + s * 0.034, y - 0.088, 1.76), (0.012, 0.012, 0.014), M["wood"])
            strut(coll, f"Arm{k}", (x + s * 0.075, y - 0.03, 1.62), (x + s * 0.03, y - 0.092, 1.55), 0.032, 0.032, w)
            ball(coll, f"Foot{k}", (x + s * 0.05, y - 0.075, 1.468), (0.032, 0.045, 0.022), w)
        timber(coll, "Tail", (x - 0.045, y + 0.07, 1.45), (x + 0.045, y + 0.095, 1.6), M["wood"], 2, 1, 0, 0.01, Matrix.Rotation(-0.25, 3, "X"), (x, y + 0.08, 1.45))
    else:
        timber(coll, "Plinth", (0, 0.76, 0), (0.24, 1.0, 0.12), M["metal"], 0)
        box(coll, "Shaft", (0.04, 0.8, 0.1), (0.2, 0.96, 1.38 if full else 0.7), M["plaster"])
        if not full:
            return
        for k, z in enumerate((0.34, 0.94)):
            timber(coll, f"Band{k}", (0.022, 0.782, z), (0.218, 0.978, z + 0.06), M["paint"], 0)
        slab(coll, "Plate", [(0.065, 0.52), (0.175, 0.52), (0.175, 0.8), (0.065, 0.8)], 0.775, 0.803, M["metal"])
        slab(coll, "PlateMark", [(0.12, 0.58), (0.155, 0.66), (0.12, 0.74), (0.085, 0.66)], 0.762, 0.778, M["paint"])
        timber(coll, "Capital", (0, 0.76, 1.36), (0.24, 1.0, 1.44), M["metal"], 0)
        m = M["metal"]
        timber(coll, "Body", (x - 0.077, y - 0.055, 1.435), (x + 0.077, y + 0.075, 1.66), m, 2)
        timber(coll, "Head", (x - 0.072, y - 0.09, 1.655), (x + 0.072, y + 0.05, 1.8), m, 2)
        timber(coll, "Muzzle", (x - 0.045, y - 0.125, 1.67), (x + 0.045, y - 0.085, 1.722), m, 0, 1, 0, 0.01)
        timber(coll, "Bib", (x - 0.045, y - 0.065, 1.48), (x + 0.045, y - 0.05, 1.62), M["paint"], 2, 1, 0, 0.005)
        box(coll, "Teeth", (x - 0.018, y - 0.118, 1.635), (x + 0.018, y - 0.1, 1.675), M["plaster"])
        for k, s in enumerate((-1, 1)):
            box(coll, f"Ear{k}", (x + s * 0.055 - 0.018, y - 0.02, 1.795), (x + s * 0.055 + 0.018, y + 0.01, 1.84), m)
            box(coll, f"Eye{k}", (x + s * 0.036 - 0.014, y - 0.099, 1.742), (x + s * 0.036 + 0.014, y - 0.085, 1.77), M["glass"])
            timber(coll, f"Foot{k}", (x + s * 0.045 - 0.028, y - 0.105, 1.438), (x + s * 0.045 + 0.028, y - 0.05, 1.475), m, 1, 1, 0, 0.008)
        timber(coll, "Tail", (x - 0.05, y + 0.078, 1.44), (x + 0.05, y + 0.1, 1.6), M["paint"], 2, 1, 0, 0.008, Matrix.Rotation(-0.12, 3, "X"), (x, y + 0.08, 1.44))


def path_lamp(coll, f, full=True):
    """Lamp post on the back-left corner with an arm over the path, so beavers walk underneath."""
    M = mats(f)
    ft = f == "Folktails"
    x, y = 0.09, 0.9
    if ft:
        turned(coll, "Post", (x, y), [(0, 0.06), (0.3, 0.052), (1.73 if full else 0.8, 0.042)], M["wood"], 7)
        for k, (p, q) in enumerate(((-0.02, -0.095), (0.1, -0.035), (0.055, 0.055))):
            rock(coll, f"Rock{k}", (x + p, y + q, 0), (0.065, 0.045, 0.13), M["plaster"], 320 + k, k * 0.9)
        if not full:
            return
        pole(coll, "Arm", (x - 0.06, y, 1.655), (0.58, y, 1.7), 0.034, M["wood"], 7, 0.026)
        strut(coll, "Knee", (x + 0.02, y, 1.42), (0.33, y, 1.67), 0.035, 0.035, M["woodlight"])
        rope_wrap(coll, "Lash", (x, y), 1.6, 0.044, 3, M, 7)
        blob(coll, "Ivy0", (x, y, 0.32), (0.085, 0.08, 0.24), M["leaf"], 320)
        blob(coll, "Ivy1", (x + 0.01, y, 0.7), (0.07, 0.065, 0.2), M["leaf"], 321)
    else:
        timber(coll, "Plate", (0, 0.81, 0), (0.18, 0.99, 0.05), M["metal"], 0)
        timber(coll, "Post", (x - 0.043, y - 0.043, 0.04), (x + 0.043, y + 0.043, 1.6 if full else 0.8), M["accent"], 2)
        if not full:
            return
        for k, z in enumerate((0.05, 0.86, 1.53)):
            timber(coll, f"Clamp{k}", (x - 0.057, y - 0.057, z), (x + 0.057, y + 0.057, z + 0.07), M["metal"], 0, 1, 0, 0.012)
        sweep(coll, "Arm", [(x, y, 1.58), (x, y, 1.66), (x + 0.02, y, 1.695), (x + 0.06, y, 1.71), (0.47, y, 1.71), (0.495, y, 1.7), (0.5, y, 1.66)], 0.024, M["metal"], 6)
        sweep(coll, "Knee", [(x + 0.04, y, 1.45), (0.33, y, 1.7)], 0.016, M["metal"], 5)
        for k, (p, q) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
            turned(coll, f"Bolt{k}", (x + p * 0.068, y + q * 0.068), [(0.045, 0.016), (0.066, 0.014)], M["metal"], 6)
    sweep(coll, "Hook", [(0.5, y, 1.7), (0.5, y, 1.48)], 0.009, M["metal"], 5)
    lantern(coll, "Lamp", 0.5, y, 1.15, M, ft)


def twin_lamp(coll, f, full=True):
    """Tall post with two lanterns on a crossbar."""
    M = mats(f)
    ft = f == "Folktails"
    c = (0.5, 0.5)
    if ft:
        turned(coll, "Post", c, [(0, 0.08), (0.3, 0.066), (1.62 if full else 0.8, 0.055)], M["wood"], 8)
        ring_rocks(coll, c, 0.12, 5, 0.085, M, 330, 0.4)
        if not full:
            return
        pole(coll, "Cross", (0.07, 0.5, 1.49), (0.93, 0.5, 1.49), 0.04, M["wood"], 7)
        for k, s in enumerate((-1, 1)):
            strut(coll, f"Knee{k}", (0.5 + s * 0.045, 0.5, 1.24), (0.5 + s * 0.2, 0.5, 1.46), 0.036, 0.036, M["woodlight"])
        rope_wrap(coll, "Lash", c, 1.41, 0.058, 5, M, 8)
        turned(coll, "Top", c, [(1.6, 0.058), (1.625, 0.075), (1.65, 0.07), (1.73, 0.0)], M["woodlight"], 8)
    else:
        timber(coll, "Plate", (0.36, 0.36, 0), (0.64, 0.64, 0.055), M["metal"], 0)
        timber(coll, "Post", (0.45, 0.45, 0.045), (0.55, 0.55, 1.5 if full else 0.8), M["accent"], 2)
        for k, (p, q) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
            turned(coll, f"Bolt{k}", (0.5 + p * 0.105, 0.5 + q * 0.105), [(0.05, 0.022), (0.076, 0.019)], M["metal"], 6)
        if not full:
            return
        for k, z in enumerate((0.055, 0.74, 1.44)):
            timber(coll, f"Clamp{k}", (0.434, 0.434, z), (0.566, 0.566, z + 0.075), M["metal"], 0, 1, 0, 0.012)
        for k, s in enumerate((-1, 1)):
            q = lambda d: 0.5 + s * d
            sweep(coll, f"Arm{k}", [(q(0.03), 0.5, 1.48), (q(0.035), 0.5, 1.55), (q(0.07), 0.5, 1.595), (q(0.12), 0.5, 1.61), (q(0.26), 0.5, 1.61), (q(0.29), 0.5, 1.595), (q(0.3), 0.5, 1.56)], 0.023, M["metal"], 6)
            sweep(coll, f"Knee{k}", [(q(0.05), 0.5, 1.36), (q(0.2), 0.5, 1.6)], 0.015, M["metal"], 5)
        turned(coll, "Top", c, [(1.49, 0.045), (1.54, 0.045), (1.6, 0.0)], M["metal"], 8)
    for k, x in enumerate((0.2, 0.8)):
        sweep(coll, f"Hook{k}", [(x, 0.5, 1.5 if ft else 1.6), (x, 0.5, 1.36)], 0.009, M["metal"], 5)
        lantern(coll, f"Lamp{k}", x, 0.5, 1.03, M, ft)


def banner_pole(coll, f, full=True):
    """Pole with a banner that turns to face the wind (Tower) and a spinning vane on top (rotor)."""
    M = mats(f)
    ft = f == "Folktails"
    c, top = (0.5, 0.5), 1.62
    if ft:
        turned(coll, "Pole", c, [(0, 0.075), (0.3, 0.06), (1.66 if full else 0.9, 0.045)], M["wood"], 8)
        ring_rocks(coll, c, 0.15, 6, 0.1, M, 355)
    else:
        timber(coll, "Base", (0.3, 0.3, 0), (0.7, 0.7, 0.055), M["metal"], 0)
        timber(coll, "Pole", (0.452, 0.452, 0.045), (0.548, 0.548, 1.6 if full else 0.9), M["accent"], 2)
        for k in range(4):
            a = math.pi / 4 + k * math.pi / 2
            ca, sa = math.cos(a), math.sin(a)
            turned(coll, f"Bolt{k}", (0.5 + 0.22 * ca, 0.5 + 0.22 * sa), [(0.05, 0.03), (0.08, 0.026)], M["metal"], 6)
            if full:
                sweep(coll, f"Stay{k}", [(0.5 + 0.21 * ca, 0.5 + 0.21 * sa, 0.05), (0.5 + 0.06 * ca, 0.5 + 0.06 * sa, 0.42)], 0.015, M["metal"], 5)
    if not full:
        return
    if ft:
        rope_wrap(coll, "Lash", c, 1.42, 0.05, 3, M, 8)
        parts = [pole(coll, "Bar", (0.5, 0.41, top), (0.5, 1.09, top), 0.024, M["woodlight"], 7)]
        pts = [(0.555, 1.56), (1.055, 1.56), (1.055, 0.86), (0.93, 1.0), (0.805, 0.88), (0.68, 1.0), (0.555, 0.86)]
        cloth = M["plaster"]
    else:
        for k, z in enumerate((0.4, 0.95, 1.53)):
            timber(coll, f"Clamp{k}", (0.436, 0.436, z), (0.564, 0.564, z + 0.07), M["metal"], 0, 1, 0, 0.012)
        parts = [sweep(coll, "Bar", [(0.5, 0.5, top), (0.5, 1.09, top)], 0.022, M["metal"], 6),
                 sweep(coll, "BarLow", [(0.5, 0.56, 1.04), (0.5, 1.06, 1.04)], 0.018, M["metal"], 6)]
        pts = [(0.565, 1.6), (1.055, 1.6), (1.055, 1.05), (0.565, 1.05)]
        cloth = M["paint"]

    def sheet(name, pts, t, mat):  # flat piece in y/z, 2t thick, centred on x = 0.5
        bm = bmesh.new()
        A, B = ([bm.verts.new((x, y, z)) for y, z in pts] for x in (0.5 - t, 0.5 + t))
        bm.faces.new(A), bm.faces.new(B)
        for i in range(len(pts)):
            bm.faces.new((A[i], A[(i + 1) % len(pts)], B[(i + 1) % len(pts)], B[i]))
        bmesh.ops.triangulate(bm, faces=[p for p in bm.faces if len(p.verts) > 4])
        return _emit(coll, name, bm, mat, lambda fc, v: _lerp(_reg(mat), (v.co.y - 0.5) / 0.6, (v.co.z - 0.85) / 0.8))
    parts.append(sheet("Cloth", pts, 0.011, cloth))
    if ft:
        for k in range(4):
            y = 0.6 + k * 0.137
            parts.append(sheet(f"Tie{k}", [(y - 0.02, top + 0.03), (y + 0.02, top + 0.03), (y + 0.02, 1.54), (y - 0.02, 1.54)], 0.03, M["thatch"]))
        parts.append(sheet("Hem", [(0.555, 1.14), (1.055, 1.14), (1.055, 1.09), (0.555, 1.09)], 0.016, M["thatch"]))
        # leaf emblem: blade and stalk
        parts.append(sheet("LeafMark", [(0.805, 1.2), (0.89, 1.29), (0.9, 1.38), (0.805, 1.51), (0.71, 1.38), (0.72, 1.29)], 0.018, M["wood"]))
        parts.append(sheet("LeafVein", [(0.797, 1.17), (0.813, 1.17), (0.813, 1.44), (0.797, 1.44)], 0.023, M["woodlight"]))
    else:
        n = 9
        rim = lambda r, k: (0.81 + r * math.cos(math.tau * k / n), 1.325 + r * math.sin(math.tau * k / n))
        parts.append(sheet("GearMark", [rim(0.125, k + s) for k in range(n) for s in (0, 0.54)], 0.02, M["plaster"]))
        for k in range(n):
            parts.append(sheet(f"GearTooth{k}", [rim(0.125, k), rim(0.165, k + 0.12), rim(0.165, k + 0.42), rim(0.125, k + 0.54)], 0.02, M["plaster"]))
        parts.append(sheet("GearHub", [(0.81 + 0.06 * math.cos(math.tau * k / 8), 1.325 + 0.06 * math.sin(math.tau * k / 8)) for k in range(8)], 0.026, M["accent"]))
    tower = node(coll, "#BannerTowerMisc", parts, (0.5, 0.5, top))
    rp = [turned(coll, "Finial", c, [(top + 0.02, 0.03), (top + 0.12, 0.024), (top + 0.18, 0.032), (top + 0.21, 0.0)], M["metal"] if not ft else M["woodlight"], 7)]
    for k in range(4):
        a = k * math.pi / 2
        if ft:
            rp.append(timber(coll, f"Vane{k}", (0.515, 0.472, top + 0.135), (0.64, 0.528, top + 0.15), M["woodlight"], 0, 1, k, 0.004, spin(a) @ Matrix.Rotation(0.5, 3, "X"), (0.5, 0.5, top + 0.143)))
        else:
            ca, sa = math.cos(a), math.sin(a)
            rp.append(sweep(coll, f"Rod{k}", [(0.5 + 0.022 * ca, 0.5 + 0.022 * sa, top + 0.145), (0.5 + 0.11 * ca, 0.5 + 0.11 * sa, top + 0.145)], 0.008, M["metal"], 5))
            rp.append(ball(coll, f"Cup{k}", (0.5 + 0.12 * ca, 0.5 + 0.12 * sa, top + 0.145), (0.03, 0.03, 0.03), M["paint"]))
    rotor = node(coll, "#BannerRotorMisc", rp, (0.5, 0.5, top + 0.15))
    parent_keep(rotor, tower)


# ---------- 0.38.7: ten more redrawn buildings, six walls, Lamp Wall and three dams. Footprints, heights, open passages and the banner picture as before ----------
def ngon(cx, cz, r, n, a0=0.0):
    return [(cx + r * math.cos(a0 + math.tau * k / n), cz + r * math.sin(a0 + math.tau * k / n)) for k in range(n)]


def boards(coll, name, x0, x1, z0, z1, n, mat, flat=False, y0=0.035, y1=0.085):
    """Row of n separate boards filling a wall field, every second one set back a little."""
    for k in range(n):
        b = 0.005 * (k % 2)
        if flat:
            h = (z1 - z0) / n
            timber(coll, f"{name}{k}", (x0, y0 + b, z0 + k * h), (x1, y1 - b, z0 + (k + 1) * h), mat, 0, 1, k, 0.008)
        else:
            w = (x1 - x0) / n
            timber(coll, f"{name}{k}", (x0 + k * w, y0 + b, z0), (x0 + (k + 1) * w, y1 - b, z1), mat, 2, 1, k, 0.008)


def wall_set(coll, M, ft, full):
    """Frame shared by the six walls. Folktails: timbers on a stone sill, log on top, lashed. Iron Teeth: metal posts with painted inlays."""
    top = 1.87 if full else 0.8
    if ft:
        for k in range(3):
            timber(coll, f"SillStone{k}", (k / 3 + 0.002, -0.008 - 0.006 * (k % 2), 0), ((k + 1) / 3 - 0.002, 0.128 + 0.006 * (k % 2), 0.085), M["plaster"], 0, 1, k, 0.014)
        for k, x in enumerate((0.0, 0.88)):
            timber(coll, f"FramePost{k}", (x, 0.004, 0.075), (x + 0.12, 0.116, top), M["wood"], 2, 1, k, 0.016)
        if full:
            pole(coll, "FrameTop", (0.0, 0.06, 1.915), (1.0, 0.06, 1.915), 0.066, M["wood"], 8)
            for k, x in enumerate((0.004, 0.876)):
                for j in range(3):
                    timber(coll, f"Lash{k}{j}", (x - 0.002, -0.008 - 0.004 * (j == 1), 1.735 + j * 0.033), (x + 0.122, 0.128 + 0.004 * (j == 1), 1.768 + j * 0.033), M["thatch"], 0, 1, j, 0.01)
    else:
        timber(coll, "FrameSill", (0.0, -0.01, 0), (1.0, 0.13, 0.08), M["metal"], 0, 1, 0, 0.014)
        for k, x in enumerate((0.0, 0.88)):
            timber(coll, f"FramePost{k}", (x, 0.004, 0.07), (x + 0.12, 0.116, top), M["metal"], 2, 1, k, 0.014)
            timber(coll, f"Inlay{k}", (x + 0.028, -0.01, 0.17), (x + 0.092, 0.13, top - 0.17), M["paint"], 2, 1, k, 0.01)
        if full:
            timber(coll, "FrameTop", (0.0, -0.004, 1.86), (1.0, 0.124, 1.98), M["accent"], 0, 1, 0, 0.016)
            for k, s in enumerate((1, -1)):
                e = 0.002 if s > 0 else 0.998
                slab(coll, f"Gusset{k}", [(e, 1.77), (e + s * 0.12, 1.77), (e + s * 0.21, 1.87), (e + s * 0.21, 1.96), (e, 1.96)][::s], -0.016, 0.136, M["metal"])
                for j, (p, q) in enumerate(((0.06, 1.92), (0.16, 1.92), (0.06, 1.81))):
                    for i, y in enumerate((-0.016, 0.136)):
                        ball(coll, f"Bolt{k}{j}{i}", (e + s * p, y, q), (0.014, 0.01, 0.014), M["paint"])
    return full


def wall_plank(coll, f, full=True):
    """Plain wall: upright boards, a middle rail and a brace (Folktails) or crossed straps (Iron Teeth)."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_set(coll, M, ft, full):
        return
    if ft:
        boards(coll, "Panel", 0.12, 0.88, 0.08, 1.86, 5, M["woodlight"])
        timber(coll, "MidRail", (0.115, 0.012, 0.92), (0.885, 0.108, 1.01), M["wood"], 0, 1, 0, 0.014)
        strut(coll, "BraceLow", (0.17, 0.06, 0.12), (0.83, 0.06, 0.9), 0.07, 0.082, M["wood"])
        for k, (x, z) in enumerate(((0.3, 1.45), (0.66, 1.3))):  # patches where a board was mended
            timber(coll, f"Patch{k}", (x - 0.1, 0.02, z), (x + 0.1, 0.1, z + 0.07), M["accent"], 0, 1, k, 0.01)
    else:
        boards(coll, "Panel", 0.12, 0.88, 0.08, 1.86, 5, M["accent"])
        timber(coll, "MidRail", (0.115, 0.014, 0.93), (0.885, 0.106, 1.0), M["metal"], 0, 1, 0, 0.012)
        for k, (a, b) in enumerate(((0.16, 0.84), (0.84, 0.16))):
            strut(coll, f"Strap{k}", (a, 0.06, 1.03), (b, 0.06, 1.8), 0.045, 0.078 + 0.008 * k, M["metal"])
        slab(coll, "Hub", ngon(0.5, 1.415, 0.085, 8, math.pi / 8), 0.006, 0.114, M["paint"])
        for k, x in enumerate((0.2, 0.5, 0.8)):
            for i, y in enumerate((0.014, 0.106)):
                ball(coll, f"Rivet{k}{i}", (x, y, 0.965), (0.016, 0.012, 0.016), M["paint"])


def wall_window(coll, f, full=True):
    """Window with open shutters and a flower box (Folktails) or a riveted porthole (Iron Teeth)."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_set(coll, M, ft, full):
        return
    if ft:
        boards(coll, "Lower", 0.12, 0.88, 0.08, 0.84, 5, M["woodlight"])
        boards(coll, "Upper", 0.12, 0.88, 1.5, 1.86, 5, M["woodlight"])
        for k, (a, b) in enumerate(((0.12, 0.25), (0.75, 0.88))):
            timber(coll, f"Flank{k}", (a, 0.037, 0.84), (b, 0.083, 1.5), M["woodlight"], 2, 1, k, 0.008)
        slab(coll, "Glass", [(0.25, 0.84), (0.75, 0.84), (0.75, 1.5), (0.25, 1.5)], 0.027, 0.093, M["glass"])  # over 0.06 thick: stock_windows swaps thinner panes for a small round one
        for k, x in enumerate((0.22, 0.72)):
            timber(coll, f"Jamb{k}", (x, 0.012, 0.84), (x + 0.06, 0.108, 1.5), M["wood"], 2, 1, k, 0.012)
        timber(coll, "Head", (0.18, 0.004, 1.48), (0.82, 0.116, 1.56), M["wood"], 0, 1, 0, 0.014)
        timber(coll, "WindowSill", (0.16, -0.045, 0.79), (0.84, 0.15, 0.85), M["wood"], 0, 1, 1, 0.014)
        timber(coll, "Mullion", (0.482, 0.016, 0.84), (0.518, 0.104, 1.49), M["wood"], 2, 1, 0, 0.008)
        timber(coll, "Transom", (0.27, 0.02, 1.2), (0.73, 0.1, 1.234), M["wood"], 0, 1, 0, 0.008)
        for k, (x, s) in enumerate(((0.215, -1), (0.785, 1))):  # shutters folded back against the wall
            R = Matrix.Rotation(-s * 0.16, 3, "Z")
            timber(coll, f"Shutter{k}", (min(x, x + s * 0.17), -0.018, 0.87), (max(x, x + s * 0.17), 0.004, 1.47), M["accent"], 2, 2, k, 0.008, R, (x, 0.0, 1.0))
            for j, z in enumerate((0.98, 1.33)):
                timber(coll, f"Batten{k}{j}", (min(x + s * 0.01, x + s * 0.16), -0.03, z), (max(x + s * 0.01, x + s * 0.16), -0.012, z + 0.045), M["wood"], 0, 1, j, 0.005, R, (x, 0.0, 1.0))
        timber(coll, "FlowerBox", (0.22, -0.15, 0.62), (0.78, 0.03, 0.76), M["wood"], 0, 2, 2, 0.014)
        blob(coll, "Flowers", (0.5, -0.06, 0.75), (0.27, 0.075, 0.1), M["leaf"], 900)
        for k, (x, y, z) in enumerate(((0.33, -0.12, 0.8), (0.44, -0.13, 0.83), (0.55, -0.12, 0.84), (0.66, -0.13, 0.8))):
            ball(coll, f"Bloom{k}", (x, y, z), (0.022, 0.022, 0.022), M["cap"] if k % 2 else M["plaster"])
    else:
        boards(coll, "Panel", 0.12, 0.88, 0.08, 1.86, 9, M["accent"], True)
        c, r = (0.5, 1.2), math.pi / 12
        slab(coll, "Ring", ngon(*c, 0.32, 12, r), 0.006, 0.114, M["metal"])
        slab(coll, "RingPaint", ngon(*c, 0.27, 12, r), -0.008, 0.128, M["paint"])
        slab(coll, "Glass", ngon(*c, 0.225, 12, r), -0.016, 0.136, M["glass"])
        timber(coll, "Mullion", (0.486, -0.026, 0.96), (0.514, 0.146, 1.44), M["metal"], 2, 1, 0, 0.006)
        timber(coll, "Transom", (0.26, -0.023, 1.186), (0.74, 0.143, 1.214), M["metal"], 0, 1, 0, 0.006)
        for k in range(6):
            x, z = ngon(*c, 0.295, 6, 0.0)[k]
            for i, y in enumerate((0.006, 0.114)):
                ball(coll, f"RingBolt{k}{i}", (x, y, z), (0.016, 0.012, 0.016), M["metal"])
        timber(coll, "WindowSill", (0.12, -0.05, 0.76), (0.88, 0.16, 0.81), M["metal"], 0, 1, 0, 0.012)
        for k, x in enumerate((0.22, 0.78)):
            strut(coll, f"SillStay{k}", (x, 0.02, 0.62), (x, -0.035, 0.765), 0.035, 0.03, M["metal"])


def arch_points(half, spring, rise, n):
    return [(0.5 - half * math.cos(math.pi * k / n), spring + rise * math.sin(math.pi * k / n)) for k in range(n + 1)]


def arch_fill(coll, name, pts, top, mat):
    """Upright boards from the arch line up to the beam."""
    for k, (a, b) in enumerate(zip(pts, pts[1:])):
        s = 0.004 * (k % 2)
        slab(coll, f"{name}{k}", [a, b, (b[0], top), (a[0], top)], 0.036 + s, 0.084 - s, mat)


def arch_band(coll, name, pts, w, d, mat):
    for k, (a, b) in enumerate(zip(pts, pts[1:])):
        dx, dz = (b[0] - a[0]) * 0.06, (b[1] - a[1]) * 0.06
        strut(coll, f"{name}{k}", (a[0] - dx, 0.06, a[1] - dz), (b[0] + dx, 0.06, b[1] + dz), w, d - 0.006 * (k % 2), mat)


def small_lamp(coll, x, y, z, M, ft):
    """Little wall lamp, hung from a bracket at z + 0.2."""
    turned(coll, "LampFloor", (x, y), [(z, 0.04), (z + 0.02, 0.046)], M["wood"] if ft else M["metal"], 6)
    turned(coll, "LampGlow", (x, y), [(z + 0.018, 0.036), (z + 0.1, 0.036)], M["glass"], 6)
    turned(coll, "LampHat", (x, y), [(z + 0.095, 0.068), (z + 0.11, 0.066), (z + 0.155, 0.02), (z + 0.165, 0.0)], M["thatch"] if ft else M["paint"], 6)
    sweep(coll, "LampArm", [(x, 0.02, z + 0.12), (x, y * 0.6, z + 0.2), (x, y, z + 0.2), (x, y, z + 0.15)], 0.01, M["metal"], 5)


def wall_arch(coll, f, full=True):
    """Open archway: a curved band under upright boards, nothing in the passage."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_set(coll, M, ft, full):
        return
    pts = arch_points(0.38, 1.26, 0.4, 8)
    arch_fill(coll, "Above", pts, 1.86, M["woodlight"] if ft else M["accent"])
    inner = arch_points(0.355, 1.24, 0.395, 8)
    arch_band(coll, "Arch", inner, 0.06, 0.112, M["wood"] if ft else M["metal"])
    if ft:
        slab(coll, "Key", [(0.45, 1.6), (0.55, 1.6), (0.58, 1.76), (0.42, 1.76)], -0.012, 0.132, M["accent"])
        for k, x in enumerate((0.12, 0.82)):
            timber(coll, f"Corbel{k}", (x, 0.0, 1.16), (x + 0.06, 0.12, 1.25), M["accent"], 0, 1, k, 0.012)
        blob(coll, "Vine0", (0.2, 0.05, 1.66), (0.12, 0.075, 0.12), M["leaf"], 930)
        blob(coll, "Vine1", (0.09, 0.05, 1.42), (0.075, 0.08, 0.14), M["leaf"], 931)
    else:
        slab(coll, "Key", [(0.44, 1.59), (0.56, 1.59), (0.6, 1.78), (0.4, 1.78)], -0.012, 0.132, M["paint"])
        for k, x in enumerate((0.12, 0.82)):
            timber(coll, f"Corbel{k}", (x, 0.0, 1.14), (x + 0.06, 0.12, 1.24), M["paint"], 0, 1, k, 0.012)
        for k in (1, 2, 5, 6):
            x, z = [(inner[k][i] + inner[k + 1][i]) / 2 for i in (0, 1)]
            for i, y in enumerate((0.005, 0.115)):
                ball(coll, f"ArchBolt{k}{i}", (x, y, z), (0.014, 0.012, 0.014), M["paint"])


def wall_banner(coll, f, full=True):
    """Panel with a picture the player chooses (stock Banners decal). The '#WallBanner' quad copies the stock
    SquareBanner '#display' quad: 5 vertices, Paper material, UVs in the u 0.5-1, v 0-0.5 quarter."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_set(coll, M, ft, full):
        return
    boards(coll, "Panel", 0.12, 0.88, 0.08, 1.86, 5 if ft else 9, M["woodlight"] if ft else M["accent"], not ft)
    bm = bmesh.new()
    corners = [(0.13, -0.01, 1.42), (0.87, -0.01, 1.42), (0.5, -0.01, 1.05), (0.13, -0.01, 0.68), (0.87, -0.01, 0.68)]  # square, as the game pictures are
    vs = [bm.verts.new(c) for c in corners]
    for a, b, c in ((0, 2, 1), (1, 2, 4), (4, 2, 3), (3, 2, 0)):  # wound to face the front; the other way it is culled
        bm.faces.new((vs[a], vs[b], vs[c]))
    o = add_obj(coll, "#WallBanner", bm, M["paper"])
    uv = o.data.uv_layers.active.data
    for poly in o.data.polygons:
        for li in poly.loop_indices:
            vi = o.data.loops[li].vertex_index
            x, _, z = corners[vi]
            uv[li].uv = (0.5 + (x - 0.13) / 0.74 * 0.5, (z - 0.68) / 0.74 * 0.5)
    # the game draws the chosen picture through the second UV map (_DetailAlbedoMap3), with white vertex colours
    pic = o.data.uv_layers.new(name="Picture")
    for loop in o.data.loops:
        x, _, z = corners[loop.vertex_index]
        pic.data[loop.index].uv = ((x - 0.13) / 0.74, (z - 0.68) / 0.74)
    for c in o.data.color_attributes.new("Color", "BYTE_COLOR", "CORNER").data:
        c.color = (1.0, 1.0, 1.0, 1.0)
    node(coll, "#WallBanner", [o], (0.5, -0.01, 1.05))  # Flip pattern mirrors the node about its origin: keep it mid-picture
    for j, z in enumerate((1.435, 0.665)):
        if ft:
            pole(coll, f"Rod{j}", (0.09, -0.03, z), (0.91, -0.03, z), 0.024, M["wood"], 7)
            for k, x in enumerate((0.09, 0.91)):
                ball(coll, f"RodEnd{j}{k}", (x, -0.03, z), (0.036, 0.036, 0.036), M["accent"])
            for k, x in enumerate((0.24, 0.5, 0.76)):
                timber(coll, f"Tie{j}{k}", (x - 0.018, -0.062, z - 0.034), (x + 0.018, 0.034, z + 0.034), M["thatch"], 0, 1, k, 0.008)
        else:
            sweep(coll, f"Rod{j}", [(0.1, -0.03, z), (0.9, -0.03, z)], 0.02, M["metal"], 6)
            for k, x in enumerate((0.13, 0.87)):
                timber(coll, f"Clamp{j}{k}", (x - 0.03, -0.06, z - 0.035), (x + 0.03, 0.034, z + 0.035), M["paint"], 0, 1, k, 0.01)
    if ft:  # the back shows a rail and a brace instead of bare boards
        timber(coll, "BackRail", (0.115, 0.08, 0.95), (0.885, 0.112, 1.03), M["wood"], 0, 1, 0, 0.01)
    else:
        for k, x in enumerate((0.3, 0.7)):
            timber(coll, f"BackRib{k}", (x - 0.025, 0.08, 0.08), (x + 0.025, 0.11, 1.86), M["metal"], 2, 1, k, 0.008)


def wall_trellis(coll, f, full=True):
    """See-through lattice with climbing plants: crossed laths and loose vines, or a metal grid with clipped columns."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_set(coll, M, ft, full):
        return
    if ft:
        x0, x1, z0, z1 = 0.11, 0.89, 0.3, 1.87
        for s in (1, -1):  # diagonal laths in two layers
            for k in range(-2, 6):
                c = z0 + k * 0.39
                a, b = max(x0, x0 + z0 - c), min(x1, x0 + z1 - c)
                if b - a > 0.12:
                    X = (lambda t: t) if s > 0 else (lambda t: 1.0 - t)
                    y = 0.05 if s > 0 else 0.071
                    strut(coll, f"Lath{'AB'[s < 0]}{k + 2}", (X(a), y, c + a - x0), (X(b), y, c + b - x0), 0.034, 0.018, M["woodlight"])
        timber(coll, "Trough", (0.13, -0.05, 0.08), (0.87, 0.17, 0.27), M["wood"], 0, 2, 0, 0.016)
        box(coll, "Soil", (0.16, -0.025, 0.25), (0.84, 0.145, 0.283), M["dirt"])
        timber(coll, "TroughRim", (0.115, 0.02, 0.27), (0.885, 0.1, 0.31), M["wood"], 0, 1, 1, 0.01)
        for k, pts in enumerate(([(0.26, 0.02, 0.26), (0.22, 0.03, 0.7), (0.34, 0.03, 1.1), (0.26, 0.03, 1.5)], [(0.7, 0.02, 0.26), (0.78, 0.03, 0.6), (0.66, 0.03, 0.95), (0.72, 0.03, 1.3)])):
            sweep(coll, f"Stem{k}", pts, 0.013, M["wood"], 5)
        for i, (x, z, r) in enumerate(((0.27, 0.36, 0.13), (0.7, 0.36, 0.14), (0.23, 0.72, 0.12), (0.75, 0.68, 0.11), (0.33, 1.08, 0.11), (0.66, 1.02, 0.1), (0.27, 1.46, 0.1), (0.72, 1.36, 0.08))):
            blob(coll, f"Vine{i}", (x, 0.06, z), (r, 0.075, r * 0.95), M["leaf"], 910 + i)
        for i, (x, z) in enumerate(((0.3, 0.46), (0.66, 0.45), (0.19, 0.78), (0.78, 0.74), (0.37, 1.13), (0.62, 1.08), (0.3, 1.52))):
            for j, y in enumerate((-0.012, 0.132)):
                ball(coll, f"Bloom{i}{j}", (x, y, z + 0.02), (0.022, 0.018, 0.022), M["plaster"] if i % 3 else M["cap"])
    else:
        for i in range(5):
            z = 0.42 + i * 0.32
            sweep(coll, f"Bar{i}", [(0.11, 0.06, z), (0.89, 0.06, z)], 0.013, M["metal"], 5)
        for i in range(4):
            x = 0.215 + i * 0.19
            sweep(coll, f"Rod{i}", [(x, 0.06, 0.2), (x, 0.06, 1.87)], 0.011, M["metal"], 5)
        timber(coll, "Trough", (0.13, -0.05, 0.08), (0.87, 0.17, 0.28), M["metal"], 0, 1, 0, 0.014)
        timber(coll, "TroughBand", (0.125, -0.058, 0.2), (0.875, 0.178, 0.245), M["paint"], 0, 1, 0, 0.008)
        box(coll, "Soil", (0.16, -0.02, 0.26), (0.84, 0.14, 0.293), M["dirt"])
        for i, (x, h) in enumerate(((0.25, 1.45), (0.5, 1.05), (0.75, 1.45))):  # clipped columns
            for j in range(int(h / 0.3)):
                leaf_cube(coll, f"Hedge{i}{j}", (x - 0.095, -0.012, 0.3 + j * 0.3), (x + 0.095, 0.132, 0.56 + j * 0.3), M["leaf"])


def spillway_wall(coll, f, full=True):
    """Lamp Wall, full height (Levee): palisade logs or plated concrete, with a lantern on the front edge."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        box(coll, "Core", (0.004, 0.1, 0), (0.996, 0.9, 0.93 if full else 0.4), M["wood"])
        for j, y in enumerate((0.1, 0.9)):
            for k in range(5):
                r = 0.092 + 0.006 * (k % 2)
                turned(coll, f"Pale{j}{k}", (0.1 + k * 0.2, y), [(0, 0.098), (0.92 if full else 0.45 + 0.04 * (k % 3), r)], M["woodlight"] if (k + j) % 2 else M["wood"], 8, math.pi / 8)
        if not full:
            return
        for j, y in enumerate((-0.012, 0.985)):
            timber(coll, f"Belt{j}", (0.0, y, 0.6), (1.0, y + 0.027, 0.7), M["wood"], 0, 1, j, 0.012)
            for k, x in enumerate((0.2, 0.8)):
                for i in range(2):
                    timber(coll, f"Tie{j}{k}{i}", (x - 0.055 + i * 0.056, y - 0.01, 0.58), (x - 0.001 + i * 0.056, y + 0.037, 0.72), M["thatch"], 2, 1, i, 0.008)
        for k in range(5):
            timber(coll, f"Walk{k}", (0.0, k * 0.2, 0.92), (1.0, (k + 1) * 0.2, 1.0 - 0.004 * (k % 2)), M["woodlight"], 0, 1, k, 0.012)
        rock(coll, "Rock0", (0.18, 0.02, 0), (0.12, 0.07, 0.16), M["plaster"], 440)
        rock(coll, "Rock1", (0.86, 0.02, 0), (0.09, 0.06, 0.11), M["plaster"], 441)
        post(coll, "LampPost", (0.5, 0.17), 0.05, 0.98, 1.24, M["wood"], 7)
    else:
        timber(coll, "Core", (0.0, 0.07, 0), (1.0, 0.93, 0.93 if full else 0.4), M["plaster"], 0, 1, 0, 0.012)
        if not full:
            return
        for j, (y, s) in enumerate(((0.07, -1), (0.93, 1))):
            for k, x in enumerate((0.0, 0.42, 0.84)):  # sloped buttresses
                a, b = sorted((y - s * 0.01, y + s * 0.07))
                timber(coll, f"Buttress{j}{k}", (x + 0.002, a, 0), (x + 0.158, b, 0.86), M["metal"], 2, 1, k, 0.016)
            a, b = sorted((y - s * 0.01, y + s * 0.045))
            for k, x in enumerate((0.16, 0.58)):
                timber(coll, f"Plate{j}{k}", (x + 0.03, a, 0.5), (x + 0.23, b, 0.66), M["paint"], 0, 1, k, 0.012)
                for i in range(2):
                    ball(coll, f"Bolt{j}{k}{i}", (x + 0.06 + i * 0.14, y + s * 0.045, 0.58), (0.016, 0.012, 0.016), M["metal"])
        timber(coll, "Walk", (0.0, 0.0, 0.9), (1.0, 1.0, 1.0), M["metal"], 0, 1, 0, 0.018)
        turned(coll, "LampBase", (0.5, 0.17), [(0.99, 0.1), (1.03, 0.09), (1.05, 0.055)], M["metal"], 8)
        turned(coll, "LampPost", (0.5, 0.17), [(1.04, 0.042), (1.25, 0.04)], M["paint"], 8)
    lantern(coll, "Lamp", 0.5, 0.17, 1.235, M, ft)


def log_courses(coll, M, zs, r, y0, y1, x0=0.0, x1=1.0):
    for k, z in enumerate(zs):
        for j, y in enumerate((y0, y1)):
            pole(coll, f"Log{k}_{j}", (x0, y, z), (x1, y, z), r - 0.004 * ((k + j) % 2), M["woodlight"] if (k + j) % 2 else M["wood"], 8)


def dam_wall(coll, f, full=True):
    """Full-height wall (1.0 like the stock Levee): log courses between stakes, or concrete with bands and a painted sluice wheel."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        box(coll, "Core", (0.004, 0.08, 0), (0.996, 0.92, 0.92 if full else 0.42), M["wood"])
        log_courses(coll, M, [0.115 + 0.2 * k for k in range(4 if full else 2)], 0.104, 0.105, 0.895)
        if not full:
            return
        for k in range(5):
            timber(coll, f"Walk{k}", (k * 0.2, 0.0, 0.9), ((k + 1) * 0.2, 1.0, 1.0 - 0.004 * (k % 2)), M["woodlight"], 1, 1, k, 0.012)
        for j, y in enumerate((0.005, 0.995)):
            for k, x in enumerate((0.16, 0.84)):
                post(coll, f"Stake{j}{k}", (x, y), 0.045, 0.0, 0.9, M["wood"], 7)
                turned(coll, f"Rope{j}{k}", (x, y), [(0.6, 0.05), (0.63, 0.064), (0.66, 0.05)], M["thatch"], 7)
                turned(coll, f"RopeB{j}{k}", (x, y), [(0.655, 0.05), (0.685, 0.064), (0.715, 0.05)], M["thatch"], 7)
        blob(coll, "Moss", (0.52, 0.0, 0.03), (0.17, 0.06, 0.13), M["leaf"], 390)
        rock(coll, "Rock", (0.36, 0.01, 0), (0.09, 0.06, 0.12), M["plaster"], 391)
    else:
        timber(coll, "Core", (0.0, 0.05, 0), (1.0, 0.95, 0.92 if full else 0.42), M["plaster"], 0, 1, 0, 0.012)
        if not full:
            return
        timber(coll, "Walk", (0.0, 0.0, 0.9), (1.0, 1.0, 1.0), M["metal"], 0, 1, 0, 0.018)
        for j, (y, s) in enumerate(((0.05, -1), (0.95, 1))):
            a, b = sorted((y - s * 0.01, y + s * 0.05))
            timber(coll, f"Foot{j}", (0.0, a, 0), (1.0, b, 0.12), M["metal"], 0, 1, 0, 0.014)
            for k, x in enumerate((0.0, 0.87)):
                timber(coll, f"Pier{j}{k}", (x + 0.002, a - 0.004, 0.11), (x + 0.128, b + 0.004, 0.91), M["metal"], 2, 1, k, 0.014)
            slab(coll, f"Gate{j}", [(0.24, 0.12), (0.76, 0.12), (0.76, 0.58), (0.66, 0.7), (0.34, 0.7), (0.24, 0.58)], *sorted((y - s * 0.01, y + s * 0.028)), M["paint"])
            slab(coll, f"Hub{j}", ngon(0.5, 0.4, 0.045, 8), *sorted((y, y + s * 0.07)), M["metal"])
            rim = ngon(0.5, 0.4, 0.15, 10)
            for k in range(10):
                (ax, az), (bx, bz) = rim[k], rim[(k + 1) % 10]
                strut(coll, f"Rim{j}{k}", (ax, y + s * 0.05, az), (bx, y + s * 0.05, bz), 0.03, 0.032 + 0.003 * (k % 2), M["metal"])
            for k in range(2):
                t = math.pi / 5 + k * math.pi / 2
                strut(coll, f"Spoke{j}{k}", (0.5 - 0.14 * math.cos(t), y + s * 0.05, 0.4 - 0.14 * math.sin(t)), (0.5 + 0.14 * math.cos(t), y + s * 0.05, 0.4 + 0.14 * math.sin(t)), 0.026, 0.02 + 0.004 * k, M["metal"])


def beaver_face(coll, c, s, M, ft):
    """Beaver face in relief on the front (y towards the viewer is smaller). c = (x, y, z) of the middle, s = half width."""
    x, y, z = c
    a, b = (M["cap"], M["wood"]) if ft else (M["metal"], M["paint"])
    P = lambda pts: [(x + p * s, z + q * s) for p, q in pts]
    slab(coll, "Face", P(ngon(0, 0, 1.0, 10, math.pi / 10) if ft else [(-0.6, -0.95), (0.6, -0.95), (0.95, -0.4), (0.95, 0.5), (0.6, 0.9), (-0.6, 0.9), (-0.95, 0.5), (-0.95, -0.4)]), y - 0.035, y + 0.03, a)
    for k, t in enumerate((-1, 1)):
        slab(coll, f"Ear{k}", P(ngon(t * 0.78, 0.85, 0.3, 6)), y - 0.028, y + 0.03, a)
        slab(coll, f"Eye{k}", P(ngon(t * 0.42, 0.28, 0.14, 6)), y - 0.052, y, b)
        slab(coll, f"Tooth{k}", P([(t * 0.13 - 0.11, -0.95), (t * 0.13 + 0.11, -0.95), (t * 0.13 + 0.11, -0.45), (t * 0.13 - 0.11, -0.45)]), y - 0.046, y, M["plaster"])
    slab(coll, "Muzzle", P([(-0.66, -0.3), (-0.5, -0.52), (0.5, -0.52), (0.66, -0.3), (0.5, 0.02), (-0.5, 0.02)]), y - 0.056, y, M["woodlight"])
    slab(coll, "Nose", P([(-0.2, 0.08), (-0.12, -0.12), (0.12, -0.12), (0.2, 0.08), (0.0, 0.14)][::-1]), y - 0.068, y, b)


def carved_dam(coll, f, full=True):
    """Working dam (0.65 high like the stock Dam) with a beaver face on the front."""
    M = mats(f)
    ft = f == "Folktails"
    h = 0.65
    if ft:
        box(coll, "Core", (0.004, 0.08, 0), (0.996, 0.92, h - 0.02 if full else 0.3), M["wood"])
        log_courses(coll, M, [0.11 + 0.195 * k for k in range(3 if full else 1)], 0.1, 0.08, 0.92)
        if not full:
            return
        for k in range(5):
            timber(coll, f"Cap{k}", (k * 0.2, 0.0, h - 0.03), ((k + 1) * 0.2, 1.0, h + 0.05 - 0.004 * (k % 2)), M["wood"], 1, 1, k, 0.012)
        beaver_face(coll, (0.5, -0.012, 0.33), 0.22, M, ft)
        blob(coll, "Moss", (0.13, 0.0, 0.03), (0.12, 0.06, 0.12), M["leaf"], 380)
        rock(coll, "Rock", (0.88, 0.01, 0), (0.09, 0.06, 0.12), M["plaster"], 381)
    else:
        timber(coll, "Core", (0.0, 0.05, 0), (1.0, 0.95, h - 0.01 if full else 0.3), M["plaster"], 0, 1, 0, 0.012)
        if not full:
            return
        timber(coll, "Cap", (0.0, 0.0, h - 0.04), (1.0, 1.0, h + 0.05), M["metal"], 0, 1, 0, 0.018)
        for j, (y, s) in enumerate(((0.05, -1), (0.95, 1))):
            a, b = sorted((y - s * 0.01, y + s * 0.045))
            timber(coll, f"Rib{j}", (0.0, a, 0), (1.0, b, 0.1), M["metal"], 0, 1, 0, 0.014)
            for k, x in enumerate((0.0, 0.88)):
                timber(coll, f"Pier{j}{k}", (x + 0.002, a - 0.004, 0.09), (x + 0.118, b + 0.004, h - 0.03), M["paint"], 2, 1, k, 0.014)
                for i, z in enumerate((0.2, 0.5)):
                    ball(coll, f"Rivet{j}{k}{i}", (x + 0.06, y + s * 0.05, z), (0.018, 0.012, 0.018), M["metal"])
        beaver_face(coll, (0.5, 0.03, 0.34), 0.2, M, ft)
        for k, x in enumerate((0.3, 0.7)):
            timber(coll, f"BackRib{k}", (x - 0.04, 0.94, 0.09), (x + 0.04, 0.985, h - 0.03), M["metal"], 2, 1, k, 0.012)


def dam_planter(coll, f, full=True):
    """Dam (0.65) with a flower bed on top: stone courses under a timber trough, or a ribbed metal tank with clipped hedges."""
    M = mats(f)
    ft = f == "Folktails"
    h = 0.65
    if ft:
        box(coll, "Core", (0.004, 0.08, 0), (0.996, 0.92, h if full else 0.22), M["plaster"])
        for j, y in enumerate((0.03, 0.87)):  # two staggered courses front and back
            for r, cuts in enumerate(((0.0, 0.36, 0.7, 1.0), (0.0, 0.2, 0.55, 1.0))[:2 if full else 1]):
                for k, (a, b) in enumerate(zip(cuts, cuts[1:])):
                    d = 0.008 * ((k + r) % 2)
                    timber(coll, f"Stone{j}{r}{k}", (a + 0.002, y - d, r * 0.205), (b - 0.002, y + 0.1 + d, r * 0.205 + 0.202), M["plaster"], 0, 1, k, 0.02)
        if not full:
            return
        for j, y in enumerate((-0.005, 0.925)):
            pole(coll, f"Lip{j}", (0.0, y + 0.04, 0.7), (1.0, y + 0.04, 0.7), 0.066, M["wood"], 8)
            timber(coll, f"Side{j}", (0.0, y + 0.01, 0.41), (1.0, y + 0.07, 0.66), M["woodlight"], 0, 2, j, 0.012)
            for k, x in enumerate((0.1, 0.9)):
                timber(coll, f"Cleat{j}{k}", (x - 0.04, y - 0.018, 0.38), (x + 0.04, y + 0.098, 0.74), M["wood"], 2, 1, k, 0.014)
        box(coll, "Soil", (0.004, 0.07, h - 0.02), (0.996, 0.93, h + 0.05), M["dirt"])
        for k, (x, y) in enumerate(((0.2, 0.34), (0.53, 0.3), (0.82, 0.42), (0.3, 0.7), (0.68, 0.72))):
            blob(coll, f"Bush{k}", (x, y, h + 0.05), (0.17, 0.17, 0.17), M["leaf"], 420 + k)
            for i in range(3):
                t = 2.1 * i + k
                ball(coll, f"Bloom{k}{i}", (x + 0.1 * math.cos(t), y + 0.1 * math.sin(t), h + 0.17), (0.026, 0.026, 0.026), M["cap"] if (i + k) % 3 == 0 else M["plaster"])
    else:
        timber(coll, "Core", (0.003, 0.05, 0), (0.997, 0.95, h if full else 0.3), M["metal"], 0, 1, 0, 0.012)
        if not full:
            return
        for j, (y, s) in enumerate(((0.05, -1), (0.95, 1))):
            a, b = sorted((y - s * 0.03, y + s * 0.05))
            timber(coll, f"Lip{j}", (0.0, a, h - 0.05), (1.0, b, h + 0.12), M["paint"], 0, 1, j, 0.016)
            timber(coll, f"Foot{j}", (0.0, a, 0), (1.0, b, 0.09), M["metal"], 0, 1, j, 0.014)
            for k in range(4):
                x = 0.05 + k * 0.3
                timber(coll, f"Rib{j}{k}", (x - 0.035, *sorted((y - s * 0.01, y + s * 0.04))[:1], 0.08), (x + 0.035, sorted((y - s * 0.01, y + s * 0.04))[1], h - 0.04), M["metal"], 2, 1, k, 0.012)
            for k in range(3):
                timber(coll, f"Panel{j}{k}", (0.1 + k * 0.3, sorted((y - s * 0.01, y + s * 0.015))[0], 0.14), (0.3 + k * 0.3, sorted((y - s * 0.01, y + s * 0.015))[1], 0.54), M["woodlight"], 2, 2, k, 0.01)
        box(coll, "Soil", (0.004, 0.07, h - 0.02), (0.996, 0.93, h + 0.07), M["dirt"])
        for k in range(6):
            x, y = (0.2, 0.5, 0.8)[k % 3], (0.32, 0.68)[k // 3]
            leaf_cube(coll, f"Hedge{k}", (x - 0.115, y - 0.13, h + 0.07), (x + 0.115, y + 0.13, h + 0.24 + 0.04 * (k in (0, 2, 4))), M["leaf"])


# ---------- 0.39.0: the last forty redrawn
def _cards(bm, spots, size, rnd):
    """Loose leaves on a leaf mass: small two-sided triangles that stick out and droop. Added after the body is closed."""
    for p, n in spots:
        n = n.normalized()
        s = n.cross(Vector((0, 0, 1)))
        s = s.normalized() if s.length > 0.2 else Vector((1, 0, 0))
        s = (s + n.cross(s) * rnd.uniform(-0.5, 0.5)).normalized()
        k = size * rnd.uniform(0.8, 1.25)
        a, b, t = p - s * k * 0.6 - n * 0.012, p + s * k * 0.6 - n * 0.012, p + n * k * 0.62 - Vector((0, 0, k * 0.5))
        bm.faces.new([bm.verts.new(v) for v in (a, b, t)])
        bm.faces.new([bm.verts.new(v) for v in (a, t, b)])


def tuft(coll, name, c, rad, mat, seed, cards=None, low=-0.55, size=None):
    """Round leafy bush: a lumpy ball with loose leaves over it (Folktails plants)."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    for v in bm.verts:
        j = 1 + rnd.uniform(-0.09, 0.09)
        v.co = Vector((c[0] + v.co.x * rad[0] * j, c[1] + v.co.y * rad[1] * j, c[2] + max(v.co.z, low) * rad[2] * j))
    m = max(rad)
    n = int(12 + 22 * m) if cards is None else cards
    spots = []
    for i in range(n):
        z = 0.95 - 1.35 * (i + 0.5) / n
        a = i * 2.39996 + rnd.uniform(-0.3, 0.3)
        s = math.sqrt(1 - z * z)
        d = Vector((s * math.cos(a), s * math.sin(a), z))
        spots.append((Vector((c[0] + d.x * rad[0] * 0.95, c[1] + d.y * rad[1] * 0.95, c[2] + d.z * rad[2] * 0.95)),
                      Vector((d.x / rad[0], d.y / rad[1], d.z / rad[2]))))
    _cards(bm, spots, size or 0.05 + 0.13 * m, rnd)
    return add_obj(coll, name, bm, mat, scale=1.0)


def clip(coll, name, mn, mx, mat, seed=0, jit=0.01, bevel=0.035, step=0.24, taper=0.04, cards=0):
    """Clipped hedge block: straight sides, soft edges, a faintly uneven cut (Iron Teeth plants)."""
    rnd = random.Random(seed)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    d = [mx[i] - mn[i] for i in range(3)]
    mid = [(mx[i] + mn[i]) / 2 for i in range(3)]
    for v in bm.verts:
        v.co = Vector([mid[i] + v.co[i] * d[i] for i in range(3)])
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=min(bevel, 0.25 * min(d)), segments=1, affect="EDGES", profile=0.5)
    for ax in range(3):
        n = max(1, round(d[ax] / step))
        for k in range(1, n):
            co, no = [0.0] * 3, [0.0] * 3
            co[ax], no[ax] = mn[ax] + d[ax] * k / n, 1.0
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=co, plane_no=no)
    for v in bm.verts:
        t = (v.co.z - mn[2]) / d[2]
        for i in range(2):
            v.co[i] = mid[i] + (v.co[i] - mid[i]) * (1 - taper * t)
        v.co += Vector([rnd.uniform(-jit, jit) if mn[i] + 0.002 < v.co[i] < mx[i] - 0.002 else -abs(rnd.uniform(0, jit)) * (1 if v.co[i] > mid[i] else -1) for i in range(3)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    if cards:
        bm.normal_update()
        fs = [f for f in bm.faces if f.normal.z > -0.3]
        _cards(bm, [(f.calc_center_median(), f.normal.copy()) for f in rnd.sample(fs, min(cards, len(fs)))], 0.1, rnd)
    return add_obj(coll, name, bm, mat, scale=1.0)


def trunk(coll, name, path, mat, segs=10, lobes=5, amp=0.1, seed=0, flare=0.0):
    """Living tree trunk or limb along path [(x, y, z, r)], with bark ridges. `flare` spreads the foot between the ridges into roots."""
    rnd = random.Random(seed)
    P = [Vector(p[:3]) for p in path]
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    rings, dist = [], [0.0]
    ph = [rnd.uniform(-0.05, 0.05) for _ in range(segs)]
    for i, p in enumerate(P):
        t = ((P[i] - P[i - 1]).normalized() if i else Vector()) + ((P[i + 1] - P[i]).normalized() if i < len(P) - 1 else Vector())
        t.normalize()
        if abs(t.z) > 0.75:
            a, b = Vector((1, 0, 0)), Vector((0, 1, 0))
            if i in (0,):  # flat foot
                t = Vector((0, 0, 1))
            a = (a - t * a.dot(t)).normalized()
            b = t.cross(a)
        else:
            b = (Vector((0, 0, 1)) - t * t.z).normalized()
            a = b.cross(t)
        k = 1 - i / max(1, len(P) - 1)
        ring = []
        for j in range(segs):
            w = math.tau * j / segs
            r = path[i][3] * (1 + ph[j] + amp * math.cos(lobes * w) + (flare * max(0.0, math.cos(lobes * w)) if i == 0 else 0))
            ring.append(bm.verts.new(p + (a * math.cos(w) + b * math.sin(w)) * r))
        rings.append(ring)
        if i:
            dist.append(dist[-1] + (P[i] - P[i - 1]).length)
    nu = 2 * max(1, round(math.tau * max(p[3] for p in path) / 2.4))
    pp = lambda x: abs((x + 1) % 2 - 1)
    f = lambda j, i: (0.69 + 0.28 * pp(nu * j / segs), 0.04 + 0.4 * pp(dist[i] / 1.68))
    for i in range(len(P) - 1):
        for j in range(segs):
            fc = bm.faces.new((rings[i][j], rings[i][(j + 1) % segs], rings[i + 1][(j + 1) % segs], rings[i + 1][j]))
            for l, (dj, di) in zip(fc.loops, ((0, 0), (1, 0), (1, 1), (0, 1))):
                l[uv].uv = f(j + dj, i + di)
    for ring in (rings[0], rings[-1]):
        fc = bm.faces.new(ring)
        for j, l in enumerate(fc.loops):
            l[uv].uv = (0.8 + 0.05 * math.cos(math.tau * j / segs), 0.2 + 0.05 * math.sin(math.tau * j / segs))
    bmesh.ops.triangulate(bm, faces=[fc for fc in bm.faces if len(fc.verts) == 4])
    return _emit_keep(coll, name, bm, mat)


def flower(coll, name, p, n, r, mat, eye=None):
    """Five-petal flower on point p, looking along n."""
    n = Vector(n).normalized()
    s = n.cross(Vector((0, 0, 1)))
    s = s.normalized() if s.length > 0.1 else Vector((1, 0, 0))
    u = s.cross(n)
    p = Vector(p)
    bm = bmesh.new()
    top, bot = bm.verts.new(p + n * r * 0.12), bm.verts.new(p - n * r * 0.55)
    rim = []
    for k in range(10):
        a = math.tau * k / 10
        q = r if k % 2 == 0 else r * 0.62
        rim.append(bm.verts.new(p + (s * math.cos(a) + u * math.sin(a)) * q + n * r * (0.3 if k % 2 == 0 else 0.1)))
    for k in range(10):
        bm.faces.new((top, rim[k], rim[(k + 1) % 10]))
        bm.faces.new((bot, rim[(k + 1) % 10], rim[k]))
    add_obj(coll, name, bm, mat)
    if eye:
        q = p + n * r * 0.24
        ball(coll, name + "Eye", tuple(q), (r * 0.32,) * 3, eye, 1)


def dotted(coll, name, c, rad, n, r, mats_, seed, eye=None, zlo=0.1, front=False):
    """n flowers spread over the upper half of a bush."""
    rnd = random.Random(seed)
    for i in range(n):
        z = zlo + (0.95 - zlo) * (i + 0.5) / n
        a = i * 2.39996 + rnd.uniform(-0.25, 0.25) + seed
        if front:
            a = -math.pi / 2 + rnd.uniform(-1.4, 1.4)
        s = math.sqrt(1 - z * z)
        d = (s * math.cos(a), s * math.sin(a), z)
        flower(coll, f"{name}{i}", [c[k] + d[k] * rad[k] * 1.03 for k in range(3)], [d[k] / rad[k] for k in range(3)], r * rnd.uniform(0.85, 1.1), mats_[i % len(mats_)], eye)


def half_barrel(coll, c, r, h, M, hoops=True, name="Tub"):
    turned(coll, name, c, [(0, r * 0.76), (h * 0.5, r * 0.95), (h, r), (h, r * 0.86), (h - 0.05, r * 0.84), (h - 0.05, 0)], M["woodlight"], 12)
    if hoops:
        for k, z in enumerate((h * 0.18, h * 0.66)):
            q = r * (0.76 + 0.24 * min(1, z / h * 1.35))
            turned(coll, f"{name}Hoop{k}", c, [(z, q - 0.01), (z + 0.005, q + 0.018), (z + 0.04, q + 0.02), (z + 0.045, q - 0.01)], M["metal"], 12)
    turned(coll, f"{name}Soil", c, [(h - 0.06, r * 0.88), (h - 0.02, r * 0.84), (h + 0.015, 0)], M["dirt"], 12)


def steel_tub(coll, x0, y0, x1, y1, h, M, name="Tub"):
    """Iron Teeth plant tub: painted plates in a riveted metal frame."""
    timber(coll, f"{name}Body", (x0 + 0.03, y0 + 0.03, 0.03), (x1 - 0.03, y1 - 0.03, h - 0.03), M["paint"], 0, 1, 0, 0.012)
    for k, (z0, z1) in enumerate(((0, 0.06), (h - 0.07, h))):
        for j, (a, b) in enumerate((((x0, y0), (x1, y0 + 0.06)), ((x0, y1 - 0.06), (x1, y1)))):
            timber(coll, f"{name}Rail{k}{j}", (*a, z0), (*b, z1), M["metal"], 0, 1, j, 0.012)
        for j, (a, b) in enumerate((((x0 + 0.003, y0 + 0.055), (x0 + 0.06, y1 - 0.055)), ((x1 - 0.06, y0 + 0.055), (x1 - 0.003, y1 - 0.055)))):
            timber(coll, f"{name}Side{k}{j}", (*a, z0 + 0.002), (*b, z1 - 0.002), M["metal"], 1, 1, j, 0.012)
    n = max(1, round((x1 - x0) / 0.4))
    for j, (y, s) in enumerate(((y0, 1), (y1, -1))):
        for k in range(n + 1):
            x = x0 + 0.03 + (x1 - x0 - 0.06) * k / n
            timber(coll, f"{name}Rib{j}{k}", (x - 0.025, min(y + s * 0.012, y + s * 0.05), 0.05), (x + 0.025, max(y + s * 0.012, y + s * 0.05), h - 0.06), M["metal"], 2, 1, k, 0.008)
    box(coll, f"{name}Soil", (x0 + 0.055, y0 + 0.055, h - 0.05), (x1 - 0.055, y1 - 0.055, h - 0.015), M["dirt"])


def plank_tub(coll, x0, y0, x1, y1, h, M, rows=1, name="Tub", posts=True):
    """Folktails planter: boards between corner posts."""
    d = (h - 0.015) / rows
    for r in range(rows):
        z0, z1 = 0.015 + r * d, 0.015 + (r + 1) * d - 0.006
        for j, y in enumerate((y0 + 0.012, y1 - 0.062)):
            timber(coll, f"{name}Long{j}{r}", (x0 + 0.02, y, z0), (x1 - 0.02, y + 0.05, z1), M["woodlight"], 0, 2 if d > 0.13 else 1, r + j, 0.012)
        for j, x in enumerate((x0 + 0.012, x1 - 0.062)):
            timber(coll, f"{name}Short{j}{r}", (x, y0 + 0.06, z0), (x + 0.05, y1 - 0.06, z1), M["woodlight"], 1, 2 if d > 0.13 else 1, r + j, 0.012)
    if posts:
        for k, (x, y) in enumerate(((x0, y0), (x1, y0), (x0, y1), (x1, y1))):
            sx, sy = (1 if x == x0 else -1), (1 if y == y0 else -1)
            a, b = sorted((x, x + sx * 0.085)), sorted((y, y + sy * 0.085))
            timber(coll, f"{name}Post{k}", (a[0], b[0], 0), (a[1], b[1], h + 0.05), M["wood"], 2, 1, k, 0.016)
    box(coll, f"{name}Soil", (x0 + 0.055, y0 + 0.055, h - 0.06), (x1 - 0.055, y1 - 0.055, h - 0.03), M["dirt"])


def garden_bed(coll, cx, cy, r, M, ft, seed=0, stones=None, gap=()):
    """Ground round a tree: a low earth mound inside a ring of field stones, or a square bed with a metal kerb."""
    if ft:
        turned(coll, "Bed", (cx, cy), [(0, r * 0.97), (0.035, r * 0.92), (0.075, r * 0.5), (0.085, 0)], M["dirt"], 14)
        n = stones or round(r * 11)
        rnd = random.Random(seed)
        for k in range(n):
            if k in gap:
                continue
            a = math.tau * k / n + rnd.uniform(-0.06, 0.06)
            s = rnd.uniform(0.85, 1.15)
            rock(coll, f"Kerb{k}", (cx + (r - 0.08) * math.cos(a), cy + (r - 0.08) * math.sin(a), 0), (0.085 * s, 0.115 * s, 0.12 * s), M["plaster"], seed + k, a)
    else:
        box(coll, "Bed", (cx - r + 0.03, cy - r + 0.03, 0.006), (cx + r - 0.03, cy + r - 0.03, 0.055), M["dirt"])
        for j, s in enumerate((-1, 1)):
            a, b = sorted((s * r, s * (r - 0.075)))
            timber(coll, f"KerbA{j}", (cx - r, cy + a, 0), (cx + r, cy + b, 0.13), M["metal"], 0, 1, j, 0.018)
            timber(coll, f"KerbB{j}", (cx + a, cy - r + 0.07, 0), (cx + b, cy + r - 0.07, 0.127), M["metal"], 1, 1, j, 0.018)
        for k, (p, q) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            x, y = cx + p * (r - 0.062), cy + q * (r - 0.062)
            timber(coll, f"KerbPost{k}", (x - 0.05, y - 0.05, 0.012), (x + 0.05, y + 0.05, 0.19), M["paint"], 2, 1, k, 0.016)


def tree_plate(coll, x, y, M):
    """Little name plate on two pegs, front edge of an Iron Teeth tree bed."""
    for k, s in enumerate((-1, 1)):
        timber(coll, f"PlatePeg{k}", (x + s * 0.12 - 0.02, y, 0), (x + s * 0.12 + 0.02, y + 0.035, 0.3), M["metal"], 2, 1, k, 0.008)
    timber(coll, "Plate", (x - 0.2, y - 0.02, 0.18), (x + 0.2, y + 0.015, 0.38), M["woodlight"], 0, 1, 0, 0.014)


def hoop_band(coll, name, c, r, z, M, h=0.07, segs=12):
    turned(coll, name, c, [(z, r - 0.03), (z + 0.004, r), (z + h - 0.004, r), (z + h, r - 0.03)], M["metal"], segs)


def window_planter(coll, f, full=True):
    """Flower box for house tops: a plank trough on two bearers with flowers over the edge, or a metal trough on brackets."""
    M = mats(f)
    if f == "Folktails":
        for k, x in enumerate((0.24, 0.76)):
            timber(coll, f"Bearer{k}", (x - 0.05, 0.27, 0), (x + 0.05, 0.73, 0.06), M["wood"], 1, 1, k)
        for j, y in enumerate((0.3, 0.65)):
            timber(coll, f"Long{j}", (0.09, y, 0.055), (0.91, y + 0.05, 0.27), M["woodlight"], 0, 2, j, 0.014)
        for j, x in enumerate((0.1, 0.85)):
            timber(coll, f"Short{j}", (x, 0.345, 0.057), (x + 0.05, 0.655, 0.265), M["woodlight"], 1, 2, j, 0.012)
        if not full:
            return
        for k, x in enumerate((0.12, 0.5, 0.88)):
            for j, y in enumerate((0.278, 0.693)):
                timber(coll, f"Batten{k}{j}", (x - 0.03, y, 0.03), (x + 0.03, y + 0.03, 0.305), M["wood"], 2, 1, k + j, 0.01)
        box(coll, "Soil", (0.14, 0.34, 0.12), (0.86, 0.66, 0.235), M["dirt"])
        for k, x in enumerate((0.26, 0.5, 0.74)):
            c, r = (x, 0.5 + 0.02 * (k % 2), 0.31), (0.135, 0.135, 0.15 + 0.03 * (k == 1))
            tuft(coll, f"Bush{k}", c, r, M["leaf"], 360 + k)
            dotted(coll, f"Bloom{k}", c, r, 5, 0.045, [M["cap"], M["plaster"]], 2 * k + 1, None)
        for k, x in enumerate((0.32, 0.68)):
            tuft(coll, f"Trail{k}", (x, 0.3, 0.24), (0.1, 0.055, 0.09), M["leaf"], 366 + k, 8, -0.9)
    else:
        for k, x in enumerate((0.22, 0.78)):
            timber(coll, f"Foot{k}", (x - 0.045, 0.285, 0), (x + 0.045, 0.715, 0.07), M["metal"], 1, 1, k)
        timber(coll, "Trough", (0.12, 0.32, 0.06), (0.88, 0.68, 0.24), M["metal"], 0, 1, 0, 0.03)
        if not full:
            return
        for k, x in enumerate((0.22, 0.5, 0.78)):
            for j, y in enumerate((0.3, 0.672)):
                timber(coll, f"Strap{k}{j}", (x - 0.028, y, 0.05), (x + 0.028, y + 0.03, 0.235), M["metal"], 2, 1, k, 0.008)
        for j, y in enumerate((0.285, 0.655)):
            timber(coll, f"RimA{j}", (0.085, y, 0.22), (0.915, y + 0.06, 0.29), M["paint"], 0, 1, j, 0.014)
        for j, x in enumerate((0.088, 0.852)):
            timber(coll, f"RimB{j}", (x, 0.34, 0.223), (x + 0.06, 0.66, 0.287), M["paint"], 1, 1, j, 0.012)
        box(coll, "Soil", (0.14, 0.34, 0.2), (0.86, 0.66, 0.255), M["dirt"])
        for k, x in enumerate((0.27, 0.5, 0.73)):
            clip(coll, f"Hedge{k}", (x - 0.1, 0.385, 0.25), (x + 0.1, 0.615, 0.43 + 0.1 * (k == 1)), M["leaf"], 370 + k, step=0.12)
            for j in range(2):
                box(coll, f"Bloom{k}{j}", (x - 0.055 + 0.07 * j, 0.368, 0.32 + 0.045 * j), (x - 0.02 + 0.07 * j, 0.388, 0.355 + 0.045 * j), M["plaster"])


def spiral_topiary(coll, f, full=True):
    """Hedge clipped into one rising spiral: round in a half barrel, or a square screw in a metal tub."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        half_barrel(coll, (0.5, 0.5), 0.25, 0.42, M)
    else:
        steel_tub(coll, 0.24, 0.24, 0.76, 0.76, 0.42, M)
    pole(coll, "Stem", (0.5, 0.5, 0.38), (0.5, 0.5, 1.6 if full else 0.85), 0.038, M["wood"], 7, 0.024)
    if not full:
        return
    if ft:
        n, turns, rnd = 40, 2.9, random.Random(1240)
        bm = bmesh.new()
        rings, spots = [], []
        for i in range(n + 1):
            t = i / n
            a = math.tau * turns * t
            R, r = 0.21 * (1 - t) + 0.02, 0.092 * (1 - t) ** 0.7 + 0.03
            out, c = Vector((math.cos(a), math.sin(a), 0)), Vector((0.5 + R * math.cos(a), 0.5 + R * math.sin(a), 0.53 + 1.03 * t))
            ring = []
            for j in range(6):
                w = math.tau * j / 6
                d = out * math.cos(w) + Vector((0, 0, 0.72)) * math.sin(w)
                ring.append(bm.verts.new(c + d * r * (1 + rnd.uniform(-0.1, 0.1))))
                if j in (0, 1, 5) and i % 2 == j % 2 and i < n - 3:
                    spots.append((c + d * r * 0.95, d))
            rings.append(ring)
        for i in range(n):
            for j in range(6):
                bm.faces.new((rings[i][j], rings[i + 1][j], rings[i + 1][(j + 1) % 6], rings[i][(j + 1) % 6]))
        bm.faces.new(rings[0]), bm.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        if bm.calc_volume(signed=True) < 0:
            bmesh.ops.reverse_faces(bm, faces=bm.faces)
        _cards(bm, spots, 0.055, rnd)
        add_obj(coll, "Spiral", bm, M["leaf"], scale=1.0)
        tuft(coll, "Moss", (0.5, 0.5, 0.42), (0.17, 0.17, 0.06), M["leaf"], 1255, 10)
        dotted(coll, "Bloom", (0.5, 0.5, 0.42), (0.19, 0.19, 0.07), 6, 0.032, [M["cap"], M["plaster"]], 5)
    else:
        for k in range(9):  # square plates, each turned an eighth further
            h = 0.235 - 0.02 * k
            o = clip(coll, f"Turn{k}", (0.5 - h, 0.5 - h, 0.47 + k * 0.122), (0.5 + h, 0.5 + h, 0.47 + k * 0.122 + 0.1), M["leaf"], 1240 + k, 0.006, 0.02, 0.3, 0.1)
            o.data.transform(Matrix.Translation(to_blender((0.5, 0.5, 0))) @ Matrix.Rotation(k * math.pi / 10, 4, "Z") @ Matrix.Translation(-to_blender((0.5, 0.5, 0))))


def boxwood_balls(coll, f, full=True):
    """Three clipped boxwoods of falling size in a low bed: balls, or cubes for Iron Teeth."""
    M = mats(f)
    if f == "Folktails":
        plank_tub(coll, 0.06, 0.18, 0.94, 0.82, 0.19, M)
        if not full:
            return
        for k, (x, y, r) in enumerate(((0.32, 0.52, 0.2), (0.62, 0.44, 0.135), (0.79, 0.6, 0.095))):
            tuft(coll, f"Ball{k}", (x, y, 0.15 + r), (r, r, r), M["leaf"], 1230 + k, 26 if k == 0 else 14, -0.9, 0.06)
        for k, (x, y) in enumerate(((0.5, 0.29), (0.42, 0.72), (0.63, 0.7))):
            tuft(coll, f"Low{k}", (x, y, 0.16), (0.07, 0.06, 0.06), M["leaf"], 1236 + k, 6)
            dotted(coll, f"Bloom{k}", (x, y, 0.16), (0.075, 0.065, 0.065), 3, 0.03, [M["cap"], M["plaster"]], k + 3)
    else:
        steel_tub(coll, 0.06, 0.18, 0.94, 0.82, 0.2, M)
        if not full:
            return
        for k, (x, y, r) in enumerate(((0.31, 0.5, 0.18), (0.62, 0.47, 0.115), (0.81, 0.53, 0.075))):
            clip(coll, f"Cube{k}", (x - r, y - r, 0.18), (x + r, y + r, 0.18 + 2.05 * r), M["leaf"], 1230 + k, 0.008, 0.03, 0.18)


def topiary(coll, f, full=True):
    """Tree clipped to a beaver: round on two leaf balls in a half barrel, or square with a metal lightning rod."""
    M = mats(f)
    leaf = M["leaf"]
    if f == "Folktails":
        half_barrel(coll, (0.5, 0.5), 0.29, 0.34, M)
        pole(coll, "Stem", (0.5, 0.5, 0.3), (0.5, 0.5, 1.3 if full else 1.05), 0.045, M["wood"], 7, 0.035)
        if not full:
            return
        tuft(coll, "BallLow", (0.5, 0.5, 0.62), (0.26, 0.26, 0.22), leaf, 21, 26, -0.9, 0.075)
        tuft(coll, "BallMid", (0.5, 0.5, 0.98), (0.2, 0.2, 0.17), leaf, 22, 20, -0.9, 0.07)
        tuft(coll, "Head", (0.5, 0.5, 1.34), (0.19, 0.18, 0.18), leaf, 23, 12, -0.9, 0.06)
        tuft(coll, "Snout", (0.5, 0.33, 1.29), (0.105, 0.085, 0.07), leaf, 24, 0, -0.95)
        for k, s in enumerate((-1, 1)):
            tuft(coll, f"Ear{k}", (0.5 + s * 0.14, 0.5, 1.51), (0.055, 0.04, 0.06), leaf, 25 + k, 0, -0.95)
            ball(coll, f"Eye{k}", (0.5 + s * 0.075, 0.335, 1.41), (0.026, 0.02, 0.028), M["wooddark"], 2)
            tuft(coll, f"Paw{k}", (0.5 + s * 0.13, 0.33, 0.93), (0.06, 0.06, 0.05), leaf, 27 + k, 0, -0.95)
        ball(coll, "Nose", (0.5, 0.245, 1.325), (0.04, 0.028, 0.028), M["wooddark"], 2)
        timber(coll, "Teeth", (0.455, 0.262, 1.16), (0.545, 0.3, 1.25), M["plaster"], 2, 2, 0, 0.01)
    else:
        steel_tub(coll, 0.21, 0.21, 0.79, 0.79, 0.34, M)
        pole(coll, "Stem", (0.5, 0.5, 0.3), (0.5, 0.5, 1.2), 0.04, M["wood"], 6)
        if not full:
            return
        clip(coll, "CubeLow", (0.26, 0.26, 0.42), (0.74, 0.74, 0.82), leaf, 21)
        clip(coll, "CubeMid", (0.33, 0.33, 0.88), (0.67, 0.67, 1.14), leaf, 22, step=0.18)
        clip(coll, "Head", (0.31, 0.34, 1.19), (0.69, 0.68, 1.52), leaf, 23, step=0.2)
        clip(coll, "Snout", (0.4, 0.235, 1.23), (0.6, 0.35, 1.355), leaf, 24, 0.004, 0.02, 0.12)
        for k, s in enumerate((-1, 1)):
            clip(coll, f"Ear{k}", (0.5 + s * 0.2 - 0.05, 0.46, 1.43), (0.5 + s * 0.2 + 0.05, 0.56, 1.57), leaf, 25 + k, 0.004, 0.02)
            timber(coll, f"Eye{k}", (0.5 + s * 0.1 - 0.026, 0.322, 1.4), (0.5 + s * 0.1 + 0.026, 0.348, 1.45), M["metal"], 2, 1, k, 0.006)
        timber(coll, "Nose", (0.455, 0.215, 1.31), (0.545, 0.245, 1.36), M["metal"], 0, 1, 0, 0.008)
        timber(coll, "Teeth", (0.45, 0.25, 1.13), (0.55, 0.285, 1.235), M["plaster"], 2, 2, 0, 0.008)
        turned(coll, "Rod", (0.5, 0.52), [(1.5, 0.06), (1.53, 0.055), (1.545, 0.018), (1.68, 0.014), (1.76, 0.0)], M["metal"], 6)


topiary_it = topiary


def hedge_row(coll, f, full=True):
    """Hedge that joins into a line: three leafy humps behind a low wattle, or a clipped wall with battlements."""
    M = mats(f)
    ft = f == "Folktails"
    box(coll, "Soil", (0.004, 0.2, 0), (0.996, 0.8, 0.1), M["dirt"])
    if ft:
        for j, y in enumerate((0.165, 0.835)):
            for k, x in enumerate((0.0, 0.33, 0.66)):
                pole(coll, f"Stake{j}{k}", (x + 0.165, y, 0), (x + 0.165, y, 0.23 + 0.02 * (k % 2)), 0.028, M["wood"], 6)
            for k, z in enumerate((0.05, 0.115, 0.18)):
                s = 0.012 * (1 if k % 2 else -1)
                sweep(coll, f"Withy{j}{k}", [(0.002, y, z)] + [(0.165 + 0.33 * i, y + s * 2.4 * (1 if i % 2 else -1), z) for i in range(3)] + [(0.998, y, z)], 0.026, M["woodlight"], 5)
        if not full:
            return
        clip(coll, "Body", (0.001, 0.2, 0.08), (0.999, 0.8, 0.42), M["leaf"], 1210, 0.02, 0.06, 0.2, 0.05, 26)
        for k, x in enumerate((0.18, 0.5, 0.82)):
            r = (0.17, 0.24, 0.19 + 0.02 * (k == 1))
            tuft(coll, f"Hump{k}", (x, 0.5, 0.42), r, M["leaf"], 1220 + k)
            dotted(coll, f"Bloom{k}", (x, 0.5, 0.42), r, 3, 0.034, [M["plaster"], M["cap"]], k + 1)
    else:
        for j, y in enumerate((0.16, 0.79)):
            timber(coll, f"Kerb{j}", (0.0, y, 0.02), (1.0, y + 0.05, 0.16), M["paint"], 0, 1, j, 0.012)
            for k, x in enumerate((0.25, 0.75)):
                timber(coll, f"Post{j}{k}", (x - 0.03, y - 0.015, 0), (x + 0.03, y + 0.065, 0.2), M["metal"], 2, 1, k, 0.012)
        if not full:
            return
        clip(coll, "Body", (0.001, 0.22, 0.08), (0.999, 0.78, 0.5), M["leaf"], 1210, 0.008, 0.03, 0.22, 0.0)
        for k, x in enumerate((0.25, 0.75)):
            clip(coll, f"Merlon{k}", (x - 0.14, 0.31, 0.485), (x + 0.14, 0.69, 0.7), M["leaf"], 1220 + k, 0.008, 0.03, 0.2)


def cloud_pine(coll, f, full=True):
    """Cloud-pruned pine: a crooked trunk with leaf clouds and stones, or a straight mast with paired square pads."""
    M = mats(f)
    ft = f == "Folktails"
    if ft:
        plank_tub(coll, 0.11, 0.11, 0.89, 0.89, 0.17, M)
        path = [(0.52, 0.5, 0.1, 0.1), (0.46, 0.52, 0.4, 0.075), (0.42, 0.52, 0.68, 0.068), (0.5, 0.49, 0.95, 0.06), (0.55, 0.48, 1.2, 0.052), (0.5, 0.5, 1.5, 0.035)]
        trunk(coll, "Trunk", path if full else path[:3], M["bark"], 8, 3, 0.12, 5, 0.3)
        if not full:
            return
        for k, (a, b, c) in enumerate((((0.42, 0.52, 0.62), (0.32, 0.5, 0.66), (0.25, 0.5, 0.7)), ((0.48, 0.49, 0.88), (0.62, 0.46, 0.9), (0.74, 0.44, 0.97)),
                                       ((0.54, 0.48, 1.1), (0.43, 0.56, 1.14), (0.33, 0.62, 1.22)))):
            trunk(coll, f"Branch{k}", [(*a, 0.04), (*b, 0.032), (*c, 0.02)], M["bark"], 6, 2, 0.05, k)
        for k, (x, y, z, r) in enumerate(((0.27, 0.5, 0.74, 0.2), (0.73, 0.44, 1.0, 0.2), (0.33, 0.62, 1.25, 0.18), (0.5, 0.5, 1.55, 0.24))):
            tuft(coll, f"Cloud{k}", (x, y, z), (r, r * 0.92, 0.095), M["leaf"], 1200 + k, 18, -0.45, 0.07)
        for k, (x, y, s) in enumerate(((0.7, 0.32, 0.1), (0.29, 0.7, 0.075), (0.8, 0.44, 0.06))):
            rock(coll, f"Stone{k}", (x, y, 0.12), (s, s * 0.85, s * 1.1), M["plaster"], 1210 + k)
        for k, (x, y) in enumerate(((0.3, 0.29), (0.68, 0.72))):
            tuft(coll, f"Moss{k}", (x, y, 0.13), (0.11, 0.1, 0.06), M["leaf"], 1215 + k, 8)
    else:
        steel_tub(coll, 0.11, 0.11, 0.89, 0.89, 0.2, M)
        pole(coll, "Trunk", (0.5, 0.5, 0.15), (0.5, 0.5, 1.5 if full else 0.7), 0.06, M["wood"], 8, 0.045 if full else 0.055)
        if not full:
            return
        for k, (z, ax) in enumerate(((0.72, 0), (1.1, 1))):
            a, b = [0.5, 0.5, z], [0.5, 0.5, z]
            a[ax], b[ax] = 0.22, 0.78
            pole(coll, f"Arm{k}", a, b, 0.026, M["wood"], 6)
            turned(coll, f"Collar{k}", (0.5, 0.5), [(z - 0.045, 0.05), (z - 0.04, 0.075), (z + 0.04, 0.075), (z + 0.045, 0.05)], M["metal"], 8)
            for j, s in enumerate((-1, 1)):
                p = [0.5, 0.5]
                p[ax] += s * 0.25
                clip(coll, f"Pad{k}{j}", (p[0] - 0.14, p[1] - 0.14, z + 0.015), (p[0] + 0.14, p[1] + 0.14, z + 0.13), M["leaf"], 1200 + 2 * k + j, 0.006, 0.025, 0.2)
        clip(coll, "PadTop", (0.29, 0.29, 1.47), (0.71, 0.71, 1.64), M["leaf"], 1205, 0.006, 0.03, 0.2)
        for k, (x, y) in enumerate(((0.27, 0.27), (0.73, 0.27), (0.27, 0.73), (0.73, 0.73))):
            clip(coll, f"Low{k}", (x - 0.07, y - 0.07, 0.17), (x + 0.07, y + 0.07, 0.29), M["leaf"], 1210 + k, 0.005, 0.02)


def shrub_drift(coll, f, full=True):
    """Garden bed to walk into: mixed bushes round a stepping-stone path, or a clipped grid with a plank walk."""
    M = mats(f)
    if f == "Folktails":
        garden_bed(coll, 1.0, 1.0, 0.97, M, True, 1260, 20, (14, 15))
        if not full:
            return
        for k, (x, y, r, h) in enumerate(((0.52, 1.42, 0.33, 0.44), (1.02, 1.58, 0.26, 0.34), (1.48, 1.38, 0.3, 0.42), (0.42, 0.88, 0.21, 0.27),
                                          (1.57, 0.82, 0.24, 0.32), (0.72, 1.06, 0.15, 0.2), (1.3, 1.1, 0.16, 0.22), (0.6, 0.5, 0.15, 0.17), (1.42, 0.46, 0.14, 0.16))):
            tuft(coll, f"Bush{k}", (x, y, 0.06 + h * 0.4), (r, r * 0.93, h * 0.62), M["leaf"], 1260 + k)
            if k in (1, 3, 4, 7, 8):
                dotted(coll, f"Bloom{k}_", (x, y, 0.06 + h * 0.4), (r, r * 0.93, h * 0.62), 6, 0.042, [M["cap"], M["plaster"]] if k % 2 else [M["plaster"]], k)
        for k, (x, y, r) in enumerate(((1.02, 0.2, 0.15), (0.93, 0.5, 0.16), (1.06, 0.8, 0.15), (0.98, 1.1, 0.16))):
            rock(coll, f"Step{k}", (x, y, 0.05), (r * 1.15, r * 0.95, 0.09), M["plaster"], 1280 + k, k * 0.7, 0.72)
    else:
        garden_bed(coll, 1.0, 1.0, 1.0, M, False)
        if not full:
            return
        for k in range(6):
            timber(coll, f"Walk{k}", (0.76, 0.1 + k * 0.17, 0.05), (1.24, 0.255 + k * 0.17, 0.1), M["woodlight"], 0, 1, k, 0.012)
        for k, (x, y, h) in enumerate(((0.4, 0.4, 0.34), (1.6, 0.4, 0.34), (0.4, 1.0, 0.24), (1.6, 1.0, 0.24), (0.4, 1.6, 0.42), (1.6, 1.6, 0.42), (1.0, 1.6, 0.52))):
            clip(coll, f"Bush{k}", (x - 0.21, y - 0.21, 0.05), (x + 0.21, y + 0.21, 0.05 + h), M["leaf"], 1260 + k, 0.008, 0.035, 0.22)
            if k == 6:
                clip(coll, "BushTop", (x - 0.13, y - 0.13, 0.55), (x + 0.13, y + 0.13, 0.72), M["leaf"], 1270, 0.006, 0.03, 0.2)
        for k, x in enumerate((0.7, 1.3)):
            pole(coll, f"Rail{k}", (x, 0.1, 0.17), (x, 1.12, 0.17), 0.016, M["paint"], 6)
            for j, y in enumerate((0.12, 0.61, 1.1)):
                timber(coll, f"RailPost{k}{j}", (x - 0.022, y - 0.022, 0.04), (x + 0.022, y + 0.022, 0.2), M["metal"], 2, 1, j, 0.008)


def flower_shrub(coll, f, full=True):
    """One big flowering bush: white daisies in a woven basket, or white square blooms on a clipped block in a metal tub."""
    M = mats(f)
    if f == "Folktails":
        turned(coll, "Basket", (0.5, 0.5), [(0, 0.27), (0.26, 0.335), (0.26, 0.29), (0.2, 0.28), (0.2, 0)], M["woodlight"], 12)
        for k, (z, r) in enumerate(((0.035, 0.285), (0.115, 0.306), (0.195, 0.326))):
            ring = [(0.5 + (r + 0.012 * (1 if i % 2 else -1)) * math.cos(math.tau * i / 12 + 0.26 * k), 0.5 + (r + 0.012 * (1 if i % 2 else -1)) * math.sin(math.tau * i / 12 + 0.26 * k), z) for i in range(13)]
            sweep(coll, f"Weave{k}", ring, 0.024, M["wood"], 5)
        ring = [(0.5 + 0.335 * math.cos(math.tau * i / 12), 0.5 + 0.335 * math.sin(math.tau * i / 12), 0.265) for i in range(13)]
        sweep(coll, "Rim", ring, 0.032, M["wood"], 6)
        if not full:
            return
        tuft(coll, "Mound", (0.5, 0.5, 0.38), (0.36, 0.36, 0.32), M["leaf"], 1250, 34, -0.5, 0.1)
        dotted(coll, "Bloom", (0.5, 0.5, 0.38), (0.37, 0.37, 0.33), 20, 0.056, [M["plaster"]], 2, M["cap"], 0.02)
    else:
        steel_tub(coll, 0.15, 0.15, 0.85, 0.85, 0.29, M)
        if not full:
            return
        clip(coll, "Low", (0.21, 0.21, 0.26), (0.79, 0.79, 0.52), M["leaf"], 1250, 0.008, 0.035, 0.2)
        clip(coll, "Top", (0.3, 0.3, 0.505), (0.7, 0.7, 0.7), M["leaf"], 1251, 0.008, 0.035, 0.2)
        k = 0
        for a in range(4):
            for u, z, d in ((-0.17, 0.36, 0.29), (0.02, 0.44, 0.288), (0.18, 0.35, 0.29), (-0.08, 0.6, 0.198), (0.09, 0.62, 0.197)):
                c, s = (0, -1, 0, 1)[a], (-1, 0, 1, 0)[a]
                x, y = 0.5 + c * d - s * u, 0.5 + s * d + c * u
                timber(coll, f"Bloom{k}", (x - 0.033, y - 0.033, z - 0.033), (x + 0.033, y + 0.033, z + 0.033), M["plaster"], 2, 1, k, 0.012)
                k += 1
        for x, y in ((0.41, 0.42), (0.6, 0.4), (0.5, 0.6)):
            timber(coll, f"Bloom{k}", (x - 0.035, y - 0.035, 0.67), (x + 0.035, y + 0.035, 0.725), M["plaster"], 0, 1, k, 0.012)
            k += 1


def planter(coll, f, full=True):
    """Deep planter with a mixed planting: board box with corner posts, or an eight-sided tub on legs with a name tag."""
    M = mats(f)
    if f == "Folktails":
        plank_tub(coll, 0.07, 0.07, 0.93, 0.93, 0.43, M, 2)
        if not full:
            return
        for k, (x, y, z, r, h, n) in enumerate(((0.37, 0.4, 0.5, 0.2, 0.18, 7), (0.63, 0.64, 0.6, 0.2, 0.32, 0), (0.67, 0.31, 0.44, 0.15, 0.13, 6), (0.3, 0.72, 0.45, 0.14, 0.14, 5))):
            tuft(coll, f"Bush{k}", (x, y, z), (r, r, h), M["leaf"], 1 + k)
            if n:
                dotted(coll, f"Bloom{k}", (x, y, z), (r, r, h), n, 0.042, [M["cap"]] if k == 0 else [M["plaster"]], k + 1, M["cap"] if k else None)
        for k, x in enumerate((0.3, 0.6)):
            tuft(coll, f"Trail{k}", (x, 0.1, 0.42), (0.1, 0.055, 0.09), M["leaf"], 9 + k, 8, -0.9)
    else:
        c, a0 = (0.5, 0.5), math.pi / 8
        for k, (p, q) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            x, y = 0.5 + p * 0.26, 0.5 + q * 0.26
            timber(coll, f"Leg{k}", (x - 0.05, y - 0.05, 0), (x + 0.05, y + 0.05, 0.16), M["metal"], 2, 1, k, 0.014)
        turned(coll, "Tub", c, [(0.11, 0.33), (0.14, 0.38), (0.5, 0.4), (0.5, 0.35), (0.45, 0.35), (0.45, 0)] if full else [(0.11, 0.33), (0.14, 0.38), (0.22, 0.38)], M["paint"], 8, a0)
        if not full:
            return
        for k, (z, r) in enumerate(((0.16, 0.4), (0.44, 0.42))):
            turned(coll, f"Band{k}", c, [(z, r - 0.03), (z + 0.005, r), (z + 0.065, r + 0.003), (z + 0.07, r - 0.03)], M["metal"], 8, a0)
        for k in range(8):
            a = k * math.pi / 4 + a0
            pole(coll, f"Rivet{k}", (0.5 + 0.38 * math.cos(a), 0.5 + 0.38 * math.sin(a), 0.225), (0.5 + 0.38 * math.cos(a), 0.5 + 0.38 * math.sin(a), 0.445), 0.02, M["metal"], 5)
        turned(coll, "Soil", c, [(0.44, 0.36), (0.475, 0.345), (0.485, 0)], M["dirt"], 8, a0)
        clip(coll, "HedgeA", (0.24, 0.27, 0.46), (0.5, 0.53, 0.76), M["leaf"], 1, step=0.16)
        clip(coll, "HedgeB", (0.49, 0.47, 0.462), (0.75, 0.73, 0.95), M["leaf"], 2, step=0.18)
        clip(coll, "HedgeC", (0.56, 0.25, 0.458), (0.72, 0.41, 0.62), M["leaf"], 3, step=0.12)
        timber(coll, "Tag", (0.4, 0.075, 0.26), (0.6, 0.11, 0.4), M["plaster"], 0, 1, 0, 0.012)
        timber(coll, "TagTop", (0.385, 0.068, 0.395), (0.615, 0.115, 0.425), M["wood"], 0, 1, 0, 0.008)


planter_it = planter


def vine(coll, f, full=True):
    """Climber on a frame along the back edge: a crossed lattice with orange flowers, or steel wires with clipped columns."""
    M = mats(f)
    leaf = M["leaf"]
    if f == "Folktails":
        plank_tub(coll, 0.09, 0.7, 0.91, 0.955, 0.19, M, posts=False)
        for k, x in enumerate((0.13, 0.87)):
            pole(coll, f"Post{k}", (x, 0.86, 0.0), (x, 0.86, 1.0 if full else 0.5), 0.042, M["wood"], 7)
        if not full:
            return
        pole(coll, "Top", (0.05, 0.86, 0.955), (0.95, 0.86, 0.955), 0.034, M["wood"], 7)
        for j, s in enumerate((-1, 1)):  # crossed laths, cut to the frame
            for k in range(-1, 4):
                x0, z0, x1, z1 = 0.17 + 0.22 * k, 0.17, 0.17 + 0.22 * k + 0.6, 0.93
                if x0 < 0.16:
                    z0 += (0.16 - x0) * 0.76 / 0.6
                    x0 = 0.16
                if x1 > 0.84:
                    z1 -= (x1 - 0.84) * 0.76 / 0.6
                    x1 = 0.84
                if s < 0:
                    x0, x1 = 1 - x0, 1 - x1
                strut(coll, f"Lath{j}{k + 1}", (x0, 0.85 + 0.02 * j, z0), (x1, 0.85 + 0.02 * j, z1), 0.026, 0.018, M["woodlight"])
        for k, pts in enumerate((((0.3, 0.17), (0.24, 0.4), (0.33, 0.62), (0.28, 0.86)), ((0.52, 0.17), (0.6, 0.4), (0.5, 0.65), (0.56, 0.9)), ((0.74, 0.17), (0.8, 0.42), (0.7, 0.66), (0.79, 0.88)))):
            sweep(coll, f"Stem{k}", [(x, 0.82, z) for x, z in pts], 0.013, M["wood"], 5)
        for k, (x, z, r) in enumerate(((0.23, 0.28, 0.13), (0.5, 0.29, 0.15), (0.77, 0.27, 0.13), (0.3, 0.53, 0.13), (0.61, 0.53, 0.13), (0.83, 0.58, 0.09), (0.46, 0.77, 0.12), (0.74, 0.82, 0.12), (0.22, 0.83, 0.1))):
            tuft(coll, f"Ivy{k}", (x, 0.8, z), (r, 0.085, r * 0.95), leaf, 300 + k, 14, -0.9, 0.07)
            dotted(coll, f"Bloom{k}", (x, 0.8, z), (r, 0.085, r * 0.95), 2 + (k < 3), 0.036, [M["cap"], M["plaster"]], k, None, 0.0, True)
    else:
        steel_tub(coll, 0.09, 0.7, 0.91, 0.96, 0.2, M)
        for k, x in enumerate((0.11, 0.89)):
            timber(coll, f"Post{k}", (x - 0.055, 0.79, 0), (x + 0.055, 0.9, 0.93 if full else 0.5), M["metal"], 2, 1, k, 0.018)
        if not full:
            return
        timber(coll, "Top", (0.03, 0.775, 0.915), (0.97, 0.915, 1.0), M["paint"], 0, 1, 0, 0.018)
        for k, x in enumerate((0.28, 0.5, 0.72)):
            pole(coll, f"Wire{k}", (x, 0.845, 0.17), (x, 0.845, 0.93), 0.016, M["paint"], 6)
        for k, z in enumerate((0.42, 0.68)):
            pole(coll, f"Cross{k}", (0.15, 0.872, z), (0.85, 0.872, z), 0.014, M["metal"], 6)
        for k, (x, h) in enumerate(((0.28, 0.82), (0.5, 0.6), (0.72, 0.82))):
            clip(coll, f"Column{k}", (x - 0.085, 0.768, 0.17), (x + 0.085, 0.93, h), leaf, 300 + k, 0.007, 0.03, 0.17)
            for j in range(3 if h > 0.7 else 2):
                timber(coll, f"Bloom{k}{j}", (x - 0.045 + 0.05 * (j % 2), 0.742, 0.32 + 0.17 * j), (x + 0.005 + 0.05 * (j % 2), 0.768, 0.37 + 0.17 * j), M["plaster"], 0, 1, j, 0.01)


def giant_redwood(coll, f, full=True):
    """The tallest tree: a fluted red column on spreading roots, with a narrow crown high up."""
    M = mats(f)
    ft = f == "Folktails"
    garden_bed(coll, 1.0, 1.0, 0.96, M, ft, 1490, 12)
    path = [(1, 1, 0.03, 0.66), (1, 1, 0.35, 0.58), (1, 1, 0.9, 0.5), (1, 1, 2.2, 0.43), (1.01, 1, 3.8, 0.35), (1, 1.01, 5.4, 0.22), (1, 1, 6.6, 0.07)]
    trunk(coll, "Trunk", path if full else path[:3] + [(1, 1, 2.2, 0.43)], M["barkred"], 14, 7, 0.09, 3, 0.35)
    if not full:
        return
    if ft:
        for k in range(12):
            t = k / 11
            a, z = k * 2.4, 3.55 + 2.75 * t
            r, d = 0.36 - 0.17 * t, 0.4 - 0.26 * t
            x, y = 1 + d * math.cos(a), 1 + d * math.sin(a)
            trunk(coll, f"Bough{k}", [(1, 1, z - 0.18, 0.05), (x, y, z, 0.025)], M["barkred"], 5, 2, 0, k)
            tuft(coll, f"Crown{k}", (x, y, z), (r, r, 0.2 - 0.05 * t), M["leaf"], 1490 + k, 16, -0.6, 0.11)
        tuft(coll, "Top", (1, 1, 6.6), (0.17, 0.17, 0.36), M["leaf"], 1509, 14, -0.8, 0.1)
        slab(coll, "Hollow", [(1 + x, z) for x, z in ((-0.17, 0.05), (0.17, 0.05), (0.19, 0.4), (0.1, 0.66), (0, 0.78), (-0.1, 0.66), (-0.19, 0.4))], 0.325, 0.5, M["wooddark"])
        for k, x in enumerate((0.7, 1.32)):
            tuft(coll, f"Fern{k}", (x, 0.34, 0.09), (0.14, 0.12, 0.12), M["leaf"], 1512 + k, 14)
    else:
        for k, (z, r) in enumerate(((3.7, 0.66), (4.3, 0.6), (4.9, 0.52), (5.45, 0.42), (5.95, 0.31), (6.4, 0.19))):
            clip(coll, f"Crown{k}", (1 - r, 1 - r, z), (1 + r, 1 + r, z + 0.26), M["leaf"], 1490 + k, 0.012, 0.05, 0.36, 0.12)
        for k, (z, r) in enumerate(((1.15, 0.53), (2.5, 0.465))):
            hoop_band(coll, f"Band{k}", (1, 1), r, z, M, 0.09, 14)
        for k, x in enumerate((0.88, 1.12)):
            pole(coll, f"LadderRail{k}", (x, 0.38, 0.05), (x, 0.57, 3.55), 0.02, M["metal"], 6)
        for k in range(11):
            z = 0.35 + k * 0.3
            y = 0.38 + 0.19 * (z - 0.05) / 3.5
            pole(coll, f"Rung{k}", (0.88, y, z), (1.12, y, z), 0.014, M["metal"], 5)
        tree_plate(coll, 0.42, 0.1, M)


def baobab(coll, f, full=True):
    """Bottle tree: a swollen pale trunk with a crown of short arms, a little door in the foot, or steel hoops round it."""
    M = mats(f)
    ft = f == "Folktails"
    garden_bed(coll, 1.0, 1.0, 0.97, M, ft, 1420, 14, (10, 11))
    path = [(1, 1, 0.03, 0.7), (1, 1, 0.3, 0.68), (1, 1, 1.2, 0.76), (1, 1, 2.1, 0.72), (1, 1, 3.0, 0.56), (1, 1, 3.6, 0.42), (1, 1, 3.95, 0.36)]
    trunk(coll, "Trunk", path if full else path[:4], M["barkpale"], 14, 5, 0.05, 11, 0.16)
    if not full:
        return
    for k in range(6):
        a = k * math.pi / 3 + 0.4
        c, s = math.cos(a), math.sin(a)
        z = 4.45 + 0.14 * (k % 2)
        trunk(coll, f"Arm{k}", [(1 + 0.12 * c, 1 + 0.12 * s, 3.7, 0.16), (1 + 0.36 * c, 1 + 0.36 * s, 4.12, 0.1), (1 + 0.55 * c, 1 + 0.55 * s, z, 0.045)], M["barkpale"], 7, 3, 0.06, k)
        if ft:
            tuft(coll, f"Crown{k}", (1 + 0.58 * c, 1 + 0.58 * s, z + 0.03), (0.33, 0.33, 0.17), M["leaf"], 1420 + k, 20, -0.5, 0.11)
        else:
            x, y = 1 + 0.6 * c, 1 + 0.6 * s
            clip(coll, f"Crown{k}", (x - 0.27, y - 0.27, z), (x + 0.27, y + 0.27, z + 0.2), M["leaf"], 1420 + k, 0.01, 0.045, 0.28)
    trunk(coll, "ArmTop", [(1, 1, 3.8, 0.2), (1, 1, 4.6, 0.07)], M["barkpale"], 7, 3, 0.06, 9)
    if ft:
        tuft(coll, "CrownTop", (1, 1, 4.72), (0.4, 0.4, 0.22), M["leaf"], 1430, 24, -0.5, 0.12)
        door = [(-0.19, 0.04), (0.19, 0.04), (0.19, 0.5), (0.12, 0.66), (0, 0.72), (-0.12, 0.66), (-0.19, 0.5)]
        slab(coll, "DoorFrame", [(1 + x * 1.32, 0.02 + z * 1.12) for x, z in door], 0.2, 0.42, M["wood"])
        slab(coll, "Door", [(1 + x, z) for x, z in door], 0.17, 0.3, M["woodlight"])
        for k, z in enumerate((0.2, 0.48)):
            timber(coll, f"Hinge{k}", (0.84, 0.158, z), (1.12, 0.18, z + 0.04), M["metal"], 0, 1, k, 0.006)
        ball(coll, "Knob", (1.13, 0.155, 0.36), (0.022, 0.022, 0.022), M["cap"], 2)
        rock(coll, "Doorstep", (1.0, 0.14, 0.0), (0.24, 0.12, 0.07), M["plaster"], 1433, 0, 0.6)
        small_lamp(coll, 1.32, 0.24, 0.6, M, True)
    else:
        clip(coll, "CrownTop", (0.66, 0.66, 4.58), (1.34, 1.34, 4.84), M["leaf"], 1430, 0.012, 0.05, 0.34)
        for k, (z, r) in enumerate(((0.75, 0.78), (1.55, 0.805), (2.35, 0.73))):
            hoop_band(coll, f"Hoop{k}", (1, 1), r, z, M, 0.09, 14)
            timber(coll, f"Clamp{k}", (0.92, 1 - r - 0.045, z - 0.03), (1.08, 1 - r + 0.05, z + 0.12), M["paint"], 0, 1, k, 0.015)
        tree_plate(coll, 0.4, 0.1, M)


def great_cedar(coll, f, full=True):
    """Cedar: flat leaf plates on level boughs, loose and drifting, or clipped into a square pagoda with guy rods."""
    M = mats(f)
    ft = f == "Folktails"
    garden_bed(coll, 1.0, 1.0, 0.94, M, ft, 1450, 13)
    path = [(1, 1, 0.03, 0.34), (1, 1, 0.35, 0.27), (1.02, 1, 1.6, 0.22), (0.99, 1.01, 3.2, 0.16), (1, 1, 4.6, 0.1), (1, 1, 5.55, 0.045)]
    trunk(coll, "Trunk", path if full else path[:3], M["bark"], 10, 5, 0.1, 7, 0.5)
    if not full:
        return
    if ft:
        for k in range(15):
            t = k / 14
            a, z = k * 2.2, 1.0 + 4.25 * t
            r, d = 0.44 - 0.2 * t, 0.47 - 0.34 * t
            x, y = 1 + d * math.cos(a), 1 + d * math.sin(a)
            trunk(coll, f"Bough{k}", [(1, 1, z - 0.08, 0.055 - 0.02 * t), (x, y, z, 0.025)], M["bark"], 5, 2, 0, k)
            tuft(coll, f"Plate{k}", (x, y, z + 0.02), (r, r, 0.1), M["leaf"], 1450 + k, 16, -0.45, 0.11)
        tuft(coll, "Top", (1, 1, 5.55), (0.17, 0.17, 0.2), M["leaf"], 1470, 12, -0.6, 0.09)
        for k, (x, y) in enumerate(((0.62, 0.5), (1.45, 0.6))):
            tuft(coll, f"Fern{k}", (x, y, 0.08), (0.14, 0.13, 0.11), M["leaf"], 1475 + k, 12)
    else:
        for k in range(7):
            r, z = 0.84 - 0.1 * k, 1.1 + 0.72 * k
            clip(coll, f"Plate{k}", (1 - r, 1 - r, z), (1 + r, 1 + r, z + 0.16), M["leaf"], 1450 + k, 0.012, 0.045, 0.4, 0.1)
        hoop_band(coll, "Band", (1, 1), 0.3, 0.5, M, 0.08, 10)
        for k, (p, q) in enumerate(((-1, -1), (1, -1), (-1, 1), (1, 1))):
            pole(coll, f"Guy{k}", (1 + p * 0.78, 1 + q * 0.78, 0.12), (1 + p * 0.17, 1 + q * 0.17, 1.12), 0.018, M["metal"], 6)
        hoop_band(coll, "Collar", (1, 1), 0.27, 1.0, M, 0.08, 10)
        tree_plate(coll, 0.6, 0.12, M)


def ancient_oak(coll, f, full=True):
    """Old oak: a waisted trunk with spreading roots and four big limbs, a rope swing, or crutches and hoops."""
    M = mats(f)
    ft = f == "Folktails"
    garden_bed(coll, 1.5, 1.5, 1.3, M, ft, 1400, 17)
    path = [(1.5, 1.5, 0.03, 0.62), (1.5, 1.5, 0.3, 0.5), (1.49, 1.51, 0.9, 0.4), (1.47, 1.53, 1.6, 0.42), (1.46, 1.54, 2.05, 0.5), (1.46, 1.54, 2.3, 0.3)]
    trunk(coll, "Trunk", path if full else path[:4], M["bark"], 15, 5, 0.12, 4, 0.55)
    if not full:
        return
    ends = ((0.76, 0.78, 2.85), (2.26, 0.76, 2.95), (2.24, 2.24, 3.1), (0.76, 2.24, 3.0))
    for k, (x, y, z) in enumerate(ends):
        mx, my = 1.46 + (x - 1.46) * 0.5, 1.54 + (y - 1.54) * 0.5
        trunk(coll, f"Limb{k}", [(1.46 + (x - 1.46) * 0.15, 1.54 + (y - 1.54) * 0.15, 1.8, 0.22), (mx, my, 2.3, 0.15), (x, y, z, 0.07)], M["bark"], 8, 3, 0.1, k)
    trunk(coll, "Limb4", [(1.46, 1.54, 2.1, 0.26), (1.53, 1.5, 2.8, 0.16), (1.5, 1.5, 3.5, 0.07)], M["bark"], 8, 3, 0.1, 6)
    if ft:
        for k, (x, y, z, r, h) in enumerate(((0.72, 0.74, 2.95, 0.57, 0.38), (2.28, 0.73, 3.05, 0.57, 0.38), (2.27, 2.27, 3.2, 0.57, 0.4), (0.73, 2.27, 3.1, 0.57, 0.4), (1.5, 1.5, 3.72, 0.78, 0.5),
                                             (1.5, 0.6, 3.4, 0.45, 0.3), (2.42, 1.5, 3.4, 0.43, 0.3), (0.58, 1.5, 3.35, 0.43, 0.3), (1.5, 2.42, 3.42, 0.43, 0.3))):
            tuft(coll, f"Crown{k}", (x, y, z), (r, r, h), M["leaf"], 1400 + k, 34, -0.55, 0.15)
        timber(coll, "SwingSeat", (2.0, 0.66, 0.42), (2.44, 0.84, 0.46), M["woodlight"], 0, 2, 0, 0.012)
        for k, x in enumerate((2.05, 2.39)):
            pole(coll, f"Rope{k}", (x, 0.75, 0.4), (x, 0.75, 2.85), 0.013, M["thatch"], 5)
        for k, a in enumerate((0.9, 2.2, 4.2)):
            tuft(coll, f"Fern{k}", (1.5 + 0.92 * math.cos(a), 1.5 + 0.92 * math.sin(a), 0.08), (0.17, 0.16, 0.12), M["leaf"], 1412 + k, 12)
        for k, (x, y, h, r) in enumerate(((0.95, 0.72, 0.17, 0.09), (0.82, 0.86, 0.12, 0.065))):
            toadstool(coll, k, x, y, h, r, M)
    else:
        for k, (x, y, z, r, h) in enumerate(((0.7, 0.7, 2.75, 0.5, 0.42), (2.3, 0.7, 2.85, 0.5, 0.42), (2.3, 2.3, 3.0, 0.5, 0.42), (0.7, 2.3, 2.9, 0.5, 0.42), (1.5, 1.5, 3.3, 0.7, 0.5))):
            clip(coll, f"Crown{k}", (x - r, y - r, z), (x + r, y + r, z + h), M["leaf"], 1400 + k, 0.014, 0.06, 0.34, 0.08)
        clip(coll, "CrownTop", (1.08, 1.08, 3.78), (1.92, 1.92, 4.08), M["leaf"], 1406, 0.014, 0.06, 0.34, 0.08)
        for k, (x, y, u, v, z) in enumerate(((0.42, 0.42, 0.62, 0.62, 2.78), (2.58, 0.42, 2.38, 0.62, 2.88), (2.58, 2.58, 2.38, 2.38, 3.03), (0.42, 2.58, 0.62, 2.38, 2.93))):
            strut(coll, f"Crutch{k}", (x, y, 0.05), (u, v, z), 0.09, 0.09, M["paint"])
            timber(coll, f"CrutchFoot{k}", (x - 0.11, y - 0.11, 0.03), (x + 0.11, y + 0.11, 0.1), M["metal"], 0, 1, k, 0.014)
        for k, (z, r) in enumerate(((0.85, 0.47), (1.45, 0.475))):
            hoop_band(coll, f"Hoop{k}", (1.485, 1.515), r, z, M, 0.09, 15)
        tree_plate(coll, 1.5, 0.27, M)


def banyan(coll, f, full=True):
    """Meeting tree: one wide roof of leaves on a ring of hanging roots, with seats round the trunk."""
    M = mats(f)
    ft = f == "Folktails"
    garden_bed(coll, 1.5, 1.5, 1.4, M, ft, 1440, 17, (12, 13) if ft else ())
    path = [(1.5, 1.5, 0.03, 0.42), (1.5, 1.5, 0.3, 0.33), (1.5, 1.5, 1.3, 0.27), (1.5, 1.5, 2.3, 0.3), (1.5, 1.5, 2.95, 0.16)]
    trunk(coll, "Trunk", path if full else path[:3], M["bark"], 14, 7, 0.14, 8, 0.45)
    if not full:
        return
    legs = [(0.36, 0.36), (2.64, 0.38), (2.64, 2.64), (0.38, 2.62), (1.5, 0.3), (2.7, 1.5), (1.5, 2.7), (0.3, 1.5)]
    for k, (x, y) in enumerate(legs):
        tx, ty = x + (1.5 - x) * 0.16, y + (1.5 - y) * 0.16
        r = 0.075 if k < 4 else 0.055
        if ft:
            trunk(coll, f"Root{k}", [(x, y, 0.0, r * 1.5), (x, y, 0.18, r), (x + (tx - x) * 0.7, y + (ty - y) * 0.7, 1.4, r * 0.8), (tx, ty, 2.95, r)], M["bark"], 6, 3, 0.1, k, 0.4)
        else:
            pole(coll, f"Root{k}", (x, y, 0.0), (x, y, 2.85), r, M["wood"], 7)
            timber(coll, f"RootFoot{k}", (x - 0.1, y - 0.1, 0.0), (x + 0.1, y + 0.1, 0.16), M["metal"], 2, 1, k, 0.018)
            turned(coll, f"RootBand{k}", (x, y), [(1.4, r - 0.01), (1.405, r + 0.025), (1.485, r + 0.025), (1.49, r - 0.01)], M["paint"], 7)
        trunk(coll, f"Limb{k}", [(1.5, 1.5, 2.25, 0.12), (1.5 + (tx - 1.5) * 0.5, 1.5 + (ty - 1.5) * 0.5, 2.72, 0.08), (tx if ft else x, ty if ft else y, 2.9, 0.05)], M["bark"], 6, 3, 0.08, 20 + k)
    if ft:
        for k, (x, y, z, r, h) in enumerate(((1.5, 1.5, 3.3, 0.85, 0.42), (0.7, 0.7, 3.0, 0.6, 0.34), (2.3, 0.7, 3.02, 0.6, 0.34), (2.3, 2.3, 3.05, 0.6, 0.34), (0.7, 2.3, 3.0, 0.6, 0.34),
                                             (1.5, 0.56, 3.05, 0.48, 0.32), (2.44, 1.5, 3.06, 0.48, 0.32), (1.5, 2.44, 3.05, 0.48, 0.32), (0.56, 1.5, 3.05, 0.48, 0.32))):
            tuft(coll, f"Crown{k}", (x, y, z), (r, r, h), M["leaf"], 1440 + k, 34, -0.5, 0.15)
        for k, (x, y, z) in enumerate(((0.95, 0.55, 1.75), (2.05, 0.6, 1.5), (2.4, 1.05, 1.9), (0.6, 2.0, 1.6), (2.05, 2.45, 1.7))):
            pole(coll, f"Strand{k}", (x, y, z), (x, y, 2.95), 0.018, M["wood"], 5, 0.026)
        for k in range(6):
            a = k * math.pi / 3
            pole(coll, f"Stool{k}", (1.5 + 0.78 * math.cos(a), 1.5 + 0.78 * math.sin(a), 0.03), (1.5 + 0.78 * math.cos(a), 1.5 + 0.78 * math.sin(a), 0.29), 0.125, M["wood"], 9)
        for k, x in enumerate((1.25, 1.75)):
            z = 2.35
            pole(coll, f"LampRope{k}", (x, 0.7, z + 0.3), (x, 0.7, 2.95), 0.01, M["thatch"], 5)
            lantern(coll, f"Lamp{k}", x, 0.7, z, M, True)
    else:
        for k, (r, z, h) in enumerate(((1.38, 2.78, 0.3), (0.98, 3.05, 0.27), (0.52, 3.29, 0.25))):
            clip(coll, f"Crown{k}", (1.5 - r, 1.5 - r, z), (1.5 + r, 1.5 + r, z + h), M["leaf"], 1440 + k, 0.014, 0.06, 0.4, 0.05)
        for k in range(4):
            c, s = ((0, -1), (1, 0), (0, 1), (-1, 0))[k]
            for j in range(2):
                d = 0.63 + 0.13 * j
                a, b = sorted((c * (d - 0.06) if c else -0.45, c * (d + 0.06) if c else 0.45)), sorted((s * (d - 0.06) if s else -0.45, s * (d + 0.06) if s else 0.45))
                timber(coll, f"Seat{k}{j}", (1.5 + a[0], 1.5 + b[0], 0.26), (1.5 + a[1], 1.5 + b[1], 0.31), M["woodlight"], 1 if c else 0, 1, j, 0.012)
            for j, u in enumerate((-0.32, 0.32)):
                x, y = 1.5 + c * 0.695 - s * u, 1.5 + s * 0.695 + c * u
                w = (0.1, 0.035) if c else (0.035, 0.1)
                timber(coll, f"SeatLeg{k}{j}", (x - w[0], y - w[1], 0.03), (x + w[0], y + w[1], 0.265), M["metal"], 2, 1, j, 0.012)
        for k, x in enumerate((1.15, 1.85)):
            pole(coll, f"LampRod{k}", (x, 0.55, 2.6), (x, 0.55, 2.82), 0.014, M["metal"], 5)
            lantern(coll, f"Lamp{k}", x, 0.55, 2.3, M, False)


def weeping_willow(coll, f, full=True):
    """Willow: a leaning trunk under a dome that spills long leaf curtains, open at the front, or clipped to square tassels on a hoop."""
    M = mats(f)
    ft = f == "Folktails"
    garden_bed(coll, 1.5, 1.5, 1.3, M, ft, 1460, 17)
    path = [(1.55, 1.5, 0.03, 0.42), (1.52, 1.51, 0.3, 0.32), (1.42, 1.56, 1.1, 0.25), (1.38, 1.6, 1.8, 0.27), (1.4, 1.6, 2.4, 0.15)]
    trunk(coll, "Trunk", path if full else path[:3], M["bark"], 12, 5, 0.12, 9, 0.5)
    if not full:
        return
    for k, e in enumerate(((0.78, 0.95, 2.95), (2.2, 1.0, 2.95), (2.05, 2.15, 3.05), (0.85, 2.15, 3.0))):
        trunk(coll, f"Limb{k}", [(1.39, 1.6, 1.75, 0.16), (1.39 + (e[0] - 1.39) * 0.5, 1.6 + (e[1] - 1.6) * 0.5, 2.55, 0.1), (*e, 0.05)], M["bark"], 7, 3, 0.1, k)
    if ft:
        tuft(coll, "Crown", (1.5, 1.52, 2.85), (1.12, 1.1, 0.68), M["leaf"], 1460, 60, -0.35, 0.2)
        for k, (x, y, r) in enumerate(((0.95, 1.1, 0.5), (2.05, 1.15, 0.5), (1.9, 2.05, 0.5), (1.0, 2.0, 0.5))):
            tuft(coll, f"Lump{k}", (x, y, 3.12), (r, r, 0.34), M["leaf"], 1462 + k, 22, -0.4, 0.17)
        rnd = random.Random(1470)
        n = 26
        for k in range(n):  # flat hanging strands, pointed at the hem
            a = -math.pi / 2 + math.tau * (k + 0.5) / n
            R = 1.16 if k % 2 else 1.03
            front = abs(math.sin((a + math.pi / 2) / 2)) < 0.26
            z1, z0 = 2.75 + rnd.uniform(-0.05, 0.1), (1.75 if front else 0.55) + rnd.uniform(0, 0.45)
            x, y = 1.5 + R * math.cos(a), 1.5 + R * math.sin(a)
            bm = bmesh.new()
            t, o = Vector((-math.sin(a), math.cos(a), 0)), Vector((math.cos(a), math.sin(a), 0))
            rings = []
            m = max(3, round((z1 - z0) / 0.42))
            for i in range(m + 1):
                q = i / m
                w, dep = 0.17 * (1 - q) ** 0.5 + 0.025, 0.075 * (1 - q) ** 0.5 + 0.015
                w *= 1 + (0.18 if i % 2 else -0.1)
                c = Vector((x, y, z1 + (z0 - z1) * q)) + o * 0.1 * math.sin(q * 2.2) - o * 0.05 * q
                rings.append([bm.verts.new(c + t * w), bm.verts.new(c + o * dep), bm.verts.new(c - t * w), bm.verts.new(c - o * dep)])
            for i in range(m):
                for j in range(4):
                    bm.faces.new((rings[i][j], rings[i + 1][j], rings[i + 1][(j + 1) % 4], rings[i][(j + 1) % 4]))
            bm.faces.new(rings[0]), bm.faces.new(rings[-1])
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            if bm.calc_volume(signed=True) < 0:
                bmesh.ops.reverse_faces(bm, faces=bm.faces)
            _cards(bm, [((rings[i][1].co + rings[i][2 * (i % 2)].co) / 2, o + t * (0.4 if i % 2 == 0 else -0.4)) for i in range(1, m)], 0.14, rnd)
            add_obj(coll, f"Curtain{k}", bm, M["leaf"], scale=1.0)
        for k, x in enumerate((1.2, 1.44)):
            timber(coll, f"BenchTop{k}", (1.02, 0.62 + 0.13 * k, 0.3), (1.9, 0.74 + 0.13 * k, 0.345), M["woodlight"], 0, 1, k, 0.012)
        for k, x in enumerate((1.16, 1.76)):
            pole(coll, f"BenchLeg{k}", (x, 0.745, 0.03), (x, 0.745, 0.305), 0.09, M["wood"], 8)
    else:
        clip(coll, "Crown", (0.11, 0.11, 2.7), (2.89, 2.89, 3.04), M["leaf"], 1460, 0.014, 0.06, 0.4, 0.06)
        clip(coll, "CrownTop", (0.6, 0.6, 3.02), (2.4, 2.4, 3.38), M["leaf"], 1461, 0.014, 0.06, 0.4, 0.06)
        for j, s in enumerate((-1, 1)):
            timber(coll, f"HoopA{j}", (0.2, 1.5 + s * 1.2 - 0.04, 2.58), (2.8, 1.5 + s * 1.2 + 0.04, 2.67), M["metal"], 0, 1, j, 0.018)
            timber(coll, f"HoopB{j}", (1.5 + s * 1.2 - 0.04, 0.33, 2.582), (1.5 + s * 1.2 + 0.04, 2.67, 2.668), M["metal"], 1, 1, j, 0.018)
            timber(coll, f"BeamA{j}", (0.3, 1.5 + s * 0.5 - 0.035, 2.59), (2.7, 1.5 + s * 0.5 + 0.035, 2.665), M["paint"], 0, 1, j, 0.014)
        k = 0
        for i in range(5):
            for j in range(5):
                if i in (0, 4) or j in (0, 4):
                    if (i, j) == (2, 0):
                        continue  # way in at the front
                    x, y = 0.34 + i * 0.58, 0.34 + j * 0.58
                    lo = 0.95 + 0.4 * ((i + j) % 2)
                    clip(coll, f"Tassel{k}", (x - 0.2, y - 0.2, lo), (x + 0.2, y + 0.2, 2.74), M["leaf"], 1470 + k, 0.012, 0.045, 0.42, -0.12)
                    k += 1
        strut(coll, "Crutch", (0.85, 1.68, 0.05), (1.27, 1.6, 1.55), 0.09, 0.09, M["paint"])
        timber(coll, "CrutchFoot", (0.74, 1.57, 0.03), (0.96, 1.79, 0.1), M["metal"], 0, 1, 0, 0.014)
        hoop_band(coll, "Hoop", (1.4, 1.58), 0.31, 1.45, M, 0.08, 12)
        tree_plate(coll, 1.5, 0.27, M)


def course(coll, name, lo, hi, t, mat, seed=0, jag=0.03, per=0.5):
    """One layer of roofing between the underside lines lo (eave side) and hi: thick at the lower edge, thin above, so that
    layers on top of each other show steps. A jagged lower edge for thatch, a straight one for planks."""
    rnd = random.Random(seed)
    lo, hi = [Vector(p) for p in lo], [Vector(p) for p in hi]
    n = len(lo) - 1
    bm = bmesh.new()
    uv = bm.loops.layers.uv.verify()
    L, H = (lo[-1] - lo[0]).length, (hi[-1] - hi[0]).length
    s = max(1, round(L * per)) / L
    pp = lambda x: abs((x + 1) % 2 - 1)
    rows = [[], [], [], []]
    for i in range(n + 1):
        d = (lo[i] - hi[i]).normalized()
        w = (hi[i] - lo[i]).length
        ul, uh = pp(s * L * i / n), pp(s * ((L - H) / 2 + H * i / n))
        j = rnd.uniform(-0.3, 1) * jag if 0 < i < n else 0
        z = Vector((0, 0, t))
        for r, (p, q) in enumerate(((lo[i], (ul, 0.0)), (lo[i] + z + d * j, (ul, 0.03 + t * 0.4)), (hi[i] + z * 0.45, (uh, 0.05 + t * 0.4 + w * 0.5)), (hi[i], (uh, 0.03 + w * 0.5)))):
            rows[r].append((bm.verts.new(p), q))
    def quad(*vs):
        f = bm.faces.new([v[0] for v in vs])
        for l, v in zip(f.loops, vs):
            l[uv].uv = (min(1, max(0, v[1][0])) * 0.98 + 0.01, min(0.99, max(0.01, v[1][1])))
    for i in range(n):
        for r in range(4):
            a, b = rows[r], rows[(r + 1) % 4]
            quad(a[i], a[i + 1], b[i + 1], b[i])
    quad(*[rows[r][0] for r in range(4)])
    quad(*[rows[r][n] for r in (3, 2, 1, 0)])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    return _emit_keep(coll, name, bm, mat)


def roof_side(coll, name, x0, x1, eave, ridge, n, M, ft, seed=0):
    """Roof slope with its ridge along x, in n layers from eave (y, z) up to ridge (y, z)."""
    k = 14 if ft else 4
    for i in range(n):
        a, b = i / n, (i + 1) / n
        p = [(eave[0] + (ridge[0] - eave[0]) * q, eave[1] + (ridge[1] - eave[1]) * q) for q in (a, b)]
        e = 0.012 * (i % 2)
        line = lambda y, z: [(x0 + e + (x1 - x0 - 2 * e) * j / k, y, z) for j in range(k + 1)]
        course(coll, f"{name}{i}", line(*p[0]), line(*p[1]), 0.15 if ft else 0.09, M["thatch"], seed + i, 0.05 if ft else 0.0)


def saddle_poles(coll, name, xs, y, z, M):
    """Crossed poles that hold the thatch down on the ridge."""
    for k, x in enumerate(xs):
        for j, s in enumerate((-1, 1)):
            pole(coll, f"{name}{k}{j}", (x + 0.03 * s, y - s * 0.3, z - 0.12), (x + 0.03 * s, y + s * 0.13, z + 0.17), 0.026, M["wood"], 6)


def wire(coll, name, a, b, sag, r, mat, n=8):
    pts = [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, a[2] + (b[2] - a[2]) * i / n - sag * (1 - (2 * i / n - 1) ** 2)) for i in range(n + 1)]
    sweep(coll, name, pts, r, mat, 5)
    return pts


def string_lights(coll, f, full=True):
    """Two corner posts with a string of lamps between them; the path below stays free."""
    M = mats(f)
    ft = f == "Folktails"
    top = 1.55 if full else 0.7
    for k, x in enumerate((0.065, 0.935)):
        if ft:
            pole(coll, f"Post{k}", (x, 0.92, 0), (x, 0.92, top), 0.05, M["wood"], 8, 0.042)
            for j in range(3):
                a = j * 2.1 + k
                rock(coll, f"Foot{k}{j}", (x + 0.03 * math.cos(a), 0.92 + 0.035 * math.sin(a), 0), (0.055, 0.045, 0.1), M["plaster"], 40 + 3 * k + j, a)
        else:
            timber(coll, f"Post{k}", (x - 0.04, 0.88, 0), (x + 0.04, 0.96, top), M["metal"], 2, 1, k, 0.012)
            timber(coll, f"Foot{k}", (x - 0.062, 0.858, 0), (x + 0.062, 0.982, 0.16), M["paint"], 2, 1, k, 0.016)
    if not full:
        return
    s = 0.92
    if ft:
        for k, x in enumerate((0.065, 0.935)):
            rope_wrap(coll, f"Rope{k}", (x, s), 1.36, 0.045, 3, M)
            turned(coll, f"Hat{k}", (x, s), [(1.52, 0.064), (1.545, 0.062), (1.62, 0.02), (1.64, 0)], M["thatch"], 8)
        pts = wire(coll, "Wire", (0.07, s, 1.45), (0.93, s, 1.45), 0.24, 0.012, M["thatch"], 12)
        for i in range(1, 12):
            x, y, z = pts[i]
            if i % 2:  # little paper lanterns
                turned(coll, f"LampTop{i}", (x, y), [(z - 0.045, 0.034), (z - 0.03, 0.032), (z - 0.005, 0.012)], M["wood"], 6)
                turned(coll, f"Lamp{i}", (x, y), [(z - 0.135, 0.02), (z - 0.115, 0.038), (z - 0.065, 0.038), (z - 0.044, 0.024)], M["glass"], 6)
            else:
                slab(coll, f"Pennant{i}", [(x - 0.045, z), (x + 0.045, z), (x, z - 0.12)], y - 0.012, y + 0.012, M["cap"] if i % 4 else M["plaster"])
    else:
        for k, (x, q) in enumerate(((0.065, 1), (0.935, -1))):
            turned(coll, f"Cap{k}", (x, s), [(1.53, 0.062), (1.56, 0.062), (1.6, 0.03), (1.62, 0)], M["paint"], 8)
            pole(coll, f"Arm{k}", (x, s, 1.45), (x + q * 0.15, s, 1.45), 0.02, M["paint"], 6)
        for j, z in enumerate((1.45, 1.36)):
            pts = wire(coll, f"Wire{j}", (0.1, s, z), (0.9, s, z), 0.17, 0.01, M["metal"], 10)
        for i in (1, 3, 5, 7, 9):  # shaded bulbs under the lower cable
            x, y, z = pts[i]
            pole(coll, f"Tie{i}", (x, y, z), (x, y, z + 0.09), 0.008, M["metal"], 5)
            turned(coll, f"Lamp{i}", (x, y), [(z - 0.12, 0.018), (z - 0.1, 0.035), (z - 0.055, 0.035)], M["glass"], 6)
            turned(coll, f"Shade{i}", (x, y), [(z - 0.066, 0.064), (z - 0.05, 0.06), (z - 0.005, 0.02), (z + 0.01, 0)], M["paint"], 8)


def _fin(coll, name, pts, x0, x1, mat):
    """Flat board cut to an outline in y/z."""
    o = slab(coll, name, pts, x0, x1, mat)
    # slab lies in x/z: turn it a quarter about the vertical axis so that x becomes y
    o.data.transform(Matrix(((0, 1, 0, 0), (1, 0, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))))
    o.data.flip_normals()
    return o


def wind_chime(coll, f, full=True):
    """Weather vane with a beaver-tail fin, a pinwheel and three bamboo chimes on a post in a ring of stones."""
    M = mats(f)
    turned(coll, "Mound", (0.5, 0.5), [(0, 0.27), (0.05, 0.24), (0.1, 0.12), (0.11, 0)], M["dirt"], 10)
    ring_rocks(coll, (0.5, 0.5), 0.25, 9, 0.075, M, 90)
    pole(coll, "Pole", (0.5, 0.5, 0.02), (0.5, 0.5, 1.53 if full else 0.9), 0.05, M["wood"], 8, 0.038)
    if not full:
        return
    for k in range(3):
        a = 0.6 + k * 2.1
        x, y = 0.5 + 0.13 * math.cos(a), 0.5 + 0.13 * math.sin(a)
        tuft(coll, f"Bush{k}", (x, y, 0.1), (0.1, 0.1, 0.1), M["leaf"], 90 + k, 9)
        dotted(coll, f"Bloom{k}", (x, y, 0.1), (0.1, 0.1, 0.1), 3, 0.032, [M["cap"], M["plaster"]], k + 1)
    rope_wrap(coll, "Rope", (0.5, 0.5), 1.28, 0.042, 3, M)
    top = 1.6
    parts = [pole(coll, "Arm", (0.5, 0.2, top), (0.5, 0.82, top), 0.03, M["wood"], 7),
             turned(coll, "Hub", (0.5, 0.5), [(top - 0.08, 0.05), (top - 0.07, 0.066), (top + 0.05, 0.066), (top + 0.1, 0.02), (top + 0.11, 0)], M["woodlight"], 8),
             _fin(coll, "Fin", [(0.76, top - 0.045), (0.82, top - 0.1), (0.92, top - 0.12), (1.0, top - 0.09), (1.03, top), (1.0, top + 0.09), (0.92, top + 0.12), (0.82, top + 0.1), (0.76, top + 0.045)], 0.482, 0.518, M["woodlight"])]
    for k in range(3):  # tail pattern
        parts.append(timber(coll, f"Scale{k}", (0.474, 0.83 + 0.06 * k, top - 0.085), (0.526, 0.845 + 0.06 * k, top + 0.085), M["wood"], 2, 1, k, 0.004))
    parts.append(turned(coll, "ChimeRing", (0.5, 0.36), [(top - 0.17, 0.085), (top - 0.165, 0.095), (top - 0.14, 0.095), (top - 0.135, 0.085)], M["wood"], 9))
    parts.append(pole(coll, "ChimeString", (0.5, 0.36, top - 0.15), (0.5, 0.36, top), 0.008, M["thatch"], 5))
    for k in range(4):
        a = k * math.pi / 2 + 0.5
        x, y, z = 0.5 + 0.066 * math.cos(a), 0.36 + 0.066 * math.sin(a), top - 0.42 - 0.035 * k
        parts += [pole(coll, f"Chime{k}", (x, y, z), (x, y, top - 0.21), 0.019, M["woodlight"], 6), pole(coll, f"String{k}", (x, y, top - 0.22), (x, y, top - 0.15), 0.006, M["thatch"], 5)]
    tower = node(coll, "#WindChimeTowerMisc", parts, (0.5, 0.5, top))
    parts = [pole(coll, "RotorHub", (0.5, 0.205, top), (0.5, 0.115, top), 0.035, M["wood"], 7, 0.02)]
    for k in range(6):
        a = k * math.pi / 3
        c, s = math.cos(a), math.sin(a)
        q = lambda r, w: (0.5 + r * c - w * s, top + r * s + w * c)
        parts.append(slab(coll, f"Blade{k}", [q(0.02, -0.012), q(0.2, -0.05), q(0.23, 0.0), q(0.2, 0.05), q(0.02, 0.016)], 0.15 + 0.004 * (k % 2), 0.176 + 0.004 * (k % 2), M["cap"] if k % 2 else M["plaster"]))
    rotor = node(coll, "#WindChimeRotorMisc", parts, (0.5, 0.17, top))
    parent_keep(rotor, tower)


def wind_chime_it(coll, f, full=True):
    """Weather mast with a spinning cup wheel, a tail plate, pipe chimes and a pressure gauge."""
    M = mats(f)
    timber(coll, "Base", (0.22, 0.22, 0), (0.78, 0.78, 0.09), M["metal"], 0, 2, 0, 0.018)
    timber(coll, "Shoe", (0.38, 0.38, 0.085), (0.62, 0.62, 0.17), M["paint"], 0, 1, 0, 0.018)
    timber(coll, "Mast", (0.455, 0.455, 0.15), (0.545, 0.545, 1.48 if full else 0.8), M["paint"], 2, 1, 0, 0.012)
    if not full:
        return
    for k, (x, y) in enumerate(((0.28, 0.28), (0.72, 0.28), (0.28, 0.72), (0.72, 0.72))):
        turned(coll, f"Bolt{k}", (x, y), [(0.085, 0.034), (0.12, 0.03), (0.125, 0)], M["metal"], 6)
        strut(coll, f"Stay{k}", (x, y, 0.1), (0.5 + (x - 0.5) * 0.12, 0.5 + (y - 0.5) * 0.12, 0.55), 0.028, 0.028, M["metal"])
    pole(coll, "Gauge", (0.5, 0.465, 0.86), (0.5, 0.41, 0.86), 0.095, M["metal"], 12)
    pole(coll, "GaugeFace", (0.5, 0.42, 0.86), (0.5, 0.402, 0.86), 0.076, M["plaster"], 12)
    strut(coll, "Needle", (0.5, 0.4, 0.86), (0.54, 0.4, 0.915), 0.012, 0.01, M["wooddark"])
    top = 1.55
    parts = [timber(coll, "Housing", (0.42, 0.42, top - 0.09), (0.58, 0.58, top + 0.06), M["metal"], 0, 1, 0, 0.018),
             pole(coll, "TailArm", (0.5, 0.55, top), (0.5, 0.84, top), 0.02, M["metal"], 6),
             _fin(coll, "TailFin", [(0.76, top - 0.035), (0.96, top - 0.13), (0.96, top + 0.13), (0.76, top + 0.035)], 0.486, 0.514, M["paint"]),
             timber(coll, "PipeBar", (0.33, 0.385, top - 0.1), (0.67, 0.425, top - 0.06), M["paint"], 0, 1, 0, 0.008)]
    for k, x in enumerate((0.36, 0.42, 0.58, 0.64)):
        parts.append(pole(coll, f"Pipe{k}", (x, 0.405, top - 0.5 + 0.09 * (k % 2)), (x, 0.405, top - 0.09), 0.02, M["metal"], 7))
    tower = node(coll, "#WindChimeTowerMisc", parts, (0.5, 0.5, top))
    parts = [pole(coll, "Shaft", (0.5, 0.5, top + 0.055), (0.5, 0.5, top + 0.25), 0.02, M["metal"], 6),
             turned(coll, "Hub", (0.5, 0.5), [(top + 0.17, 0.04), (top + 0.18, 0.048), (top + 0.24, 0.044), (top + 0.27, 0)], M["paint"], 8)]
    for k in range(3):
        a = k * math.tau / 3
        c, s = math.cos(a), math.sin(a)
        ex, ey, z = 0.5 + 0.22 * c, 0.5 + 0.22 * s, top + 0.21
        parts.append(pole(coll, f"Spoke{k}", (0.5, 0.5, z), (ex, ey, z), 0.012, M["metal"], 5))
        parts.append(pole(coll, f"Cup{k}", (ex + 0.035 * s, ey - 0.035 * c, z), (ex - 0.045 * s, ey + 0.045 * c, z), 0.068, M["cap"], 9, 0.022))
    rotor = node(coll, "#WindChimeRotorMisc", parts, (0.5, 0.5, top + 0.2))
    parent_keep(rotor, tower)


def lantern_arch(coll, f, full=True):
    """Gate over a path: a thatched beam on log posts with three lanterns, or a braced steel gate with a name board."""
    M = mats(f)
    ft = f == "Folktails"
    h = 1.72 if full else 0.8
    for k, x in enumerate((0.08, 0.92)):
        if ft:
            pole(coll, f"Post{k}", (x, 0.5, 0), (x, 0.5, h), 0.07, M["wood"], 9, 0.06)
            for j in range(4):
                a = j * math.pi / 2 + 0.7
                rock(coll, f"Foot{k}{j}", (x + 0.05 * math.cos(a), 0.5 + 0.075 * math.sin(a), 0), (0.065, 0.065, 0.13), M["plaster"], 410 + 4 * k + j, a)
        else:
            timber(coll, f"Post{k}", (x - 0.05, 0.45, 0), (x + 0.05, 0.55, h), M["metal"], 2, 1, k, 0.014)
            timber(coll, f"Foot{k}", (x - 0.076, 0.41, 0), (x + 0.076, 0.59, 0.2), M["paint"], 2, 1, k, 0.018)
    if not full:
        return
    if ft:
        pole(coll, "Lintel", (-0.03, 0.5, 1.74), (1.03, 0.5, 1.74), 0.06, M["wood"], 8)
        for k, x in enumerate((0.08, 0.92)):
            timber(coll, f"Cross{k}", (x - 0.035, 0.24, 1.665), (x + 0.035, 0.76, 1.735), M["wood"], 1, 1, k, 0.012)
            rope_wrap(coll, f"Rope{k}", (x, 0.5), 1.52, 0.062, 3, M)
            tuft(coll, f"Ivy{k}", (x, 0.46, 0.28 + 0.5 * k), (0.1, 0.11, 0.14), M["leaf"], 410 + k, 12, -0.9)
            tuft(coll, f"IvyUp{k}", (x, 0.45, 0.5 + 0.5 * k), (0.085, 0.09, 0.13), M["leaf"], 412 + k, 10, -0.9)
        roof_side(coll, "CapA", -0.06, 1.06, (0.22, 1.745), (0.5, 1.93), 2, M, True, 5)
        roof_side(coll, "CapB", -0.06, 1.06, (0.78, 1.745), (0.5, 1.93), 2, M, True, 9)
        pole(coll, "Ridge", (-0.08, 0.5, 2.0), (1.08, 0.5, 2.0), 0.05, M["thatch"], 8)
        for k, (x, q) in enumerate(((0.14, 1), (0.86, -1))):
            strut(coll, f"Brace{k}", (x, 0.5, 1.4), (x + q * 0.2, 0.5, 1.7), 0.045, 0.045, M["wood"])
        for k, (x, y, z) in enumerate(((0.5, 0.5, 1.2), (0.08, 0.3, 1.18), (0.92, 0.3, 1.18))):
            pole(coll, f"Hang{k}", (x, y, z + 0.33), (x, y, 1.7), 0.011, M["thatch"], 5)
            lantern(coll, f"Lamp{k}", x, y, z, M, True)
    else:
        timber(coll, "Lintel", (-0.02, 0.42, 1.7), (1.02, 0.58, 1.83), M["paint"], 0, 1, 0, 0.02)
        for k, y in enumerate((0.4, 0.57)):
            timber(coll, f"Flange{k}", (0.0, y, 1.695), (1.0, y + 0.03, 1.735), M["metal"], 0, 1, k, 0.008)
        for k, (x, q) in enumerate(((0.12, 1), (0.88, -1))):
            strut(coll, f"Brace{k}", (x, 0.5, 1.42), (x + q * 0.24, 0.5, 1.71), 0.045, 0.045, M["metal"])
            timber(coll, f"Bracket{k}", (0.055 if k == 0 else 0.895, 0.2, 1.6), (0.105 if k == 0 else 0.945, 0.46, 1.645), M["metal"], 1, 1, k, 0.01)
        for k, x in enumerate((0.36, 0.64)):
            timber(coll, f"SignLeg{k}", (x - 0.02, 0.44, 1.82), (x + 0.02, 0.48, 1.9), M["metal"], 2, 1, k, 0.006)
        timber(coll, "Sign", (0.27, 0.43, 1.88), (0.73, 0.49, 2.04), M["plaster"], 0, 1, 0, 0.018)
        pole(coll, "Badge", (0.5, 0.44, 1.96), (0.5, 0.41, 1.96), 0.05, M["metal"], 8)
        for k, (x, y, z) in enumerate(((0.5, 0.5, 1.22), (0.08, 0.27, 1.18), (0.92, 0.27, 1.18))):
            pole(coll, f"Hang{k}", (x, y, z + 0.33), (x, y, 1.72 if k == 0 else 1.62), 0.013, M["metal"], 5)
            lantern(coll, f"Lamp{k}", x, y, z, M, False)


def arch(coll, f, full=True):
    """Bent-willow arch: two hoops with rungs between them, wrapped in leaves and flowers."""
    M = mats(f)
    line = [(0.09, 0.0), (0.085, 0.8)] + ([(0.5 - 0.415 * math.cos(math.pi * k / 10), 1.38 + 0.42 * math.sin(math.pi * k / 10)) for k in range(11)] + [(0.915, 0.8), (0.91, 0.0)] if full else [])
    for j, y in enumerate((0.36, 0.64)):
        sweep(coll, f"Hoop{j}", [(x, y, z) for x, z in line], 0.032, M["wood"], 7)
        if not full:
            sweep(coll, f"HoopR{j}", [(1 - x, y, z) for x, z in line], 0.032, M["wood"], 7)
    for i, x in enumerate((0.088, 0.912)):
        for k, z in enumerate((0.3, 0.62, 0.94, 1.26) if full else (0.3, 0.62)):
            pole(coll, f"Rung{i}{k}", (x, 0.32, z), (x, 0.68, z), 0.02, M["woodlight"], 6)
    if not full:
        return
    for k in range(1, 6):
        a = math.pi * k / 6
        x, z = 0.5 - 0.415 * math.cos(a), 1.38 + 0.42 * math.sin(a)
        pole(coll, f"TopRung{k}", (x, 0.32, z), (x, 0.68, z), 0.02, M["woodlight"], 6)
    for k in range(9):  # garland over the top
        a = math.pi * k / 8
        c = (0.5 - 0.44 * math.cos(a), 0.5 + 0.05 * (-1) ** k, 1.4 + 0.44 * math.sin(a))
        r = (0.115, 0.2, 0.1)
        tuft(coll, f"Garland{k}", c, r, M["leaf"], 80 + k, 16, -0.9, 0.085)
        dotted(coll, f"Bloom{k}", c, r, 3, 0.046, [M["cap"], M["plaster"]], k, None, 0.05, k % 3 == 0)
    for i, x in enumerate((0.09, 0.91)):
        for k, (z, y) in enumerate(((0.1, 0.5), (0.36, 0.42), (0.64, 0.58), (0.92, 0.45), (1.17, 0.54))):
            r = (0.1 if k else 0.125, 0.15 if k else 0.21, 0.13)
            tuft(coll, f"Side{i}{k}", (x, y, z), r, M["leaf"], 100 + 5 * i + k, 13, -0.75, 0.08)
            if k != 3:
                dotted(coll, f"SideBloom{i}{k}", (x, y, z), r, 2, 0.042, [M["plaster"], M["cap"]], k + i, None, 0.0, True)


def arch_it(coll, f, full=True):
    """Square steel arch with clipped hedge on the beam and two hanging plant tubs."""
    M = mats(f)
    for i, x in enumerate((0.07, 0.93)):
        for j, y in enumerate((0.36, 0.64)):
            timber(coll, f"Post{i}{j}", (x - 0.034, y - 0.034, 0), (x + 0.034, y + 0.034, 1.7 if full else 0.8), M["metal"], 2, 1, i + j, 0.01)
        steel_tub(coll, x - 0.066, 0.29, x + 0.066, 0.71, 0.27, M, f"Tub{i}")
        for k, z in enumerate((0.62, 1.0, 1.38) if full else (0.62,)):
            timber(coll, f"Rung{i}{k}", (x - 0.02, 0.38, z), (x + 0.02, 0.62, z + 0.045), M["paint"], 1, 1, k, 0.008)
    if not full:
        return
    timber(coll, "Lintel", (0.0, 0.31, 1.66), (1.0, 0.69, 1.8), M["paint"], 0, 2, 0, 0.02)
    timber(coll, "Sign", (0.26, 0.27, 1.62), (0.74, 0.312, 1.79), M["woodlight"], 0, 1, 0, 0.014)
    for i, (x, q) in enumerate(((0.07, 1), (0.93, -1))):
        clip(coll, f"Column{i}", (x - 0.05, 0.4, 0.24), (x + 0.05, 0.6, 1.3 - 0.35 * i), M["leaf"], 110 + i, 0.006, 0.025, 0.2, 0.0)
        for j, y in enumerate((0.36, 0.64)):
            strut(coll, f"Brace{i}{j}", (x + q * 0.02, y, 1.42), (x + q * 0.22, y, 1.68), 0.035, 0.035, M["metal"])
    for k, (x, w, h) in enumerate(((0.17, 0.14, 0.13), (0.5, 0.17, 0.2), (0.83, 0.14, 0.13))):
        clip(coll, f"Hedge{k}", (x - w, 0.35, 1.78), (x + w, 0.65, 1.8 + h), M["leaf"], 80 + k, 0.007, 0.03, 0.17)
        for j in range(2):
            timber(coll, f"Bloom{k}{j}", (x - 0.07 + 0.09 * j, 0.33, 1.83 + 0.05 * j), (x - 0.02 + 0.09 * j, 0.36, 1.88 + 0.05 * j), M["plaster"], 0, 1, j, 0.01)
    for i, x in enumerate((0.3, 0.7)):
        for j, q in enumerate((-1, 1)):
            pole(coll, f"Chain{i}{j}", (x + q * 0.055, 0.5, 1.36), (x + q * 0.02, 0.5, 1.67), 0.008, M["metal"], 5)
        turned(coll, f"Pot{i}", (x, 0.5), [(1.24, 0.05), (1.25, 0.06), (1.36, 0.085), (1.36, 0.0)], M["paint"], 8)
        clip(coll, f"PotLeaf{i}", (x - 0.065, 0.435, 1.34), (x + 0.065, 0.565, 1.45), M["leaf"], 90 + i, 0.005, 0.02, 0.13)


def roof_hip(coll, f, full=True):
    """Four-sided roof in layers, with rolled hips and a tied knot on top, or metal hips and a vent cap."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    n, h0, h1, z0, z1 = 3, 1.63, 0.1, 0.09, 0.93
    t = 0.15 if ft else 0.09
    for i in range(n):
        a, b = h0 + (h1 - h0) * i / n, h0 + (h1 - h0) * (i + 1) / n
        za, zb = z0 + (z1 - z0) * i / n, z0 + (z1 - z0) * (i + 1) / n
        for s in range(4):
            c, d = ((0, -1), (1, 0), (0, 1), (-1, 0))[s]
            k = max(2, 10 - 3 * i) if ft else 2
            row = lambda r, z: [(1.5 + c * r - d * (-r + 2 * r * j / k), 1.5 + d * r + c * (-r + 2 * r * j / k), z) for j in range(k + 1)]
            course(coll, f"Side{i}{s}", row(a, za), row(b, zb), t, M["thatch"], 10 * i + s, 0.06 if ft else 0.0)
    for s in range(4):
        p, q = ((-1, -1), (1, -1), (-1, 1), (1, 1))[s]
        for i in range(n):
            a, b = h0 + (h1 - h0) * i / n, h0 + (h1 - h0) * (i + 1) / n
            za, zb = z0 + (z1 - z0) * i / n + t, z0 + (z1 - z0) * (i + 1) / n + t * 0.6
            A, B = (1.5 + p * (a + 0.01), 1.5 + q * (a + 0.01), za), (1.5 + p * b, 1.5 + q * b, zb + 0.03)
            if ft:
                pole(coll, f"Hip{s}{i}", A, B, 0.07, M["thatch"], 7, 0.055)
            else:
                strut(coll, f"Hip{s}{i}", A, B, 0.09, 0.09, M["metal"])
    if ft:
        turned(coll, "Knot", (1.5, 1.5), [(0.93, 0.24), (1.02, 0.2), (1.09, 0.1), (1.12, 0.085), (1.16, 0.1), (1.28, 0.17), (1.3, 0.12), (1.26, 0)], M["thatch"], 10)
        for k in range(2):
            turned(coll, f"KnotRope{k}", (1.5, 1.5), [(1.085 + k * 0.034, 0.085), (1.102 + k * 0.034, 0.108), (1.119 + k * 0.034, 0.085)], M["wood"], 10)
    else:
        timber(coll, "VentBox", (1.36, 1.36, 0.95), (1.64, 1.64, 1.14), M["metal"], 2, 2, 0, 0.018)
        for k in range(4):
            c, d = ((0, -1), (1, 0), (0, 1), (-1, 0))[k]
            for j, z in enumerate((1.03, 1.08)):
                box(coll, f"Louvre{k}{j}", (1.5 + c * 0.145 - (0.09 if d else 0.012), 1.5 + d * 0.145 - (0.09 if c else 0.012), z), (1.5 + c * 0.145 + (0.09 if d else 0.012), 1.5 + d * 0.145 + (0.09 if c else 0.012), z + 0.022), M["wooddark"])
        turned(coll, "VentCap", (1.5, 1.5), [(1.12, 0.29), (1.15, 0.29), (1.25, 0.08), (1.27, 0)], M["paint"], 4, math.pi / 4)


def roof_gable(coll, f, full=True):
    """Pitched roof: layered thatch over framed plaster gables, or planks with metal seams, a hatch and a vent pipe."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    t = 0.15 if ft else 0.09
    for j, y in enumerate((-0.2, 3.2)):
        roof_side(coll, f"Slope{j}", -0.15, 3.15, (y, 0.08), (1.5, 0.9), 3, M, ft, 20 + 5 * j)
    if ft:
        pole(coll, "Ridge", (-0.19, 1.5, 1.0), (3.19, 1.5, 1.0), 0.1, M["thatch"], 9)
        saddle_poles(coll, "Saddle", (0.35, 1.12, 1.88, 2.65), 1.5, 1.05, M)
    else:
        timber(coll, "Ridge", (-0.18, 1.42, 0.92), (3.18, 1.58, 1.02), M["metal"], 0, 1, 0, 0.02)
        for k, x in enumerate((0.0, 1.0, 2.0, 3.0)):  # standing seams
            for j, (y, s) in enumerate(((-0.2, 1), (3.2, -1))):
                strut(coll, f"Seam{k}{j}", (x, y - s * 0.03, 0.16), (x, 1.5 - s * 0.05, 0.99), 0.05, 0.05, M["metal"])
        strut(coll, "HatchFrame", (1.5, 0.42, 0.475), (1.5, 0.95, 0.735), 0.62, 0.07, M["metal"])
        strut(coll, "Hatch", (1.5, 0.48, 0.53), (1.5, 0.88, 0.726), 0.5, 0.07, M["paint"])
        pole(coll, "Pipe", (2.5, 2.35, 0.5), (2.5, 2.35, 1.12), 0.075, M["metal"], 9)
        turned(coll, "PipeCap", (2.5, 2.35), [(1.1, 0.13), (1.12, 0.13), (1.18, 0.03), (1.19, 0)], M["paint"], 9)
    for k, (x, q) in enumerate(((0.0, -1), (3.0, 1))):
        gable_slab(coll, f"Gable{k}", x, -q, ((0.02, 0.1), (2.98, 0.1), (1.5, 0.87)), M["plaster"] if ft else M["accent"])
        a, b = sorted((x + q * 0.012, x + q * 0.02))
        box(coll, f"GableWindow{k}", (a, 1.35, 0.3), (b, 1.65, 0.55), M["glass"])
        mat, X = (M["wood"], x + q * 0.02) if ft else (M["metal"], x + q * 0.015)
        strut(coll, f"King{k}", (X, 1.5, 0.6), (X, 1.5, 0.88), 0.05, 0.07, mat)
        for j, s in enumerate((-1, 1)):
            strut(coll, f"Stud{k}{j}", (X, 1.5 + s * 0.62, 0.1), (X, 1.5 + s * 0.62, 0.57), 0.05, 0.07, mat)
            X2 = x + q * 0.17
            strut(coll, f"Barge{k}{j}", (X2, 1.5 + s * 1.78, 0.07), (X2, 1.5 - s * (0.1 if ft else 0.0), 0.99 if ft else 0.94), 0.045, 0.1, M["wood"] if ft else M["paint"])
        sill = sorted((x + q * 0.005, x + q * 0.06))
        timber(coll, f"Sill{k}", (sill[0], 1.3, 0.24), (sill[1], 1.7, 0.285), mat, 1, 1, k, 0.008)


def roof_tent(coll, f, full=True):
    """Round market tent with striped canvas and scallops, or a riveted dome with ribs and a vent."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    N = 12
    pt = lambda k, r, z, da=0.0: Vector((1.5 + r * math.cos(math.tau * (k + 0.5) / N + da), 1.5 + r * math.sin(math.tau * (k + 0.5) / N + da), z))
    turned(coll, "Drum", (1.5, 1.5), [(0.06, 1.46), (0.22, 1.46), (0.22, 0)], M["wood"] if ft else M["metal"], N, math.pi / N)
    prof = [(1.62, 0.21), (1.1, 0.42), (0.6, 0.7), (0.07, 1.12)] if ft else [(1.6, 0.2), (1.42, 0.55), (0.98, 0.86), (0.3, 1.04)]
    for k in range(N):  # one gore of cloth or plate at a time
        bm = bmesh.new()
        rows = [[bm.verts.new(pt(k + i, r, z - d)) for r, z in prof] for i in (0, 1) for d in (0.0, 0.05)]
        a, a2, b, b2 = rows
        for i in range(3):
            bm.faces.new((a[i], b[i], b[i + 1], a[i + 1]))
            bm.faces.new((a2[i], a2[i + 1], b2[i + 1], b2[i]))
            bm.faces.new((a[i], a[i + 1], a2[i + 1], a2[i]))
            bm.faces.new((b[i], b2[i], b2[i + 1], b[i + 1]))
        bm.faces.new((a[0], a2[0], b2[0], b[0]))
        bm.faces.new((a[3], b[3], b2[3], a2[3]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        add_obj(coll, f"Gore{k}", bm, (M["plaster"] if k % 2 else M["cap"]) if ft else (M["accent"] if k % 2 else M["thatch"]))
        p, q = pt(k, 1.63, 0.23), pt(k + 1, 1.63, 0.23)
        if ft:
            o = ((p + q) / 2 - Vector((1.5, 1.5, 0.23))).normalized() * 0.03
            z = Vector((0, 0, 0.07))
            bm = bmesh.new()
            f5 = [p, q, q - z, (p + q) / 2 - z * 2.1, p - z]
            A, B = [bm.verts.new(v + o * 0.6) for v in f5], [bm.verts.new(v - o * 0.4) for v in f5]
            bm.faces.new(A), bm.faces.new(B)
            for i in range(5):
                bm.faces.new((A[i], A[(i + 1) % 5], B[(i + 1) % 5], B[i]))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            add_obj(coll, f"Scallop{k}", bm, M["cap"] if k % 2 else M["plaster"])
        else:
            for i in range(3):
                u, v = pt(k, *prof[i]), pt(k, *prof[i + 1])
                strut(coll, f"Rib{k}{i}", u, v + (v - u) * 0.03, 0.07, 0.07, M["metal"])
    if ft:
        turned(coll, "Collar", (1.5, 1.5), [(1.03, 0.15), (1.06, 0.15), (1.14, 0.05), (1.16, 0)], M["wood"], 9)
        pole(coll, "FlagPole", (1.5, 1.5, 1.1), (1.5, 1.5, 1.55), 0.022, M["wood"], 6)
        slab(coll, "Flag", [(1.515, 1.5), (1.515, 1.32), (1.68, 1.36), (1.84, 1.34), (1.76, 1.41), (1.84, 1.5), (1.68, 1.48)], 1.488, 1.512, M["cap"])
        for k, (x, y) in enumerate(((0.02, 0.02), (2.98, 0.02), (0.02, 2.98), (2.98, 2.98))):  # guy ropes to the corner pegs
            a = math.atan2(y - 1.5, x - 1.5)
            pole(coll, f"Guy{k}", (x, y, 0.13), (1.5 + 1.55 * math.cos(a), 1.5 + 1.55 * math.sin(a), 0.26), 0.012, M["thatch"], 5)
            pole(coll, f"Peg{k}", (x, y, 0.05), (x, y, 0.22), 0.035, M["wood"], 7)
    else:
        turned(coll, "Rim", (1.5, 1.5), [(0.16, 1.6), (0.165, 1.66), (0.24, 1.66), (0.245, 1.58)], M["metal"], N, math.pi / N)
        turned(coll, "VentNeck", (1.5, 1.5), [(1.0, 0.33), (1.05, 0.33), (1.06, 0.2), (1.2, 0.2), (1.2, 0)], M["metal"], N, math.pi / N)
        turned(coll, "VentCap", (1.5, 1.5), [(1.18, 0.31), (1.21, 0.31), (1.31, 0.07), (1.33, 0)], M["paint"], N, math.pi / N)
        for k in range(6):
            c = pt(2 * k + 0.5, 1.53, 0.4)
            ball(coll, f"Port{k}", tuple(c), (0.1, 0.1, 0.1), M["paint"], 2)


def roof_sawtooth(coll, f, full=True):
    """Workshop roof: three slopes, each with a row of windows on its steep side."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    mat = M["wood"] if ft else M["metal"]
    for k in range(3):
        y0, y1 = k + (-0.06 if k == 0 else 0.03), k + 1.0
        roof_side(coll, f"Tooth{k}", -0.1, 3.1, (y0, 0.1), (y1 - 0.06, 0.62), 2, M, ft, 30 + 3 * k)
        for j, (x, q) in enumerate(((0.0, 1), (3.0, -1))):
            gable_slab(coll, f"Cheek{k}{j}", x, q, ((y0 + 0.06, 0.1), (y1 - 0.02, 0.1), (y1 - 0.02, 0.6)), M["plaster"] if ft else M["accent"])
        timber(coll, f"Sill{k}", (-0.06, y1 - 0.09, 0.1), (3.06, y1 + 0.02, 0.28), mat, 0, 2, k, 0.012)
        timber(coll, f"Head{k}", (-0.12, y1 - 0.09, 0.58), (3.12, y1 + 0.035, 0.75), M["wood"] if ft else M["paint"], 0, 2, k, 0.018)
        for i in range(6):
            x = 0.03 + i * 0.588
            timber(coll, f"Mullion{k}{i}", (x - 0.03, y1 - 0.08, 0.27), (x + 0.03, y1 + 0.015, 0.59), mat, 2, 1, i, 0.008)
            if i < 5:
                glow(coll, f"Pane{k}{i}", (x + 0.028, y1 - 0.075, 0.275), (x + 0.56, y1 - 0.004, 0.585), M["glass"])
                box(coll, f"Bar{k}{i}", (x + 0.028, y1 - 0.02, 0.42), (x + 0.56, y1 + 0.006, 0.445), mat)
        if ft:
            saddle_poles(coll, f"Saddle{k}", (0.6, 1.5, 2.4), y1 - 0.06, 0.72, M)
    if not ft:
        for k in range(3):
            pole(coll, f"Pipe{k}", (2.6, k + 0.5, 0.35), (2.6, k + 0.5, 0.72), 0.06, M["metal"], 8)
            turned(coll, f"PipeCap{k}", (2.6, k + 0.5), [(0.7, 0.1), (0.72, 0.1), (0.77, 0.03), (0.78, 0)], M["paint"], 8)


def roof_garden(coll, f, full=True):
    """Garden on a flat roof: a log rim round grass, bushes and a log bench, or square beds along a plank walk."""
    M = mats(f)
    ft = f == "Folktails"
    if not roof_base(coll, f, M, ft, full):
        return
    box(coll, "Deck", (0.07, 0.07, 0.02), (2.93, 2.93, 0.12), M["plank"])
    box(coll, "Soil", (0.1, 0.1, 0.115), (2.9, 2.9, 0.17), M["dirt"])
    if ft:
        for j, c in enumerate((0.08, 2.92)):
            for k, z in enumerate((0.17, 0.3)):
                e = 0.05 * (k % 2)
                pole(coll, f"RimX{j}{k}", (-0.04 + e, c, z), (3.04 - e, c, z), 0.072, M["wood"], 8)
                pole(coll, f"RimY{j}{k}", (c, 0.1, z), (c, 2.9, z), 0.068, M["wood"], 8)
        for k, (x, y) in enumerate(((0.07, 0.07), (2.93, 0.07), (0.07, 2.93), (2.93, 2.93))):
            pole(coll, f"Corner{k}", (x, y, 0.06), (x, y, 0.5), 0.105, M["wood"], 9)
        for k, (x, y, r, h) in enumerate(((0.55, 0.55, 0.34, 0.36), (2.45, 0.5, 0.29, 0.3), (0.5, 2.45, 0.32, 0.42), (2.45, 2.45, 0.37, 0.46), (1.5, 2.5, 0.27, 0.3), (0.42, 1.5, 0.21, 0.22), (2.6, 1.5, 0.21, 0.24))):
            c, R = (x, y, 0.15 + h * 0.35), (r, r, h * 0.65)
            tuft(coll, f"Shrub{k}", c, R, M["leaf"], 800 + k)
            if k in (1, 2, 4, 5):
                dotted(coll, f"Bloom{k}_", c, R, 7, 0.05, [M["cap"], M["plaster"]] if k % 2 else [M["plaster"]], k)
        for k, (x, y, r) in enumerate(((1.5, 0.35, 0.17), (1.32, 0.68, 0.15), (1.62, 0.98, 0.16), (1.4, 1.9, 0.14), (1.75, 2.05, 0.13))):
            rock(coll, f"Step{k}", (x, y, 0.15), (r, r * 0.85, 0.06), M["plaster"], 820 + k, k, 0.6)
        for k, x in enumerate((1.1, 1.9)):
            pole(coll, f"BenchLeg{k}", (x, 1.45, 0.14), (x, 1.45, 0.33), 0.1, M["wood"], 9)
        for k in range(2):
            timber(coll, f"BenchTop{k}", (0.95, 1.31 + 0.145 * k, 0.325), (2.05, 1.445 + 0.145 * k, 0.375), M["woodlight"], 0, 1, k, 0.012)
    else:
        for j, c in enumerate((0.0, 2.9)):
            timber(coll, f"RimX{j}", (0.0, c, 0.09), (3.0, c + 0.1, 0.34), M["paint"], 0, 2, j, 0.02)
            timber(coll, f"RimY{j}", (c, 0.09, 0.09), (c + 0.1, 2.91, 0.335), M["paint"], 1, 2, j, 0.02)
            for k in range(1, 3):
                for a in (0, 1):
                    m = (k - 0.035, c - 0.014, 0.08) if a else (c - 0.014, k - 0.035, 0.08)
                    x = (k + 0.035, c + 0.114, 0.352) if a else (c + 0.114, k + 0.035, 0.352)
                    timber(coll, f"Clamp{j}{k}{a}", m, x, M["metal"], 2, 1, k, 0.01)
        for k, (x, y) in enumerate(((0.05, 0.05), (2.95, 0.05), (0.05, 2.95), (2.95, 2.95))):
            timber(coll, f"Corner{k}", (x - 0.075, y - 0.075, 0.05), (x + 0.075, y + 0.075, 0.42), M["metal"], 2, 1, k, 0.02)
        for k in range(14):
            timber(coll, f"Walk{k}", (1.16, 0.12 + 0.197 * k, 0.15), (1.84, 0.3 + 0.197 * k, 0.205), M["woodlight"], 0, 1, k, 0.012)
        for k, (x, y, h) in enumerate(((0.6, 0.6, 0.3), (2.4, 0.6, 0.3), (0.6, 1.5, 0.18), (2.4, 1.5, 0.18), (0.6, 2.4, 0.42), (2.4, 2.4, 0.42))):
            clip(coll, f"Shrub{k}", (x - 0.33, y - 0.33, 0.14), (x + 0.33, y + 0.33, 0.17 + h), M["leaf"], 800 + k, 0.01, 0.04, 0.3)
            if k in (2, 3):
                for a, (u, v) in enumerate(((-0.15, -0.12), (0.12, 0.02), (-0.1, 0.17), (0.16, -0.2), (0.18, 0.2))):
                    timber(coll, f"Bloom{k}{a}", (x + u - 0.035, y + v - 0.035, 0.31), (x + u + 0.035, y + v + 0.035, 0.385), M["plaster"], 0, 1, a, 0.012)
            if k > 3:
                clip(coll, f"ShrubTop{k}", (x - 0.2, y - 0.2, 0.56), (x + 0.2, y + 0.2, 0.75), M["leaf"], 810 + k, 0.008, 0.035, 0.25)
        for k in range(2):
            timber(coll, f"BenchTop{k}", (1.12, 2.32 + 0.14 * k, 0.4), (1.88, 2.45 + 0.14 * k, 0.45), M["woodlight"], 0, 1, k, 0.012)
        for k, x in enumerate((1.24, 1.76)):
            timber(coll, f"BenchLeg{k}", (x - 0.035, 2.35, 0.19), (x + 0.035, 2.56, 0.405), M["metal"], 2, 1, k, 0.012)


def keg(coll, name, c, M, z=0.0, r=0.13, h=0.34):
    """Stave barrel with two hoops and a lid."""
    turned(coll, name, c, [(z, r * 0.82), (z + h * 0.5, r), (z + h, r * 0.82), (z + h, r * 0.72), (z + h - 0.02, 0)], M["woodlight"], 10)
    for k, t in enumerate((0.16, 0.74)):
        q = r * (0.82 + 0.18 * (1 - abs(2 * t - 1))) + 0.008
        turned(coll, f"{name}Hoop{k}", c, [(z + h * t, q - 0.02), (z + h * t + 0.004, q), (z + h * t + 0.036, q), (z + h * t + 0.04, q - 0.02)], M["metal"], 10)


def basket(coll, name, c, z, M, fill, seed, r=0.14):
    """Woven basket heaped with round fruit."""
    turned(coll, name, c, [(z, r * 0.7), (z + 0.11, r), (z + 0.125, r * 1.04), (z + 0.13, r * 0.86), (z + 0.1, 0)], M["thatch"], 10)
    turned(coll, name + "Band", c, [(z + 0.05, r * 0.86), (z + 0.062, r * 0.91), (z + 0.074, r * 0.93)], M["wood"], 10)
    rnd = random.Random(seed)
    for k in range(9):
        a = k * 2.39996
        d = r * 0.62 * math.sqrt(k / 8)
        ball(coll, f"{name}Fruit{k}", (c[0] + d * math.cos(a), c[1] + d * math.sin(a), z + 0.14 - d * 0.35 + rnd.uniform(-0.008, 0.008)), (0.042, 0.042, 0.04), fill, 1)


def jar(coll, name, c, z, M, fill, h=0.17, r=0.045):
    turned(coll, name, c, [(z, r * 0.8), (z + 0.02, r), (z + h * 0.7, r), (z + h * 0.82, r * 0.55), (z + h, r * 0.55), (z + h, 0)], fill, 8)
    turned(coll, name + "Lid", c, [(z + h - 0.01, r * 0.66), (z + h + 0.025, r * 0.66), (z + h + 0.03, 0)], M["wood"], 8)


def pergola(coll, f, full=True):
    """Vine pergola: log posts under round rafters with leaves, grapes and a bench."""
    M = mats(f)
    top = 0.92
    posts = [(0.15, 0.15), (1.85, 0.15), (0.15, 1.85), (1.85, 1.85)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        pole(coll, f"Post{i}", (x, y, 0.0), (x, y, top), 0.072, M["wood"], 9, 0.058)
        for k in range(3):
            a = k * 2.1 + i
            rock(coll, f"Foot{i}{k}", (x + 0.07 * math.cos(a), y + 0.07 * math.sin(a), 0), (0.065, 0.055, 0.09), M["plaster"], 500 + 4 * i + k, a)
    for i, y in enumerate((0.15, 1.85) if full else (0.15,)):
        pole(coll, f"Beam{i}", (-0.02, y, top - 0.03), (2.02, y, top - 0.03), 0.062, M["wood"], 8)
    if not full:
        return
    for i, (x, y) in enumerate(posts):
        rope_wrap(coll, f"Tie{i}", (x, y), top - 0.21, 0.064, 3, M)
        strut(coll, f"Knee{i}", (x, y, top - 0.3), (x + (0.24 if x < 1 else -0.24), y, top - 0.05), 0.045, 0.045, M["wood"])
    for k in range(7):
        x = 0.12 + k * 0.293
        pole(coll, f"Rafter{k}", (x, 0.0, top + 0.05 + 0.006 * (k % 2)), (x, 2.0, top + 0.05 + 0.006 * (k % 2)), 0.032, M["woodlight"], 7)
    for i, (x, y) in enumerate(((0.15, 0.15), (1.85, 1.85))):  # vine stems up two posts
        sweep(coll, f"Stem{i}", [(x + 0.078 * math.cos(t * 7.5 + i), y + 0.078 * math.sin(t * 7.5 + i), t * (top - 0.02)) for t in [j / 14 for j in range(15)]], 0.018, M["wood"], 5)
        for k, z in enumerate((0.14, 0.42, 0.74)):
            a = k * 2.3 + i
            tuft(coll, f"Vine{i}{k}", (x + 0.07 * math.cos(a), y + 0.07 * math.sin(a), z), (0.11, 0.11, 0.11), M["leaf"], 510 + 5 * i + k, 9, -0.9)
    for k, (x, y, r) in enumerate(((0.3, 0.3, 0.28), (0.68, 0.34, 0.24), (0.36, 0.72, 0.2), (1.66, 1.68, 0.3), (1.25, 1.66, 0.25), (1.66, 1.25, 0.22), (1.05, 0.2, 0.18), (0.2, 1.2, 0.16))):
        tuft(coll, f"Canopy{k}", (x, y, top + 0.1), (r, r * 0.9, 0.09), M["leaf"], 520 + k, 16, -0.4, 0.1)
        if k % 2 == 0:
            dotted(coll, f"Bloom{k}", (x, y, top + 0.1), (r, r * 0.9, 0.09), 4, 0.04, [M["cap"], M["plaster"]], k)
    for k, (x, y) in enumerate(((0.66, 0.56), (0.5, 0.2), (1.4, 1.5), (1.56, 1.85))):  # hanging fruit
        for j in range(5):
            ball(coll, f"Grape{k}{j}", (x + 0.028 * ((j % 3) - 1) * (j < 3) + 0.016 * (j == 3) - 0.014 * (j == 4), y, top - 0.02 - 0.034 * (j // 3) - 0.03 * (j == 4)), (0.03, 0.03, 0.03), M["barkred"], 1)
    for k in range(2):
        timber(coll, f"BenchTop{k}", (0.5, 1.5 + 0.135 * k, 0.25), (1.5, 1.628 + 0.135 * k, 0.3), M["woodlight"], 0, 1, k, 0.012)
    for k, x in enumerate((0.64, 1.36)):
        pole(coll, f"BenchLeg{k}", (x, 1.62, 0), (x, 1.62, 0.26), 0.085, M["wood"], 9)


def pergola_it(coll, f, full=True):
    """Steel pergola: pipe posts, girders, planks, a lamp and a clipped hedge with a bench."""
    M = mats(f)
    top = 0.9
    posts = [(0.12, 0.12), (1.88, 0.12), (0.12, 1.88), (1.88, 1.88)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        pole(coll, f"Pipe{i}", (x, y, 0), (x, y, top - 0.08), 0.052, M["metal"], 9)
        turned(coll, f"Base{i}", (x, y), [(0, 0.11), (0.05, 0.11), (0.06, 0.07), (0.1, 0.06)], M["paint"], 8)
        turned(coll, f"Collar{i}", (x, y), [(top - 0.24, 0.05), (top - 0.235, 0.072), (top - 0.19, 0.072), (top - 0.185, 0.05)], M["paint"], 8)
    if not full:
        return
    for i, y in enumerate((0.12, 1.88)):
        timber(coll, f"Girder{i}", (-0.02, y - 0.04, top - 0.115), (2.02, y + 0.04, top - 0.005), M["paint"], 0, 1, i, 0.012)
        for k, z in enumerate((top - 0.118, top - 0.018)):
            timber(coll, f"Flange{i}{k}", (-0.01, y - 0.065, z), (2.01, y + 0.065, z + 0.022), M["metal"], 0, 1, k, 0.006)
    for i, x in enumerate((0.12, 1.88)):
        timber(coll, f"Cross{i}", (x - 0.03, 0.185, top - 0.09), (x + 0.03, 1.815, top - 0.025), M["metal"], 1, 2, i, 0.01)
    for i, (x, y) in enumerate(posts):
        strut(coll, f"Brace{i}", (x, y, top - 0.36), (x + (0.26 if x < 1 else -0.26), y, top - 0.1), 0.04, 0.04, M["metal"])
    for k in range(5):
        y = 0.27 + k * 0.365
        timber(coll, f"Board{k}", (0.02, y - 0.095, top - 0.003), (1.98, y + 0.095, top + 0.047), M["woodlight"], 0, 2, k, 0.012)
        for j, x in enumerate((0.12, 1.88)):
            ball(coll, f"Rivet{k}{j}", (x, y, top + 0.05), (0.022, 0.022, 0.014), M["metal"], 1)
    steel_tub(coll, 0.3, 1.66, 1.7, 1.94, 0.2, M, "Trough")
    for k, x in enumerate((0.55, 1.0, 1.45)):
        clip(coll, f"Hedge{k}", (x - 0.2, 1.7, 0.17), (x + 0.2, 1.9, 0.36 + 0.09 * (k == 1)), M["leaf"], 530 + k, 0.007, 0.03, 0.18)
    for k in range(2):
        timber(coll, f"BenchTop{k}", (0.55, 1.3 + 0.13 * k, 0.24), (1.45, 1.42 + 0.13 * k, 0.285), M["woodlight"], 0, 1, k, 0.012)
    for k, x in enumerate((0.66, 1.34)):
        timber(coll, f"BenchLeg{k}", (x - 0.025, 1.33, 0), (x + 0.025, 1.52, 0.25), M["metal"], 2, 1, k, 0.01)
    pole(coll, "LampRod", (1.0, 0.99, top - 0.18), (1.0, 0.99, top), 0.012, M["metal"], 5)
    lantern(coll, "Lamp", 1.0, 0.99, top - 0.52, M, False)


def deck(coll, f, full=True):
    """Raised garden deck on log stilts with knee braces, plank floor, pots and undergrowth."""
    M = mats(f)
    legs = [(0.12, 0.12), (1.88, 0.12), (0.12, 1.88), (1.88, 1.88), (1.0, 0.12), (1.0, 1.88)]
    for i, (x, y) in enumerate(legs if full else legs[:4]):
        pole(coll, f"Leg{i}", (x, y, 0), (x, y, 0.83), 0.095, M["wood"], 9, 0.08)
    if not full:
        timber(coll, "Joist", (0.0, 0.05, 0.8), (2.0, 0.19, 0.9), M["wood"], 0, 2, 0, 0.018)
        return
    for j, y in enumerate((0.12, 1.88)):
        timber(coll, f"Joist{j}", (0.0, y - 0.075, 0.785), (2.0, y + 0.075, 0.9), M["wood"], 0, 2, j, 0.018)
    for i, (x, y) in enumerate(legs[:4]):
        strut(coll, f"Knee{i}", (x, y, 0.44), (x + (0.32 if x < 1 else -0.32), y, 0.8), 0.055, 0.055, M["wood"])
        rope_wrap(coll, f"Rope{i}", (x, y), 0.66, 0.086, 3, M)
    for k in range(8):
        y = 0.125 + k * 0.25
        timber(coll, f"Plank{k}", (-0.004 * (k % 2), y - 0.119, 0.895 + 0.003 * (k % 2)), (2.0, y + 0.119, 0.977 + 0.003 * (k % 2)), M["woodlight"], 0, 2, k, 0.014)
    for i, (x, y) in enumerate(legs[:4]):
        for k, (z, r) in enumerate(((0.11, 0.17), (0.34, 0.11))):
            tuft(coll, f"Ivy{i}{k}", (x, y, z), (r, r, r), M["leaf"], 60 + 2 * i + k, 10, -0.65)
    for k, (x, y, r) in enumerate(((0.95, 1.05, 0.3), (1.3, 0.85, 0.2), (0.65, 0.8, 0.17))):
        tuft(coll, f"Fern{k}", (x, y, r * 0.35), (r, r, r * 0.65), M["leaf"], 65 + k, 16, -0.5)
    for k, (x, y, z) in enumerate(((0.62, 0.55, 0), (1.45, 1.35, 0))):
        toadstool(coll, k, x, y, 0.16, 0.085, M)
    for k, (x, y, r, h) in enumerate(((0.3, 1.7, 0.16, 0.2), (0.62, 1.75, 0.1, 0.13), (1.7, 1.7, 0.17, 0.24), (1.72, 0.3, 0.12, 0.16))):
        turned(coll, f"Pot{k}", (x, y), [(0.977, r * 0.72), (0.977 + h, r), (0.977 + h, r * 0.84), (0.977 + h - 0.03, 0)], M["woodlight"], 9)
        turned(coll, f"PotBand{k}", (x, y), [(0.977 + h - 0.06, r * 0.93), (0.977 + h - 0.045, r * 1.02), (0.977 + h - 0.02, r * 0.99)], M["wood"], 9)
        c = (x, y, 0.977 + h + r * 0.55)
        tuft(coll, f"PotBush{k}", c, (r, r, r), M["leaf"], 70 + k, 11, -0.7)
        dotted(coll, f"PotBloom{k}", c, (r, r, r), 4, 0.035, [M["cap"], M["plaster"]], k)


def deck_it(coll, f, full=True):
    """Steel garden deck: ground beams, riveted columns, a plate floor with rails of planters below and above."""
    M = mats(f)
    for i, x in enumerate((0.15, 1.85)):
        timber(coll, f"Beam{i}", (x - 0.075, 0.0, 0.0), (x + 0.075, 2.0, 0.09), M["metal"], 1, 1, i, 0.018)
        for j, y in enumerate((0.15, 1.0, 1.85) if full else (0.15,)):
            timber(coll, f"Column{i}{j}", (x - 0.055, y - 0.055, 0.085), (x + 0.055, y + 0.055, 0.82), M["paint"], 2, 1, j, 0.014)
            timber(coll, f"Shoe{i}{j}", (x - 0.072, y - 0.072, 0.088), (x + 0.072, y + 0.072, 0.17), M["metal"], 2, 1, j, 0.012)
    if not full:
        return
    for i, x in enumerate((0.15, 1.85)):
        timber(coll, f"Girder{i}", (x - 0.06, 0.02, 0.8), (x + 0.06, 1.98, 0.895), M["metal"], 1, 2, i, 0.015)
        for j, (y0, y1) in enumerate(((0.21, 0.94), (1.06, 1.79))):
            strut(coll, f"Diag{i}{j}", (x, y0 if j == 0 else y1, 0.2), (x, y1 if j == 0 else y0, 0.78), 0.035, 0.035, M["metal"])
    for k in range(5):
        x = 0.2 + 0.4 * k
        timber(coll, f"Plate{k}", (max(x - 0.198, 0.035), 0.02, 0.892), (min(x + 0.198, 1.965), 1.98, 0.955), M["paint"], 1, 2, k, 0.01)
    for j, y in enumerate((0.0, 1.93)):
        timber(coll, f"EdgeX{j}", (0.0, y, 0.875), (2.0, y + 0.07, 0.98), M["metal"], 0, 2, j, 0.014)
    for j, x in enumerate((0.0, 1.93)):
        timber(coll, f"EdgeY{j}", (x, 0.07, 0.878), (x + 0.07, 1.93, 0.977), M["metal"], 1, 2, j, 0.014)
    for k, (x, y) in enumerate(((x, y) for x in (0.12, 0.7, 1.3, 1.88) for y in (0.035, 1.965))):
        ball(coll, f"Rivet{k}", (x, y, 0.983), (0.022, 0.022, 0.014), M["metal"], 1)
    for i, (x, y) in enumerate(((0.19, 0.57), (1.81, 1.43))):  # planter boxes bolted to the girders
        timber(coll, f"Hang{i}", (x - 0.13, y - 0.2, 0.55), (x + 0.13, y + 0.2, 0.7), M["metal"], 1, 1, i, 0.018)
        for j, dy in enumerate((-0.15, 0.15)):
            pole(coll, f"HangRod{i}{j}", (x, y + dy, 0.69), (x, y + dy, 0.89), 0.012, M["metal"], 5)
        clip(coll, f"HangLeaf{i}", (x - 0.11, y - 0.18, 0.68), (x + 0.11, y + 0.18, 0.8), M["leaf"], 540 + i, 0.006, 0.025, 0.15)
    for k, (x, y, r, h) in enumerate(((0.35, 1.68, 0.14, 0.18), (0.66, 1.72, 0.1, 0.12), (1.68, 1.68, 0.16, 0.2), (1.7, 0.32, 0.11, 0.14))):
        timber(coll, f"Tub{k}", (x - r, y - r, 0.953), (x + r, y + r, 0.953 + h), M["metal"], 2, 2, k, 0.02)
        timber(coll, f"TubFace{k}", (x - r * 0.72, y - r - 0.012, 0.975), (x + r * 0.72, y - r + 0.02, 0.953 + h - 0.025), M["paint"], 0, 1, k, 0.008)
        clip(coll, f"TubLeaf{k}", (x - r * 0.85, y - r * 0.85, 0.953 + h - 0.01), (x + r * 0.85, y + r * 0.85, 0.953 + h + r * 1.5), M["leaf"], 550 + k, 0.007, 0.03, 0.16)


def _stall_slots(coll):
    for i, (x, y) in enumerate([(0.4, 0.75), (0.8, 0.75), (1.2, 0.75), (1.6, 0.75), (1.0, 0.4), (1.4, 0.4)]):
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.0), (x, 1.2, 0))  # second row waits behind the counter queue: 6 = capacity
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def stall(coll, f, full=True):
    """Berry stall: plank counter with fruit baskets, thatched awning on log posts, shelf of jam jars."""
    M = mats(f)
    posts = [(0.1, 1.15), (1.9, 1.15), (0.1, 1.9), (1.9, 1.9)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        pole(coll, f"Post{i}", (x, y, 0), (x, y, (1.31 if y < 1.5 else 1.55) if full else 0.8), 0.055, M["wood"], 9, 0.048)
    boards(coll, "Front", 0.14, 1.86, 0.03, 0.53, 8, M["woodlight"], False, 1.07, 1.13)
    for j, x in enumerate((0.14, 1.8)):
        timber(coll, f"Side{j}", (x, 1.12, 0.03), (x + 0.06, 1.36, 0.53), M["woodlight"], 1, 2, j, 0.012)
    if not full:
        return
    timber(coll, "CounterTop", (0.04, 1.0, 0.53), (1.96, 1.4, 0.6), M["wood"], 0, 3, 0, 0.018)
    for i, x in enumerate((0.45, 1.0, 1.55)):
        basket(coll, f"Basket{i}", (x, 1.2), 0.6, M, M["barkred"] if i != 1 else M["cap"], 70 + i)
    for i, x in enumerate((0.1, 1.9)):
        strut(coll, f"Rafter{i}", (x, 0.92, 1.25), (x, 2.0, 1.56), 0.05, 0.06, M["wood"])
    pole(coll, "Lintel", (0.02, 1.15, 1.29), (1.98, 1.15, 1.29), 0.035, M["wood"], 7)
    roof_side(coll, "Roof", -0.05, 2.05, (0.85, 1.24), (2.05, 1.58), 3, M, True, 570)
    for k in range(8):  # scalloped cloth under the eave
        x = 0.14 + k * 0.245
        slab(coll, f"Flag{k}", [(x - 0.11, 1.32), (x + 0.11, 1.32), (x + 0.11, 1.27), (x, 1.21), (x - 0.11, 1.27)], 0.9, 0.925, M["cap"] if k % 2 else M["plaster"])
    for k, x in enumerate((0.25, 1.75)):
        timber(coll, f"ShelfLeg{k}", (x - 0.035, 1.77, 0.0), (x + 0.035, 1.84, 0.62), M["wood"], 2, 1, k, 0.012)
    timber(coll, "Shelf", (0.2, 1.7, 0.6), (1.8, 1.9, 0.65), M["woodlight"], 0, 2, 0, 0.012)
    for i, x in enumerate((0.42, 0.66, 0.9, 1.18, 1.42, 1.62)):
        jar(coll, f"Jar{i}", (x, 1.8), 0.645, M, M["cap"] if i % 3 == 0 else M["plaster"] if i % 3 == 1 else M["paint"], 0.15 + 0.03 * (i % 2))
    tuft(coll, "Bush", (1.75, 0.25, 0.13), (0.19, 0.19, 0.19), M["leaf"], 75, 14, -0.6)
    dotted(coll, "Berry", (1.75, 0.25, 0.13), (0.19, 0.19, 0.19), 6, 0.035, [M["barkred"]], 3)
    _stall_slots(coll)


def stall_it(coll, f, full=True):
    """Iron Teeth berry kiosk: riveted counter, plank roof, a sign with a gear and crates of fruit."""
    M = mats(f)
    timber(coll, "Kiosk", (0.1, 1.2, 0), (1.9, 1.95, 0.56), M["metal"], 0, 3, 0, 0.022)
    for k, x in enumerate((0.16, 0.74, 1.32)):
        timber(coll, f"Panel{k}", (x, 1.182, 0.08), (x + 0.52, 1.215, 0.5), M["paint"], 0, 1, k, 0.012)
    if not full:
        return
    timber(coll, "Counter", (0.04, 1.08, 0.555), (1.96, 1.46, 0.645), M["woodlight"], 0, 3, 0, 0.018)
    for k in range(9):
        timber(coll, f"Back{k}", (0.1 + k * 0.2, 1.86, 0.56), (0.3 + k * 0.2, 1.93 + 0.012 * (k % 2), 1.38), M["paint"], 2, 1, k, 0.01)
    for i, x in enumerate((0.11, 1.89)):
        pole(coll, f"Pole{i}", (x, 1.17, 0.64), (x, 1.17, 1.33), 0.035, M["metal"], 8)
        timber(coll, f"BackPost{i}", (x - 0.045, 1.87, 0.5), (x + 0.045, 1.96, 1.47), M["metal"], 2, 1, i, 0.012)
        strut(coll, f"Rafter{i}", (x, 0.99, 1.28), (x, 1.99, 1.48), 0.05, 0.055, M["metal"])
    roof_side(coll, "Roof", -0.05, 2.05, (0.95, 1.29), (2.05, 1.51), 2, M, False, 580)
    for k, x in enumerate((0.0, 0.66, 1.34, 2.0)):
        strut(coll, f"Seam{k}", (x, 0.98, 1.39), (x, 2.02, 1.6), 0.035, 0.035, M["metal"])
    for k, x in enumerate((0.72, 1.28)):
        pole(coll, f"SignLeg{k}", (x, 1.93, 1.45), (x, 1.93, 1.66), 0.016, M["metal"], 5)
    timber(coll, "Sign", (0.6, 1.895, 1.62), (1.4, 1.955, 1.84), M["paint"], 0, 2, 0, 0.015)
    pole(coll, "SignGear", (1.0, 1.9, 1.73), (1.0, 1.86, 1.73), 0.075, M["cap"], 10)
    for i, x in enumerate((0.35, 0.85, 1.35)):
        timber(coll, f"Crate{i}", (x, 1.17, 0.64), (x + 0.3, 1.41, 0.76), M["metal"], 0, 1, i, 0.015)
        for j in range(8):
            ball(coll, f"Load{i}{j}", (x + 0.05 + 0.067 * (j % 4), 1.23 + 0.11 * (j // 4), 0.775 + 0.006 * (j % 3)), (0.038, 0.038, 0.035), M["cap"] if i != 1 else M["plaster"], 1)
    pole(coll, "ScalePost", (1.79, 1.28, 0.64), (1.79, 1.28, 0.9), 0.014, M["metal"], 5)
    pole(coll, "ScaleBar", (1.7, 1.28, 0.89), (1.88, 1.28, 0.89), 0.01, M["metal"], 5)
    for k, x in enumerate((1.71, 1.87)):
        pole(coll, f"ScaleCord{k}", (x, 1.28, 0.79), (x, 1.28, 0.89), 0.004, M["metal"], 4)
        turned(coll, f"ScalePan{k}", (x, 1.28), [(0.775, 0.03), (0.79, 0.055), (0.8, 0.052), (0.79, 0)], M["paint"], 8)
    _stall_slots(coll)


def tonic_bar(coll, f, full=True):
    """2x2x1 bar: panelled counter, stools, shelves of bottles under a gable roof; a keg, or a powered mixer tank."""
    M = mats(f)
    ft = f == "Folktails"
    for i, x in enumerate((0.1, 1.9)):
        if ft:
            pole(coll, f"Post{i}", (x, 1.9, 0), (x, 1.9, 1.45 if full else 0.7), 0.065, M["wood"], 9)
        else:
            timber(coll, f"Post{i}", (x - 0.05, 1.85, 0.012), (x + 0.05, 1.95, 1.45 if full else 0.7), M["metal"], 2, 1, i, 0.014)
    h = 0.8 if full else 0.4
    if ft:
        boards(coll, "CounterFront", 0.17, 1.83, 0.02, h, 8, M["woodlight"], False, 1.2, 1.26)
    else:
        timber(coll, "CounterFront", (0.17, 1.2, 0.02), (1.83, 1.27, h), M["paint"], 0, 3, 0, 0.012)
    for j, x in enumerate((0.15, 1.77)):
        timber(coll, f"CounterSide{j}", (x, 1.215, 0.02), (x + 0.08, 1.6, h - 0.004), M["wood"] if ft else M["metal"], 1, 2, j, 0.012)
    if not full:
        return
    plinth(coll, f, 0.0, 1.05, 2.0, 2.0)
    for k, x in enumerate((0.16, 0.71, 1.29, 1.84)):
        timber(coll, f"Stile{k}", (x - 0.035, 1.182, 0.05), (x + 0.035, 1.215, 0.79), M["wood"] if ft else M["metal"], 2, 1, k, 0.01)
    timber(coll, "CounterTop", (0.08, 1.13, 0.8), (1.92, 1.66, 0.87), M["wood"] if ft else M["woodlight"], 0, 3, 0, 0.018)
    for i, x in enumerate((0.5, 1.0, 1.5)):
        jar(coll, f"Glass{i}", (x, 1.35), 0.87, M, M["glass"], 0.1, 0.035)
    timber(coll, "Back", (0.16, 1.93, 0.55), (1.84, 1.975, 1.3), M["woodlight"] if ft else M["paint"], 0, 4, 2, 0.008)
    for j, z in enumerate((0.9, 1.11)):
        timber(coll, f"Shelf{j}", (0.18, 1.83, z), (1.82, 1.945, z + 0.03), M["wood"] if ft else M["metal"], 0, 1, j, 0.006)
        for i in range(8):
            x = 0.3 + i * 0.2 + 0.03 * (j % 2)
            jar(coll, f"Bottle{j}{i}", (x, 1.885), z + 0.028, M, M["cap"] if (i + j) % 3 == 0 else M["glass"] if (i + j) % 3 == 1 else M["paint"], 0.12 + 0.02 * ((i + j) % 2), 0.035)
    pole(coll, "Beam", (0.0, 1.9, 1.37), (2.0, 1.9, 1.37), 0.05, M["wood"] if ft else M["metal"], 8)
    braces(coll, "Brace", [(0.1, 1.9), (1.9, 1.9)], 1.32, M, ft, 0.2)
    for j, y in enumerate((0.62, 2.18)):
        roof_side(coll, f"Slope{j}", -0.12, 2.12, (y, 1.33), (1.4, 1.77), 3, M, ft, 590 + 5 * j)
    for k, x in enumerate((0.1, 1.9)):  # front struts carry the eave
        strut(coll, f"EaveStrut{k}", (x, 1.86, 0.98), (x, 0.82, 1.45), 0.045, 0.045, M["wood"] if ft else M["metal"])
        strut(coll, f"Rafter{k}", (x, 1.4, 1.72), (x, 1.9, 1.42), 0.05, 0.05, M["wood"] if ft else M["metal"])
    if ft:
        pole(coll, "Ridge", (-0.16, 1.4, 1.86), (2.16, 1.4, 1.86), 0.08, M["thatch"], 9)
        saddle_poles(coll, "Saddle", (0.4, 1.0, 1.6), 1.4, 1.9, M)
    else:
        timber(coll, "Ridge", (-0.15, 1.33, 1.8), (2.15, 1.47, 1.88), M["metal"], 0, 1, 0, 0.02)
    for k, x in enumerate((0.7, 1.3)):
        pole(coll, f"SignCord{k}", (x, 0.66, 1.46), (x, 0.66, 1.55), 0.008, M["metal"], 5)
    timber(coll, "Sign", (0.62, 0.63, 1.31), (1.38, 0.69, 1.48), M["woodlight"] if ft else M["paint"], 0, 1, 0, 0.016)
    pole(coll, "SignMark", (1.0, 0.64, 1.395), (1.0, 0.615, 1.395), 0.055, M["cap"], 9)
    for i, x in enumerate((0.5, 1.0, 1.5)):
        if ft:
            pole(coll, f"Stool{i}", (x, 0.95, 0), (x, 0.95, 0.36), 0.085, M["wood"], 9, 0.1)
            turned(coll, f"Seat{i}", (x, 0.95), [(0.355, 0.125), (0.37, 0.135), (0.41, 0.13), (0.42, 0)], M["woodlight"], 10)
        else:
            pole(coll, f"Stool{i}", (x, 0.95, 0), (x, 0.95, 0.38), 0.03, M["metal"], 7)
            turned(coll, f"Foot{i}", (x, 0.95), [(0, 0.11), (0.03, 0.1), (0.05, 0.03)], M["metal"], 9)
            turned(coll, f"Seat{i}", (x, 0.95), [(0.37, 0.11), (0.385, 0.125), (0.415, 0.12), (0.42, 0)], M["paint"], 10)
        slot(coll, f"#Slot#Seat_{i}", (x, 0.95, 0.42), (x, 2.0, 0.42))
    if ft:
        keg(coll, "Keg", (0.2, 0.6), M, 0, 0.15, 0.38)
        pole(coll, "Tap", (0.2, 0.46, 0.14), (0.2, 0.4, 0.14), 0.016, M["metal"], 5)
    else:
        turned(coll, "Tank", (0.2, 0.6), [(0.05, 0.12), (0.09, 0.165), (0.62, 0.165), (0.7, 0.1), (0.71, 0)], M["paint"], 10)
        for k, z in enumerate((0.14, 0.52)):
            turned(coll, f"TankBand{k}", (0.2, 0.6), [(z, 0.155), (z + 0.005, 0.18), (z + 0.045, 0.18), (z + 0.05, 0.155)], M["metal"], 10)
        for k in range(3):
            a = k * math.tau / 3
            pole(coll, f"TankLeg{k}", (0.2 + 0.13 * math.cos(a), 0.6 + 0.13 * math.sin(a), 0), (0.2 + 0.09 * math.cos(a), 0.6 + 0.09 * math.sin(a), 0.08), 0.025, M["metal"], 5)
        glow(coll, "TankLight", (0.17, 0.425, 0.3), (0.23, 0.445, 0.46), M["glass"])
        pole(coll, "MixerShaft", (0.2, 0.6, 0.69), (0.2, 0.6, 0.98), 0.03, M["metal"], 6)
        timber(coll, "Gearbox", (0.09, 0.49, 0.94), (0.31, 0.71, 1.07), M["metal"], 0, 1, 0, 0.02)
        turned(coll, "Flywheel", (0.2, 0.6), [(1.065, 0.14), (1.075, 0.17), (1.115, 0.17), (1.125, 0.14), (1.13, 0)], M["paint"], 12)
        timber(coll, "PowerStub", (0.0, 0.55, 0.0), (0.07, 0.65, 0.12), M["metal"], 0, 1, 0, 0.01)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def lookout(coll, f, full=True):
    """Lookout platform on log stilts with stairs, a rope-tied rail and a thatched shelter at the back."""
    M = mats(f)
    z = 1.05
    stilts = [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85), (2.85, 0.15)]
    for i, (x, y) in enumerate(stilts if full else stilts[:3]):
        pole(coll, f"Stilt{i}", (x, y, 0), (x, y, z - 0.09 if full else 0.7), 0.105, M["wood"], 9, 0.09)
    if not full:
        return
    for j, y in enumerate((1.05, 2.85)):
        timber(coll, f"Joist{j}", (0.02, y - 0.07, z - 0.19), (2.98, y + 0.07, z - 0.075), M["wood"], 0, 2, j, 0.018)
        for k, (x, q) in enumerate(((0.15, 1), (2.85, -1))):
            strut(coll, f"Knee{j}{k}", (x, y, 0.5), (x + q * 0.38, y, z - 0.16), 0.06, 0.06, M["wood"])
    timber(coll, "JoistFront", (2.78, 0.1, z - 0.187), (2.92, 0.98, z - 0.078), M["wood"], 1, 1, 0, 0.018)
    for k in range(8):
        y = 1.0 + k * 0.25 + 0.125
        timber(coll, f"Deck{k}", (0.0 - 0.004 * (k % 2), y - 0.118, z - 0.08), (3.0, y + 0.118, z), M["woodlight"], 0, 3, k, 0.014)
    for k in range(3):
        x = 2.3 + 0.233 * k
        timber(coll, f"Landing{k}", (x + 0.003, 0.0, z - 0.077), (x + 0.231, 0.997, z - 0.003), M["woodlight"], 1, 1, k, 0.014)
    for k in range(8):  # open steps on two stringers
        x = 0.3 + k * 0.25
        timber(coll, f"Step{k}", (x, 0.35, z * (k + 1) / 8 - 0.06), (x + 0.27, 0.95, z * (k + 1) / 8), M["woodlight"], 1, 2, k, 0.012)
    for j, y in enumerate((0.4, 0.9)):
        strut(coll, f"Stringer{j}", (0.33, y, 0.03), (2.34, y, z - 0.1), 0.055, 0.1, M["wood"])
    r = z + 0.42
    rails = [((0.04, 2.96), (2.96, 2.96)), ((0.04, 1.02), (0.04, 2.96)), ((2.96, 0.04), (2.96, 2.96)), ((0.04, 1.02), (2.3, 1.02))]
    for i, (a, b) in enumerate(rails):
        pole(coll, f"Rail{i}", (*a, r + 0.004 * i), (*b, r + 0.004 * i), 0.034, M["woodlight"], 7)
        wire(coll, f"Rope{i}", (*a, z + 0.26), (*b, z + 0.26), 0.07, 0.014, M["thatch"], 10)
    for i, (x, y) in enumerate([(0.04, 1.02), (0.04, 1.98), (0.04, 2.96), (1.5, 2.96), (2.96, 2.96), (2.96, 1.5), (2.96, 0.04), (1.15, 1.02), (2.27, 1.02)]):
        pole(coll, f"Baluster{i}", (x, y, z - 0.03), (x, y, r + 0.06), 0.042, M["wood"], 7)
    for i, x in enumerate((0.15, 2.85)):
        pole(coll, f"RoofPost{i}", (x, 2.85, z), (x, 2.85, 1.9), 0.065, M["wood"], 8)
        pole(coll, f"FrontPost{i}", (x, 1.98, z), (x, 1.98, 1.82), 0.055, M["wood"], 8)
    pole(coll, "EaveBeam", (-0.04, 1.98, 1.8), (3.04, 1.98, 1.8), 0.045, M["wood"], 8)
    pole(coll, "BackBeam", (-0.04, 2.85, 1.86), (3.04, 2.85, 1.86), 0.045, M["wood"], 8)
    roof_side(coll, "RoofFront", -0.1, 3.1, (1.72, 1.74), (2.55, 1.98), 3, M, True, 600)
    roof_side(coll, "RoofBack", -0.1, 3.1, (3.17, 1.8), (2.55, 1.98), 2, M, True, 610)
    pole(coll, "Ridge", (-0.14, 2.55, 2.07), (3.14, 2.55, 2.07), 0.08, M["thatch"], 9)
    saddle_poles(coll, "Saddle", (0.45, 1.5, 2.55), 2.55, 2.1, M)
    for i, p in enumerate([(0.8, 2.45), (1.4, 2.55), (2.4, 2.45)]):
        pole(coll, f"UpStool{i}", (*p, z - 0.01), (*p, z + 0.22), 0.13, M["wood"], 10, 0.12)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], z + 0.22), (p[0], 0.0, z))
    timber(coll, "FrontBench", (0.25, 1.2, z + 0.16), (1.95, 1.42, z + 0.22), M["woodlight"], 0, 2, 0, 0.014)
    for j, x in enumerate((0.35, 1.85)):
        pole(coll, f"FrontBenchLeg{j}", (x, 1.31, z - 0.01), (x, 1.31, z + 0.17), 0.06, M["wood"], 8)
    for j, x in enumerate((0.5, 1.1, 1.7)):
        slot(coll, f"#Slot#Seat_{5 + j}", (x, 1.31, z + 0.22), (x, 0.0, z))
    for i, p in enumerate([(0.8, 1.9), (2.0, 1.9)]):
        log_seat(coll, f"DownLog{i}", p, 0.6, 0.0, M["woodlight"])
        for j, dx in enumerate((-0.17, 0.17)):
            slot(coll, f"#Slot#Seat_{3 + i if j == 0 else 8 + i}", (p[0] + dx, p[1], 0.28), (p[0] + dx, 1.0, 0.28))
    walk_slot(coll, "#Slot#Walk_0", (0.15, 0.55, 0.0), (2.55, 0.55, z))
    walk_slot(coll, "#Slot#Walk_1", (0.15, 0.78, 0.0), (2.6, 0.78, z))
    for i, (x, y) in enumerate(stilts[:4]):
        for k, (h, q) in enumerate(((0.14, 0.17), (0.42, 0.12))):
            tuft(coll, f"Ivy{i}{k}", (x, y, h), (q, q, q * 1.1), M["leaf"], 100 + 2 * i + k, 10, -0.7)
    for k, (x, y) in enumerate(((0.5, 2.2), (2.6, 2.75))):
        tuft(coll, f"RoofMoss{k}", (x, y, 1.95), (0.24, 0.2, 0.07), M["leaf"], 105 + k, 12, -0.3, 0.08)
    lantern(coll, "Lamp", 1.5, 1.98, 1.37, M, True)
    pole(coll, "LampCord", (1.5, 1.98, 1.68), (1.5, 1.98, 1.8), 0.008, M["thatch"], 4)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def lookout_it(coll, f, full=True):
    """Steel watch platform: braced columns, plate deck, pipe rails and a signal mast with lamp and flag."""
    M = mats(f)
    z = 1.05
    cols = [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85), (2.85, 0.15)]
    for i, (x, y) in enumerate(cols if full else cols[:3]):
        timber(coll, f"Column{i}", (x - 0.06, y - 0.06, 0), (x + 0.06, y + 0.06, z - 0.07 if full else 0.7), M["paint"], 2, 1, i, 0.015)
        timber(coll, f"Foot{i}", (x - 0.1, y - 0.1, 0), (x + 0.1, y + 0.1, 0.07), M["metal"], 0, 1, i, 0.015)
    if not full:
        return
    for i, y in enumerate((1.05, 2.85)):
        strut(coll, f"BraceA{i}", (0.2, y - 0.015, 0.12), (2.8, y - 0.015, z - 0.15), 0.045, 0.03, M["metal"])
        strut(coll, f"BraceB{i}", (2.8, y + 0.02, 0.12), (0.2, y + 0.02, z - 0.15), 0.045, 0.03, M["metal"])
    for k in range(6):
        x = 0.25 + 0.5 * k
        timber(coll, f"Plate{k}", (x - 0.248, 1.01, z - 0.075), (x + 0.248, 2.98, z - 0.004), M["paint"], 1, 2, k, 0.01)
    timber(coll, "Landing", (2.3, 0.02, z - 0.078), (2.98, 1.01, z - 0.007), M["paint"], 1, 2, 0, 0.01)
    for j, y in enumerate((0.96, 2.95)):
        timber(coll, f"EdgeX{j}", (0.0, y, z - 0.1), (2.996 if j else 2.3, y + 0.06, z + 0.006), M["metal"], 0, 3, j, 0.014)
    timber(coll, "EdgeLeft", (0.0, 1.02, z - 0.097), (0.06, 2.95, z + 0.003), M["metal"], 1, 2, 0, 0.014)
    timber(coll, "EdgeRight", (2.94, 0.0, z - 0.095), (3.0, 2.95, z + 0.004), M["metal"], 1, 3, 1, 0.014)
    for k in range(7):
        x = 0.3 + k * 0.2857
        timber(coll, f"Step{k}", (x, 0.35, z * (k + 1) / 7 - 0.045), (x + 0.3, 0.95, z * (k + 1) / 7), M["metal"], 1, 2, k, 0.01)
    for j, y in enumerate((0.38, 0.92)):
        strut(coll, f"Stringer{j}", (0.35, y, 0.04), (2.34, y, z - 0.09), 0.035, 0.11, M["paint"])
    for j, (x, h) in enumerate(((0.45, 0.16), (1.35, 0.65), (2.28, z))):
        pole(coll, f"StairPost{j}", (x, 0.34, h - 0.05), (x, 0.34, h + 0.43), 0.018, M["metal"], 6)
    pole(coll, "StairRail", (0.4, 0.34, 0.57), (2.32, 0.34, z + 0.43), 0.024, M["paint"], 7)
    r = z + 0.42
    rails = [((0.04, 2.96), (2.96, 2.96)), ((0.04, 1.02), (0.04, 2.96)), ((2.96, 0.04), (2.96, 2.96)), ((0.04, 1.02), (2.3, 1.02))]
    for i, (a, b) in enumerate(rails):
        pole(coll, f"Rail{i}", (*a, r + 0.003 * i), (*b, r + 0.003 * i), 0.024, M["metal"], 7)
        pole(coll, f"MidRail{i}", (*a, z + 0.22 + 0.003 * i), (*b, z + 0.22 + 0.003 * i), 0.013, M["metal"], 5)
    for i, (x, y) in enumerate([(0.04, 1.02), (0.04, 1.98), (0.04, 2.96), (1.5, 2.96), (2.96, 1.5), (2.96, 0.04), (1.15, 1.02), (2.27, 1.02)]):
        pole(coll, f"Baluster{i}", (x, y, z - 0.02), (x, y, r + 0.03), 0.024, M["metal"], 6)
    pole(coll, "Mast", (2.85, 2.85, z), (2.85, 2.85, 1.86), 0.055, M["metal"], 9)
    lantern(coll, "Lamp", 2.85, 2.85, 1.84, M, False)
    pole(coll, "FlagBar", (2.3, 2.85, 1.8), (2.83, 2.85, 1.8), 0.016, M["metal"], 6)
    slab(coll, "Flag", [(2.34, 1.79), (2.8, 1.79), (2.8, 1.5), (2.57, 1.58), (2.34, 1.5)], 2.838, 2.862, M["paint"])
    pole(coll, "FlagGear", (2.57, 2.84, 1.69), (2.57, 2.82, 1.69), 0.06, M["cap"], 9)
    for i, p in enumerate([(0.8, 2.45), (1.4, 2.55), (2.3, 2.45)]):
        keg(coll, f"UpDrum{i}", p, M, z - 0.01, 0.135, 0.23)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], z + 0.22), (p[0], 0.0, z))
    for j, x in enumerate((0.5, 1.1, 1.7)):
        keg(coll, f"FrontDrum{j}", (x, 1.31), M, z - 0.01, 0.125, 0.23)
        slot(coll, f"#Slot#Seat_{5 + j}", (x, 1.31, z + 0.22), (x, 0.0, z))
    for i, p in enumerate([(0.8, 1.9), (2.0, 1.9)]):
        timber(coll, f"Bench{i}", (p[0] - 0.3, p[1] - 0.12, 0.23), (p[0] + 0.3, p[1] + 0.12, 0.28), M["woodlight"], 0, 1, i, 0.012)
        for j, dx in enumerate((-0.22, 0.22)):
            timber(coll, f"BenchLeg{i}{j}", (p[0] + dx - 0.025, p[1] - 0.09, 0), (p[0] + dx + 0.025, p[1] + 0.09, 0.235), M["metal"], 2, 1, j, 0.01)
        for j, dx in enumerate((-0.17, 0.17)):
            slot(coll, f"#Slot#Seat_{3 + i if j == 0 else 8 + i}", (p[0] + dx, p[1], 0.28), (p[0] + dx, 1.0, 0.28))
    walk_slot(coll, "#Slot#Walk_0", (0.15, 0.55, 0.0), (2.55, 0.55, z))
    walk_slot(coll, "#Slot#Walk_1", (0.15, 0.78, 0.0), (2.6, 0.78, z))
    timber(coll, "Planter", (0.16, 2.55, z - 0.01), (0.52, 2.9, z + 0.14), M["metal"], 0, 1, 0, 0.02)
    clip(coll, "PlanterLeaf", (0.2, 2.59, z + 0.12), (0.48, 2.86, z + 0.38), M["leaf"], 620, 0.007, 0.03, 0.15)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def gym(coll, f, full=True):
    """Open gym hall: framed posts, grindstones, scratching posts, the tail-painting chair with its decal board,
    a jogging lane; Folktails rest on a bench, Iron Teeth lift weights."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wood"] if ft else M["metal"]
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.06)
    cols = [(0.1, 0.1), (2.9, 0.1), (0.1, 2.9), (2.9, 2.9), (1.5, 2.9)]
    for i, (x, y) in enumerate(cols if full else cols[:3]):
        h = 1.98 if full else 0.8
        if ft:
            pole(coll, f"Post{i}", (x, y, 0.05), (x, y, h), 0.085, M["wood"], 9, 0.072)
            turned(coll, f"Foot{i}", (x, y), [(0.05, 0.13), (0.14, 0.11), (0.17, 0.07)], M["plaster"], 8, i)
        else:
            timber(coll, f"Post{i}", (x - 0.065, y - 0.065, 0.05), (x + 0.065, y + 0.065, h), M["paint"], 2, 1, i, 0.016)
            timber(coll, f"Foot{i}", (x - 0.095, y - 0.095, 0.05), (x + 0.095, y + 0.095, 0.2), M["metal"], 2, 1, i, 0.016)
    if not full:
        return
    if ft:
        for k in range(8):
            y = 0.22 + k * 0.265
            timber(coll, f"Mat{k}", (0.2, y, 0.058), (2.8, y + 0.262, 0.09), M["woodlight"], 0, 3, k, 0.008)
    else:
        for k in range(4):
            x = 0.2 + k * 0.65
            timber(coll, f"Mat{k}", (x + 0.004, 0.22, 0.058), (x + 0.646, 2.34, 0.09), M["paint"], 1, 2, k, 0.01)
    frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 2.0, M, ft)
    for k, x in enumerate((0.75, 1.5, 2.25)):
        pole(coll, f"Rafter{k}", (x, 0.02, 1.945), (x, 2.98, 1.945), 0.042, frame, 8)
    braces(coll, "Brace", [(0.1, 0.1), (2.9, 0.1), (0.1, 2.9), (2.9, 2.9)], 1.88, M, ft, 0.25)
    for i, x in enumerate((0.45, 1.0)):  # grindstones on A-frames with a crank
        for j, dx in enumerate((-0.085, 0.085)):
            strut(coll, f"LegA{i}{j}", (x + dx, 0.48, 0.07), (x + dx, 0.65, 0.57), 0.045, 0.045, frame)
            strut(coll, f"LegB{i}{j}", (x + dx, 0.82, 0.07), (x + dx, 0.65, 0.57), 0.045, 0.045, frame)
        pole(coll, f"Axle{i}", (x - 0.13, 0.65, 0.55), (x + 0.13, 0.65, 0.55), 0.022, M["metal"], 6)
        pole(coll, f"Wheel{i}", (x - 0.045, 0.65, 0.55), (x + 0.045, 0.65, 0.55), 0.21, M["plaster"], 14)
        strut(coll, f"Crank{i}", (x + 0.135, 0.65, 0.55), (x + 0.135, 0.65, 0.43), 0.022, 0.022, M["metal"])
        pole(coll, f"Handle{i}", (x + 0.13, 0.65, 0.43), (x + 0.19, 0.65, 0.43), 0.016, M["wood"], 6)
        timber(coll, f"Step{i}", (x - 0.13, 0.26, 0.085), (x + 0.13, 0.46, 0.125), M["woodlight"] if ft else M["metal"], 0, 1, i, 0.01)
        slot(coll, f"#Slot#Sharpen_{i}", (x, 0.35, 0.09), (x, 0.65, 0.09))
    for i in range(3 if ft else 2):
        y = 0.7 + i * 0.55
        turned(coll, f"ScratchFoot{i}", (2.65, y), [(0.085, 0.17), (0.13, 0.15), (0.14, 0.1)], frame, 8, i)
        pole(coll, f"ScratchPost{i}", (2.65, y, 0.09), (2.65, y, 1.22), 0.08, M["woodlight"] if ft else M["metal"], 10)
        rope_wrap(coll, f"Scratch{i}_", (2.65, y), 0.34, 0.085, 17, M, 10) if ft else None
        if not ft:
            for k in range(6):
                turned(coll, f"Grip{i}{k}", (2.65, y), [(0.36 + k * 0.11, 0.078), (0.37 + k * 0.11, 0.105), (0.42 + k * 0.11, 0.105), (0.43 + k * 0.11, 0.078)], M["paint"], 10)
        turned(coll, f"ScratchCap{i}", (2.65, y), [(1.2, 0.11), (1.24, 0.115), (1.27, 0.05), (1.28, 0)], frame, 9)
        slot(coll, f"#Slot#Scratch_{i}", (2.4, y, 0.09), (2.65, y, 0.09))
    seat = M["woodlight"] if ft else M["paint"]
    for j, x in enumerate((1.33, 1.67)):
        for k, y in enumerate((1.29, 1.57)):
            timber(coll, f"ChairLeg{j}{k}", (x - 0.03, y - 0.03, 0.085), (x + 0.03, y + 0.03, 0.31 if k == 0 else 0.76), frame, 2, 1, j, 0.01)
    timber(coll, "PaintChair", (1.28, 1.24, 0.3), (1.72, 1.56, 0.35), seat, 0, 2, 0, 0.012)
    for k, z in enumerate((0.46, 0.62)):
        timber(coll, f"ChairSlat{k}", (1.34, 1.55, z), (1.66, 1.59, z + 0.11), seat, 0, 1, k, 0.012)
    for k, (x, c) in enumerate(((1.1, "cap"), (1.9, "accent"), (1.95, "leaf"))):
        turned(coll, f"PaintPot{k}", (x, 1.35 + 0.12 * k), [(0.085, 0.052), (0.2, 0.065), (0.21, 0.058), (0.19, 0)], M["metal"], 9)
        turned(coll, f"Paint{k}", (x, 1.35 + 0.12 * k), [(0.188, 0.055), (0.2, 0)], M[c], 9)
    pole(coll, "Brush", (1.09, 1.35, 0.16), (1.02, 1.32, 0.34), 0.012, M["wood"], 5)
    pole(coll, "BoardPost", (1.5, 1.72, 0.085), (1.5, 1.72, 0.87), 0.035, frame, 7)
    for j, x in enumerate((1.22, 1.78)):
        timber(coll, f"BoardSide{j}", (x - 0.028, 1.655, 0.83), (x + 0.028, 1.715, 1.27), frame, 2, 1, j, 0.008)
    timber(coll, "BoardRail", (1.19, 1.65, 1.27), (1.81, 1.72, 1.32), frame, 0, 1, 0, 0.008)
    node(coll, "#GymDecalIcon", [box(coll, "DecalBoard", (1.25, 1.66, 0.85), (1.75, 1.7, 1.25), M["plaster"])], (1.5, 1.68, 1.05))
    slot(coll, "#Slot#Detail_0", (1.5, 1.4, 0.35), (1.5, 0.0, 0.35))
    if ft:
        timber(coll, "RestBench", (0.25, 1.6, 0.3), (0.95, 1.85, 0.36), M["woodlight"], 0, 2, 0, 0.014)
        for k, x in enumerate((0.34, 0.86)):
            pole(coll, f"RestBenchLeg{k}", (x, 1.725, 0.05), (x, 1.725, 0.31), 0.065, M["wood"], 9)
        for k, x in enumerate((0.45, 0.75)):
            slot(coll, f"#Slot#Seat_{k}", (x, 1.72, 0.36), (x, 0.0, 0.36))
    else:
        for k, (x, y) in enumerate(((0.4, 1.4), (0.85, 1.4), (0.6, 1.9))):
            pole(coll, f"Barbell{k}", (x - 0.2, y, 0.17), (x + 0.2, y, 0.17), 0.016, M["metal"], 6)
            for j, sx in enumerate((-0.17, 0.17)):
                pole(coll, f"Plate{k}{j}", (x + sx - 0.02, y, 0.17), (x + sx + 0.02, y, 0.17), 0.085, M["paint"], 10)
            slot(coll, f"#Slot#Exercise_{k}", (x, y + 0.2, 0.09), (x, 0.0, 0.09))
        turned(coll, "PunchBag", (2.25, 0.5), [(0.55, 0.05), (0.59, 0.12), (1.14, 0.12), (1.2, 0.06), (1.21, 0)], M["accent"], 10)
        for k, z in enumerate((0.68, 1.02)):
            turned(coll, f"BagBand{k}", (2.25, 0.5), [(z, 0.11), (z + 0.005, 0.132), (z + 0.05, 0.132), (z + 0.055, 0.11)], M["metal"], 10)
        pole(coll, "PunchChain", (2.25, 0.5, 1.2), (2.25, 0.5, 1.92), 0.01, M["metal"], 4)
    for k in range(9):
        timber(coll, f"Lane{k}", (0.2 + k * 0.29, 2.4, 0.056), (0.484 + k * 0.29, 2.8, 0.082), M["woodlight"] if ft else M["metal"], 1, 1, k, 0.008)
    for j, y in enumerate((2.38, 2.79)):
        timber(coll, f"LaneEdge{j}", (0.18, y, 0.055), (2.82, y + 0.03, 0.1), frame, 0, 3, j, 0.006)
    walk_slot(coll, "#Slot#Jog_0", (0.3, 2.5, 0.08), (2.5, 2.5, 0.08))
    walk_slot(coll, "#Slot#Jog_1", (2.5, 2.7, 0.08), (0.3, 2.7, 0.08))
    keg(coll, "WaterBarrel", (0.28, 2.15), M, 0.058, 0.14, 0.36)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def tiers(coll, name, c, low, high, n, mat, segs, a0=0.0):
    """Round or many-sided roof in n overlapping rings from low (z, radius) to high (z, radius)."""
    (z0, r0), (z1, r1) = low, high
    for k in range(n):
        za, zb = z0 + (z1 - z0) * k / n, z0 + (z1 - z0) * (k + 1) / n
        ra, rb = r0 + (r1 - r0) * k / n, r0 + (r1 - r0) * (k + 1) / n
        turned(coll, f"{name}{k}", c, [(za + 0.012, ra - 0.12), (za, ra), (za + 0.05, ra + 0.004), (zb + 0.05, rb - 0.015), (zb + 0.035, rb - 0.13)], mat, segs, a0)


def gable_pair(coll, name, x0, x1, y_front, y_back, y_ridge, z_eave, z_ridge, M, ft, seed, rows=3):
    """Gable roof with its ridge along x: two layered slopes, ridge beam and end rafters."""
    for j, y in enumerate((y_front, y_back)):
        roof_side(coll, f"{name}Slope{j}", x0, x1, (y, z_eave), (y_ridge, z_ridge), rows, M, ft, seed + 5 * j)
    if ft:
        pole(coll, f"{name}Ridge", (x0 - 0.03, y_ridge, z_ridge + 0.085), (x1 + 0.03, y_ridge, z_ridge + 0.085), 0.075, M["thatch"], 9)
        saddle_poles(coll, f"{name}Saddle", tuple(x0 + (x1 - x0) * t for t in (0.22, 0.5, 0.78)), y_ridge, z_ridge + 0.12, M)
    else:
        timber(coll, f"{name}Ridge", (x0 - 0.02, y_ridge - 0.07, z_ridge + 0.04), (x1 + 0.02, y_ridge + 0.07, z_ridge + 0.11), M["metal"], 0, 1, 0, 0.02)
    for k, x in enumerate((x0 + 0.08, x1 - 0.08)):
        for j, y in enumerate((y_front, y_back)):
            strut(coll, f"{name}Barge{k}{j}", (x, y + (0.05 if j == 0 else -0.05), z_eave - 0.02), (x, y_ridge, z_ridge - 0.02), 0.05, 0.06, M["wood"] if ft else M["metal"])


def hall_post(coll, name, x, y, z0, z1, M, ft, r=0.075):
    if ft:
        pole(coll, name, (x, y, z0), (x, y, z1), r, M["wood"], 9, r * 0.86)
        turned(coll, name + "Foot", (x, y), [(z0, r + 0.045), (z0 + 0.07, r + 0.025), (z0 + 0.1, r * 0.7)], M["plaster"], 8, x + y)
    else:
        h = r * 0.82
        timber(coll, name, (x - h, y - h, z0), (x + h, y + h, z1), M["paint"], 2, 1, int(x + y), 0.016)
        timber(coll, name + "Foot", (x - h - 0.028, y - h - 0.028, z0), (x + h + 0.028, y + h + 0.028, z0 + 0.13), M["metal"], 2, 1, int(x * 2), 0.014)


def floor_boards(coll, name, x0, y0, x1, y1, z0, z1, M, ft, n=8):
    for k in range(n):
        if ft:
            a, b = y0 + (y1 - y0) * k / n, y0 + (y1 - y0) * (k + 1) / n
            timber(coll, f"{name}{k}", (x0, a + 0.003, z0), (x1, b - 0.003, z1 - 0.003 * (k % 2)), M["woodlight"], 0, 3, k, 0.01)
        else:
            a, b = x0 + (x1 - x0) * k / n, x0 + (x1 - x0) * (k + 1) / n
            timber(coll, f"{name}{k}", (a + 0.004, y0, z0), (b - 0.004, y1, z1 - 0.003 * (k % 2)), M["paint"], 1, 2, k, 0.01)


def music_pavilion(coll, f, full=True):
    """3x3x2 round stage under a tiered six-sided roof, with a gramophone or loudspeakers."""
    M = mats(f)
    ft = f == "Folktails"
    turned(coll, "StageBase", (1.5, 1.5), [(0, 1.45), (0.1, 1.45), (0.1, 1.38), (0.12, 0)], M["wooddark"] if ft else M["metal"], 16)
    turned(coll, "Stage", (1.5, 1.5), [(0.095, 1.36), (0.16, 1.36), (0.162, 0)], M["woodlight"] if ft else M["paint"], 16)
    cols = ring_of(6, (1.5, 1.5), 1.3, 0, 0.0)
    for i, (x, y, _) in enumerate(cols if full else cols[:3]):
        hall_post(coll, f"Column{i}", x, y, 0.09, 1.52 if full else 0.8, M, ft, 0.065)
    if not full:
        return
    for k in range(6):
        (xa, ya, _), (xb, yb, _) = cols[k], cols[(k + 1) % 6]
        pole(coll, f"Lintel{k}", (xa, ya, 1.485 + 0.004 * (k % 2)), (xb, yb, 1.485 + 0.004 * (k % 2)), 0.045, M["wood"] if ft else M["metal"], 7)
        if ya < 0.6 and yb < 0.6:
            continue
        pole(coll, f"Rail{k}", (xa, ya, 0.56 + 0.004 * (k % 2)), (xb, yb, 0.56 + 0.004 * (k % 2)), 0.035, M["woodlight"] if ft else M["metal"], 7)
        for j in range(1, 4):
            t = j / 4
            pole(coll, f"Baluster{k}{j}", (xa + (xb - xa) * t, ya + (yb - ya) * t, 0.14), (xa + (xb - xa) * t, ya + (yb - ya) * t, 0.55), 0.018, M["wood"] if ft else M["metal"], 6)
    tiers(coll, "Roof", (1.5, 1.5), (1.52, 1.5), (2.2, 0.14), 4, M["thatch"] if ft else M["metal"], 6)
    for k in range(6):
        x, y, _ = cols[k]
        strut(coll, f"Hip{k}", (1.5 + (x - 1.5) * 1.12, 1.5 + (y - 1.5) * 1.12, 1.6), (1.5, 1.5, 2.27), 0.05, 0.05, M["wood"] if ft else M["paint"])
    turned(coll, "FinialBase", (1.5, 1.5), [(2.21, 0.16), (2.28, 0.12), (2.32, 0.05)], M["wood"] if ft else M["metal"], 8)
    pole(coll, "Finial", (1.5, 1.5, 2.3), (1.5, 1.5, 2.46), 0.02, M["metal"], 6)
    ball(coll, "FinialBall", (1.5, 1.5, 2.47), (0.06, 0.06, 0.06), M["cap"], 1)
    pts = ring_of(6, (1.5, 1.5), 1.3, 0, 0.0)
    for k in range(6):  # pennants under the lintels
        (xa, ya, _), (xb, yb, _) = pts[k], pts[(k + 1) % 6]
        wire(coll, f"Cord{k}", (xa, ya, 1.42), (xb, yb, 1.42), 0.08, 0.008, M["thatch"] if ft else M["metal"], 8)
        for j in range(1, 6):
            t = j / 6
            ball(coll, f"Bulb{k}{j}", (xa + (xb - xa) * t, ya + (yb - ya) * t, 1.42 - 0.32 * t * (1 - t) - 0.03), (0.032, 0.032, 0.04), M["cap"] if (j + k) % 2 else M["plaster"], 1)
    if ft:
        timber(coll, "MusicBox", (1.28, 2.28, 0.155), (1.72, 2.62, 0.5), M["wood"], 0, 2, 0, 0.022)
        timber(coll, "MusicLid", (1.25, 2.26, 0.49), (1.75, 2.64, 0.54), M["woodlight"], 0, 1, 0, 0.012)
        pole(coll, "HornNeck", (1.5, 2.48, 0.53), (1.5, 2.5, 0.72), 0.035, M["metal"], 7)
        pole(coll, "Horn", (1.5, 2.5, 0.7), (1.5, 2.2, 0.95), 0.04, M["cap"], 12, 0.24)
        pole(coll, "Crank", (1.72, 2.42, 0.34), (1.83, 2.42, 0.34), 0.012, M["metal"], 5)
    else:
        for i, x in enumerate((0.8, 2.2)):
            timber(coll, f"Speaker{i}", (x - 0.17, 2.3, 0.155), (x + 0.17, 2.6, 0.78), M["paint"], 2, 1, i, 0.025)
            for j, (z, r) in enumerate(((0.32, 0.11), (0.6, 0.075))):
                pole(coll, f"Cone{i}{j}", (x, 2.31, z), (x, 2.265, z), r, M["metal"], 12)
                pole(coll, f"ConeCap{i}{j}", (x, 2.28, z), (x, 2.245, z), r * 0.4, M["cap"], 8)
        wire(coll, "Cable", (0.8, 2.6, 0.2), (2.2, 2.6, 0.2), 0.035, 0.012, M["metal"], 8)
    for i, (x, y, _) in enumerate(ring_of(6, (1.5, 1.4), 0.7, 0.16, 0.3)):
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.16), (1.5, 1.4, 0.16))
    timber(coll, "Step", (1.08, 0.0, 0), (1.92, 0.2, 0.08), M["woodlight"] if ft else M["metal"], 0, 1, 0, 0.015)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def ferris_wheel(coll, f, full=True):
    """3x2x3 wheel on two A-frames; the wheel (#FerrisRotorMisc) spins with power (baked node animation)."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wood"] if ft else M["metal"]
    c = (1.5, 1.0, 1.6)
    for j, y in enumerate((0.55, 1.45)):
        for k, x in enumerate((0.35, 2.65)):
            top = (c[0] + (-0.035 if k == 0 else 0.035), y, c[2]) if full else ((x + c[0]) / 2, y, 0.8)
            strut(coll, f"Leg{j}{k}", (x, y, 0.06), top, 0.095, 0.095 - 0.006 * k, frame)
    if not full:
        return
    for j, y in enumerate((0.55, 1.45)):
        timber(coll, f"Cross{j}", (0.85, y - 0.03, 0.68), (2.15, y + 0.03, 0.76), frame, 0, 1, j, 0.012)
        for k, x in enumerate((0.35, 2.65)):
            timber(coll, f"Shoe{j}{k}", (x - 0.11, y - 0.085, 0.085), (x + 0.11, y + 0.085, 0.16), M["plaster"] if ft else M["paint"], 0, 1, k, 0.018)
        turned(coll, f"Boss{j}", (c[0], y), [(c[2] - 0.11, 0.02), (c[2] - 0.1, 0.1), (c[2] + 0.1, 0.1), (c[2] + 0.11, 0.02)], M["cap"], 9)
    floor_boards(coll, "Platform", 0.5, 0.0, 2.5, 0.45, 0, 0.15, M, ft, 3 if ft else 6)
    timber(coll, "Base", (0.2, 0.45, 0), (2.8, 1.55, 0.1), M["wooddark"] if ft else M["metal"], 0, 4, 0, 0.018)
    node(coll, "#FerrisTowerMisc", [pole(coll, "Hub", (c[0], 0.52, c[2]), (c[0], 1.48, c[2]), 0.055, M["metal"], 10)], c)
    parts = []
    R, n = 1.25, 8
    rim = M["woodlight"] if ft else M["metal"]
    for side, y in enumerate((0.75, 1.25)):
        for k in range(n):
            a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
            p0 = (c[0] + R * math.cos(a0), y, c[2] + R * math.sin(a0))
            p1 = (c[0] + R * math.cos(a1), y, c[2] + R * math.sin(a1))
            q0 = (c[0] + R * 0.62 * math.cos(a0), y, c[2] + R * 0.62 * math.sin(a0))
            q1 = (c[0] + R * 0.62 * math.cos(a1), y, c[2] + R * 0.62 * math.sin(a1))
            parts.append(pole(coll, f"Rim{side}{k}", p0, p1, 0.036, rim, 7))
            parts.append(pole(coll, f"Inner{side}{k}", q0, q1, 0.02, rim, 6))
            parts.append(pole(coll, f"Spoke{side}{k}", (c[0], y, c[2]), p0, 0.024, M["wood"] if ft else M["paint"], 6))
            parts.append(ball(coll, f"Knot{side}{k}", p0, (0.055, 0.05, 0.055), M["metal"], 1))
        parts.append(pole(coll, f"WheelBoss{side}", (c[0], y - 0.05, c[2]), (c[0], y + 0.05, c[2]), 0.14, M["cap"] if side == 0 else M["metal"], 10))
    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        gx, gz = c[0] + (R - 0.05) * math.cos(a), c[2] + (R - 0.05) * math.sin(a)
        tone = M["paint"] if k % 2 else M["cap"]
        parts.append(timber(coll, f"Tub{k}", (gx - 0.14, 0.83, gz - 0.2), (gx + 0.14, 1.17, gz - 0.06), tone, 0, 2, k, 0.03))
        for j, (dx, dy) in enumerate(((-0.11, 0.86), (0.11, 0.86), (-0.11, 1.14), (0.11, 1.14))):
            parts.append(pole(coll, f"Stay{k}{j}", (gx + dx, dy, gz - 0.07), (gx + dx, dy, gz + 0.03), 0.012, M["metal"], 5))
        parts.append(slab(coll, f"Awning{k}", [(gx - 0.17, gz + 0.025), (gx + 0.17, gz + 0.025), (gx, gz + 0.11)], 0.81, 1.19, M["thatch"] if ft else M["paint"]))
        parts.append(pole(coll, f"Axle{k}", (gx, 0.72, gz + 0.07), (gx, 1.28, gz + 0.07), 0.016, M["metal"], 5))
    rotor = node(coll, "#FerrisRotorMisc", parts, c)
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 0, 239
    rotor.rotation_mode = "XYZ"
    for fr, ang in ((0, 0.0), (240, 2 * math.pi)):
        rotor.rotation_euler = (0.0, ang, 0.0)
        rotor.keyframe_insert(data_path="rotation_euler", frame=fr)
    act = rotor.animation_data.action
    for fc in act.fcurves if hasattr(act, "fcurves") else act.layers[0].strips[0].channelbags[0].fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    for k, (x0, x1) in enumerate(((0.55, 1.15), (1.85, 2.45))):
        timber(coll, f"QueueBench{k}", (x0, 0.1, 0.3), (x1, 0.3, 0.36), M["woodlight"] if ft else M["metal"], 0, 1, k, 0.014)
    for k, x in enumerate((0.65, 1.05, 1.95, 2.35)):
        timber(coll, f"QueueBenchLeg{k}", (x - 0.03, 0.15, 0.14), (x + 0.03, 0.25, 0.305), M["wooddark"] if ft else M["paint"], 2, 1, k, 0.01)
    for i, x in enumerate((0.75, 1.05, 1.35, 1.65, 1.95, 2.25)):
        slot(coll, f"#Slot#Seat_{i}", (x, 0.2, 0.36), (1.5, 1.0, 0.36) if i in (0, 5) else (x, 1.0, 0.36))
    timber(coll, "Motor", (2.52, 1.28, 0.095), (2.92, 1.7, 0.48), M["metal"] if ft else M["paint"], 0, 2, 0, 0.03)
    pole(coll, "MotorWheel", (2.72, 1.25, 0.3), (2.72, 1.29, 0.3), 0.13, M["paint"] if ft else M["metal"], 12)
    glow(coll, "MotorLight", (2.66, 1.215, 0.27), (2.78, 1.255, 0.33), M["glass"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.0, 0))


def sauna_cabin(coll, f, full=True):
    """2x2x1 log cabin (steel panels for Iron Teeth) with a wood stove; open front so the benches show."""
    M = mats(f)
    ft = f == "Folktails"
    plinth(coll, f, 0.0, 0.0, 2.0, 2.0)
    for k in range(5 if full else 2):
        z = 0.06 + k * 0.215
        if ft:
            pole(coll, f"LogBack{k}", (0.0, 1.88, z + 0.105), (2.0, 1.88, z + 0.105), 0.11, M["wood"], 9)
            for i, x in enumerate((0.11, 1.89)):
                pole(coll, f"LogSide{i}{k}", (x, 0.5, z + 0.11 - 0.008 * (i + 1)), (x, 1.99, z + 0.11 - 0.008 * (i + 1)), 0.098, M["wood"], 9)
    if not ft:
        h = 1.14 if full else 0.5
        for k in range(6):
            x = 0.04 + k * 0.32
            timber(coll, f"BackPanel{k}", (x + 0.004, 1.85, 0.06), (x + 0.316, 1.95 + 0.008 * (k % 2), h), M["paint"], 2, 1, k, 0.012)
        for i, x in enumerate((0.04, 1.86)):
            for k in range(4):
                y = 0.52 + k * 0.33
                timber(coll, f"SidePanel{i}{k}", (x - 0.006 * (k % 2), y + 0.004, 0.06), (x + 0.1, y + 0.326, h - 0.004), M["paint"], 2, 1, k, 0.012)
            timber(coll, f"SideRail{i}", (x - 0.02, 0.5, h * 0.55), (x + 0.115, 1.84, h * 0.55 + 0.08), M["metal"], 1, 1, i, 0.012)
    for i, x in enumerate((0.1, 1.9)):
        if full:
            hall_post(coll, f"FrontPost{i}", x, 0.48, 0.05, 1.16, M, ft, 0.07)
    if not full:
        return
    floor_boards(coll, "Floor", 0.21, 0.5, 1.79, 1.78, 0.05, 0.085, M, ft, 5 if ft else 4)
    for k, x in enumerate((0.1, 1.9)):
        gable_slab(coll, f"Gable{k}", x, 1 if x < 1.5 else -1, ((0.48, 1.13), (1.96, 1.13), (1.25, 1.62)), M["plank"] if ft else M["metal"])
    pole(coll, "Lintel", (0.0, 0.48, 1.16), (2.0, 0.48, 1.16), 0.05, M["wood"] if ft else M["metal"], 8)
    gable_pair(coll, "Roof", -0.12, 2.12, 0.28, 2.2, 1.25, 1.13, 1.66, M, ft, 700)
    timber(coll, "Bench", (0.23, 1.45, 0.34), (1.77, 1.78, 0.4), M["woodlight"] if ft else M["metal"], 0, 2, 0, 0.014)
    for k, x in enumerate((0.35, 1.65)):
        timber(coll, f"BenchLeg{k}", (x - 0.04, 1.5, 0.08), (x + 0.04, 1.73, 0.345), M["wood"] if ft else M["paint"], 2, 1, k, 0.01)
    for i, x in enumerate((0.5, 1.0, 1.5)):
        slot(coll, f"#Slot#Seat_{i}", (x, 1.6, 0.4), (x, 0.0, 0.4))
    timber(coll, "LowBench", (0.25, 0.95, 0.22), (0.8, 1.2, 0.28), M["woodlight"] if ft else M["metal"], 0, 1, 0, 0.012)
    for k, x in enumerate((0.32, 0.73)):
        timber(coll, f"LowBenchLeg{k}", (x - 0.03, 1.03, 0.06), (x + 0.03, 1.12, 0.225), M["wood"] if ft else M["paint"], 2, 1, k, 0.01)
    slot(coll, "#Slot#Seat_3", (0.5, 1.07, 0.28), (0.5, 0.0, 0.28))
    timber(coll, "Stove", (1.28, 0.83, 0.06), (1.72, 1.27, 0.56), M["metal"] if ft else M["paint"], 0, 2, 0, 0.04)
    timber(coll, "StoveTop", (1.25, 0.8, 0.55), (1.75, 1.3, 0.6), M["wooddark"] if ft else M["metal"], 0, 1, 0, 0.012)
    glow(coll, "StoveDoor", (1.39, 0.8, 0.17), (1.61, 0.84, 0.36), M["glass"])
    for k, (x, y) in enumerate(((1.36, 0.91), (1.64, 0.93), (1.38, 1.18), (1.63, 1.17))):
        rock(coll, f"SaunaStone{k}", (x, y, 0.595), (0.085, 0.075, 0.06), M["plaster"], 710 + k, k)
    pole(coll, "StovePipe", (1.5, 1.05, 0.59), (1.5, 1.05, 1.84), 0.055, M["metal"], 9)
    turned(coll, "StoveCap", (1.5, 1.05), [(1.82, 0.05), (1.85, 0.11), (1.9, 0.02)], M["metal"], 9)
    keg(coll, "Bucket", (1.68, 0.26), M, 0.06, 0.12, 0.22)
    pole(coll, "Ladle", (1.68, 0.26, 0.24), (1.55, 0.2, 0.44), 0.012, M["wood"], 5)
    for k in range(5):  # firewood by the door
        x, z = 0.16 + (k % 3) * 0.13 + 0.065 * (k // 3), 0.13 + 0.11 * (k // 3)
        pole(coll, f"Firewood{k}", (x, 0.12, z), (x, 0.42, z), 0.063, M["woodlight"], 8)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def aroma_lounge(coll, f, full=True):
    """2x2x1 lounge: floor cushions under a gable awning with hanging plants and scent burners."""
    M = mats(f)
    ft = f == "Folktails"
    posts = [(0.1, 1.9), (1.9, 1.9), (0.1, 0.4), (1.9, 0.4)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        hall_post(coll, f"Post{i}", x, y, 0.05, 1.22 if full else 0.7, M, ft, 0.058)
    if not full:
        return
    plinth(coll, f, 0.0, 0.25, 2.0, 2.0)
    floor_boards(coll, "Floor", 0.04, 0.29, 1.96, 1.96, 0.05, 0.1, M, ft, 7 if ft else 5)
    frame_beams(coll, "Beam", 0.0, 0.3, 2.0, 2.0, 1.25, M, ft)
    braces(coll, "Brace", posts, 1.13, M, ft, 0.2)
    gable_pair(coll, "Roof", -0.12, 2.12, 0.1, 2.22, 1.16, 1.22, 1.68, M, ft, 720)
    for k in range(7):
        x = 0.17 + k * 0.277
        slab(coll, f"Valance{k}", [(x - 0.125, 1.16), (x + 0.125, 1.16), (x + 0.125, 1.07), (x, 0.99), (x - 0.125, 1.07)], 0.255, 0.285, M["cap"] if k % 2 else M["accent"])
    for i, (x, y) in enumerate([(0.5, 1.5), (1.5, 1.5), (0.5, 0.9), (1.5, 0.9)]):
        tone = M["accent"] if i % 2 else M["cap"]
        turned(coll, f"Cushion{i}", (x, y), [(0.095, 0.2), (0.135, 0.255), (0.185, 0.245), (0.22, 0.17), (0.215, 0)], tone, 12)
        turned(coll, f"Button{i}", (x, y), [(0.21, 0.045), (0.232, 0.035), (0.235, 0)], M["plaster"], 8)
        slot(coll, f"#Slot#Seat_{i}", (x, y, 0.22), (1.0, 1.2, 0.22))
    for i, (x, y) in enumerate([(1.0, 1.2), (1.0, 1.85)]):
        turned(coll, f"Burner{i}", (x, y), [(0.095, 0.1), (0.12, 0.08), (0.14, 0.035), (0.25, 0.035), (0.27, 0.09), (0.31, 0.095), (0.3, 0)], M["metal"], 10)
        glow(coll, f"BurnerGlow{i}", (x - 0.045, y - 0.045, 0.295), (x + 0.045, y + 0.045, 0.35), M["glass"])
    for i, x in enumerate((0.35, 1.0, 1.65)):
        for j, dx in enumerate((-0.075, 0.075)):
            pole(coll, f"Hanger{i}{j}", (x + dx, 1.9, 0.92), (x, 1.9, 1.2), 0.007, M["thatch"] if ft else M["metal"], 4)
        turned(coll, f"Pot{i}", (x, 1.9), [(0.82, 0.06), (0.93, 0.1), (0.94, 0.085), (0.92, 0)], M["woodlight"] if ft else M["paint"], 9)
        tuft(coll, f"HangPlant{i}", (x, 1.9, 0.98), (0.12, 0.12, 0.09), M["leaf"], 730 + i, 9, -0.9)
        for k in range(3):
            ball(coll, f"Trail{i}{k}", (x + 0.09 * (1 if i % 2 else -1), 1.84, 0.88 - 0.075 * k), (0.035, 0.035, 0.045), M["leaf"], 1)
    for k, (x, y) in enumerate([(1.8, 0.55), (0.2, 1.72)]):
        keg(coll, f"CornerTub{k}", (x, y), M, 0.09, 0.11, 0.2)
        tuft(coll, f"CornerPlant{k}", (x, y, 0.4), (0.13, 0.13, 0.14), M["leaf"], 740 + k, 11, -0.6)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def bonfire_hall(coll, f, full=True):
    """3x3x2 open hall: four posts, a four-sided tiered roof with a smoke hole, fire pit and benches around."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wooddark"] if ft else M["metal"]
    posts = [(0.15, 0.15), (2.85, 0.15), (0.15, 2.85), (2.85, 2.85)]
    for i, (x, y) in enumerate(posts):
        hall_post(coll, f"Post{i}", x, y, 0.03, 1.55 if full else 0.8, M, ft, 0.11)
    if not full:
        return
    frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 1.55, M, ft, 0.14)
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.05)
    braces(coll, "Brace", posts, 1.42, M, ft, 0.35)
    q = math.pi / 4
    tiers(coll, "Roof", (1.5, 1.5), (1.55, 2.2), (2.18, 0.78), 3, M["thatch"] if ft else M["paint"], 4, q)
    for k, (x, y) in enumerate(posts):
        sx, sy = (1 if x > 1.5 else -1), (1 if y > 1.5 else -1)
        strut(coll, f"Hip{k}", (1.5 + sx * 1.52, 1.5 + sy * 1.52, 1.6), (1.5 + sx * 0.55, 1.5 + sy * 0.55, 2.24), 0.075, 0.075, frame)
    for i, (x, y) in enumerate([(1.0, 1.0), (2.0, 1.0), (1.0, 2.0), (2.0, 2.0)]):
        pole(coll, f"HoodPost{i}", (x, y, 2.15), (x, y, 2.47), 0.032, frame, 7)
    tiers(coll, "Hood", (1.5, 1.5), (2.44, 0.86), (2.66, 0.12), 2, M["thatch"] if ft else M["metal"], 4, q)
    turned(coll, "HoodCap", (1.5, 1.5), [(2.66, 0.15), (2.72, 0.1), (2.76, 0.02)], frame, 8)
    for i, (x, y, _) in enumerate(ring_of(9, (1.5, 1.5), 0.4, 0)):
        rock(coll, f"PitStone{i}", (x, y, 0.035), (0.13, 0.11, 0.13 if ft else 0.11), M["plaster"] if ft else M["metal"], 650 + i, i * 0.7)
    for i in range(4):
        a = i * math.pi / 4
        pole(coll, f"FireLog{i}", (1.5 - 0.27 * math.cos(a), 1.5 - 0.27 * math.sin(a), 0.09 + 0.02 * i), (1.5 + 0.27 * math.cos(a), 1.5 + 0.27 * math.sin(a), 0.11 + 0.02 * i), 0.045, M["wood"], 8)
    for i, (x, y, h, r) in enumerate(((1.5, 1.5, 0.45, 0.13), (1.38, 1.42, 0.3, 0.08), (1.63, 1.55, 0.33, 0.09), (1.47, 1.64, 0.26, 0.07))):
        turned(coll, f"Flame{i}", (x, y), [(0.1, r * 0.55), (0.1 + h * 0.35, r), (0.1 + h, 0.008)], M["glass"], 7, i)
    seats = []
    for i, (cx, cy, ang) in enumerate([(1.5, 2.55, 0.0), (0.45, 1.5, math.pi / 2), (2.55, 1.5, math.pi / 2)]):
        if ft:
            log_seat(coll, f"BenchLog{i}", (cx, cy), 1.4, ang, M["woodlight"])
        else:
            dx, dy = (0.7, 0.13) if ang == 0 else (0.13, 0.7)
            timber(coll, f"Bench{i}", (cx - dx, cy - dy, 0.22), (cx + dx, cy + dy, 0.28), M["woodlight"], 0 if ang == 0 else 1, 2, i, 0.014)
            for j, t in enumerate((-0.55, 0.55)):
                px, py = cx + (t if ang == 0 else 0), cy + (0 if ang == 0 else t)
                timber(coll, f"BenchLeg{i}{j}", (px - 0.07, py - 0.07, 0.03), (px + 0.07, py + 0.07, 0.225), M["metal"], 2, 1, j, 0.014)
        for k in (-0.54, -0.18, 0.18, 0.54):
            seats.append((cx + (k if ang == 0 else 0), cy + (0 if ang == 0 else k)))
    for i, (x, y) in enumerate(seats):
        slot(coll, f"#Slot#Seat_{i}", (x, y, 0.28), (1.5, 1.5, 0.28))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def mud_spa(coll, f, full=True):
    """2x2x1 covered mud tub for four."""
    M = mats(f)
    ft = f == "Folktails"
    posts = [(0.1, 0.1), (1.9, 0.1), (0.1, 1.9), (1.9, 1.9)]
    for i, (x, y) in enumerate(posts):
        hall_post(coll, f"Post{i}", x, y, 0.05, 1.33 if full else 0.7, M, ft, 0.065)
    if not full:
        return
    plinth(coll, f, 0.0, 0.0, 2.0, 2.0)
    for nm, x0, x1, y0, y1 in (("Front", 0.25, 1.75, 0.35, 0.43), ("Back", 0.25, 1.75, 1.67, 1.75)):
        for k in range(9):
            a = x0 + (x1 - x0) * k / 9
            timber(coll, f"Tub{nm}{k}", (a + 0.002, y0 + 0.004 * (k % 2), 0.06), (a + (x1 - x0) / 9 - 0.002, y1, 0.47), M["woodlight"] if ft else M["paint"], 2, 1, k, 0.01)
    for nm, x0, x1 in (("L", 0.25, 0.33), ("R", 1.67, 1.75)):
        for k in range(7):
            a = 0.43 + 1.24 * k / 7
            timber(coll, f"Tub{nm}{k}", (x0 + 0.004 * (k % 2), a + 0.002, 0.063), (x1, a + 1.24 / 7 - 0.002, 0.467), M["woodlight"] if ft else M["paint"], 2, 1, k, 0.01)
    lip = M["wooddark"] if ft else M["metal"]
    for nm, mn, mx in (("Front", (0.2, 0.3), (1.8, 0.44)), ("Back", (0.2, 1.66), (1.8, 1.8)), ("L", (0.2, 0.445), (0.34, 1.655)), ("R", (1.66, 0.445), (1.8, 1.655))):
        timber(coll, f"TubLip{nm}", (*mn, 0.45), (*mx, 0.525), lip, 0 if nm in ("Front", "Back") else 1, 2, len(nm), 0.018)
    box(coll, "Mud", (0.335, 0.435, 0.3), (1.665, 1.665, 0.44), M["mud"])
    for k, (x, y, r) in enumerate(((0.45, 0.55, 0.05), (1.5, 0.58, 0.035), (1.02, 1.12, 0.06), (0.5, 1.55, 0.04), (1.55, 1.5, 0.05), (1.0, 0.55, 0.03))):
        ball(coll, f"Bubble{k}", (x, y, 0.437), (r, r, r * 0.55), M["mud"], 1)
    for i, (x, y) in enumerate([(0.65, 0.8), (1.35, 0.8), (0.65, 1.35), (1.35, 1.35)]):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.42), (1.0, 1.05, 0.42))
    for k, (z, y0) in enumerate(((0.12, 0.1), (0.24, 0.2))):
        timber(coll, f"Step{k}", (0.62, y0, 0.04 if k == 0 else 0.11), (1.38, 0.34, z), M["woodlight"] if ft else M["metal"], 0, 1, k, 0.012)
    frame_beams(coll, "Beam", 0.0, 0.0, 2.0, 2.0, 1.35, M, ft)
    braces(coll, "Brace", posts, 1.23, M, ft, 0.22)
    gable_pair(coll, "Roof", -0.12, 2.12, -0.14, 2.14, 1.0, 1.33, 1.82, M, ft, 750)
    if ft:
        keg(coll, "MudBarrel", (1.85, 1.05), M, 0.06, 0.13, 0.34)
        pole(coll, "Paddle", (1.87, 1.03, 0.3), (1.93, 0.9, 0.72), 0.016, M["wood"], 6)
        tuft(coll, "Lily", (1.0, 1.9, 0.12), (0.2, 0.09, 0.14), M["leaf"], 640, 12, -0.6)
    else:
        timber(coll, "Pump", (1.76, 0.4, 0.05), (1.98, 0.68, 0.55), M["paint"], 2, 1, 0, 0.03)
        pole(coll, "PipeUp", (1.87, 0.6, 0.54), (1.87, 0.6, 0.66), 0.035, M["metal"], 7)
        pole(coll, "PipeIn", (1.87, 0.6, 0.64), (1.55, 0.6, 0.64), 0.035, M["metal"], 7)
        pole(coll, "Spout", (1.56, 0.6, 0.65), (1.56, 0.6, 0.55), 0.042, M["metal"], 7)
        glow(coll, "PumpLight", (1.82, 0.375, 0.4), (1.92, 0.405, 0.48), M["glass"])
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))


def hospital_walls(coll, f, M, ft, wall):
    """Framed walls with shuttered windows, a plank door and a layered pitched roof."""
    post = M["wood"] if ft else M["paint"]
    rib = M["wooddark"] if ft else M["metal"]
    timber(coll, "WallBack", (0.13, 2.87, 0.1), (2.87, 2.97, 1.44), wall, 0, 2, 0, 0.008)
    for i, x in enumerate((0.03, 2.85)):
        timber(coll, f"WallSide{i}", (x, 0.55, 0.1), (x + 0.12, 2.97, 1.44), wall, 1, 2, i, 0.008)
        out = x - 0.02 if i == 0 else x + 0.1
        for k, y in enumerate((0.55, 1.72, 2.9)):
            timber(coll, f"SideStud{i}{k}", (x - 0.02, y, 0.1), (x + 0.14, y + 0.09, 1.455), rib, 2, 1, k, 0.012)
        for k, y in enumerate((1.05, 2.15)):
            glow(coll, f"SideWindow{i}{k}", (out, y, 0.72), (out + 0.04, y + 0.46, 1.12), M["glass"])
            for j, z in enumerate((0.67, 1.12)):
                timber(coll, f"SideSill{i}{k}{j}", (out - 0.008, y - 0.04, z), (out + 0.048, y + 0.5, z + 0.05), rib, 1, 1, k, 0.008)
            timber(coll, f"SideMullion{i}{k}", (out - 0.01, y + 0.21, 0.715), (out + 0.05, y + 0.25, 1.125), rib, 2, 1, k, 0.006)
    for i, (x0, x1) in enumerate(((0.15, 1.2), (1.8, 2.85))):
        timber(coll, f"FrontWall{i}", (x0, 0.56, 0.1), (x1, 0.66, 1.44), wall, 0, 2, i, 0.008)
        a, b = x0 + 0.24, x1 - 0.24
        glow(coll, f"FrontWindow{i}", (a, 0.53, 0.74), (b, 0.57, 1.12), M["glass"])
        for j, z in enumerate((0.69, 1.12)):
            timber(coll, f"FrontSill{i}{j}", (a - 0.05, 0.52, z), (b + 0.05, 0.58, z + 0.05), rib, 0, 1, j, 0.008)
        timber(coll, f"FrontMullion{i}", ((a + b) / 2 - 0.02, 0.515, 0.735), ((a + b) / 2 + 0.02, 0.575, 1.125), rib, 2, 1, i, 0.006)
        for j, s in enumerate((a - 0.14, b + 0.04)):
            timber(coll, f"Shutter{i}{j}", (s, 0.525, 0.72), (s + 0.1, 0.57, 1.14), M["woodlight"] if ft else M["paint"], 2, 1, j, 0.01)
    for k, x in enumerate((1.19, 1.73)):
        timber(coll, f"DoorPost{k}", (x, 0.52, 0.1), (x + 0.08, 0.68, 1.22), rib, 2, 1, k, 0.012)
    timber(coll, "DoorHead", (1.19, 0.515, 1.2), (1.81, 0.685, 1.3), rib, 0, 1, 0, 0.012)
    boards(coll, "Door", 1.27, 1.73, 0.1, 1.2, 4, M["woodlight"], False, 0.57, 0.62)
    ball(coll, "Knob", (1.66, 0.56, 0.62), (0.025, 0.025, 0.025), M["metal"], 1)
    frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 1.5, M, ft)
    braces(coll, "Brace", [(0.08, 0.08), (2.92, 0.08)], 1.38, M, ft, 0.22)
    for k, x in enumerate((0.09, 2.91)):
        gable_slab(coll, f"Gable{k}", x, 1 if x < 1.5 else -1, ((0.0, 1.5), (3.0, 1.5), (1.5, 1.86)), wall)
    gable_pair(coll, "Roof", -0.15, 3.15, -0.18, 3.18, 1.5, 1.45, 1.88, M, ft, 760, 4)


def hospital(coll, f, full=True, walls=True):
    """3x3x2 ward with six beds. Open front, beds in two rows, medicine cabinet and herb beds; leaf sign."""
    M = mats(f)
    ft = f == "Folktails"
    wall = M["plaster"] if ft else M["accent"]
    post = M["wood"] if ft else M["paint"]
    rib = M["wooddark"] if ft else M["metal"]
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.1)
    for i, (x, y) in enumerate([(0.08, 0.08), (2.92, 0.08), (0.08, 2.92), (2.92, 2.92), (1.5, 2.93)]):
        hall_post(coll, f"Post{i}", x, y, 0.07, (1.46 if walls else 1.96) if full else 0.8, M, ft, 0.085)
    if not full:
        return
    floor_boards(coll, "Floor", 0.14, 0.14, 2.86, 2.86, 0.07, 0.11, M, ft, 10 if ft else 6)
    if walls:
        hospital_walls(coll, f, M, ft, wall)
    else:
        for k, x in enumerate((0.04, 2.9)):
            pole(coll, f"Rail{k}", (x + 0.03, 0.08, 0.5), (x + 0.03, 2.92, 0.5), 0.038, post, 7)
            for j, y in enumerate((0.55, 1.45, 2.2)):
                pole(coll, f"RailPost{k}{j}", (x + 0.03, y, 0.1), (x + 0.03, y, 0.52), 0.032, post, 7)
        pole(coll, "RailBack", (0.08, 2.93, 0.47), (2.92, 2.93, 0.47), 0.038, post, 7)
        frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 2.0, M, ft)
        braces(coll, "Brace", [(0.08, 0.08), (2.92, 0.08), (0.08, 2.92), (2.92, 2.92)], 1.88, M, ft, 0.25)
        cloth = M["plaster"] if ft else M["accent"]
        for k, x in enumerate((0.03, 2.89)):
            pole(coll, f"AwningRail{k}", (x + 0.04, 0.82, 1.2), (x + 0.04, 2.68, 1.2), 0.032, post, 7)
            for j, y in enumerate((0.84, 2.66)):
                pole(coll, f"AwningStay{k}{j}", (x + 0.04, y, 1.18), (x + 0.04, y, 1.94), 0.022, rib, 6)
        for i, (x, y) in enumerate([(0.55, 1.15), (0.55, 1.75), (0.55, 2.35), (2.45, 1.15), (2.45, 1.75), (2.45, 2.35)]):
            edge = 0.07 if x < 1.5 else 2.93
            inner = x - 0.05 if x < 1.5 else x + 0.05
            bm = bmesh.new()
            pts = ((edge, y - 0.27, 1.19), (edge, y + 0.27, 1.19), (inner, y + 0.27, 0.95), (inner, y - 0.27, 0.95))
            vs = [bm.verts.new(p) for p in pts] + [bm.verts.new((p[0], p[1], p[2] + 0.03)) for p in pts]
            for fc in [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]:
                bm.faces.new([vs[j] for j in fc])
            add_obj(coll, f"Awning{i}", bm, cloth)
            for j, dy in enumerate((-0.25, 0.25)):
                pole(coll, f"AwningPole{i}{j}", (inner, y + dy, 0.1), (inner, y + dy, 0.97), 0.018, post, 6)
    for i, (x, y) in enumerate([(0.55, 1.15), (0.55, 1.75), (0.55, 2.35), (2.45, 1.15), (2.45, 1.75), (2.45, 2.35)]):
        s = -1 if x < 1.5 else 1
        timber(coll, f"Bed{i}", (x - 0.35, y - 0.2, 0.17), (x + 0.35, y + 0.2, 0.31), M["wood"] if ft else M["metal"], 0, 1, i, 0.016)
        for j, (dx, dy) in enumerate(((-0.31, -0.16), (0.31, -0.16), (-0.31, 0.16), (0.31, 0.16))):
            pole(coll, f"BedLeg{i}{j}", (x + dx, y + dy, 0.09), (x + dx, y + dy, 0.19), 0.025, post, 6)
        timber(coll, f"Headboard{i}", (x + s * 0.33 - 0.025, y - 0.21, 0.17), (x + s * 0.33 + 0.025, y + 0.21, 0.56), M["woodlight"] if ft else M["paint"], 1, 2, i, 0.014)
        box(coll, f"Mattress{i}", (x - 0.3, y - 0.17, 0.305), (x + 0.3, y + 0.17, 0.4), M["plaster"])
        turned(coll, f"Pillow{i}", (x + s * 0.21, y), [(0.395, 0.07), (0.425, 0.105), (0.455, 0.08), (0.465, 0)], M["cap"] if ft else M["plaster"], 8)
        a, b = (x - 0.31, x + 0.09) if s > 0 else (x - 0.09, x + 0.31)
        box(coll, f"Blanket{i}", (a, y - 0.18, 0.375), (b, y + 0.18, 0.43), M["accent"] if not ft else M["paint"])
        slot(coll, f"#Slot#Spot_{i}", (x, y, 0.42), (1.5, y, 0.42))
    timber(coll, "Cabinet", (1.2, 2.58, 0.1), (1.8, 2.83, 1.0), M["wood"] if ft else M["paint"], 2, 2, 0, 0.022)
    for k, x in enumerate((1.23, 1.515)):
        timber(coll, f"CabinetDoor{k}", (x, 2.555, 0.16), (x + 0.255, 2.59, 0.62), M["woodlight"] if ft else M["metal"], 2, 1, k, 0.01)
        ball(coll, f"CabinetKnob{k}", (1.46 + 0.08 * k, 2.545, 0.4), (0.018, 0.018, 0.018), M["metal"], 1)
    timber(coll, "CabinetTop", (1.16, 2.54, 0.99), (1.84, 2.86, 1.04), rib, 0, 1, 0, 0.01)
    for k in range(3):
        jar(coll, f"Jar{k}", (1.3 + k * 0.2, 2.7), 1.035, M, M["glass"] if k != 1 else M["plaster"], 0.14, 0.05)
    pole(coll, "LampCord", (1.5, 1.78, 1.36), (1.5, 1.78, 1.9 if not walls else 1.9), 0.008, M["metal"], 4)
    lantern(coll, "Lamp", 1.5, 1.78, 1.03, M, ft)
    if walls:
        pole(coll, "LampBeam", (0.1, 1.78, 1.56), (2.9, 1.78, 1.56), 0.045, rib, 7)
    else:
        pole(coll, "LampBeam", (0.1, 1.78, 1.93), (2.9, 1.78, 1.93), 0.05, rib, 7)
    for k, x in enumerate((0.45, 2.55)):
        timber(coll, f"HerbBed{k}", (x - 0.3, 0.13, 0.09), (x + 0.3, 0.42, 0.28), M["woodlight"] if ft else M["metal"], 0, 2, k, 0.016)
        for j, dx in enumerate((-0.17, 0.0, 0.17)):
            tuft(coll, f"Herbs{k}{j}", (x + dx, 0.275, 0.33), (0.1, 0.1, 0.09 + 0.02 * (j % 2)), M["leaf"], 700 + 3 * k + j, 7, -0.8)
    y, z = (0.46, 1.16) if walls else (0.1, 1.68)
    timber(coll, "SignBoard", (1.25, y, z), (1.75, y + 0.045, z + 0.22), M["woodlight"] if ft else M["metal"], 0, 1, 0, 0.014)
    slab(coll, "SignLeaf", [(1.4, z + 0.11), (1.46, z + 0.175), (1.55, z + 0.17), (1.6, z + 0.11), (1.55, z + 0.05), (1.46, z + 0.045)], y - 0.015, y + 0.005, M["leaf"])
    if not walls:
        for k, x in enumerate((1.32, 1.68)):
            pole(coll, f"SignCord{k}", (x, 0.12, z + 0.21), (x, 0.08, 1.94), 0.007, M["metal"], 4)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


def bathhouse(coll, f, full=True):
    """3x3x2. Back two rows: closed steam room with stove. Front row: porch with a warm tub.
    Flat plank roof at z=2.0 (stackable); nothing pokes above it."""
    M = mats(f)
    ft = f == "Folktails"
    wall = M["plaster"] if ft else M["accent"]
    frame = M["wood"] if ft else M["paint"]
    rib = M["wooddark"] if ft else M["metal"]
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.1)
    for i, (x, y) in enumerate([(0.09, 0.09), (2.91, 0.09), (0.09, 2.91), (2.91, 2.91), (0.09, 1.0), (2.91, 1.0)]):
        hall_post(coll, f"Post{i}", x, y, 0.07, 1.76 if full else 0.9, M, ft, 0.088)
    if not full:
        return
    timber(coll, "WallBack", (0.12, 2.87, 0.1), (2.88, 2.97, 1.76), wall, 0, 2, 0, 0.008)
    for i, x in enumerate((0.03, 2.87)):
        timber(coll, f"WallSide{i}", (x, 1.04, 0.1), (x + 0.1, 2.87, 1.757), wall, 1, 2, i, 0.008)
        out = x - 0.02 if i == 0 else x + 0.08
        for k, y in enumerate((1.45, 2.3)):
            glow(coll, f"SideWindow{i}{k}", (out, y, 0.92), (out + 0.04, y + 0.36, 1.24), M["glass"])
            for j, z in enumerate((0.87, 1.24)):
                timber(coll, f"SideSill{i}{k}{j}", (out - 0.006, y - 0.04, z), (out + 0.046, y + 0.4, z + 0.05), rib, 1, 1, k, 0.008)
        for k, y in enumerate((1.18, 2.02, 2.76)):
            timber(coll, f"SideStud{i}{k}", (x - 0.02, y - 0.04, 0.1), (x + 0.12, y + 0.04, 1.77), rib, 2, 1, k, 0.012)
        timber(coll, f"SideRail{i}", (x - 0.028, 1.05, 0.72), (x + 0.128, 2.86, 0.8), rib, 1, 2, i, 0.01)
    for i, (x0, x1) in enumerate(((0.12, 1.2), (1.8, 2.88))):
        timber(coll, f"FrontWall{i}", (x0, 0.96, 0.1), (x1, 1.06, 1.76), wall, 0, 2, i, 0.008)
        a = x0 + 0.22
        glow(coll, f"Window{i}", (a, 0.93, 0.94), (a + 0.62, 0.97, 1.24), M["glass"])
        for j, z in enumerate((0.88, 1.24)):
            timber(coll, f"WindowSill{i}{j}", (a - 0.05, 0.9, z), (a + 0.67, 0.98, z + 0.06), rib, 0, 1, j, 0.01)
        for j, dx in enumerate((0.2, 0.4)):
            timber(coll, f"Mullion{i}{j}", (a + dx, 0.918, 0.935), (a + dx + 0.03, 0.975, 1.245), rib, 2, 1, j, 0.006)
    for k, x in enumerate((1.18, 1.74)):
        timber(coll, f"DoorPost{k}", (x, 0.92, 0.1), (x + 0.08, 1.09, 1.36), rib, 2, 1, k, 0.012)
    timber(coll, "Lintel", (1.18, 0.93, 1.33), (1.82, 1.08, 1.76), rib, 0, 2, 0, 0.014)
    for k in range(3):
        x = 1.265 + k * 0.155
        slab(coll, f"Curtain{k}", [(x, 1.34), (x + 0.15, 1.34), (x + 0.15, 1.02), (x + 0.075, 0.96), (x, 1.02)], 0.975, 1.0, M["cap"] if k == 1 else M["accent"])
    for i, x in enumerate((0.64, 2.36)):
        timber(coll, f"BackStud{i}", (x - 0.04, 2.89, 0.1), (x + 0.04, 2.995, 1.77), rib, 2, 1, i, 0.012)
    timber(coll, "Cornice", (-0.06, -0.06, 1.741), (3.06, 0.14, 1.86), rib, 0, 1, 0, 0.018)
    timber(coll, "CorniceBack", (-0.06, 2.86, 1.741), (3.06, 3.06, 1.86), rib, 0, 1, 1, 0.018)
    for k, x in enumerate((-0.06, 2.86)):
        timber(coll, f"CorniceSide{k}", (x, 0.14, 1.743), (x + 0.2, 2.86, 1.858), rib, 1, 1, k, 0.018)
    floor_boards(coll, "Deck", -0.02, -0.02, 3.02, 3.02, 1.855, 1.955, M, ft, 12 if ft else 6)
    for i, (mn, mx) in enumerate([((-0.06, -0.06), (3.06, 0.04)), ((-0.06, 2.96), (3.06, 3.06))]):
        timber(coll, f"RoofRim{i}", (*mn, 1.91), (*mx, 2.0), frame, 0, 2, i, 0.012)
    for i, x in enumerate((-0.06, 2.96)):
        timber(coll, f"RoofRimSide{i}", (x, 0.04, 1.912), (x + 0.1, 2.96, 1.998), frame, 1, 2, i, 0.012)
    floor_boards(coll, "Porch", 0.18, 0.06, 2.82, 0.94, 0.07, 0.11, M, ft, 4 if ft else 6)
    if ft:
        turned(coll, "Tub", (0.75, 0.5), [(0.09, 0.39), (0.5, 0.43), (0.5, 0.37), (0.36, 0.36)], M["woodlight"], 16)
        for k, z in enumerate((0.17, 0.39)):
            turned(coll, f"TubBand{k}", (0.75, 0.5), [(z, 0.385), (z + 0.005, 0.432 + 0.008 * k), (z + 0.045, 0.437 + 0.008 * k), (z + 0.05, 0.39)], M["metal"], 16)
        turned(coll, "TubWater", (0.75, 0.5), [(0.43, 0.375), (0.455, 0)], M["water"], 16)
    else:
        for nm, mn, mx in (("F", (0.3, 0.1), (1.2, 0.17)), ("B", (0.3, 0.83), (1.2, 0.9)), ("L", (0.3, 0.17), (0.37, 0.83)), ("R", (1.13, 0.17), (1.2, 0.83))):
            timber(coll, f"Tub{nm}", (*mn, 0.09), (*mx, 0.5), M["metal"], 0, 2, len(nm), 0.018)
        for k, x in enumerate((0.42, 0.87)):
            timber(coll, f"TubPlate{k}", (x, 0.083, 0.16), (x + 0.21, 0.11, 0.43), M["paint"], 2, 1, k, 0.008)
        box(coll, "TubWater", (0.355, 0.155, 0.38), (1.145, 0.845, 0.455), M["water"])
    for i, (x, y) in enumerate([(0.61, 0.36), (0.89, 0.36), (0.61, 0.64), (0.89, 0.64)]):
        slot(coll, f"#Slot#Float_{i}", (x, y, 0.42), (0.75, 0.5, 0.42))
    timber(coll, "PorchBench", (1.9, 0.68, 0.3), (2.8, 0.9, 0.36), M["woodlight"], 0, 1, 0, 0.014)
    for k, x in enumerate((2.0, 2.7)):
        timber(coll, f"PorchBenchLeg{k}", (x - 0.035, 0.72, 0.1), (x + 0.035, 0.86, 0.305), frame, 2, 1, k, 0.01)
    for i, x in enumerate((2.15, 2.6)):
        slot(coll, f"#Slot#Seat_{i}", (x, 0.8, 0.36), (x, 0.0, 0.36))
    for t, (y0, z) in enumerate([(2.2, 0.45), (2.55, 0.75)]):
        timber(coll, f"Tier{t}", (0.14, y0, z - 0.06), (2.86, y0 + 0.31, z), M["woodlight"] if ft else M["metal"], 0, 3, t, 0.012)
    for i, (x, y, z) in enumerate([(0.6, 2.35, 0.45), (1.5, 2.35, 0.45), (2.4, 2.35, 0.45), (1.0, 2.7, 0.75), (2.0, 2.7, 0.75), (2.65, 2.7, 0.75)]):
        slot(coll, f"#Slot#Seat_{2 + i}", (x, y, z), (x, 1.0, z))
    timber(coll, "Stove", (0.2, 1.35, 0.1), (0.7, 1.85, 0.62), M["metal"], 0, 2, 0, 0.04)
    timber(coll, "StoveRim", (0.17, 1.32, 0.61), (0.73, 1.88, 0.68), M["wooddark"] if ft else M["paint"], 0, 1, 0, 0.012)
    for i, (x, y) in enumerate([(0.32, 1.48), (0.56, 1.5), (0.44, 1.72), (0.6, 1.74), (0.3, 1.73)]):
        rock(coll, f"HotRock{i}", (x, y, 0.675), (0.09, 0.08, 0.07), M["plaster"], 660 + i, i)
    glow(coll, "StoveDoor", (0.35, 1.32, 0.2), (0.55, 1.36, 0.4), M["glass"])
    keg(coll, "SteamBucket", (0.95, 1.5), M, 0.09, 0.12, 0.24)
    keg(coll, "Bucket", (2.62, 0.3), M, 0.09, 0.11, 0.21)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))


# ---------- 0.40.0: detailed props and toadstools
def mug(coll, name, c, z, M, wood=True, r=0.062, h=0.115):
    body = M["wood"] if wood else M["metal"]
    x, y = c
    turned(coll, name, c, [(z, r * 0.9), (z + h * 0.5, r), (z + h, r * 0.92), (z + h, r * 0.74), (z + h * 0.72, r * 0.72)], body, 10)
    turned(coll, name + "Drink", c, [(z + h * 0.7, r * 0.74), (z + h * 0.86, r * 0.7)], M["cap"] if wood else M["thatch"], 10)
    for k, t in enumerate((0.16, 0.72)):
        tube(coll, f"{name}Band{k}", c, r * 1.08, r * 0.9, z + h * t, z + h * (t + 0.12), M["metal"] if wood else M["accent"], 10)
    sweep(coll, name + "Handle", [(x + r * 0.9, y, z + h * 0.84), (x + r * 1.6, y, z + h * 0.74), (x + r * 1.62, y, z + h * 0.34), (x + r * 0.9, y, z + h * 0.2)], r * 0.2, body, 5)
def plate(coll, name, c, z, M, r=0.135):
    turned(coll, name, c, [(z, r * 0.68), (z + 0.022, r), (z + 0.03, r * 0.96), (z + 0.016, r * 0.72), (z + 0.016, 0)], M["woodlight"], 12)
def loaf(coll, name, c, z, M):
    x, y = c
    ball(coll, name, (x, y, z + 0.04), (0.11, 0.068, 0.058), M["thatch"], 2)
    for k, dx in enumerate((-0.045, 0.0, 0.045)):
        strut(coll, f"{name}Cut{k}", (x + dx - 0.015, y - 0.035, z + 0.096), (x + dx + 0.015, y + 0.035, z + 0.096), 0.016, 0.014, M["plaster"])
def carrot(coll, name, c, z, M, a):
    x, y = c
    dx, dy = math.cos(a), math.sin(a)
    pole(coll, name, (x - dx * 0.075, y - dy * 0.075, z + 0.03), (x + dx * 0.08, y + dy * 0.08, z + 0.016), 0.03, M["cap"], 7, 0.008)
    for k, s in enumerate((-0.6, 0.0, 0.6)):
        sweep(coll, f"{name}Top{k}", [(x - dx * 0.072, y - dy * 0.072, z + 0.034), (x - dx * 0.11 - dy * s * 0.04, y - dy * 0.11 + dx * s * 0.04, z + 0.075)], 0.009, M["leaf"], 4)
def berries(coll, name, c, z, M, n=7, r=0.033):
    for k in range(n):
        a, d = k * 2.39996, r * 1.5 * math.sqrt(k)  * 0.8
        ball(coll, f"{name}B{k}", (c[0] + d * math.cos(a), c[1] + d * math.sin(a), z + r * 0.9 + (0.03 if k == 0 else 0)), (r, r, r * 0.95), M["berry"], 1)
def woven_basket(coll, name, c, z, M, r=0.17):
    x, y = c
    for k in range(5):
        t = z + k * 0.028
        rr = r * (0.72 + 0.07 * k)
        turned(coll, f"{name}Weave{k}", c, [(t, rr * 0.93), (t + 0.014, rr * (1.04 if k % 2 else 0.98)), (t + 0.028, rr * 0.95)], M["thatch"] if k % 2 else M["wood"], 12, 0.26 * k)
    top = z + 0.14
    sweep(coll, name + "Rim", [(x + r * math.cos(math.tau * k / 12), y + r * math.sin(math.tau * k / 12), top) for k in range(13)], 0.017, M["wood"], 5)
    sweep(coll, name + "Handle", [(x + r * math.cos(math.pi * k / 8), y, top + r * 1.15 * math.sin(math.pi * k / 8)) for k in range(9)], 0.016, M["wood"], 5)
    berries(coll, name + "Heap", c, z + 0.085, M, 9, r * 0.26)
def jug(coll, name, c, z, M, h=0.27):
    x, y = c
    turned(coll, name, c, [(z, h * 0.22), (z + h * 0.12, h * 0.34), (z + h * 0.42, h * 0.37), (z + h * 0.68, h * 0.17), (z + h * 0.86, h * 0.14), (z + h, h * 0.2), (z + h * 0.96, h * 0.11)], M["plaster"], 12)
    tube(coll, name + "Band", c, h * 0.385, h * 0.3, z + h * 0.36, z + h * 0.45, M["paint"], 12)
    turned(coll, name + "Cork", c, [(z + h * 0.94, h * 0.1), (z + h * 1.12, h * 0.12), (z + h * 1.13, 0)], M["wood"], 8)
    sweep(coll, name + "Handle", [(x + h * 0.15, y, z + h * 0.9), (x + h * 0.44, y, z + h * 0.82), (x + h * 0.48, y, z + h * 0.56), (x + h * 0.34, y, z + h * 0.42)], h * 0.055, M["plaster"], 6)
def lathe_wavy(coll, name, c, prof, mat, segs):
    """turned() with a per-point ripple: prof = [(z, r, dr, dz), ...], dr/dz alternate sign around the ring (gills, rim waves)."""
    bm = bmesh.new()
    R = []
    for z, r, dr, dz in prof:
        if r == 0:
            R.append([bm.verts.new((c[0], c[1], z))])
            continue
        R.append([bm.verts.new((c[0] + (r + dr * (1 if i % 2 else -1)) * math.cos(math.tau * i / segs),
                                c[1] + (r + dr * (1 if i % 2 else -1)) * math.sin(math.tau * i / segs), z + dz * (i % 2))) for i in range(segs)])
    for a, b in zip(R, R[1:]):
        for i in range(segs):
            j = (i + 1) % segs
            bm.faces.new([a[0], b[j], b[i]] if len(a) == 1 else [a[i], a[j], b[0]] if len(b) == 1 else [a[i], a[j], b[j], b[i]])
    rm = max(p[1] for p in prof)
    return _emit(coll, name, bm, mat, lambda fc, v: _lerp(_reg(mat), 0.5 + 0.49 * (v.co.x - c[0]) / (rm * 1.1), 0.5 + 0.49 * (v.co.y - c[1]) / (rm * 1.1)))
def toadstool(coll, i, x, y, h, r, M, lean=(0, 0), segs=11):
    """Bulb foot, bent stem with a hanging skirt, pleated gills, curled cap with flat warts lying on it."""
    s = r / 0.3
    lx, ly = lean[0] + math.cos(i * 2.3) * 0.035 * s, lean[1] + math.sin(i * 2.3) * 0.035 * s
    turned(coll, f"Foot{i}", (x, y), [(0.02, r * 0.4), (0.02 + h * 0.1, r * 0.46), (0.02 + h * 0.24, r * 0.26)], M["plaster"], 10)
    pole(coll, f"Stem{i}", (x, y, 0.02 + h * 0.18), (x + lx, y + ly, h - 0.02 * s), r * 0.27, M["plaster"], 10, r * 0.19)
    c = (x + lx * 0.7, y + ly * 0.7)
    turned(coll, f"Skirt{i}", c, [(h * 0.6, r * 0.42), (h * 0.66, r * 0.33), (h * 0.74, r * 0.2)], M["plaster"], 12)
    c = (x + lx, y + ly)
    lathe_wavy(coll, f"Gill{i}", c, [(h - 0.015 * s, r * 0.2, 0, 0), (h - 0.035 * s, r * 0.62, 0, 0.045 * s), (h - 0.03 * s, r * 0.95, 0, 0.022 * s)], M["plaster"], 28)
    dome = [(h - 0.03 * s, r * 0.95), (h - 0.038 * s, r * 1.06), (h + 0.02 * s, r * 1.04), (h + 0.1 * s, r * 0.87), (h + 0.165 * s, r * 0.6), (h + 0.2 * s, r * 0.3), (h + 0.21 * s, 0)]
    lathe_wavy(coll, f"Cap{i}", c, [(z, rr, r * 0.018 if rr > r * 0.8 else 0, 0.012 * s if k < 3 else 0) for k, (z, rr) in enumerate(dome)], M["cap"], 20)
    for k in range(9):
        a = k * 2.39996 + i
        d = r * (0.14 + 0.84 * math.sqrt((k + 0.5) / 9)) * 0.95
        for (z0, r0), (z1, r1) in zip(dome[2:], dome[3:]):
            if r1 <= d <= r0:
                z = z0 + (z1 - z0) * (r0 - d) / (r0 - r1)
                tilt = math.atan2(z1 - z0, r0 - r1)
                n = Vector((math.cos(a) * math.sin(tilt), math.sin(a) * math.sin(tilt), math.cos(tilt)))
                p = Vector((c[0] + d * math.cos(a), c[1] + d * math.sin(a), z))
                u = n.orthogonal().normalized()
                w = n.cross(u)
                bm = bmesh.new()
                size = r * (0.085 + 0.05 * ((k + i) % 3) / 2)
                ring = [bm.verts.new(p + (u * math.cos(math.tau * j / 7) + w * math.sin(math.tau * j / 7)) * size * (1 + 0.18 * (j % 2)) - n * 0.004) for j in range(7)]
                top = bm.verts.new(p + n * size * 0.42)
                for j in range(7):
                    bm.faces.new((ring[j], ring[(j + 1) % 7], top))
                bm.faces.new(ring[::-1])
                _emit(coll, f"Wart{i}_{k}", bm, M["plaster"], lambda fc, v: _lerp(_reg(M["plaster"]), 0.3 + (v.co.x - p.x) / r, 0.3 + (v.co.y - p.y) / r))
                break
def picnic_table(coll, f, full=True):
    """Table with two benches (2x2): four seats facing the table. Folktails: plank top on crossed legs, log benches, lunch
    laid out. Iron Teeth: pedestal frame, lamp and tool box."""
    M = mats(f)
    ft = f == "Folktails"
    light = M["woodlight"]
    for k, x in enumerate((0.42, 1.58)):
        if ft:
            strut(coll, f"Leg{k}a", (x - 0.04, 0.6, 0), (x - 0.04, 1.36, 0.51), 0.075, 0.09, M["wood"])
            strut(coll, f"Leg{k}b", (x + 0.04, 1.4, 0), (x + 0.04, 0.64, 0.51), 0.075, 0.09, M["wood"])
        else:
            timber(coll, f"Foot{k}", (x - 0.06, 0.66, 0), (x + 0.06, 1.34, 0.085), M["metal"], 1)
            timber(coll, f"Leg{k}", (x - 0.06, 0.9, 0.08), (x + 0.06, 1.1, 0.47), M["accent"], 2, 2, k)
            timber(coll, f"Head{k}", (x - 0.055, 0.66, 0.44), (x + 0.055, 1.34, 0.505), M["accent"], 1, 1, k)
    if not full:
        return
    timber(coll, "Stretcher", (0.36, 0.955, 0.2), (1.64, 1.045, 0.29), light, 0, 1)
    for k in range(4):
        d = (0.0, 0.035, 0.01, 0.045)[k] if ft else 0.0
        timber(coll, f"Top{k}", (0.13 + d, 0.6 + k * 0.202, 0.5), (1.87 - d * 0.8, 0.795 + k * 0.202, 0.565), light, 0, 1, k)
    for j, y in enumerate((0.3, 1.7)):
        # the picnic table keeps its full front bench; beavers step over it (check exception)
        if ft:
            pole(coll, f"Bench{j}", (0.18, y, 0.235), (1.82, y, 0.235), 0.105, light, 9)
            for k, x in enumerate((0.42, 1.58)):
                post(coll, f"BenchLeg{j}_{k}", (x, y), 0.1, 0, 0.19, M["wood"], 7)
        else:
            timber(coll, f"Bench{j}", (0.2, y - 0.14, 0.27), (1.8, y + 0.14, 0.335), light, 0, 2, j)
            for k, x in enumerate((0.42, 1.58)):
                timber(coll, f"BenchLeg{j}_{k}", (x - 0.05, y - 0.115, 0), (x + 0.05, y + 0.115, 0.275), M["metal"], 1)
    if ft:
        box(coll, "Runner", (0.3, 0.9, 0.564), (1.7, 1.1, 0.571), M["paint"])
        woven_basket(coll, "Basket", (0.55, 1.0), 0.571, M)
        jug(coll, "Jug", (1.02, 1.0), 0.571, M)
        plate(coll, "PlateBread", (1.4, 1.0), 0.571, M, 0.15)
        loaf(coll, "Loaf", (1.4, 1.0), 0.595, M)
        for k, (x, y) in enumerate([(0.95, 0.75), (1.25, 1.25)]):
            plate(coll, f"Plate{k}", (x, y), 0.565, M)
            carrot(coll, f"Carrot{k}", (x, y), 0.583, M, 0.4 + 2.4 * k)
            berries(coll, f"Snack{k}", (x + 0.04, y + (0.045, -0.045)[k]), 0.578, M, 3, 0.026)
        for k, (x, y) in enumerate([(0.55, 0.73), (1.6, 0.76), (0.62, 1.28), (1.62, 1.25)]):
            mug(coll, f"Cup{k}", (x, y), 0.565, M)
    else:
        bath_lamp(coll, "Lamp", 0.85, 1.0, 0.565, M, False)
        timber(coll, "ToolBox", (1.18, 0.9, 0.565), (1.52, 1.08, 0.69), M["paint"], 0)
        sweep(coll, "ToolHandle", [(1.23, 0.99, 0.68), (1.25, 0.99, 0.76), (1.45, 0.99, 0.76), (1.47, 0.99, 0.68)], 0.014, M["metal"], 5)
        jug(coll, "Jug", (0.4, 1.0), 0.565, M, 0.24)
        for k, (x, y) in enumerate([(1.0, 0.76), (0.6, 1.24)]):
            plate(coll, f"Plate{k}", (x, y), 0.565, M)
            loaf(coll, f"Loaf{k}", (x, y), 0.588, M)
        for k, (x, y) in enumerate([(0.6, 0.76), (1.1, 1.26), (1.6, 0.78)]):
            mug(coll, f"Cup{k}", (x, y), 0.565, M, False)
    for k, x in enumerate((0.6, 1.4)):
        slot(coll, f"#Slot#Bench_{k}", (x, 0.3, 0.35), (x, 1.0, 0.35))
        slot(coll, f"#Slot#Bench_{k + 2}", (x, 1.7, 0.35), (x, 1.0, 0.35))
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))
# ---------- 0.40.1: interior props, stall, bar and lookout
def jar(coll, name, c, z, M, fill, h=0.17, r=0.045):
    """Bottle when slim, else a tied preserve jar: bellied body, label, neck and cap or cloth."""
    x, y = c
    if r <= 0.037:
        turned(coll, name, c, [(z, r * 0.85), (z + h * 0.08, r), (z + h * 0.55, r), (z + h * 0.72, r * 0.42), (z + h, r * 0.34), (z + h, 0)], fill, 10)
        tube(coll, name + "Label", c, r * 1.07, r * 0.9, z + h * 0.2, z + h * 0.45, M["plaster"], 10)
        turned(coll, name + "Lip", c, [(z + h * 0.94, r * 0.36), (z + h, r * 0.46), (z + h * 1.04, r * 0.34)], M["woodlight"], 8)
        turned(coll, name + "Lid", c, [(z + h * 1.02, r * 0.3), (z + h * 1.16, r * 0.34), (z + h * 1.17, 0)], M["wood"], 7)
        return
    turned(coll, name, c, [(z, r * 0.72), (z + h * 0.18, r * 1.08), (z + h * 0.5, r * 1.16), (z + h * 0.74, r * 0.9), (z + h * 0.82, r * 0.62), (z + h, r * 0.66), (z + h, 0)], fill, 12)
    tube(coll, name + "Label", c, r * 1.2, r, z + h * 0.34, z + h * 0.56, M["plaster"], 12)
    turned(coll, name + "Lid", c, [(z + h * 0.92, r * 0.98), (z + h, r * 0.8), (z + h * 1.14, r * 0.55), (z + h * 1.16, 0)], M["thatch"], 9, 0.3)
    tube(coll, name + "Tie", c, r * 0.86, r * 0.6, z + h * 0.96, z + h * 1.01, M["wood"], 9)
def basket(coll, name, c, z, M, fill, seed, r=0.14):
    """Woven basket with a rim and a handle: blueberries, or carrots when the fill is the golden material."""
    x, y = c
    for k in range(4):
        t, rr = z + k * 0.03, r * (0.74 + 0.08 * k)
        turned(coll, f"{name}Weave{k}", c, [(t, rr * 0.93), (t + 0.015, rr * (1.05 if k % 2 else 0.98)), (t + 0.03, rr * 0.95)], M["thatch"] if k % 2 else M["wood"], 12, 0.26 * k)
    top = z + 0.12
    sweep(coll, name + "Rim", [(x + r * math.cos(math.tau * k / 12), y + r * math.sin(math.tau * k / 12), top) for k in range(13)], 0.015, M["wood"], 5)
    sweep(coll, name + "Handle", [(x, y + r * math.cos(math.pi * k / 8), top + r * 0.95 * math.sin(math.pi * k / 8)) for k in range(9)], 0.012, M["wood"], 5)
    if fill == M["cap"]:
        for k in range(6):
            a = k * math.tau / 6
            carrot(coll, f"{name}Carrot{k}", (x + r * 0.38 * math.cos(a), y + r * 0.38 * math.sin(a)), z + 0.09 + 0.014 * (k % 2), M, a)
    else:
        berries(coll, name + "Heap", c, z + 0.085, M, 11, r * 0.25)
def barrel(coll, name, p, M, z=0.0):
    keg(coll, name, p, M, z, 0.14, 0.34)
    for k, a in enumerate((0.0, 2.1, 4.2)):
        ball(coll, f"{name}Peg{k}", (p[0] + 0.06 * math.cos(a), p[1] + 0.06 * math.sin(a), z + 0.325), (0.018, 0.018, 0.012), M["wood"])
def crate(coll, name, p, M, z=0.0, s=0.24):
    """Slatted box: corner posts, three boards a side with gaps, a brace, goods showing on top."""
    x, y = p
    h = s / 2
    box(coll, name, (x - h + 0.02, y - h + 0.02, z), (x + h - 0.02, y + h - 0.02, z + s * 0.86), M["wooddark"])
    for i, (sx, sy) in enumerate(((-1, -1), (1, -1), (1, 1), (-1, 1))):
        box(coll, f"{name}Post{i}", (x + sx * h - 0.022, y + sy * h - 0.022, z), (x + sx * h + 0.022, y + sy * h + 0.022, z + s + 0.012), M["wood"])
    for k in range(3):
        a, b = z + 0.012 + k * s / 3, z + 0.012 + k * s / 3 + s / 3 - 0.03
        for j, q in enumerate((-1, 1)):
            box(coll, f"{name}SideX{k}{j}", (x - h + 0.02, y + q * h - 0.012, a), (x + h - 0.02, y + q * h + 0.006, b), M["plank"])
            box(coll, f"{name}SideY{k}{j}", (x + q * h - 0.012, y - h + 0.02, a), (x + q * h + 0.006, y + h - 0.02, b), M["plank"])
    strut(coll, name + "Brace", (x - h + 0.03, y - h - 0.012, z + 0.02), (x + h - 0.03, y - h - 0.012, z + s - 0.03), 0.03, 0.014, M["wood"])
    for k in range(5):
        a = k * 2.39996
        ball(coll, f"{name}Goods{k}", (x + h * 0.5 * math.cos(a) * (k > 0), y + h * 0.5 * math.sin(a) * (k > 0), z + s * 0.9), (s * 0.19, s * 0.19, s * 0.14), M["thatch"], 1)
def sack(coll, name, p, M, z=0.0, r=0.11):
    turned(coll, name, p, [(z, r * 0.85), (z + r * 0.6, r * 1.1), (z + r * 1.6, r * 0.8), (z + r * 2.0, r * 0.3), (z + r * 2.35, r * 0.52), (z + r * 2.3, 0)], M["thatch"], 11)
    tube(coll, name + "Tie", p, r * 0.36, r * 0.2, z + r * 1.96, z + r * 2.08, M["wood"], 9)
def chalkboard(coll, name, x, y, z, M, w=0.34, h=0.22):
    box(coll, name, (x - w / 2, y - 0.012, z), (x + w / 2, y + 0.012, z + h), M["wooddark"])
    for k, (a, b) in enumerate(((0.62, 0.72), (0.42, 0.5), (0.2, 0.62))):
        box(coll, f"{name}Line{k}", (x - w * b / 2, y - 0.018, z + h * a), (x + w * b / 2 - 0.04 * k, y - 0.011, z + h * a + 0.022), M["plaster"])
    box(coll, name + "Frame", (x - w / 2 - 0.018, y - 0.018, z + h), (x + w / 2 + 0.018, y + 0.018, z + h + 0.022), M["woodlight"])
def stall(coll, f, full=True):
    """Berry stall: plank counter with fruit baskets, thatched awning on log posts, shelf of jam jars."""
    M = mats(f)
    posts = [(0.1, 1.15), (1.9, 1.15), (0.1, 1.9), (1.9, 1.9)]
    for i, (x, y) in enumerate(posts if full else posts[:2]):
        pole(coll, f"Post{i}", (x, y, 0), (x, y, (1.31 if y < 1.5 else 1.55) if full else 0.8), 0.055, M["wood"], 9, 0.048)
    boards(coll, "Front", 0.14, 1.86, 0.03, 0.53, 8, M["woodlight"], False, 1.07, 1.13)
    for j, x in enumerate((0.14, 1.8)):
        timber(coll, f"Side{j}", (x, 1.12, 0.03), (x + 0.06, 1.36, 0.53), M["woodlight"], 1, 2, j, 0.012)
    if not full:
        return
    timber(coll, "CounterTop", (0.04, 1.0, 0.53), (1.96, 1.4, 0.6), M["wood"], 0, 3, 0, 0.018)
    for i, x in enumerate((0.45, 1.0, 1.55)):
        basket(coll, f"Basket{i}", (x, 1.2), 0.6, M, M["berry"] if i != 1 else M["cap"], 70 + i, 0.17)
    for i, x in enumerate((0.1, 1.9)):
        strut(coll, f"Rafter{i}", (x, 0.92, 1.25), (x, 2.0, 1.56), 0.05, 0.06, M["wood"])
    pole(coll, "Lintel", (0.02, 1.15, 1.29), (1.98, 1.15, 1.29), 0.035, M["wood"], 7)
    roof_side(coll, "Roof", -0.05, 2.05, (0.85, 1.24), (2.05, 1.58), 3, M, True, 570)
    for k in range(8):  # scalloped cloth under the eave
        x = 0.14 + k * 0.245
        slab(coll, f"Flag{k}", [(x - 0.11, 1.32), (x + 0.11, 1.32), (x + 0.11, 1.27), (x, 1.21), (x - 0.11, 1.27)], 0.9, 0.925, M["cap"] if k % 2 else M["plaster"])
    for k, x in enumerate((0.25, 1.75)):
        timber(coll, f"ShelfLeg{k}", (x - 0.035, 1.77, 0.0), (x + 0.035, 1.84, 0.62), M["wood"], 2, 1, k, 0.012)
    timber(coll, "Shelf", (0.2, 1.7, 0.6), (1.8, 1.9, 0.65), M["woodlight"], 0, 2, 0, 0.012)
    for i, x in enumerate((0.42, 0.66, 0.9, 1.18, 1.42, 1.62)):
        jar(coll, f"Jar{i}", (x, 1.8), 0.645, M, M["cap"] if i % 3 == 0 else M["plaster"] if i % 3 == 1 else M["paint"], 0.15 + 0.03 * (i % 2))
    tuft(coll, "Bush", (1.75, 0.25, 0.13), (0.19, 0.19, 0.19), M["leaf"], 75, 14, -0.6)
    dotted(coll, "Berry", (1.75, 0.25, 0.13), (0.19, 0.19, 0.19), 6, 0.035, [M["barkred"]], 3)
    for k, x in enumerate((0.72, 1.28)):
        plate(coll, f"Tray{k}", (x, 1.07), 0.6, M, 0.085)
        if k:
            loaf(coll, "TrayLoaf", (x, 1.07), 0.62, M)
        else:
            berries(coll, "TrayBerries", (x, 1.07), 0.615, M, 6, 0.024)
    for k, x in enumerate((0.24, 0.5, 1.5, 1.76)):  # bunches hung from the lintel
        pole(coll, f"Twine{k}", (x, 1.13, 1.13), (x, 1.13, 1.28), 0.006, M["wood"], 4)
        if k % 2:
            berries(coll, f"Bunch{k}", (x, 1.13), 1.05, M, 6, 0.028)
        else:
            for j in (-1, 0, 1):
                pole(coll, f"HungCarrot{k}{j + 1}", (x + j * 0.022, 1.13, 1.15), (x + j * 0.05, 1.13 - 0.012 * j, 1.0), 0.028, M["cap"], 7, 0.006)
    chalkboard(coll, "Price", 1.0, 1.045, 0.17, M, 0.46, 0.28)
    crate(coll, "BerryCrate", (0.24, 0.78), M, 0.0, 0.26)
    berries(coll, "CrateBerries", (0.24, 0.78), 0.245, M, 10, 0.033)
    sack(coll, "Sack", (1.56, 0.82), M, 0.0, 0.12)
    _stall_slots(coll)
def stall_it(coll, f, full=True):
    """Iron Teeth berry kiosk: riveted counter, plank roof, a sign with a gear and crates of fruit."""
    M = mats(f)
    timber(coll, "Kiosk", (0.1, 1.2, 0), (1.9, 1.95, 0.56), M["metal"], 0, 3, 0, 0.022)
    for k, x in enumerate((0.16, 0.74, 1.32)):
        timber(coll, f"Panel{k}", (x, 1.182, 0.08), (x + 0.52, 1.215, 0.5), M["paint"], 0, 1, k, 0.012)
    if not full:
        return
    timber(coll, "Counter", (0.04, 1.08, 0.555), (1.96, 1.46, 0.645), M["woodlight"], 0, 3, 0, 0.018)
    for k in range(9):
        timber(coll, f"Back{k}", (0.1 + k * 0.2, 1.86, 0.56), (0.3 + k * 0.2, 1.93 + 0.012 * (k % 2), 1.38), M["paint"], 2, 1, k, 0.01)
    for i, x in enumerate((0.11, 1.89)):
        pole(coll, f"Pole{i}", (x, 1.17, 0.64), (x, 1.17, 1.33), 0.035, M["metal"], 8)
        timber(coll, f"BackPost{i}", (x - 0.045, 1.87, 0.5), (x + 0.045, 1.96, 1.47), M["metal"], 2, 1, i, 0.012)
        strut(coll, f"Rafter{i}", (x, 0.99, 1.28), (x, 1.99, 1.48), 0.05, 0.055, M["metal"])
    roof_side(coll, "Roof", -0.05, 2.05, (0.95, 1.29), (2.05, 1.51), 2, M, False, 580)
    for k, x in enumerate((0.0, 0.66, 1.34, 2.0)):
        strut(coll, f"Seam{k}", (x, 0.98, 1.39), (x, 2.02, 1.6), 0.035, 0.035, M["metal"])
    for k, x in enumerate((0.72, 1.28)):
        pole(coll, f"SignLeg{k}", (x, 1.93, 1.45), (x, 1.93, 1.66), 0.016, M["metal"], 5)
    timber(coll, "Sign", (0.6, 1.895, 1.62), (1.4, 1.955, 1.84), M["paint"], 0, 2, 0, 0.015)
    pole(coll, "SignGear", (1.0, 1.9, 1.73), (1.0, 1.86, 1.73), 0.075, M["cap"], 10)
    for i, x in enumerate((0.35, 0.85, 1.35)):
        timber(coll, f"Crate{i}", (x, 1.17, 0.64), (x + 0.3, 1.41, 0.76), M["metal"], 0, 1, i, 0.015)
        if i == 0:
            berries(coll, "LoadBerries", (x + 0.15, 1.29), 0.755, M, 12, 0.036)
        elif i == 1:
            for j in range(4):
                carrot(coll, f"LoadCarrot{j}", (x + 0.07 + 0.052 * j, 1.29 + 0.02 * (j % 2)), 0.755, M, 1.57 + 0.12 * (j - 2))
        else:
            for j, dx in enumerate((0.08, 0.22)):
                loaf(coll, f"LoadLoaf{j}", (x + dx - 0.0, 1.29 + 0.03 * (j - 0.5)), 0.745, M)
    pole(coll, "ScalePost", (1.79, 1.28, 0.64), (1.79, 1.28, 0.9), 0.014, M["metal"], 5)
    pole(coll, "ScaleBar", (1.7, 1.28, 0.89), (1.88, 1.28, 0.89), 0.01, M["metal"], 5)
    for k, x in enumerate((1.71, 1.87)):
        pole(coll, f"ScaleCord{k}", (x, 1.28, 0.79), (x, 1.28, 0.89), 0.004, M["metal"], 4)
        turned(coll, f"ScalePan{k}", (x, 1.28), [(0.775, 0.03), (0.79, 0.055), (0.8, 0.052), (0.79, 0)], M["paint"], 8)
    chalkboard(coll, "Price", 1.0, 1.165, 0.16, M, 0.46, 0.26)
    crate(coll, "BerryCrate", (0.24, 0.8), M, 0.0, 0.26)
    berries(coll, "CrateBerries", (0.24, 0.8), 0.245, M, 10, 0.033)
    keg(coll, "SideKeg", (1.72, 0.82), M, 0.0, 0.12, 0.3)
    for k in range(3):
        jar(coll, f"BackJar{k}", (0.45 + 0.55 * k, 1.78), 0.645, M, M["cap"] if k % 2 else M["paint"], 0.16, 0.05)
    _stall_slots(coll)
def _tonic_base(coll, f, full=True):
    """2x2x1 bar: panelled counter, stools, shelves of bottles under a gable roof; a keg, or a powered mixer tank."""
    M = mats(f)
    ft = f == "Folktails"
    for i, x in enumerate((0.1, 1.9)):
        if ft:
            pole(coll, f"Post{i}", (x, 1.9, 0), (x, 1.9, 1.45 if full else 0.7), 0.065, M["wood"], 9)
        else:
            timber(coll, f"Post{i}", (x - 0.05, 1.85, 0.012), (x + 0.05, 1.95, 1.45 if full else 0.7), M["metal"], 2, 1, i, 0.014)
    h = 0.8 if full else 0.4
    if ft:
        boards(coll, "CounterFront", 0.17, 1.83, 0.02, h, 8, M["woodlight"], False, 1.2, 1.26)
    else:
        timber(coll, "CounterFront", (0.17, 1.2, 0.02), (1.83, 1.27, h), M["paint"], 0, 3, 0, 0.012)
    for j, x in enumerate((0.15, 1.77)):
        timber(coll, f"CounterSide{j}", (x, 1.215, 0.02), (x + 0.08, 1.6, h - 0.004), M["wood"] if ft else M["metal"], 1, 2, j, 0.012)
    if not full:
        return
    plinth(coll, f, 0.0, 1.05, 2.0, 2.0)
    for k, x in enumerate((0.16, 0.71, 1.29, 1.84)):
        timber(coll, f"Stile{k}", (x - 0.035, 1.182, 0.05), (x + 0.035, 1.215, 0.79), M["wood"] if ft else M["metal"], 2, 1, k, 0.01)
    timber(coll, "CounterTop", (0.08, 1.13, 0.8), (1.92, 1.66, 0.87), M["wood"] if ft else M["woodlight"], 0, 3, 0, 0.018)
    for i, x in enumerate((0.5, 1.0, 1.5)):
        jar(coll, f"Glass{i}", (x, 1.35), 0.87, M, M["glass"], 0.1, 0.035)
    timber(coll, "Back", (0.16, 1.93, 0.55), (1.84, 1.975, 1.3), M["woodlight"] if ft else M["paint"], 0, 4, 2, 0.008)
    for j, z in enumerate((0.9, 1.11)):
        timber(coll, f"Shelf{j}", (0.18, 1.83, z), (1.82, 1.945, z + 0.03), M["wood"] if ft else M["metal"], 0, 1, j, 0.006)
        for i in range(8):
            x = 0.3 + i * 0.2 + 0.03 * (j % 2)
            jar(coll, f"Bottle{j}{i}", (x, 1.885), z + 0.028, M, M["cap"] if (i + j) % 3 == 0 else M["glass"] if (i + j) % 3 == 1 else M["paint"], 0.12 + 0.02 * ((i + j) % 2), 0.035)
    pole(coll, "Beam", (0.0, 1.9, 1.37), (2.0, 1.9, 1.37), 0.05, M["wood"] if ft else M["metal"], 8)
    braces(coll, "Brace", [(0.1, 1.9), (1.9, 1.9)], 1.32, M, ft, 0.2)
    for j, y in enumerate((0.62, 2.18)):
        roof_side(coll, f"Slope{j}", -0.12, 2.12, (y, 1.33), (1.4, 1.77), 3, M, ft, 590 + 5 * j)
    for k, x in enumerate((0.1, 1.9)):  # front struts carry the eave
        strut(coll, f"EaveStrut{k}", (x, 1.86, 0.98), (x, 0.82, 1.45), 0.045, 0.045, M["wood"] if ft else M["metal"])
        strut(coll, f"Rafter{k}", (x, 1.4, 1.72), (x, 1.9, 1.42), 0.05, 0.05, M["wood"] if ft else M["metal"])
    if ft:
        pole(coll, "Ridge", (-0.16, 1.4, 1.86), (2.16, 1.4, 1.86), 0.08, M["thatch"], 9)
        saddle_poles(coll, "Saddle", (0.4, 1.0, 1.6), 1.4, 1.9, M)
    else:
        timber(coll, "Ridge", (-0.15, 1.33, 1.8), (2.15, 1.47, 1.88), M["metal"], 0, 1, 0, 0.02)
    for k, x in enumerate((0.7, 1.3)):
        pole(coll, f"SignCord{k}", (x, 0.66, 1.46), (x, 0.66, 1.55), 0.008, M["metal"], 5)
    timber(coll, "Sign", (0.62, 0.63, 1.31), (1.38, 0.69, 1.48), M["woodlight"] if ft else M["paint"], 0, 1, 0, 0.016)
    pole(coll, "SignMark", (1.0, 0.64, 1.395), (1.0, 0.615, 1.395), 0.055, M["cap"], 9)
    for i, x in enumerate((0.5, 1.0, 1.5)):
        if ft:
            pole(coll, f"Stool{i}", (x, 0.95, 0), (x, 0.95, 0.36), 0.085, M["wood"], 9, 0.1)
            turned(coll, f"Seat{i}", (x, 0.95), [(0.355, 0.125), (0.37, 0.135), (0.41, 0.13), (0.42, 0)], M["woodlight"], 10)
        else:
            pole(coll, f"Stool{i}", (x, 0.95, 0), (x, 0.95, 0.38), 0.03, M["metal"], 7)
            turned(coll, f"Foot{i}", (x, 0.95), [(0, 0.11), (0.03, 0.1), (0.05, 0.03)], M["metal"], 9)
            turned(coll, f"Seat{i}", (x, 0.95), [(0.37, 0.11), (0.385, 0.125), (0.415, 0.12), (0.42, 0)], M["paint"], 10)
        slot(coll, f"#Slot#Seat_{i}", (x, 0.95, 0.42), (x, 2.0, 0.42))
    if ft:
        keg(coll, "Keg", (0.2, 0.6), M, 0, 0.15, 0.38)
        pole(coll, "Tap", (0.2, 0.46, 0.14), (0.2, 0.4, 0.14), 0.016, M["metal"], 5)
    else:
        turned(coll, "Tank", (0.2, 0.6), [(0.05, 0.12), (0.09, 0.165), (0.62, 0.165), (0.7, 0.1), (0.71, 0)], M["paint"], 10)
        for k, z in enumerate((0.14, 0.52)):
            turned(coll, f"TankBand{k}", (0.2, 0.6), [(z, 0.155), (z + 0.005, 0.18), (z + 0.045, 0.18), (z + 0.05, 0.155)], M["metal"], 10)
        for k in range(3):
            a = k * math.tau / 3
            pole(coll, f"TankLeg{k}", (0.2 + 0.13 * math.cos(a), 0.6 + 0.13 * math.sin(a), 0), (0.2 + 0.09 * math.cos(a), 0.6 + 0.09 * math.sin(a), 0.08), 0.025, M["metal"], 5)
        glow(coll, "TankLight", (0.17, 0.425, 0.3), (0.23, 0.445, 0.46), M["glass"])
        pole(coll, "MixerShaft", (0.2, 0.6, 0.69), (0.2, 0.6, 0.98), 0.03, M["metal"], 6)
        timber(coll, "Gearbox", (0.09, 0.49, 0.94), (0.31, 0.71, 1.07), M["metal"], 0, 1, 0, 0.02)
        turned(coll, "Flywheel", (0.2, 0.6), [(1.065, 0.14), (1.075, 0.17), (1.115, 0.17), (1.125, 0.14), (1.13, 0)], M["paint"], 12)
        timber(coll, "PowerStub", (0.0, 0.55, 0.0), (0.07, 0.65, 0.12), M["metal"], 0, 1, 0, 0.01)
    slot(coll, "#Slot#Entrance", (0.5, 0.0, 0.0), (0.5, 1.0, 0))
def tonic_bar(coll, f, full=True):
    """The bar at beaver height, with a water barrel, ladle and jugs beside the tonics."""
    M = mats(f)
    _tonic_base(coll, f, full)
    if full:
        jug(coll, "WaterJug", (1.72, 1.34), 0.87, M, 0.22)
        for k, x in enumerate((0.72, 1.24)):
            mug(coll, f"Mug{k}", (x, 1.24), 0.87, M, f == "Folktails", 0.05, 0.095)
    low = lambda z: z * 0.6 / 0.87 if z <= 0.87 else z - 0.27  # counter as high as the Berry Stall's
    for o in coll.objects:
        if o.type == "MESH":
            for v in o.data.vertices:
                v.co.z = low(v.co.z)
        else:
            o.location.z = low(o.location.z)
def lookout(coll, f, full=True):
    """Lookout platform on log stilts with stairs, a rope-tied rail and a thatched shelter at the back."""
    M = mats(f)
    z = 1.05
    stilts = [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85)]
    for i, (x, y) in enumerate(stilts if full else stilts[:3]):
        pole(coll, f"Stilt{i}", (x, y, 0), (x, y, z - 0.09 if full else 0.7), 0.105, M["wood"], 9, 0.09)
    if not full:
        return
    for j, y in enumerate((1.05, 2.85)):
        timber(coll, f"Joist{j}", (0.02, y - 0.07, z - 0.19), (2.98, y + 0.07, z - 0.075), M["wood"], 0, 2, j, 0.018)
        for k, (x, q) in enumerate(((0.15, 1), (2.85, -1))):
            strut(coll, f"Knee{j}{k}", (x, y, 0.5), (x + q * 0.38, y, z - 0.16), 0.06, 0.06, M["wood"])
    for k in range(8):
        y = 1.0 + k * 0.25 + 0.125
        timber(coll, f"Deck{k}", (0.0 - 0.004 * (k % 2), y - 0.118, z - 0.08), (3.0, y + 0.118, z), M["woodlight"], 0, 3, k, 0.014)
    for k in range(8):  # open steps straight up from the entrance
        timber(coll, f"Step{k}", (1.19, 0.02 + k * 0.125, z * (k + 1) / 8 - 0.05), (1.81, 0.165 + k * 0.125, z * (k + 1) / 8), M["woodlight"], 0, 2, k, 0.012)
    for j, x in enumerate((1.21, 1.79)):
        strut(coll, f"Stringer{j}", (x, 0.07, 0.02), (x, 1.03, z - 0.11), 0.05, 0.09, M["wood"])
        for k, (y, h) in enumerate(((0.07, 0.12), (0.55, 0.6))):
            pole(coll, f"StairPost{j}{k}", (x - 0.04 + 0.08 * j, y, h - 0.1), (x - 0.04 + 0.08 * j, y, h + 0.36), 0.026, M["wood"], 6)
        pole(coll, f"StairRail{j}", (x - 0.04 + 0.08 * j, 0.03, 0.44), (x - 0.04 + 0.08 * j, 1.02, z + 0.42), 0.026, M["woodlight"], 7)
    for i, x in enumerate((0.14, 1.06)):  # ground floor doorway beside the stair
        timber(coll, f"DoorPost{i}", (x - 0.04, 1.08, 0.0), (x + 0.04, 1.16, 0.74), M["wood"], 2, 1, i, 0.012)
    timber(coll, "DoorLintel", (0.06, 1.07, 0.72), (1.14, 1.17, 0.8), M["wood"], 0, 1, 0, 0.014)
    for k in range(5):
        timber(coll, f"DoorFloor{k}", (0.16 + 0.176 * k, 0.86, 0.004), (0.325 + 0.176 * k, 1.5, 0.026 + 0.002 * (k % 2)), M["woodlight"], 1, 1, k, 0.006)
    r = z + 0.42
    rails = [((0.04, 2.96), (2.96, 2.96)), ((0.04, 1.02), (0.04, 2.96)), ((2.96, 1.02), (2.96, 2.96)), ((0.04, 1.02), (1.15, 1.02)), ((1.85, 1.02), (2.96, 1.02))]
    for i, (a, b) in enumerate(rails):
        pole(coll, f"Rail{i}", (*a, r + 0.004 * i), (*b, r + 0.004 * i), 0.034, M["woodlight"], 7)
        wire(coll, f"Rope{i}", (*a, z + 0.26), (*b, z + 0.26), 0.07, 0.014, M["thatch"], 10)
    for i, (x, y) in enumerate([(0.04, 1.02), (0.04, 1.98), (0.04, 2.96), (1.5, 2.96), (2.96, 2.96), (2.96, 1.5), (2.96, 1.02), (1.15, 1.02), (1.85, 1.02)]):
        pole(coll, f"Baluster{i}", (x, y, z - 0.03), (x, y, r + 0.06), 0.042, M["wood"], 7)
    for i, x in enumerate((0.15, 2.85)):
        pole(coll, f"RoofPost{i}", (x, 2.85, z), (x, 2.85, 1.9), 0.065, M["wood"], 8)
        pole(coll, f"FrontPost{i}", (x, 1.98, z), (x, 1.98, 1.82), 0.055, M["wood"], 8)
    pole(coll, "EaveBeam", (-0.04, 1.98, 1.8), (3.04, 1.98, 1.8), 0.045, M["wood"], 8)
    pole(coll, "BackBeam", (-0.04, 2.85, 1.86), (3.04, 2.85, 1.86), 0.045, M["wood"], 8)
    roof_side(coll, "RoofFront", -0.1, 3.1, (1.72, 1.74), (2.55, 1.98), 3, M, True, 600)
    roof_side(coll, "RoofBack", -0.1, 3.1, (3.17, 1.8), (2.55, 1.98), 2, M, True, 610)
    pole(coll, "Ridge", (-0.14, 2.55, 2.07), (3.14, 2.55, 2.07), 0.08, M["thatch"], 9)
    saddle_poles(coll, "Saddle", (0.45, 1.5, 2.55), 2.55, 2.1, M)
    for i, p in enumerate([(0.8, 2.45), (1.4, 2.55), (2.4, 2.45)]):
        pole(coll, f"UpStool{i}", (*p, z - 0.01), (*p, z + 0.22), 0.13, M["wood"], 10, 0.12)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], z + 0.22), (p[0], 0.0, z))
    timber(coll, "FrontBench", (0.14, 1.2, z + 0.16), (1.12, 1.42, z + 0.22), M["woodlight"], 0, 2, 0, 0.014)
    for j, x in enumerate((0.24, 1.02)):
        pole(coll, f"FrontBenchLeg{j}", (x, 1.31, z - 0.01), (x, 1.31, z + 0.17), 0.06, M["wood"], 8)
    for j, x in enumerate((0.3, 0.63, 0.96)):
        slot(coll, f"#Slot#Seat_{5 + j}", (x, 1.31, z + 0.22), (x, 0.0, z))
    for i, p in enumerate([(0.8, 1.9), (2.0, 1.9)]):
        log_seat(coll, f"DownLog{i}", p, 0.6, 0.0, M["woodlight"])
        for j, dx in enumerate((-0.17, 0.17)):
            slot(coll, f"#Slot#Seat_{3 + i if j == 0 else 8 + i}", (p[0] + dx, p[1], 0.28), (p[0] + dx, 1.0, 0.28))
    walk_slot(coll, "#Slot#Walk_0", (1.36, 0.05, 0.0), (1.36, 1.25, z))
    walk_slot(coll, "#Slot#Walk_1", (1.64, 0.05, 0.0), (1.64, 1.25, z))
    for i, (x, y) in enumerate(stilts[:4]):
        for k, (h, q) in enumerate(((0.14, 0.17), (0.42, 0.12))):
            tuft(coll, f"Ivy{i}{k}", (x, y, h), (q, q, q * 1.1), M["leaf"], 100 + 2 * i + k, 10, -0.7)
    for k, (x, y) in enumerate(((0.5, 2.2), (2.6, 2.75))):
        tuft(coll, f"RoofMoss{k}", (x, y, 1.95), (0.24, 0.2, 0.07), M["leaf"], 105 + k, 12, -0.3, 0.08)
    lantern(coll, "Lamp", 1.5, 1.98, 1.37, M, True)
    pole(coll, "LampCord", (1.5, 1.98, 1.68), (1.5, 1.98, 1.8), 0.008, M["thatch"], 4)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))
def lookout_it(coll, f, full=True):
    """Steel watch platform: braced columns, plate deck, pipe rails and a signal mast with lamp and flag."""
    M = mats(f)
    z = 1.05
    cols = [(0.15, 1.05), (2.85, 1.05), (0.15, 2.85), (2.85, 2.85)]
    for i, (x, y) in enumerate(cols if full else cols[:3]):
        timber(coll, f"Column{i}", (x - 0.06, y - 0.06, 0), (x + 0.06, y + 0.06, z - 0.07 if full else 0.7), M["paint"], 2, 1, i, 0.015)
        timber(coll, f"Foot{i}", (x - 0.1, y - 0.1, 0), (x + 0.1, y + 0.1, 0.07), M["metal"], 0, 1, i, 0.015)
    if not full:
        return
    for i, y in enumerate((1.05, 2.85)):
        strut(coll, f"BraceA{i}", (0.2, y - 0.015, 0.12), (2.8, y - 0.015, z - 0.15), 0.045, 0.03, M["metal"])
        strut(coll, f"BraceB{i}", (2.8, y + 0.02, 0.12), (0.2, y + 0.02, z - 0.15), 0.045, 0.03, M["metal"])
    for k in range(6):
        x = 0.25 + 0.5 * k
        timber(coll, f"Plate{k}", (x - 0.248, 1.01, z - 0.075), (x + 0.248, 2.98, z - 0.004), M["paint"], 1, 2, k, 0.01)
    for j, y in enumerate((0.96, 2.95)):
        timber(coll, f"EdgeX{j}", (0.0, y, z - 0.1), (2.996, y + 0.06, z + 0.006), M["metal"], 0, 3, j, 0.014)
    timber(coll, "EdgeLeft", (0.0, 1.02, z - 0.097), (0.06, 2.95, z + 0.003), M["metal"], 1, 2, 0, 0.014)
    timber(coll, "EdgeRight", (2.94, 1.02, z - 0.095), (3.0, 2.95, z + 0.004), M["metal"], 1, 3, 1, 0.014)
    for k in range(8):  # open steps straight up from the entrance
        timber(coll, f"Step{k}", (1.19, 0.02 + k * 0.125, z * (k + 1) / 8 - 0.05), (1.81, 0.165 + k * 0.125, z * (k + 1) / 8), M["metal"], 0, 2, k, 0.012)
    for j, x in enumerate((1.21, 1.79)):
        strut(coll, f"Stringer{j}", (x, 0.07, 0.02), (x, 1.03, z - 0.11), 0.05, 0.09, M["paint"])
        for k, (y, h) in enumerate(((0.07, 0.12), (0.55, 0.6))):
            pole(coll, f"StairPost{j}{k}", (x - 0.04 + 0.08 * j, y, h - 0.1), (x - 0.04 + 0.08 * j, y, h + 0.36), 0.026, M["paint"], 6)
        pole(coll, f"StairRail{j}", (x - 0.04 + 0.08 * j, 0.03, 0.44), (x - 0.04 + 0.08 * j, 1.02, z + 0.42), 0.026, M["metal"], 7)
    for i, x in enumerate((0.14, 1.06)):  # ground floor doorway beside the stair
        timber(coll, f"DoorPost{i}", (x - 0.04, 1.08, 0.0), (x + 0.04, 1.16, 0.74), M["paint"], 2, 1, i, 0.012)
    timber(coll, "DoorLintel", (0.06, 1.07, 0.72), (1.14, 1.17, 0.8), M["paint"], 0, 1, 0, 0.014)
    for k in range(5):
        timber(coll, f"DoorFloor{k}", (0.16 + 0.176 * k, 0.86, 0.004), (0.325 + 0.176 * k, 1.5, 0.026 + 0.002 * (k % 2)), M["metal"], 1, 1, k, 0.006)
    r = z + 0.42
    rails = [((0.04, 2.96), (2.96, 2.96)), ((0.04, 1.02), (0.04, 2.96)), ((2.96, 1.02), (2.96, 2.96)), ((0.04, 1.02), (1.15, 1.02)), ((1.85, 1.02), (2.96, 1.02))]
    for i, (a, b) in enumerate(rails):
        pole(coll, f"Rail{i}", (*a, r + 0.003 * i), (*b, r + 0.003 * i), 0.024, M["metal"], 7)
        pole(coll, f"MidRail{i}", (*a, z + 0.22 + 0.003 * i), (*b, z + 0.22 + 0.003 * i), 0.013, M["metal"], 5)
    for i, (x, y) in enumerate([(0.04, 1.02), (0.04, 1.98), (0.04, 2.96), (1.5, 2.96), (2.96, 1.5), (2.96, 1.02), (1.15, 1.02), (1.85, 1.02)]):
        pole(coll, f"Baluster{i}", (x, y, z - 0.02), (x, y, r + 0.03), 0.024, M["metal"], 6)
    pole(coll, "Mast", (2.85, 2.85, z), (2.85, 2.85, 1.86), 0.055, M["metal"], 9)
    lantern(coll, "Lamp", 2.85, 2.85, 1.84, M, False)
    pole(coll, "FlagBar", (2.3, 2.85, 1.8), (2.83, 2.85, 1.8), 0.016, M["metal"], 6)
    slab(coll, "Flag", [(2.34, 1.79), (2.8, 1.79), (2.8, 1.5), (2.57, 1.58), (2.34, 1.5)], 2.838, 2.862, M["paint"])
    pole(coll, "FlagGear", (2.57, 2.84, 1.69), (2.57, 2.82, 1.69), 0.06, M["cap"], 9)
    for i, p in enumerate([(0.8, 2.45), (1.4, 2.55), (2.3, 2.45)]):
        keg(coll, f"UpDrum{i}", p, M, z - 0.01, 0.135, 0.23)
        slot(coll, f"#Slot#Seat_{i}", (p[0], p[1], z + 0.22), (p[0], 0.0, z))
    for j, x in enumerate((0.35, 0.68, 1.01)):
        keg(coll, f"FrontDrum{j}", (x, 1.31), M, z - 0.01, 0.125, 0.23)
        slot(coll, f"#Slot#Seat_{5 + j}", (x, 1.31, z + 0.22), (x, 0.0, z))
    for i, p in enumerate([(0.8, 1.9), (2.0, 1.9)]):
        timber(coll, f"Bench{i}", (p[0] - 0.3, p[1] - 0.12, 0.23), (p[0] + 0.3, p[1] + 0.12, 0.28), M["woodlight"], 0, 1, i, 0.012)
        for j, dx in enumerate((-0.22, 0.22)):
            timber(coll, f"BenchLeg{i}{j}", (p[0] + dx - 0.025, p[1] - 0.09, 0), (p[0] + dx + 0.025, p[1] + 0.09, 0.235), M["metal"], 2, 1, j, 0.01)
        for j, dx in enumerate((-0.17, 0.17)):
            slot(coll, f"#Slot#Seat_{3 + i if j == 0 else 8 + i}", (p[0] + dx, p[1], 0.28), (p[0] + dx, 1.0, 0.28))
    walk_slot(coll, "#Slot#Walk_0", (1.36, 0.05, 0.0), (1.36, 1.25, z))
    walk_slot(coll, "#Slot#Walk_1", (1.64, 0.05, 0.0), (1.64, 1.25, z))
    timber(coll, "Planter", (0.16, 2.55, z - 0.01), (0.52, 2.9, z + 0.14), M["metal"], 0, 1, 0, 0.02)
    clip(coll, "PlanterLeaf", (0.2, 2.59, z + 0.12), (0.48, 2.86, z + 0.38), M["leaf"], 620, 0.007, 0.03, 0.15)
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))
# ---------- 0.40.1: a burned fire pit in the Bonfire Hall
def bonfire_hall(coll, f, full=True):
    """3x3x2 open hall: four posts, a four-sided tiered roof with a smoke hole, fire pit and benches around."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wooddark"] if ft else M["metal"]
    posts = [(0.15, 0.15), (2.85, 0.15), (0.15, 2.85), (2.85, 2.85)]
    for i, (x, y) in enumerate(posts):
        hall_post(coll, f"Post{i}", x, y, 0.03, 1.55 if full else 0.8, M, ft, 0.11)
    if not full:
        return
    frame_beams(coll, "Beam", 0.0, 0.0, 3.0, 3.0, 1.55, M, ft, 0.14)
    plinth(coll, f, 0.0, 0.0, 3.0, 3.0, 0.05)
    braces(coll, "Brace", posts, 1.42, M, ft, 0.35)
    q = math.pi / 4
    tiers(coll, "Roof", (1.5, 1.5), (1.55, 2.2), (2.18, 0.78), 3, M["thatch"] if ft else M["paint"], 4, q)
    for k, (x, y) in enumerate(posts):
        sx, sy = (1 if x > 1.5 else -1), (1 if y > 1.5 else -1)
        strut(coll, f"Hip{k}", (1.5 + sx * 1.52, 1.5 + sy * 1.52, 1.6), (1.5 + sx * 0.55, 1.5 + sy * 0.55, 2.24), 0.075, 0.075, frame)
    for i, (x, y) in enumerate([(1.0, 1.0), (2.0, 1.0), (1.0, 2.0), (2.0, 2.0)]):
        pole(coll, f"HoodPost{i}", (x, y, 2.15), (x, y, 2.47), 0.032, frame, 7)
    tiers(coll, "Hood", (1.5, 1.5), (2.44, 0.86), (2.66, 0.12), 2, M["thatch"] if ft else M["metal"], 4, q)
    turned(coll, "HoodCap", (1.5, 1.5), [(2.66, 0.15), (2.72, 0.1), (2.76, 0.02)], frame, 8)
    # a burned pit: ash, sooted stones and charred logs; the game's own flames and smoke rise from it with beavers inside
    turned(coll, "AshBed", (1.5, 1.5), [(0.05, 0.37), (0.07, 0.34), (0.085, 0.14), (0.09, 0)], M["dirt"], 14)
    for i, (x, y, _) in enumerate(ring_of(11, (1.5, 1.5), 0.42, 0)):
        h = 0.09 + 0.025 * (i % 3)
        rock(coll, f"PitStone{i}", (x, y, 0.045), (0.12, 0.1, h), M["plaster"] if ft else M["metal"], 650 + i, i * 0.7)
        dx, dy = 1.5 - x, 1.5 - y
        rock(coll, f"Soot{i}", (x + dx * 0.14, y + dy * 0.14, 0.055), (0.075, 0.065, h * 0.75), M["wooddark"], 670 + i, i * 1.3)
    for i in range(6):
        a = i * math.tau / 6 + 0.3
        foot = (1.5 + 0.29 * math.cos(a), 1.5 + 0.29 * math.sin(a), 0.1)
        tip = (1.5 + 0.035 * math.cos(a + 2.0), 1.5 + 0.035 * math.sin(a + 2.0), 0.3 + 0.025 * (i % 3))
        pole(coll, f"CharLog{i}", foot, tip, 0.045, M["wooddark"], 7, 0.028)
        pole(coll, f"LogButt{i}", foot, tuple(foot[k] + (foot[k] - tip[k]) * 0.16 for k in range(3)), 0.046, M["wood"], 7, 0.04)
    for i in range(9):
        a = i * 2.39996
        d = 0.06 + 0.022 * i
        ball(coll, f"Ember{i}", (1.5 + d * math.cos(a), 1.5 + d * math.sin(a), 0.095), (0.026, 0.022, 0.016), M["glass"] if i % 2 else M["wooddark"])
    seats = []
    for i, (cx, cy, ang) in enumerate([(1.5, 2.55, 0.0), (0.45, 1.5, math.pi / 2), (2.55, 1.5, math.pi / 2)]):
        if ft:
            log_seat(coll, f"BenchLog{i}", (cx, cy), 1.4, ang, M["woodlight"])
        else:
            dx, dy = (0.7, 0.13) if ang == 0 else (0.13, 0.7)
            timber(coll, f"Bench{i}", (cx - dx, cy - dy, 0.22), (cx + dx, cy + dy, 0.28), M["woodlight"], 0 if ang == 0 else 1, 2, i, 0.014)
            for j, t in enumerate((-0.55, 0.55)):
                px, py = cx + (t if ang == 0 else 0), cy + (0 if ang == 0 else t)
                timber(coll, f"BenchLeg{i}{j}", (px - 0.07, py - 0.07, 0.03), (px + 0.07, py + 0.07, 0.225), M["metal"], 2, 1, j, 0.014)
        for k in (-0.54, -0.18, 0.18, 0.54):
            seats.append((cx + (k if ang == 0 else 0), cy + (0 if ang == 0 else k)))
    for i, (x, y) in enumerate(seats):
        slot(coll, f"#Slot#Seat_{i}", (x, y, 0.28), (1.5, 1.5, 0.28))
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.5, 0))
# ---------- 0.40.1: soft foliage on the big trees
SOFT_TREES = {"AncientOak", "Baobab", "CloudPine", "GiantRedwood", "GreatBanyan", "GreatCedar", "WeepingWillow"}


def soften_trees(name, coll):
    """A fringe of small loose leaves over each leaf mass, and normals that point out from the mass, so it shades softly."""
    if name not in SOFT_TREES:
        return
    for i, o in enumerate(list(coll.objects)):
        if o.type != "MESH" or not o.data.materials or not o.data.materials[0].name.startswith("Shrub"):
            continue
        rnd = random.Random(7000 + i)
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.normal_update()
        uv = bm.loops.layers.uv.verify()
        faces = [f for f in bm.faces if f.normal.z > -0.5]
        for _ in range(min(420, int(sum(f.calc_area() for f in faces) * 55))):
            f = rnd.choices(faces, [g.calc_area() for g in faces])[0] if faces else None
            if f is None:
                break
            w = [rnd.random() for _v in f.verts]
            p = sum((v.co * a for v, a in zip(f.verts, w)), Vector()) / sum(w)
            n = f.normal.copy()
            n = n if n.dot(p - sum((v.co for v in f.verts), Vector()) / len(f.verts)) > -1 else -n
            s = n.cross(Vector((0, 0, 1)))
            s = s.normalized() if s.length > 0.2 else Vector((1, 0, 0))
            s = (s + n.cross(s) * rnd.uniform(-0.8, 0.8)).normalized()
            k = rnd.uniform(0.055, 0.09)
            a, b, t = p - s * k * 0.55, p + s * k * 0.55, p + n * k * 0.8 - Vector((0, 0, k * 0.35))
            src = [l[uv].uv.copy() for l in f.loops][:3]
            for tri, order in (((a, b, t), (0, 1, 2)), ((a, t, b), (0, 2, 1))):
                new = bm.faces.new([bm.verts.new(v) for v in tri])
                new.material_index = f.material_index
                for loop, j in zip(new.loops, order):
                    loop[uv].uv = src[j]
        for f in bm.faces:
            f.smooth = True
        bm.to_mesh(o.data)
        bm.free()
        me = o.data
        c = sum((v.co for v in me.vertices), Vector()) / len(me.vertices)
        normals = []
        for poly in me.polygons:
            for li in poly.loop_indices:
                out = me.vertices[me.loops[li].vertex_index].co - c
                o_ = Vector((out.x, out.y, max(out.z, 0.0))).normalized()  # leaves below the middle turned grey-blue facing down
                normals.append((o_ * 0.85 + Vector((0, 0, 0.4))).normalized())
        me.normals_split_custom_set(normals)
# ---------- 0.41.1: more inside objects for the Aroma Lounge and the Music Pavilion
def interior_extras(name, coll, f):
    M = mats(f)
    ft = f == "Folktails"
    wood, light = (M["wood"], M["woodlight"]) if ft else (M["metal"], M["paint"])
    if name == "AromaLounge" and coll.objects.get("Cushion0"):
        # woven rug with striped border, under the cushions
        box(coll, "Rug", (0.22, 0.55, 0.088), (1.78, 1.82, 0.102), M["cap"])
        box(coll, "RugMid", (0.3, 0.63, 0.096), (1.7, 1.74, 0.108), M["thatch"] if ft else M["paint"])
        box(coll, "RugStripe", (0.3, 1.15, 0.102), (1.7, 1.23, 0.113), M["accent"])
        for i, (x, y) in enumerate([(0.5, 1.5), (1.5, 1.5), (0.5, 0.9), (1.5, 0.9)]):
            turned(coll, f"Piping{i}", (x, y), [(0.165, 0.19), (0.172, 0.262), (0.19, 0.258), (0.196, 0.19)], M["plaster"], 12)
        # low tea table: pot with spout and handle, two cups
        turned(coll, "TeaTable", (1.0, 0.56), [(0.092, 0.07), (0.11, 0.05), (0.2, 0.035), (0.21, 0.2), (0.245, 0.2), (0.247, 0)], light, 12)
        turned(coll, "TeaPot", (0.96, 0.57), [(0.245, 0.04), (0.27, 0.068), (0.305, 0.06), (0.325, 0.03), (0.34, 0.012), (0.35, 0)], M["metal"], 10)
        pole(coll, "Spout", (0.91, 0.57, 0.275), (0.855, 0.57, 0.325), 0.012, M["metal"], 6)
        wire(coll, "PotHandle", (0.99, 0.57, 0.32), (1.035, 0.57, 0.275), -0.03, 0.007, M["metal"], 6)
        for i, (x, y) in enumerate(((1.1, 0.53), (1.06, 0.64))):
            turned(coll, f"Cup{i}", (x, y), [(0.245, 0.018), (0.29, 0.028), (0.288, 0.02), (0.27, 0)], M["plaster"], 8)
        for i, (x, y) in enumerate(((1.0, 1.2), (1.0, 1.85))):
            for k, dx in enumerate((-0.04, 0.0, 0.045)):
                pole(coll, f"Incense{i}{k}", (x + dx, y + 0.02 * k, 0.3), (x + dx * 2.1, y + 0.05 * k - 0.04, 0.52), 0.005, M["thatch"], 4)
                ball(coll, f"Ember{i}{k}", (x + dx * 2.1, y + 0.05 * k - 0.04, 0.522), (0.011, 0.011, 0.014), M["glass"], 1)
        # shelf of scent jars between the back posts
        for k, z in enumerate((0.42, 0.68)):
            timber(coll, f"JarShelf{k}", (1.18, 1.82, z), (1.82, 1.96, z + 0.03), wood, 0, 1, k, 0.006)
            for j in range(4):
                jar(coll, f"Scent{k}{j}", (1.27 + j * 0.155, 1.89), z + 0.03, M, (M["accent"], M["leaf"], M["cap"], M["thatch"])[(j + k) % 4], 0.15, 0.042)
        for k, x in enumerate((1.19, 1.81)):
            pole(coll, f"ShelfLeg{k}", (x, 1.89, 0.09), (x, 1.89, 0.72), 0.018, wood, 6)
    if name == "MusicPavilion" and coll.objects.get("FinialBall"):
        z0 = 0.162
        # drums: a big one on its side and two hand drums, with skins, hoops and sticks
        for k, (x, y, r, h) in enumerate(((0.66, 1.98, 0.17, 0.3), (0.98, 2.2, 0.12, 0.36), (0.52, 1.64, 0.1, 0.24))):
            turned(coll, f"Drum{k}", (x, y), [(z0, r * 0.82), (z0 + h * 0.5, r), (z0 + h, r * 0.86)], M["accent"] if ft else M["paint"], 14)
            for j, z in enumerate((z0 + 0.02, z0 + h - 0.015)):
                turned(coll, f"Hoop{k}{j}", (x, y), [(z - 0.014, r * 0.84), (z - 0.01, r * 0.93), (z + 0.01, r * 0.93), (z + 0.014, r * 0.84)], M["metal"], 14)
            turned(coll, f"Skin{k}", (x, y), [(z0 + h, r * 0.88), (z0 + h + 0.016, r * 0.8), (z0 + h + 0.018, 0)], M["plaster"], 14)
        for k, dx in enumerate((-0.06, 0.07)):
            pole(coll, f"Stick{k}", (0.66 + dx, 1.9, z0 + 0.335), (0.66 - dx * 0.4, 2.1, z0 + 0.335 + 0.012 * k), 0.009, M["woodlight"], 6)
        # a stringed bass leaning on a stand
        x, y = 2.3, 2.02
        for k, (z, r) in enumerate(((0.36, 0.16), (0.57, 0.11))):
            ball(coll, f"BassBody{k}", (x, y, z), (r, 0.062, r * 1.05), M["woodlight"] if ft else M["paint"], 2)
        ball(coll, "SoundHole", (x, y - 0.058, 0.42), (0.042, 0.012, 0.042), M["wooddark"] if ft else M["metal"], 1)
        timber(coll, "BassNeck", (x - 0.022, y - 0.035, 0.66), (x + 0.022, y + 0.005, 1.06), wood, 2, 1, 0, 0.006)
        ball(coll, "BassHead", (x, y - 0.015, 1.09), (0.045, 0.032, 0.055), wood, 1)
        for k, dx in enumerate((-0.014, 0.0, 0.014)):
            pole(coll, f"String{k}", (x + dx, y - 0.072, 0.27), (x + dx, y - 0.044, 1.05), 0.003, M["metal"], 4)
        pole(coll, "BassPin", (x, y, z0), (x, y, 0.22), 0.012, M["metal"], 6)
        # music stand with a sheet, and a stool beside it
        pole(coll, "StandPole", (2.02, 2.3, z0), (2.02, 2.3, 0.62), 0.012, M["metal"], 6)
        for k, (dx, dy) in enumerate(((0.09, 0.0), (-0.05, 0.08), (-0.05, -0.08))):
            pole(coll, f"StandFoot{k}", (2.02, 2.3, z0 + 0.05), (2.02 + dx, 2.3 + dy, z0 + 0.004), 0.009, M["metal"], 5)
        slab(coll, "Sheet", [(1.9, 0.6), (2.14, 0.6), (2.14, 0.77), (1.9, 0.77)], 2.285, 2.3, M["plaster"])
        for k in range(3):
            box(coll, f"Note{k}", (1.93, 2.278, 0.635 + 0.043 * k), (2.11 - 0.03 * k, 2.286, 0.645 + 0.043 * k), M["wooddark"] if ft else M["metal"])
        turned(coll, "Stool", (2.38, 1.6), [(z0, 0.07), (z0 + 0.02, 0.05), (z0 + 0.19, 0.035), (z0 + 0.2, 0.12), (z0 + 0.25, 0.11), (z0 + 0.252, 0)], wood, 10)
# ---------- 0.42.0: upright Ferris gondolas with one seat each
def ferris_wheel(coll, f, full=True):
    """3x2x3 wheel on two A-frames (#FerrisRotorMisc); 8 gondolas (#FerrisCartNMisc) ride the rim upright, one seat each."""
    M = mats(f)
    ft = f == "Folktails"
    frame = M["wood"] if ft else M["metal"]
    c = (1.5, 1.0, 1.89)
    for j, y in enumerate((0.55, 1.45)):
        for k, x in enumerate((0.35, 2.65)):
            top = (c[0] + (-0.035 if k == 0 else 0.035), y, c[2]) if full else ((x + c[0]) / 2, y, 0.8)
            strut(coll, f"Leg{j}{k}", (x, y, 0.06), top, 0.095, 0.095 - 0.006 * k, frame)
    if not full:
        return
    for j, y in enumerate((0.55, 1.45)):
        timber(coll, f"Cross{j}", (0.85, y - 0.03, 0.68), (2.15, y + 0.03, 0.76), frame, 0, 1, j, 0.012)
        for k, x in enumerate((0.35, 2.65)):
            timber(coll, f"Shoe{j}{k}", (x - 0.11, y - 0.085, 0.085), (x + 0.11, y + 0.085, 0.16), M["plaster"] if ft else M["paint"], 0, 1, k, 0.018)
        turned(coll, f"Boss{j}", (c[0], y), [(c[2] - 0.11, 0.02), (c[2] - 0.1, 0.1), (c[2] + 0.1, 0.1), (c[2] + 0.11, 0.02)], M["cap"], 9)
    floor_boards(coll, "Platform", 0.5, 0.0, 2.5, 0.45, 0, 0.15, M, ft, 3 if ft else 6)
    timber(coll, "Base", (0.2, 0.45, 0), (2.8, 1.55, 0.1), M["wooddark"] if ft else M["metal"], 0, 4, 0, 0.018)
    node(coll, "#FerrisTowerMisc", [pole(coll, "Hub", (c[0], 0.52, c[2]), (c[0], 1.48, c[2]), 0.055, M["metal"], 10)], c)
    parts = []
    R, n = 1.08, 8
    rim = M["woodlight"] if ft else M["metal"]
    for side, y in enumerate((0.75, 1.25)):
        for k in range(n):
            a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
            p0 = (c[0] + R * math.cos(a0), y, c[2] + R * math.sin(a0))
            p1 = (c[0] + R * math.cos(a1), y, c[2] + R * math.sin(a1))
            q0 = (c[0] + R * 0.62 * math.cos(a0), y, c[2] + R * 0.62 * math.sin(a0))
            q1 = (c[0] + R * 0.62 * math.cos(a1), y, c[2] + R * 0.62 * math.sin(a1))
            parts.append(pole(coll, f"Rim{side}{k}", p0, p1, 0.036, rim, 7))
            parts.append(pole(coll, f"Inner{side}{k}", q0, q1, 0.02, rim, 6))
            parts.append(pole(coll, f"Spoke{side}{k}", (c[0], y, c[2]), p0, 0.024, M["wood"] if ft else M["paint"], 6))
            parts.append(ball(coll, f"Knot{side}{k}", p0, (0.055, 0.05, 0.055), M["metal"], 1))
        parts.append(pole(coll, f"WheelBoss{side}", (c[0], y - 0.05, c[2]), (c[0], y + 0.05, c[2]), 0.14, M["cap"] if side == 0 else M["metal"], 10))
    carts = []
    roof = M["thatch"] if ft else M["paint"]
    side_m = M["woodlight"] if ft else M["metal"]
    post = M["wood"] if ft else M["paint"]
    for k in range(n):
        a = 2 * math.pi * (k + 0.5) / n
        x, y, z = c[0] + R * math.cos(a), c[1], c[2] + R * math.sin(a)
        tone = M["paint"] if k % 2 else M["cap"]
        p = [timber(coll, f"CartFloor{k}", (x - 0.21, 0.81, z - 0.66), (x + 0.21, 1.19, z - 0.615), side_m, 0, 2, k, 0.012),
             timber(coll, f"CartBack{k}", (x - 0.21, 1.155, z - 0.62), (x + 0.21, 1.19, z - 0.34), tone, 0, 2, k, 0.01),
             timber(coll, f"CartSeat{k}", (x - 0.18, 1.02, z - 0.56), (x + 0.18, 1.155, z - 0.52), side_m, 0, 1, k, 0.008),
             timber(coll, f"CartLip{k}", (x - 0.21, 0.81, z - 0.62), (x + 0.21, 0.835, z - 0.54), tone, 0, 2, k, 0.006),
             slab(coll, f"CartRoof{k}", [(x - 0.23, z - 0.075), (x + 0.23, z - 0.075), (x, z - 0.01)], 0.79, 1.21, roof),
             pole(coll, f"CartAxle{k}", (x, 0.73, z), (x, 1.27, z), 0.016, M["metal"], 6)]
        for j, dx in enumerate((-0.195, 0.195)):
            p.append(timber(coll, f"CartSide{k}{j}", (x + dx - 0.015, 0.83, z - 0.62), (x + dx + 0.015, 1.16, z - 0.46), tone, 1, 2, k, 0.006))
            for i, yy in enumerate((0.83, 1.17)):
                p.append(pole(coll, f"CartPost{k}{j}{i}", (x + dx, yy, z - 0.63), (x + dx, yy, z - 0.07), 0.012, post, 6))
        for j, yy in enumerate((0.83, 1.17)):
            p.append(pole(coll, f"CartHanger{k}{j}", (x, yy, z - 0.04), (x, yy, z + 0.01), 0.014, M["metal"], 5))
        carts.append((node(coll, f"#FerrisCart{k}Misc", p, (x, y, z)), (x, z)))
    rotor = node(coll, "#FerrisRotorMisc", parts, c)
    for k, (x0, x1) in enumerate(((0.55, 1.15), (1.85, 2.45))):
        timber(coll, f"QueueBench{k}", (x0, 0.1, 0.3), (x1, 0.3, 0.36), M["woodlight"] if ft else M["metal"], 0, 1, k, 0.014)
    for k, x in enumerate((0.65, 1.05, 1.95, 2.35)):
        timber(coll, f"QueueBenchLeg{k}", (x - 0.03, 0.15, 0.14), (x + 0.03, 0.25, 0.305), M["wooddark"] if ft else M["paint"], 2, 1, k, 0.01)
    bpy.context.view_layer.update()
    for k, (cart, (x, z)) in enumerate(carts):
        seat = slot(coll, f"#Slot#Seat_{k}", (x, 1.08, z - 0.52), (x, 0.0, z - 0.52))
        bpy.context.view_layer.update()
        parent_keep(seat, cart)
        parent_keep(cart, rotor)  # Package Animation turns the wheel one way and each cart the other, so carts stay upright
        bpy.context.view_layer.update()
    timber(coll, "Motor", (2.52, 1.28, 0.095), (2.92, 1.7, 0.48), M["metal"] if ft else M["paint"], 0, 2, 0, 0.03)
    pole(coll, "MotorWheel", (2.72, 1.25, 0.3), (2.72, 1.29, 0.3), 0.13, M["paint"] if ft else M["metal"], 12)
    glow(coll, "MotorLight", (2.66, 1.215, 0.27), (2.78, 1.255, 0.33), M["glass"])
    slot(coll, "#Slot#Entrance", (1.5, 0.0, 0.0), (1.5, 1.0, 0))
# ---------- 0.43.0: Door Wall leaf is a part of its own
def wall_door(coll, f, full=True):
    """Closed door: round-topped plank door with strap hinges, or a plated door with a porthole and a hand wheel."""
    M = mats(f)
    ft = f == "Folktails"
    if not wall_set(coll, M, ft, full):
        return
    wall, leaf, trim = (M["woodlight"], M["wood"], M["accent"]) if ft else (M["accent"], M["paint"], M["metal"])
    pts = arch_points(0.3, 1.05, 0.27, 6) if ft else [(0.2, 1.22), (0.3, 1.32), (0.5, 1.32), (0.7, 1.32), (0.8, 1.22)]
    for k, (a, b) in enumerate(((0.12, 0.2), (0.8, 0.88))):
        timber(coll, f"Flank{k}", (a, 0.037, 0.08), (b, 0.083, 1.86), wall, 2, 1, k, 0.008)
    arch_fill(coll, "Above", pts, 1.86, wall)
    leaf_parts = []
    for k, (a, b) in enumerate(zip(pts, pts[1:])):  # the leaf
        s = 0.003 * (k % 2)
        leaf_parts.append(slab(coll, f"Door{k}", [(a[0], 0.082), (b[0], 0.082), b, a], 0.044 + s, 0.076 - s, leaf))
    arch_band(coll, "Trim", pts, 0.055, 0.1, trim)
    for k, x in enumerate((0.2, 0.8)):
        timber(coll, f"Jamb{k}", (x - 0.028, 0.008, 0.08), (x + 0.028, 0.112, pts[0][1] + 0.02), trim, 2, 1, k, 0.01)
    timber(coll, "Step", (0.2, -0.12, 0), (0.8, 0.02, 0.055), M["plaster"] if ft else M["metal"], 0, 1, 0, 0.014)
    if ft:
        for k, z in enumerate((0.3, 0.98)):
            for i, y in enumerate((0.03, 0.075)):
                leaf_parts.append(slab(coll, f"Hinge{k}{i}", [(0.225, z), (0.5, z + 0.012), (0.56, z + 0.03), (0.5, z + 0.048), (0.225, z + 0.06)], y, y + 0.015, M["metal"]))
        for i, y in enumerate((0.03, 0.09)):
            leaf_parts.append(ball(coll, f"Knob{i}", (0.7, y, 0.66), (0.024, 0.026, 0.024), M["metal"]))
        slab(coll, "Leaf", [(0.5, 1.42), (0.56, 1.5), (0.55, 1.58), (0.5, 1.67), (0.45, 1.58), (0.44, 1.5)], 0.02, 0.1, M["wood"])  # carved leaf over the door
    else:
        leaf_parts.append(slab(coll, "PortRing", ngon(0.5, 1.02, 0.12, 8, math.pi / 8), 0.026, 0.094, M["metal"]))
        leaf_parts.append(slab(coll, "PortGlass", ngon(0.5, 1.02, 0.08, 8, math.pi / 8), 0.018, 0.102, M["glass"]))
        for k, z in enumerate((0.18, 0.76)):
            leaf_parts.append(timber(coll, f"Belt{k}", (0.226, 0.03, z), (0.774, 0.09, z + 0.05), M["metal"], 0, 1, k, 0.008))
        leaf_parts.append(slab(coll, "WheelHub", ngon(0.5, 0.49, 0.035, 8), 0.0, 0.12, M["metal"]))
        for k in range(3):
            a = k * math.pi / 3
            leaf_parts.append(strut(coll, f"Wheel{k}", (0.5 - 0.11 * math.cos(a), 0.016, 0.49 - 0.11 * math.sin(a)), (0.5 + 0.11 * math.cos(a), 0.016, 0.49 + 0.11 * math.sin(a)), 0.022, 0.016 + 0.003 * k, M["metal"]))
        rim = ngon(0.5, 0.49, 0.115, 8, math.pi / 8)
        for k in range(8):
            (ax, az), (bx, bz) = rim[k], rim[(k + 1) % 8]
            leaf_parts.append(strut(coll, f"Rim{k}", (ax, 0.016, az), (bx, 0.016, bz), 0.022, 0.026 + 0.003 * (k % 2), M["metal"]))
    node(coll, "#DoorLeaf", leaf_parts, (0.22, 0.06, 0.0))  # hinge; Package Animation swings it
    small_lamp(coll, 0.86, -0.075, 1.36, M, ft)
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
