"""Shaky-texture (z-fighting) check for Timberborn .timbermesh models. Read only.

Usage:
  python -I zfight_check.py [--json out.json] [--strict] PATH...
PATH: a .timbermesh, a folder (searched recursively), a mod .zip (its .timbermesh members), or a
.tris.json file (triangles dumped from Blender by blender_dump_tris.py, for stock baselines).

Per model it reports:
  overlap  pairs of faces showing different pictures (material or UV differ) facing the same way, in the same plane (normal dot > 0.999, plane gap
           < 0.002 m) whose areas overlap (> 1 cm2): the GPU cannot tell which is in front, so the
           texture flickers as the camera moves. same_picture: overlaps with the same material and
           UVs, which cannot flicker visibly (counted, not failed).
  near     faces facing each other closer than 0.005 m with overlapping area (thin double walls).
  uv       per material, texture widths per tile (sqrt of UV area / world area, area-weighted
           median); outside 1.2-1.9 is listed as a note (atlas or trim materials may differ).
  degen    triangles with (almost) no area; dup = vertices repeated with the same position+uv.
Exit code: 0, or 1 with --strict when any model has overlap pairs.
Needs only the Python standard library plus model_pb2 from the Timbermesh Blender plugin.
"""
import argparse
import glob
import io
import json
import math
import os
import struct
import sys
import zipfile
import zlib

COPLANAR_DOT, COPLANAR_GAP, NEAR_GAP, MIN_OVERLAP = 0.999, 0.002, 0.005, 1e-4
UV_RANGE = (0.3, 1.5)  # texture units per metre; the stock example models measure 0.3-1.4 (0 = atlas or flat colour)


def _plugin():
    base = os.path.join(os.environ.get("APPDATA", ""), "Blender Foundation", "Blender")
    found = sorted(glob.glob(os.path.join(base, "*", "scripts", "addons", "timbermesh_blender_plugin")))
    if not found:
        sys.exit("Timbermesh Blender plugin not found under " + base)
    sys.path.insert(0, found[-1])
    import model_pb2  # noqa: E402
    return model_pb2


# ---------- vector helpers ----------
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def qrot(q, v):
    x, y, z, w = q
    t = cross((x, y, z), v)
    t = (2 * t[0], 2 * t[1], 2 * t[2])
    c = cross((x, y, z), t)
    return (v[0] + w * t[0] + c[0], v[1] + w * t[1] + c[1], v[2] + w * t[2] + c[2])


# ---------- loaders: each returns a list of (p0, p1, p2, uv0, uv1, uv2, part) ----------
def tris_from_timbermesh(raw, model_pb2):
    m = model_pb2.Model()
    m.ParseFromString(zlib.decompress(raw))
    nodes = list(m.nodes)

    def world(i, p):
        while i >= 0:
            n = nodes[i]
            s = (n.scale.x, n.scale.y, n.scale.z) if n.HasField("scale") else (1, 1, 1)
            q = (n.rotation.x, n.rotation.y, n.rotation.z, n.rotation.w) if n.HasField("rotation") else (0, 0, 0, 1)
            if q == (0, 0, 0, 0):
                q = (0, 0, 0, 1)
            t = (n.position.x, n.position.y, n.position.z) if n.HasField("position") else (0, 0, 0)
            p = qrot(q, (p[0] * s[0], p[1] * s[1], p[2] * s[2]))
            p = (p[0] + t[0], p[1] + t[1], p[2] + t[2])
            i = n.parent if n.parent != i else -1
        return p

    out, dups = [], 0
    for idx, n in enumerate(nodes):
        props = {v.name: v.data for v in n.vertexProperties}
        if "position" not in props or not n.meshes:
            continue
        pos = list(struct.iter_unpack("<3f", props["position"]))
        uvs = list(struct.iter_unpack("<2f", props["uv0"])) if "uv0" in props else [(0.0, 0.0)] * len(pos)
        seen = set()
        for p, u in zip(pos, uvs):
            key = (round(p[0], 5), round(p[1], 5), round(p[2], 5), round(u[0], 5), round(u[1], 5))
            dups += key in seen
            seen.add(key)
        # Root nodes have parent -1 or 0 pointing at themselves; walk parents only when they differ.
        wpos = [world(idx, p) for p in pos]
        for mesh in n.meshes:
            ind = list(mesh.indices)
            part = f"{n.name}/{mesh.material}"
            for k in range(0, len(ind) - 2, 3):
                a, b, c = ind[k], ind[k + 1], ind[k + 2]
                out.append((wpos[a], wpos[b], wpos[c], uvs[a], uvs[b], uvs[c], part))
    return out, dups


