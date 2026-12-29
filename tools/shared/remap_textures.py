"""Gives finished .timbermesh models the base game's texture sharpness. The shape is not changed.

The game's textures are sheets with several surfaces (planks, end grain, ribbed metal, glass). build_models.py maps every
face at one scale with a random offset, so faces came out 1.4 to 2.3 times blurrier than stock, with the grain across the
timber and pieces of several surfaces on one face. Here each flat face gets one surface: grain along its length, a whole
number of planks across it, and the density measured on the 471 stock building models of game 1.1.2.9 (2026-12-27).

Run (needs numpy, Blender's own python has it): python remap_textures.py <folder or file>... [--check] [--keep-ruins]
Run it once, on freshly exported models. --check only prints the density per material.
--keep-ruins leaves faces with the Ruins material as they are, for models that use its left half as stone."""
import collections, glob, os, random, sys, zlib
import numpy as np
sys.path.insert(0, os.path.expandvars(r"%APPDATA%/Blender Foundation/Blender/4.3/scripts/addons/timbermesh_blender_plugin"))
import model_pb2

UP = np.array([0.0, 1.0, 0.0])
P16, P8 = 1 / 16, 1 / 8
# Plank fields: u0, v0, planks, plank width, height, middle of the first plank. Read from the stock 1024 px sheets, v counted from the bottom.
WOOD_LONG = [(0.0, 0.005, 8, P16, 0.49, 0.031), (0.5, 0.505, 4, P16, 0.49, 0.031)]
WOOD_MID = [(0.75, 0.51, 4, P16, 0.36, 0.031)]
WOOD_SHORT = [(0.5, 0.255, 8, P16, 0.24, 0.031)]
RIBS_LONG = [(0.0, 0.005, 8, P16, 0.49, 0.026)]
RIBS_SHORT = [(0.5, 0.005, 4, P16, 0.24, 0.039)]
FULL = [(0.0, 0.0, 8, P8, 1.0, 0.0625)]
WOOD_BARK = (0.01, 0.53, 0.48, 0.44)  # fine grain without plank edges: logs and poles
WOOD_PALE = (0.76, 0.01, 0.23, 0.23)  # sawn ends
WOOD_RINGS = [(0.627, 0.128, 0.116, 0.116), (0.628, 0.068, 0.054, 0.054)]
METAL_PLAIN = (0.02, 0.52, 0.46, 0.46)
METAL_LID = (0.755, 0.505, 0.24, 0.24)
GLASS = (0.77, 0.055, 0.21, 0.13)  # the plain pane, which is also lit in the sheet's light map
PAPER = (0.53, 0.03, 0.43, 0.43)
SHEET_METAL = (0.505, 0.0, 0.49, 1.0)  # rusty right half of Ruins; the left half is broken wall
DENSITY = {"BaseWood": 0.45, "BaseMetal": 0.42, "IrregularPlanks": 0.52, "PaintedMetal": 0.56, "Paper": 0.44,
           "Plaster": 0.45, "RoofPlanks": 0.47, "ThatchedRoof": 0.49, "Water": 0.56, "DirtCommon": 0.4,
           "Ruins": 0.4, "WindowsAtlas": 0.0}  # texture widths per tile; a material not listed is left alone


def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


class Face:
    """One flat face: triangles that share edges and lie in one plane."""

    def __init__(self, tris, normal):
        self.tris, self.normal, self.map = tris, normal, None


