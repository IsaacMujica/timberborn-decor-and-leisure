"""Lists faces that would show in the game as odd dark, green or floating squares. Run with a Python that has numpy and protobuf:
python check_squares.py <folder with .timbermesh models>...   Exit code 1 when something is found.
Finds: glass mapped on the dark doorway or the wood of WindowsAtlas, big faces on the loud cloth strip of Details, and lone
flat sheets (one or two triangles) that stand by themselves with a picture material. Player-chosen banner panels are allowed."""
import collections, glob, os, sys, zlib
import numpy as np
sys.path.insert(0, os.path.expanduser(r"~/Tools/blender-user-scripts/addons/timbermesh_blender_plugin"))
import model_pb2

ALLOWED_NODES = ("#WallBanner", "#GymDecalIcon")
LIT = {"Folktails": [(.75, 0, 1, .5), (.55, .83, .6, .93)], "IronTeeth": [(.75, 0, 1, .5)]}  # panes, u0 v0 u1 v1


def faces(path):
    m = model_pb2.Model()
    m.ParseFromString(zlib.decompress(open(path, "rb").read()))
    for n in m.nodes:
        pr = {v.name: np.frombuffer(v.data, "<f4") for v in n.vertexProperties if v.name in ("position", "uv0")}
        if len(pr) < 2:
            continue
        P, U = pr["position"].reshape(-1, 3), pr["uv0"].reshape(-1, 2)
        for mesh in n.meshes:
            I = np.array(mesh.indices, int).reshape(-1, 3)
            if len(I):
                yield n.name, mesh.material, P[I], U[I]


def lone_sheets(P):
    par = {}

    def find(a):
        while par.setdefault(a, a) != a:
            a = par[a]
        return a
    keys = [[tuple(np.round(p, 3)) for p in t] for t in P]
    for a, b, c in keys:
        par[find(b)] = find(a)
        par[find(c)] = find(a)
    parts = collections.defaultdict(list)
    for k, t in enumerate(keys):
        parts[find(t[0])].append(k)
    return [ks for ks in parts.values() if len(ks) <= 2]


def check(path):
    faction = "Folktails" if "Folktails" in os.path.basename(path) else "IronTeeth"
    for node, mat, P, U in faces(path):
        if node in ALLOWED_NODES:
            continue
        area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1) / 2
        mid = U.mean(1) % 1.0
        if mat.startswith("WindowsAtlas"):
            lit = np.zeros(len(mid), bool)
            for a, b, c, d in LIT[faction]:
                lit |= (mid[:, 0] > a) & (mid[:, 0] < c) & (mid[:, 1] > b) & (mid[:, 1] < d)
            dark = (mid[:, 0] < .5) & (mid[:, 1] < .5)
            if (dark & (area > .002)).any():
                yield node, mat, "dark doorway area", float(area[dark].sum())
            if (~lit & ~dark & (area > .002)).any():
                yield node, mat, "window frame or wood area", float(area[~lit & ~dark].sum())
        if mat.startswith("Details"):
            loud = (mid[:, 0] > .81) & (mid[:, 1] > .5) & (area > .03)
            if loud.any():
                yield node, mat, "loud cloth strip on a big face", float(area[loud].sum())
        if not mat.startswith(("Shrub", "Hedge", "Oak", "Pine", "Maple", "Mangrove", "Birch", "Chestnut", "Water")):
            for ks in lone_sheets(P):
                size = np.ptp(P[ks].reshape(-1, 3), axis=0)
                if area[ks].sum() > .06 and size[1] > .2:
                    yield node, mat, "lone standing sheet", float(area[ks].sum())


if __name__ == "__main__":
    files = [p for a in sys.argv[1:] for p in ([a] if os.path.isfile(a) else glob.glob(a + "/**/*.timbermesh", recursive=True))]
    bad = 0
    for p in sorted(files):
        for node, mat, why, a in check(p):
            bad += 1
            print(f"{os.path.basename(p)}: {node} {mat}: {why}, {a:.3f} square tiles")
    print(f"{len(files)} models, {bad} findings")
    sys.exit(bool(bad))