def tris_from_json(raw):
    data = json.loads(raw)
    # The dump is in Blender axes (z up); the game's are y up. Swapping y and z mirrors, so the winding is reversed too.
    yup = lambda p: (p[0], p[2], p[1])
    return [(yup(t[0]), yup(t[2]), yup(t[1]), tuple(t[3]), tuple(t[5]), tuple(t[4]), t[6]) for t in data["tris"]], \
        data.get("dups", 0)


# ---------- geometry ----------
def plane(t):
    n = cross(sub(t[1], t[0]), sub(t[2], t[0]))
    area2 = math.sqrt(dot(n, n))
    if area2 < 2e-8:
        return None, 0.0, area2 / 2
    n = (n[0] / area2, n[1] / area2, n[2] / area2)
    return n, dot(n, t[0]), area2 / 2


def _clip(poly, a, b):
    out = []
    side = lambda p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        sp, sq = side(p), side(q)
        if sp >= 0:
            out.append(p)
        if (sp >= 0) != (sq >= 0):
            f = sp / (sp - sq)
            out.append((p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])))
    return out


def _area2d(poly):
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly)))) / 2


def overlap_area(t1, t2, n):
    """Area shared by two (almost) coplanar triangles, projected on the plane's dominant axis."""
    ax = max(range(3), key=lambda i: abs(n[i]))
    keep = [i for i in range(3) if i != ax]
    pr = lambda t: [(p[keep[0]], p[keep[1]]) for p in t[:3]]
    a, b = pr(t1), pr(t2)
    if _area2d(a) == 0 or _area2d(b) == 0:
        return 0.0, None, keep
    for tri in (a, b):  # make both counter-clockwise
        if (tri[1][0] - tri[0][0]) * (tri[2][1] - tri[0][1]) - (tri[1][1] - tri[0][1]) * (tri[2][0] - tri[0][0]) < 0:
            tri[1], tri[2] = tri[2], tri[1]
    poly = a
    for i in range(3):
        poly = _clip(poly, b[i], b[(i + 1) % 3])
        if not poly:
            return 0.0, None, keep
    cx = sum(q[0] for q in poly) / len(poly)
    cy = sum(q[1] for q in poly) / len(poly)
    return _area2d(poly) / max(abs(n[ax]), 1e-9), (cx, cy), keep


def gap_at(n1, d1, n2, d2, pt, keep):
    """Distance between two almost parallel planes at 2D point pt. Two faces that are slightly tilted against each other can
    have the same distance to the origin and still be centimetres apart where they overlap."""
    ax = 3 - keep[0] - keep[1]
    height = lambda n, d: (d - n[keep[0]] * pt[0] - n[keep[1]] * pt[1]) / n[ax]
    return abs(height(n1, d1) - height(n2, d2)) * abs(n1[ax])


def uv_at(t, pt, keep):
    """UV of triangle t at 2D point pt (projected on axes keep)."""
    (x1, y1), (x2, y2), (x3, y3) = [(p[keep[0]], p[keep[1]]) for p in t[:3]]
    den = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
    if abs(den) < 1e-12:
        return t[3]
    a = ((y2 - y3) * (pt[0] - x3) + (x3 - x2) * (pt[1] - y3)) / den
    b = ((y3 - y1) * (pt[0] - x3) + (x1 - x3) * (pt[1] - y3)) / den
    c = 1 - a - b
    return (a * t[3][0] + b * t[4][0] + c * t[5][0], a * t[3][1] + b * t[4][1] + c * t[5][1])


def material(t):
    return t[6].split("/")[-1]


def visible(t1, t2, centre, keep):
    """Two overlapping faces only flicker visibly when they show different pictures."""
    if t1[6].split("/")[-1] != t2[6].split("/")[-1]:
        return True
    u1, u2 = uv_at(t1, centre, keep), uv_at(t2, centre, keep)
    return abs(u1[0] - u2[0]) + abs(u1[1] - u2[1]) > 0.002