def flat_faces(P):
    """Splits the triangles into flat faces and touching parts. Returns faces, edges and part numbers."""
    ids = {}
    I = np.array([[ids.setdefault(tuple(np.round(p, 4)), len(ids)) for p in t] for t in P])
    N = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    area = np.linalg.norm(N, axis=1) / 2
    N = N / np.maximum(area * 2, 1e-12)[:, None]
    edges = collections.defaultdict(list)
    for k, t in enumerate(I):
        for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            edges[min(a, b), max(a, b)].append(k)
    root = list(range(len(P)))
    part = list(range(len(ids)))

    def find(par, a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for t in I:
        part[find(part, t[1])] = find(part, t[0])
        part[find(part, t[2])] = find(part, t[0])
    for ks in edges.values():
        for k in ks[1:]:
            if N[k] @ N[ks[0]] > 0.9995:
                root[find(root, k)] = find(root, ks[0])
    groups = collections.defaultdict(list)
    for k in range(len(P)):
        groups[find(root, k)].append(k)
    faces, of = [], {}
    for ks in groups.values():
        f = Face(ks, unit((N[ks] * area[ks, None]).sum(0)))
        f.area = area[ks].sum()
        f.part = find(part, I[ks[0], 0])
        f.points = P[ks].reshape(-1, 3)
        for k in ks:
            of[k] = f
        faces.append(f)
    for f in faces:
        f.rim = []  # (point, point, neighbour faces)
    for e, ks in edges.items():
        fs = {id(of[k]): of[k] for k in ks}
        for f in fs.values():
            if sum(of[k] is f for k in ks) == 1:
                k = next(k for k in ks if of[k] is f)
                pts = [P[k, list(I[k]).index(q)] for q in e]
                f.rim.append((pts[0], pts[1], [g for g in fs.values() if g is not f]))
    for f in faces:  # long edge direction, then the size along and across it
        t = max((unit(b - a) * np.linalg.norm(b - a) for a, b, _ in f.rim), key=np.linalg.norm, default=UP)
        t = unit(t - f.normal * (t @ f.normal))
        if not t.any():
            t = unit(np.cross(f.normal, [0.3, 0.5, 0.8]))
        b = np.cross(f.normal, t)
        size = lambda d: np.ptp(f.points @ d)
        if size(b) > size(t):
            t, b = b, -t
        if max(t, key=abs) < 0:
            t, b = -t, -b
        f.t, f.b, f.long, f.wide = t, b, size(t), size(b)
        # bmesh n-gon: six or more rim edges in all directions and about as wide as long
        f.disc = len(f.rim) >= 6 and f.wide > 0.8 * f.long and f.area < 0.93 * f.wide * f.long
    return faces


def planks(f, field, d, rnd):
    """Whole planks across the face, their length along the face. Repeats the field on faces larger than it."""
    u0, v0, count, pitch, high, middle = field
    n = max(1, round(f.wide * d / pitch))
    su = min(n * pitch / f.wide, 1.5 * d) if n == 1 else n * pitch / f.wide
    ratio = f.long * d / high
    parts = 1
    if n >= 3 and ratio > 1.45:  # a wall of boards gets joints; a single beam is stretched as in stock
        parts = round(ratio)
    sv = parts * high / f.long if ratio > 0.7 else d
    first = rnd.randrange(count - n + 1) * pitch if n <= count else 0.0
    if n == 1:
        first = max(0.0, first + middle - f.wide * su / 2)
    slack = high * parts - f.long * sv
    return dict(rect=(u0, v0, count * pitch, high), su=su, sv=sv, ou=first, ov=slack * (0.5 if high == 1 and ratio < 0.35 else rnd.choice((0, 1))),  # small painted parts stay clear of the chipped ends
               
                repeat=n > count or parts > 1, planks=True)


def area_map(f, rect, d, rnd, fit=False):
    """A surface without planks: at density d, scaled down only when the face is larger than the surface."""
    u0, v0, w, h = rect
    su, sv = (w / f.wide, h / f.long) if fit else (min(d, w / f.wide), min(d, h / f.long))
    return dict(rect=rect, su=su, sv=sv, ou=rnd.uniform(0, w - f.wide * su), ov=rnd.uniform(0, h - f.long * sv), repeat=False)


def surface(f, material, part, rnd):
    kind = material.split(".")[0].split("_")[0]
    d = DENSITY[kind]
    along = part["long"] > 1.8 * f.long and abs(f.normal @ part["axis"]) > 0.9  # the sawn end of a beam or log
    along = along and f.long < 0.3
    if kind == "BaseWood":
        if along or (f.disc and f.long < 0.3):
            if f.wide > 0.55 * f.long:
                return area_map(f, WOOD_RINGS[int(f.long < 0.11)], d, rnd, fit=True)
            return area_map(f, WOOD_PALE, d, rnd)
        if part["round"] is not None and abs(f.normal @ part["round"]) < 0.3 and f.wide < 0.13:
            turn_axis(f, part["round"])
            return area_map(f, WOOD_BARK, d, rnd)
        if f.wide < 0.06:  # a strip narrower than a plank shows only broken pieces of the plank borders
            return area_map(f, WOOD_BARK, d, rnd)
        need = f.long * d
        fields = WOOD_SHORT if need < 0.29 else WOOD_MID + WOOD_LONG if need < 0.42 else WOOD_LONG
        fields = [q for q in fields if q[2] * q[3] >= min(0.5, f.wide * d)] or WOOD_LONG[:1]
        return planks(f, rnd.choice(fields), d, rnd)
    if kind == "BaseMetal":
        if f.disc and f.long <= 1.05:  # the round lid of the sheet is blurry on anything larger: ribbed sheet there
            return area_map(f, METAL_LID, d, rnd, fit=True) if f.long > 0.2 else area_map(f, METAL_PLAIN, d, rnd)
        if 0.1 < f.wide < part["plain"] and f.long < 1.6 * f.wide or along or f.wide < 0.08:
            return area_map(f, METAL_PLAIN, d, rnd)
        return planks(f, (RIBS_SHORT if f.long * d < 0.29 and f.wide * d < 0.27 else RIBS_LONG)[0], d, rnd)
    if kind in ("IrregularPlanks", "PaintedMetal"):
        return planks(f, FULL[0], d, rnd)
    if kind == "WindowsAtlas":
        return area_map(f, GLASS, d, rnd, fit=True)
    if kind == "Paper":
        return area_map(f, PAPER, d, rnd)
    if kind == "Ruins":
        return dict(rect=SHEET_METAL, su=d, sv=d, ou=rnd.random() * 0.4, ov=rnd.random(), repeat=True)
    if kind in ("RoofPlanks", "ThatchedRoof"):  # rows run level, straws and shingles hang down the slope
        t = unit(UP - f.normal * (UP @ f.normal))
        if abs(f.normal[1]) < 0.99:
            f.t, f.b = t, np.cross(f.normal, t)
        else:
            f.t, f.b = f.b, -f.t
        f.long, f.wide = np.ptp(f.points @ f.t), np.ptp(f.points @ f.b)
    return dict(rect=(0.0, 0.0, 1.0, 1.0), su=d, sv=d, ou=rnd.random(), ov=rnd.random(), repeat=True)


def place(f, material, part, rnd):
    """The surface for one face, with the matrix that takes its points to the sheet."""
    m = surface(f, material, part, rnd)
    A = np.array([f.b * m["su"], f.t * m["sv"]])
    low = np.array([(f.points @ f.b).min() * m["su"], (f.points @ f.t).min() * m["sv"]])
    return dict(m, A=A, o=np.array([m["ou"], m["ov"]]) - low)


def turn_axis(f, axis):
    t = unit(axis - f.normal * (axis @ f.normal))
    f.t, f.b = t, np.cross(f.normal, t)
    f.long, f.wide = np.ptp(f.points @ f.t), np.ptp(f.points @ f.b)


def fold(f, g):
    """Mirrors the picture of g onto the narrow face f over their shared edge. Carrying on instead ran into the light and dark plank borders."""
    a, b = next((a, b) for a, b, gs in f.rim if g in gs)
    e = unit(b - a)
    away = lambda q: unit((lambda v: v - e * (v @ e))(q.points.mean(0) - a))
    A, o = g.map["A"], g.map["o"]  # uv = A @ point + o
    into, out = away(f), away(g)
    B = np.outer(A @ e, e) + np.outer(A @ out, into)
    f.map = dict(g.map, A=B, o=A @ a + o - B @ a, folded=True)


def split(poly, axis, cell):
    """Cuts a polygon of (point, normal, uv) rows along whole multiples of cell on one uv axis."""
    lo, hi = poly[:, 6 + axis].min(), poly[:, 6 + axis].max()
    out = []
    for k in range(int(np.floor(lo / cell + 1e-4)), int(np.ceil(hi / cell - 1e-4))):
        q = poly
        for line, sign in ((k * cell, 1), ((k + 1) * cell, -1)):
            s = sign * (q[:, 6 + axis] - line)
            s[abs(s) < 1e-4 * cell] = 0
            keep = []
            for i in range(len(q)):
                j = (i + 1) % len(q)
                if s[i] >= 0:
                    keep.append(q[i])
                if s[i] * s[j] < 0:
                    keep.append(q[i] + (q[j] - q[i]) * (s[i] / (s[i] - s[j])))
            q = np.array(keep)
            if len(q) < 3:
                break
        else:
            out.append((q, k))
    return out or [(poly, int(np.floor(lo / cell)))]


def remap(P, N, material, seed):
    """P, N: triangles x 3 x 3. Returns triangles x 3 x 8 (point, normal, uv)."""
    faces = flat_faces(P)
    parts = collections.defaultdict(list)
    for f in faces:
        parts[f.part].append(f)
    out = []
    for fs in parts.values():
        pts = np.concatenate([f.points for f in fs])
        big = max(fs, key=lambda f: f.long)
        disc = max((f for f in fs if f.disc), key=lambda f: f.area, default=None)
        part = dict(axis=big.t, long=np.ptp(pts @ big.t), round=disc.normal if disc else None,
                    plain=0.35 if "ConstructionStage" in seed else 1.0)  # an open crate shows its metal plate, which looks like concrete without ribs
        rnd = random.Random(f"{seed} {np.round(pts.min(0) + pts.max(0), 2).tolist()}")
        fs.sort(key=lambda f: -f.area)
        waiting = []
        for f in fs:
            rail = min(f.long, f.wide) < 0.035 and any(g.area > 1.5 * f.area for _, _, gs in f.rim for g in gs)
            if rail:
                waiting.append(f)
                continue
            f.map = place(f, material, part, rnd)
        while waiting:
            ready = [f for f in waiting if any(g.map for _, _, gs in f.rim for g in gs)]
            if not ready:  # nothing larger to follow: map it on its own
                f = waiting.pop(0)
                f.map = place(f, material, part, rnd)
                continue
            done = [(f, max((g for _, _, gs in f.rim for g in gs if g.map), key=lambda g: g.area)) for f in ready]
            for f, g in done:
                if g.map.get("planks") and abs(f.t @ g.t) < 0.7:  # the boards end at this edge: folding would line up their joints as dashes
                    f.map = place(f, material, part, rnd)
                else:
                    fold(f, g)
            waiting = [f for f in waiting if not f.map]
        for f in fs:
            u0, v0, w, h = f.map["rect"]
            for k in f.tris:
                uv = P[k] @ f.map["A"].T + f.map["o"]
                rows = np.concatenate([P[k], N[k], uv], axis=1)
                if f.map["repeat"]:
                    pieces = [(q, i, j) for p, i in split(rows, 0, w) for q, j in split(p, 1, h)]
                else:
                    pieces = [(rows, 0, 0)]
                for q, i, j in pieces:
                    q = q.copy()
                    q[:, 6] = u0 + np.clip(q[:, 6] - i * w, 0.002, w - 0.002)
                    q[:, 7] = v0 + np.clip(q[:, 7] - j * h, 0.002, h - 0.002)
                    out += [q[[0, i, i + 1]] for i in range(1, len(q) - 1)]
    return np.array(out)


def tangents(T):
    e1, e2 = T[:, 1, :3] - T[:, 0, :3], T[:, 2, :3] - T[:, 0, :3]
    d1, d2 = T[:, 1, 6:] - T[:, 0, 6:], T[:, 2, 6:] - T[:, 0, 6:]
    det = d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]
    t = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * np.sign(det)[:, None]
    t = np.repeat(t[:, None], 3, 1)
    n = T[:, :, 3:6]
    t = t - n * (t * n).sum(2, keepdims=True)
    size = np.linalg.norm(t, axis=2, keepdims=True)
    spare = np.cross(n, [0.31, 0.52, 0.79])
    t = np.where(size > 1e-9, t / np.maximum(size, 1e-9), spare / np.linalg.norm(spare, axis=2, keepdims=True))
    w = np.repeat(np.where(det < 0, -1.0, 1.0)[:, None, None], 3, 1)
    return np.concatenate([t, w], axis=2)


