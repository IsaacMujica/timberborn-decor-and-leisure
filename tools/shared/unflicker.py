"""Move the smaller piece of each z-fighting face pair about 3 mm off the other face's plane.

Usage:
  python -I unflicker.py IN.timbermesh OUT.timbermesh [--step 0.003] [--passes 6]
  python -I unflicker.py --dir IN_DIR OUT_DIR [--step 0.003] [--passes 6]
  python -I unflicker.py --selftest
Exit: 0 ok, 1 a model's bounding box changed or its open edges grew, 2 usage error.
Writes copies only; inputs are never overwritten.
"""
import argparse
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zfight_check as zc  # noqa: E402

BOX_TOL = 1e-5


# ---------- transforms: the same chain as zfight_check.tris_from_timbermesh ----------
def _apply(nodes, i, p, move=True):
    while i >= 0:
        n = nodes[i]
        s = (n.scale.x, n.scale.y, n.scale.z) if n.HasField("scale") else (1, 1, 1)
        q = (n.rotation.x, n.rotation.y, n.rotation.z, n.rotation.w) if n.HasField("rotation") else (0, 0, 0, 1)
        if q == (0, 0, 0, 0):
            q = (0, 0, 0, 1)
        t = (n.position.x, n.position.y, n.position.z) if n.HasField("position") else (0, 0, 0)
        p = zc.qrot(q, (p[0] * s[0], p[1] * s[1], p[2] * s[2]))
        if move:
            p = (p[0] + t[0], p[1] + t[1], p[2] + t[2])
        i = n.parent if n.parent != i else -1
    return p