def check(tris, dups=0, pairs=False):
    planes, degen = [], 0
    grid = {}
    for i, t in enumerate(tris):
        n, d, area = plane(t)
        planes.append((n, d, area))
        if n is None:
            degen += 1
            continue
        key = (round(n[0] * 20), round(n[1] * 20), round(n[2] * 20), math.floor(d / NEAR_GAP))
        grid.setdefault(key, []).append(i)
    overlaps, nears, hidden = [], [], []
    floor = min(p[1] for t in tris for p in t[:3]) if tris else 0.0
    for i, t in enumerate(tris):
        n, d, _ = planes[i]
        if n is None:
            continue
        kx, ky, kz, kd = round(n[0] * 20), round(n[1] * 20), round(n[2] * 20), math.floor(d / NEAR_GAP)
        for sign in (1, -1):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        for dd in (-1, 0, 1):
                            key = (sign * kx + dx, sign * ky + dy, sign * kz + dz, (kd if sign > 0 else -kd - 1) + dd)
                            for j in grid.get(key, ()):
                                if j <= i:
                                    continue
                                m, e, _ = planes[j]
                                c = dot(n, m)
                                if sign > 0 and c > COPLANAR_DOT:
                                    a, centre, keep = overlap_area(t, tris[j], n)
                                    # Faces on the model's underside, facing down, lie on the ground: the camera never sees them.
                                    under = n[1] < -COPLANAR_DOT and abs(d + floor) < COPLANAR_GAP
                                    if a > MIN_OVERLAP and gap_at(n, d, m, e, centre, keep) < COPLANAR_GAP:
                                        (overlaps if not under and visible(t, tris[j], centre, keep) else hidden).append((a, i, j))
                                elif sign < 0 and c < -COPLANAR_DOT:
                                    # Facing each other: each lies in front of the other, gap below NEAR_GAP.
                                    gap = dot(n, sub(tris[j][0], t[0]))
                                    if 0 < gap < NEAR_GAP:
                                        a, _, _ = overlap_area(t, tris[j], n)
                                        if a > MIN_OVERLAP:
                                            nears.append((a, i, j))
    uv = {}
    for (n, _, area), t in zip(planes, tris):
        if n is None or area < 2e-6:
            continue
        u = abs((t[4][0] - t[3][0]) * (t[5][1] - t[3][1]) - (t[4][1] - t[3][1]) * (t[5][0] - t[3][0])) / 2
        uv.setdefault(t[6].split("/")[-1], []).append((u / area, area))
    uv_med = {}
    for mat, rows in uv.items():
        rows.sort()
        half, acc = sum(r[1] for r in rows) / 2, 0
        for ratio, area in rows:
            acc += area
            if acc >= half:
                uv_med[mat] = math.sqrt(ratio)
                break

    def spot(pairs):
        if not pairs:
            return ""
        a, i, j = max(pairs)
        c = tuple(round(sum(p[k] for p in tris[i][:3]) / 3, 2) for k in range(3))
        return f"{tris[i][6]} vs {tris[j][6]} at {c}, {a * 1e4:.0f} cm2"

    return {"tris": len(tris), "overlap": len(overlaps), "same_picture": len(hidden), "near": len(nears), "degen": degen, "dup": dups,
            "overlap_area_m2": round(sum(a for a, _, _ in overlaps), 4), "worst_overlap": spot(overlaps),
            # Pairs of two different materials show most; same material with other UVs looks alike (low).
            "overlap_diff_area_m2": round(sum(a for a, i, j in overlaps if material(tris[i]) != material(tris[j])), 4),
            "worst_near": spot(nears), "uv": {k: round(v, 2) for k, v in sorted(uv_med.items())},
            "uv_out": sorted(k for k, v in uv_med.items() if v > 0.01 and not UV_RANGE[0] <= v <= UV_RANGE[1])} | \
        ({"pairs": overlaps} if pairs else {})


def sources(path):
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if name.lower().endswith(".timbermesh"):
                    yield f"{os.path.basename(path)}!{name}", z.read(name), "mesh"
    elif os.path.isdir(path):
        for f in sorted(glob.glob(os.path.join(path, "**", "*.timbermesh"), recursive=True)):
            yield f, open(f, "rb").read(), "mesh"
    elif path.lower().endswith(".json"):
        yield path, open(path, "rb").read(), "json"
    else:
        yield path, open(path, "rb").read(), "mesh"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args(argv)
    pb = None
    results = {}
    for p in args.paths:
        for name, raw, kind in sources(p):
            if kind == "mesh":
                pb = pb or _plugin()
                tris, dups = tris_from_timbermesh(raw, pb)
            else:
                tris, dups = tris_from_json(raw)
            r = results[name] = check(tris, dups)
            print(f"{r['overlap']:5} overlap {r['same_picture']:5} same {r['near']:5} near {r['degen']:4} degen {r['dup']:5} dup  "
                  f"{os.path.basename(name.split('!')[-1])}" + (f"  worst: {r['worst_overlap']}" if r["overlap"] else ""))
            if r["uv_out"]:
                print("      uv outside {}-{} per m: ".format(*UV_RANGE) + ", ".join(f"{k} {r['uv'][k]}" for k in r["uv_out"]))
    if args.json:
        with io.open(args.json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=1)
    bad = [k for k, r in results.items() if r["overlap"]]
    print(f"zfight_check: {len(results)} models, {len(bad)} with overlapping faces")
    return 1 if args.strict and bad else 0


if __name__ == "__main__":
    sys.exit(main())