def load(path):
    m = model_pb2.Model()
    m.ParseFromString(zlib.decompress(open(path, "rb").read()))
    return m


def convert(path):
    m = load(path)
    for n in m.nodes:
        props = {v.name: v for v in n.vertexProperties}
        if "uv0" not in props or not n.meshes:
            continue
        assert set(props) == {"position", "normal", "tangent", "uv0"}, (path, n.name, list(props))
        read = lambda name, k: np.frombuffer(props[name].data, "<f4").reshape(-1, k).astype(float)
        old = np.concatenate([read("position", 3), read("normal", 3), read("uv0", 2), read("tangent", 4)], axis=1)
        rows, sizes = [], []
        for mesh in n.meshes:
            if mesh.material in ("Dirt", "DirtUnderground"):  # the game draws both see-through
                mesh.material = "DirtCommon"
            T = old[np.array(mesh.indices, int).reshape(-1, 3)]
            if len(T) and mesh.material.split(".")[0].split("_")[0] in DENSITY:
                T = remap(T[:, :, :3], T[:, :, 3:6], mesh.material, os.path.basename(path).split(".")[0] + n.name)
                T = np.concatenate([T, tangents(T)], axis=2)
            rows.append(T.reshape(-1, 12))
            sizes.append(len(rows[-1]))
        rows = np.concatenate(rows).astype("<f4")
        _, first, back = np.unique(np.round(rows, 5), axis=0, return_index=True, return_inverse=True)
        new, back = rows[first], back.reshape(-1)
        n.vertexCount = len(new)
        for name, a, b in (("position", 0, 3), ("normal", 3, 6), ("uv0", 6, 8), ("tangent", 8, 12)):
            props[name].data = new[:, a:b].tobytes()
        at = 0
        for mesh, k in zip(n.meshes, sizes):
            del mesh.indices[:]
            mesh.indices.extend(back[at:at + k].tolist())
            at += k
    data = m.SerializeToString(deterministic=True)
    with open(path, "wb") as f:
        f.write(zlib.compress(data))