def _inverse_linear(nodes, i):
    """Inverse of the node's chained rotation*scale (no translation), or None when singular."""
    c = [_apply(nodes, i, e, move=False) for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    m = [[c[k][r] for k in range(3)] for r in range(3)]
    det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
           - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
           + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    if abs(det) < 1e-12:
        return None
    adj = [[m[1][1] * m[2][2] - m[1][2] * m[2][1], m[0][2] * m[2][1] - m[0][1] * m[2][2], m[0][1] * m[1][2] - m[0][2] * m[1][1]],
           [m[1][2] * m[2][0] - m[1][0] * m[2][2], m[0][0] * m[2][2] - m[0][2] * m[2][0], m[0][2] * m[1][0] - m[0][0] * m[1][2]],
           [m[1][0] * m[2][1] - m[1][1] * m[2][0], m[0][1] * m[2][0] - m[0][0] * m[2][1], m[0][0] * m[1][1] - m[0][1] * m[1][0]]]
    return [[x / det for x in row] for row in adj]


# ---------- model state ----------
def _state(model):
    """Per node: local positions, UVs and triangle lists (indices cut to whole triangles)."""
    nodes = list(model.nodes)
    st = {"nodes": nodes, "local": {}, "uv": {}, "meshes": {}, "pos_pb": {}, "inv": {}}
    for idx, n in enumerate(nodes):
        props = {v.name: v for v in n.vertexProperties}
        if "position" not in props or not n.meshes:
            continue
        st["pos_pb"][idx] = props["position"]
        st["local"][idx] = list(struct.iter_unpack("<3f", props["position"].data))
        count = len(st["local"][idx])
        st["uv"][idx] = list(struct.iter_unpack("<2f", props["uv0"].data)) if "uv0" in props else [(0.0, 0.0)] * count
        st["meshes"][idx] = []
        for m in n.meshes:
            ind = list(m.indices)
            ind = ind[: len(ind) // 3 * 3]
            st["meshes"][idx].append((ind, f"{n.name}/{m.material}", m.material))
    return st


def _build(st):
    """World triangles in zfight_check order, their vertex keys (node, index), and world positions."""
    tris, meta, wpos = [], [], {}
    for idx, meshes in st["meshes"].items():
        local, uvs = st["local"][idx], st["uv"][idx]
        for v, p in enumerate(local):
            wpos[(idx, v)] = _apply(st["nodes"], idx, p)
        for ind, part, _ in meshes:
            for k in range(0, len(ind), 3):
                a, b, c = ind[k], ind[k + 1], ind[k + 2]
                tris.append((wpos[(idx, a)], wpos[(idx, b)], wpos[(idx, c)], uvs[a], uvs[b], uvs[c], part))
                meta.append(((idx, a), (idx, b), (idx, c)))
    return tris, meta, wpos


def _inv(st, idx):
    if idx not in st["inv"]:
        st["inv"][idx] = _inverse_linear(st["nodes"], idx)
    return st["inv"][idx]


def _bbox(pts):
    return tuple(min(p[c] for p in pts) for c in range(3)), tuple(max(p[c] for p in pts) for c in range(3))


def _stats(st):
    tris, meta, wpos = _build(st)
    r = zc.check(tris, 0, pairs=True)
    edges = {}
    rp = lambda p: (round(p[0], 5), round(p[1], 5), round(p[2], 5))
    for t in tris:
        a, b, c = rp(t[0]), rp(t[1]), rp(t[2])
        for e in ((a, b), (b, c), (c, a)):
            k = tuple(sorted(e))
            edges[k] = edges.get(k, 0) + 1
    keys = [k for m in meta for k in m]
    lo, hi = _bbox([wpos[k] for k in keys]) if keys else ((0, 0, 0), (0, 0, 0))
    return {"pairs": r["overlap"], "area": r["overlap_area_m2"], "diff": r["overlap_diff_area_m2"],
            "open": sum(1 for c in edges.values() if c == 1), "lo": lo, "hi": hi}



def _inside_box(moves, wpos, lo, hi):
    return all(lo[c] - BOX_TOL <= wpos[k][c] + d[c] <= hi[c] + BOX_TOL for k, d in moves.items() for c in range(3))


def _inflate(ks, tri_ids, tris, meta, wpos, step):
    """World move per vertex that pushes every face of the piece out by about step along its own normal."""
    rp = lambda p: (round(p[0], 5), round(p[1], 5), round(p[2], 5))
    normals = {}
    for t in tri_ids:
        n, _, area = zc.plane(tris[t])
        if area <= 0:
            continue
        for k in meta[t]:
            normals.setdefault(rp(wpos[k]), set()).add(tuple(round(x, 3) for x in n))
    moves = {}
    for k in ks:
        ns = normals.get(rp(wpos[k]), ())
        if not ns:
            moves[k] = (0.0, 0.0, 0.0)
            continue
        avg = [sum(n[c] for n in ns) / len(ns) for c in range(3)]
        l2 = sum(x * x for x in avg)
        # step / |avg|^2 moves each of up to three square faces by step; capped for sharp corners.
        f = step / max(l2, 1 / 3) if l2 > 1e-9 else 0.0
        moves[k] = tuple(f * x for x in avg)
    return moves

# ---------- the move ----------
def unflicker(model, step, passes):
    """Moves pieces in place inside the model's protobuf. Returns counts of moved and kept pairs."""
    st = _state(model)
    tris, meta, wpos = _build(st)
    lo, hi = _bbox([wpos[k] for m in meta for k in m])

    # Pieces: triangle-connected vertices, plus vertices at the same position with the same material in a node.
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(b)] = find(a)

    # Keys carry the mesh (material) number: a vertex buffer shared by two materials must not make them one piece.
    tri_mesh = [mi for idx, meshes in st["meshes"].items() for mi, (ind, _, _) in enumerate(meshes) for _ in range(len(ind) // 3)]
    for (a, b, c), mi in zip(meta, tri_mesh):
        union((mi,) + a, (mi,) + b)
        union((mi,) + a, (mi,) + c)
    for idx, meshes in st["meshes"].items():
        first = {}
        for mi, (ind, _, mat) in enumerate(meshes):
            for v in ind:
                p = st["local"][idx][v]
                k = (idx, round(p[0], 5), round(p[1], 5), round(p[2], 5), mat)
                if k in first:
                    union(first[k], (mi, idx, v))
                else:
                    first[k] = (mi, idx, v)
    root_pid, tri_piece = {}, []
    for (a, _, _), mi in zip(meta, tri_mesh):
        tri_piece.append(root_pid.setdefault(find((mi,) + a), len(root_pid)))
    piece_sets = {}
    for (tri, mi) in zip(meta, tri_mesh):
        for k in tri:
            piece_sets.setdefault(root_pid[find((mi,) + k)], set()).add(k)
    # shortcut: a vertex shared by two materials moves with the piece that moves first; the other face tilts by at most the step.
    piece_keys = {pid: sorted(ks) for pid, ks in piece_sets.items()}
    piece_tris = {}
    for t, pid in enumerate(tri_piece):
        piece_tris.setdefault(pid, []).append(t)

    moved, kept, dirty = set(), set(), set()
    for _ in range(passes):
        tris, meta, wpos = _build(st)
        r = zc.check(tris, 0, pairs=True)
        if not r["pairs"]:
            break
        vol, parea = {}, {}
        for pid, ks in piece_keys.items():
            plo, phi = _bbox([wpos[k] for k in ks])
            vol[pid] = (phi[0] - plo[0]) * (phi[1] - plo[1]) * (phi[2] - plo[2])
        for i, pid in enumerate(tri_piece):
            parea[pid] = parea.get(pid, 0.0) + zc.plane(tris[i])[2]

        busy, moved_now = set(), False
        for _, i, j in sorted(r["pairs"], key=lambda x: -x[0]):
            pi, pj = tri_piece[i], tri_piece[j]
            if pi == pj or pi in busy or pj in busy:
                continue
            # Flat pieces have zero volume, so surface area breaks that tie before the vertex count.
            small = min((pi, pj), key=lambda p: (vol[p], parea[p], len(piece_keys[p])))
            ks = piece_keys[small]
            n = zc.plane(tris[i])[0]
            # Grow the piece along its own face normals first: a band wrapped round a post has
            # faces on several sides, and one straight move can't lift them all off the post.
            moves = _inflate(ks, piece_tris[small], tris, meta, wpos, step)
            if not _inside_box(moves, wpos, lo, hi):
                moves = None
                for sign in (1, -1):
                    d = tuple(sign * step * x for x in n)
                    cand = {k: d for k in ks}
                    if _inside_box(cand, wpos, lo, hi):
                        moves = cand
                        break
            invs = {idx: _inv(st, idx) for idx in {k[0] for k in ks}}
            if moves is None or any(m is None for m in invs.values()):
                kept.add((i, j))
                continue
            for idx, v in ks:
                minv, delta = invs[idx], moves[(idx, v)]
                loc = [sum(minv[r_][c] * delta[c] for c in range(3)) for r_ in range(3)]
                old = st["local"][idx][v]
                st["local"][idx][v] = tuple(old[c] + loc[c] for c in range(3))
                dirty.add(idx)
            busy.add(small)
            moved.add(small)
            moved_now = True
        if not moved_now:
            break

    # Only position bytes of nodes that had a piece moved are rewritten.
    for idx in dirty:
        st["pos_pb"][idx].data = b"".join(struct.pack("<3f", *p) for p in st["local"][idx])
    return {"moved": len(moved), "kept": len(kept)}


# ---------- files ----------
def _same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _inside(child, parent):
    c = os.path.normcase(os.path.realpath(child))
    p = os.path.normcase(os.path.realpath(parent))
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def process(pb, in_path, out_path, step, passes, label):
    with open(in_path, "rb") as f:
        model = pb.Model()
        model.ParseFromString(zlib.decompress(f.read()))
    before = _stats(_state(model))
    res = unflicker(model, step, passes)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(zlib.compress(model.SerializeToString()))
    # Measure the file as written, not the in-memory model.
    with open(out_path, "rb") as f:
        written = pb.Model()
        written.ParseFromString(zlib.decompress(f.read()))
    after = _stats(_state(written))
    same = all(abs(a - b) <= BOX_TOL for a, b in zip(before["lo"] + before["hi"], after["lo"] + after["hi"]))
    line = (f"{label}: pairs {before['pairs']} -> {after['pairs']}, "
            f"area {before['area'] * 1e4:.1f} cm2 -> {after['area'] * 1e4:.1f} cm2, "
            f"different-material area {before['diff'] * 1e4:.1f} -> {after['diff'] * 1e4:.1f} cm2, "
            f"moved {res['moved']} pieces, kept {res['kept']}, bbox same: {'yes' if same else 'no'}, "
            f"open edges {before['open']} -> {after['open']}")
    return line, same and after["open"] <= before["open"]


# ---------- self-check ----------
def _selftest():
    pb = zc._plugin()
    m = pb.Model()
    n = m.nodes.add()
    n.parent = -1
    n.name = "selftest"
    verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),                      # big square, z=0
             (0.25, 0.25, 0), (0.75, 0.25, 0), (0.75, 0.75, 0), (0.25, 0.75, 0),  # small square, z=0
             (-1, -1, -1), (2, -1, -1), (-1, 2, -1), (-1, -1, 2), (2, -1, 2), (-1, 2, 2)]  # bbox
    vp = n.vertexProperties.add()
    vp.name = "position"
    vp.data = b"".join(struct.pack("<3f", *v) for v in verts)
    for mat, ind in (("big", [0, 1, 2, 0, 2, 3]), ("small", [4, 5, 6, 4, 6, 7]), ("cube", [8, 9, 10, 11, 12, 13])):
        me = n.meshes.add()
        me.material = mat
        me.indices.extend(ind)

    before = _stats(_state(m))
    assert before["pairs"] > 0, "selftest: no overlap pair to fix"
    res = unflicker(m, 0.003, 6)
    after = _stats(_state(m))
    assert after["pairs"] == 0, f"selftest: {after['pairs']} pairs left"
    assert res["moved"] == 1, res
    local = list(struct.iter_unpack("<3f", vp.data))
    for k, v in enumerate(verts):
        exp = (v[0], v[1], v[2] + 0.003) if 4 <= k <= 7 else v
        assert all(abs(local[k][c] - exp[c]) < 1e-6 for c in range(3)), (k, local[k], exp)
    print(f"selftest OK: pairs {before['pairs']} -> {after['pairs']}, small square moved +0.003 z, {res}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--dir", action="store_true", help="paths are IN_DIR OUT_DIR")
    ap.add_argument("--step", type=float, default=0.003)
    ap.add_argument("--passes", type=int, default=6)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)
    if args.selftest:
        _selftest()
        return 0
    if len(args.paths) != 2:
        ap.error("need IN and OUT, or IN_DIR and OUT_DIR with --dir")
    src, dst = args.paths

    if args.dir:
        if _inside(dst, src):
            print("refused: OUT_DIR is IN_DIR or inside it", file=sys.stderr)
            return 2
        jobs = []
        for root, _, files in os.walk(src):
            for f in files:
                if f.lower().endswith(".timbermesh"):
                    full = os.path.join(root, f)
                    rel = os.path.relpath(full, src)
                    jobs.append((full, os.path.join(dst, rel), rel.replace(os.sep, "/")))
        jobs.sort()
        if not jobs:
            print(f"no .timbermesh under {src}", file=sys.stderr)
            return 2
    else:
        jobs = [(src, dst, os.path.basename(src))]

    for full, out, _ in jobs:
        if _same(full, out):
            print(f"refused: OUT is the same file as IN: {full}", file=sys.stderr)
            return 2

    pb = zc._plugin()
    ok_all = True
    for full, out, label in jobs:
        line, ok = process(pb, full, out, args.step, args.passes, label)
        print(line)
        ok_all = ok_all and ok
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
