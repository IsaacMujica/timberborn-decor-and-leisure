"""Moves leaf faces that lie on the cut-out border of the Shrub sheet onto its solid leaves (they showed the dark inside of the bush).
Leaves fill only a round patch in the middle of u 0.5-1, v 0.5-1; the border around it is transparent in the game.
Run with Blender's own python: fix_leaves.py <folder or files> [--check]   (--check only counts)"""
import collections, glob, os, sys, zlib
import numpy as np
sys.path.insert(0, os.path.expanduser(r"~/Tools/blender-user-scripts/addons/timbermesh_blender_plugin"))
import model_pb2

SOLID = {"Folktails": (0.62, 0.62, 0.88, 0.88), "IronTeeth": (0.60, 0.60, 0.89, 0.89)}  # u0 v0 u1 v1, measured 2026-12-30


def islands(I, n):
    par = list(range(n))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    for t in I:
        par[find(t[0])] = par[find(t[1])] = find(t[2])
    out = collections.defaultdict(list)
    for v in {int(v) for t in I for v in t}:
        out[find(v)].append(v)
    return out.values()


def moved(uv, rect):
    """uv shifted (and shrunk only when larger than the rect) so it lies inside rect."""
    lo, hi = np.array(rect[:2]), np.array(rect[2:])
    a, b = uv.min(0), uv.max(0)
    k = min(1.0, *((hi - lo) / np.maximum(b - a, 1e-6)))
    spare = (hi - lo) - (b - a) * k
    t = np.clip((a - 0.5) / np.maximum(0.5 - (b - a), 1e-6), 0, 1)  # keeps the random spread of the old places
    return lo + spare * t + (uv - a) * k


def fix(path, write=True):
    m = model_pb2.Model()
    m.ParseFromString(zlib.decompress(open(path, "rb").read()))
    count = 0
    for n in m.nodes:
        prop = next((p for p in n.vertexProperties if p.name == "uv0"), None)
        if prop is None:
            continue
        U = np.frombuffer(prop.data, "<f4").reshape(-1, 2).copy()
        for mesh in n.meshes:
            kind, _, faction = mesh.material.partition(".")
            if kind != "Shrub" or not len(mesh.indices):
                continue
            r = SOLID[faction]
            for vs in islands(np.array(mesh.indices, int).reshape(-1, 3), len(U)):
                q = U[vs]
                if q.min() < 0.5 or q.max() > 1.0:
                    continue  # bark, soil or planks
                if (q.min(0) < np.array(r[:2]) - 1e-4).any() or (q.max(0) > np.array(r[2:]) + 1e-4).any():
                    U[vs] = moved(q, r)
                    count += 1
        prop.data = U.astype("<f4").tobytes()
    if count and write:
        open(path, "wb").write(zlib.compress(m.SerializeToString()))
    return count


if __name__ == "__main__":
    u = moved(np.array([[0.52, 0.52], [0.6, 0.52], [0.52, 0.6]]), SOLID["Folktails"])
    assert u.min() >= 0.62 - 1e-6 and u.max() <= 0.88 + 1e-6 and abs(np.ptp(u[:, 0]) - 0.08) < 1e-6
    files = [f for a in sys.argv[1:] if not a.startswith("--") for f in (glob.glob(a + "/**/*.timbermesh", recursive=True) if os.path.isdir(a) else [a])]
    hits = {f: c for f in files if (c := fix(f, "--check" not in sys.argv))}
    print(f"{len(files)} models, {len(hits)} with leaf faces on the cut-out border, {sum(hits.values())} faces {'found' if '--check' in sys.argv else 'moved'}")