def measure(paths):
    total = collections.defaultdict(list)
    for path in paths:
        for n in load(path).nodes:
            props = {v.name: np.frombuffer(v.data, "<f4") for v in n.vertexProperties if v.name in ("position", "uv0")}
            for mesh in n.meshes if len(props) == 2 else ():
                I = np.array(mesh.indices, int).reshape(-1, 3)
                P, U = props["position"].reshape(-1, 3)[I], props["uv0"].reshape(-1, 2)[I]
                a = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
                d1, d2 = U[:, 1] - U[:, 0], U[:, 2] - U[:, 0]
                total[mesh.material].append(np.c_[a, abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0])][a > 2e-6])
    for name, rows in sorted(total.items()):
        r = np.concatenate(rows)
        r = r[np.argsort(r[:, 1] / r[:, 0])]
        mid = np.searchsorted(np.cumsum(r[:, 0]), r[:, 0].sum() / 2)
        print(f"{name:34} {np.sqrt(r[mid, 1] / r[mid, 0]):.3f} texture widths per tile")


def demo():
    """A 2 x 0.1 x 0.1 beam: grain along it, sawn rings at its ends, same shape, inside the sheet."""
    lo, hi = np.zeros(3), np.array([2, 0.1, 0.1])
    P = []
    for ax in range(3):
        for side in (0, 1):
            a, b = [i for i in range(3) if i != ax]
            q = []
            for x, y in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = lo.copy()
                p[ax], p[a], p[b] = (hi[ax] * side), hi[a] * x, hi[b] * y
                q.append(p)
            q = q if (side == 1) != (ax == 1) else q[::-1]
            P += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
    P = np.array(P)
    N = np.repeat(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])[:, None], 3, 1)
    T = remap(P, N / np.linalg.norm(N, axis=2, keepdims=True), "BaseWood_Brown.Folktails", "demo")
    area = lambda A: np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1).sum()
    assert abs(area(T[:, :, :3]) - area(P)) < 1e-6 and T[:, :, 6:].min() >= 0 and T[:, :, 6:].max() <= 1
    for t in T:
        d = t[1:] - t[:1]
        if abs(t[0, 3]) > 0.5:
            assert t[:, 6].min() > 0.62 and t[:, 7].max() < 0.26, "sawn end"
        else:
            k = abs(d[:, 0]).argmax()
            assert abs(d[k, 7]) > 0.4, "grain runs along the beam"


if __name__ == "__main__":
    demo()
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    args = [a for a in sys.argv[1:] if a not in flags]
    if flags - {"--check", "--keep-ruins"}:
        sys.exit(f"unknown option: {flags - {'--check', '--keep-ruins'}}")
    if "--keep-ruins" in flags:
        del DENSITY["Ruins"]
    files = [p for a in args for p in ([a] if os.path.isfile(a) else glob.glob(os.path.join(a, "**", "*.timbermesh"), recursive=True))]
    if "--check" not in flags:
        for p in files:
            convert(p)
        print("remapped", len(files))
    measure(files)
