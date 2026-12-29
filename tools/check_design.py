"""Headless Blender 4.3 design checks. Pass the mod directory after --."""
import json
import os
from pathlib import Path
import re
import sys

import bpy
import mathutils
import bmesh


def inside(point, low, high):
    return all(low[i] <= point[i] <= high[i] for i in range(3))


def triangle_box(triangle, low, high):
    """Clip the actual triangle against the six box planes, including contact."""
    polygon = list(triangle)
    for axis in range(3):
        for bound, direction in ((low[axis], 1), (high[axis], -1)):
            if not polygon:
                return False
            clipped = []
            previous = polygon[-1]
            previous_in = direction * (previous[axis] - bound) >= 0
            for current in polygon:
                current_in = direction * (current[axis] - bound) >= 0
                if current_in != previous_in:
                    t = (bound - previous[axis]) / (current[axis] - previous[axis])
                    clipped.append(tuple(
                        previous[i] + t * (current[i] - previous[i])
                        for i in range(3)
                    ))
                if current_in:
                    clipped.append(current)
                previous, previous_in = current, current_in
            polygon = clipped
    return bool(polygon)


def geometry_self_check():
    low, high = (0, 0, 0), (1, 1, 1)
    assert triangle_box(((-2, -2, .5), (4, -2, .5), (-2, 4, .5)), low, high)
    assert not triangle_box(((2, 2, .5), (2, 0, .5), (0, 2.5, .5)), low, high)
    assert triangle_box(((1, 0, 0), (2, 0, 0), (1, 2, 0)), low, high)


def main():
    geometry_self_check()
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) != 1:
        print("FAIL arguments expected one mod directory after --", flush=True)
        print("DESIGN CHECK: 1 FAIL, 0 WARN over 0 models", flush=True)
        os._exit(1)
    mod_root = Path(args[0])
    counts = {"FAIL": 0, "WARN": 0}

    def report(level, kind, model, *details):
        counts[level] += 1
        print(level, kind, model, *details, flush=True)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    collections = sorted(
        (collection for collection in bpy.data.collections
         if re.fullmatch(r".+\.(Folktails|IronTeeth)\.Model", collection.name)),
        key=lambda collection: collection.name,
    )
    models = 0
    for collection in collections:
        model = collection.name.removesuffix(".Model")
        if "ConstructionStage" in model or "Underground" in model:
            continue
        models += 1
        name, faction = model.rsplit(".", 1)
        blueprints = list((mod_root / "Buildings").glob(
            f"*/{name}/{name}.{faction}.blueprint.json"
        ))
        try:
            if len(blueprints) != 1:
                raise ValueError(f"expected one blueprint, found {len(blueprints)}")
            with blueprints[0].open(encoding="utf-8-sig") as handle:
                blueprint = json.load(handle)
            block = blueprint["BlockObjectSpec"]
            entrance = block.get("Entrance", {})
            has_entrance = entrance.get("HasEntrance", False)
            # The picnic table keeps its full benches; beavers step over the front one
            if has_entrance and name in ("PicnicTable", "DLPicnicTable"):
                has_entrance = False
            if has_entrance:
                ex = entrance["Coordinates"]["X"]
                access = blueprint.get("BuildingAccessibleSpec", {}).get("LocalAccess")
                end_y = max(.3, access["Y"] if access else .45)
                low, high = (ex + .25, 0, .25), (ex + .75, end_y, 1.0)  # beavers stand under 0.9; trim higher up is headroom, not a block
        except (OSError, ValueError, KeyError, TypeError) as error:
            report("FAIL", "blueprint", model, str(error).replace("\n", " "))
            continue

        # Floating parts: every mesh must rest on the ground or touch another part of the same model.
        # Boxes are world-space bounds, grown by 0.02.
        boxes = {}
        for obj in collection.all_objects:
            if obj.type == "MESH" and "#" not in obj.name and "Decal" not in obj.name:
                pts = [obj.matrix_world @ mathutils.Vector(c) for c in obj.bound_box]
                boxes[obj.name] = ([min(p[i] for p in pts) - .02 for i in range(3)],
                                   [max(p[i] for p in pts) + .02 for i in range(3)])
        # A part must reach the ground through a chain of touching parts: a beam held only by its ropes and seats
        # floats too (the Swing Set beam did, 2026-12-22).
        grounded = {n for n, (lo, hi) in boxes.items() if lo[2] <= .04}
        todo = list(grounded)
        while todo:
            lo, hi = boxes[todo.pop()]
            for o, (lo2, hi2) in boxes.items():
                if o not in grounded and all(lo[i] <= hi2[i] and lo2[i] <= hi[i] for i in range(3)):
                    grounded.add(o)
                    todo.append(o)
        for name_ in sorted(set(boxes) - grounded):
            report("WARN", "floating", model, name_)
        total_triangles, materials = 0, set()
        planes, fighting = {}, set()
        steps = []  # entrance lane floors: (nearest y, height)
        for obj in sorted(collection.all_objects, key=lambda obj: obj.name):
            if obj.type != "MESH":
                continue
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            try:
                vertices = []
                for vertex in mesh.vertices:
                    world = evaluated.matrix_world @ vertex.co
                    vertices.append((-world.x, -world.y, world.z))
                mesh.calc_loop_triangles()
                triangles = [tuple(vertices[i] for i in tri.vertices)
                             for tri in mesh.loop_triangles]
                total_triangles += len(triangles)
                materials.update(m.name for m in mesh.materials if m)
                leaves = any(
                    m and m.name.startswith(("Shrub", "Oak", "Pine", "Maple", "Mangrove"))
                    for m in obj.data.materials)
                if vertices:
                    lo = [min(v[i] for v in vertices) for i in range(3)]
                    hi = [max(v[i] for v in vertices) for i in range(3)]
                    if not any(tag in obj.name for tag in ("#", "Decal", "Water")):
                        size = block["Size"]
                        worst, coordinate = max(((-.2 - lo[0], lo[0]),
                            (hi[0] - size["X"] - .2, hi[0]),
                            (hi[1] - size["Y"] - .2, hi[1]),
                            (hi[2] - size["Z"] - .35, hi[2])))
                        if worst > 0:
                            report("WARN", "footprint", model, obj.name, round(coordinate, 2))
                    if not leaves and not any(tag in obj.name for tag in
                            ("#", "Decal", "Rope", "Wire", "Chain", "Cord", "String")):
                        extents = [hi[i] - lo[i] for i in range(3)]
                        if min(extents) < .015 and max(extents) > .3:
                            report("WARN", "thin", model, obj.name, min(extents))
                if not leaves and "#" not in obj.name and "Decal" not in obj.name:
                    for triangle in triangles:
                        a, b, c = map(mathutils.Vector, triangle)
                        normal = (b - a).cross(c - a)
                        if not normal.length:
                            continue
                        normal.normalize()
                        axis = max(range(3), key=lambda i: abs(normal[i]))
                        sign = 1 if normal[axis] > 0 else -1
                        if sum((normal[i] - (sign if i == axis else 0)) ** 2
                               for i in range(3)) > .001 ** 2:
                            continue
                        if axis == 2 and sign < 0:
                            continue  # undersides: the game camera looks down, they never show
                        offset = sum(v[axis] for v in triangle) / 3
                        bucket = round(offset / .002)
                        axes = [i for i in range(3) if i != axis]
                        bounds = [(min(v[i] for v in triangle), max(v[i] for v in triangle))
                                  for i in axes]
                        # round() ties can put planes exactly .002 apart two buckets apart.
                        for neighbour in range(bucket - 2, bucket + 3):
                            for other, depth, rect in planes.get((axis, sign, neighbour), ()):
                                pair = tuple(sorted((obj.name, other)))
                                if other == obj.name or pair in fighting or abs(offset - depth) > .002:
                                    continue
                                overlap = [max(0, min(bounds[i][1], rect[i][1])
                                               - max(bounds[i][0], rect[i][0])) for i in range(2)]
                                if overlap[0] * overlap[1] > .03:  # a visible patch; smaller hits were corners hidden in joints
                                    report("WARN", "z-fight", model, *pair, round(overlap[0] * overlap[1], 4))
                                    fighting.add(pair)
                        planes.setdefault((axis, sign, bucket), []).append((obj.name, offset, bounds))
                if has_entrance and "#" not in obj.name and "Decal" not in obj.name:
                    for t in triangles:  # up-facing faces over the entrance lane, low enough to be a floor
                        n = (mathutils.Vector(t[1]) - mathutils.Vector(t[0])).cross(
                            mathutils.Vector(t[2]) - mathutils.Vector(t[0]))
                        if (n.length and n.normalized().z > .9 and .03 < t[0][2] < .3
                                and min(v[0] for v in t) < low[0] + .5 and max(v[0] for v in t) > low[0]):
                            steps.append((min(v[1] for v in t), t[0][2]))
                if has_entrance:
                    if (any(inside(v, low, high) for v in vertices)
                            or any(triangle_box(t, low, high) for t in triangles)):
                        report("FAIL", "entrance", model, obj.name)
                    if any(v[1] < -.02 and .05 < v[2] < 1.1 for v in vertices):  # eaves above head height may overhang
                        report("FAIL", "pokes-out", model, obj.name)

                thin = any(tag in obj.name for tag in
                           ("Water", "Pour", "Decal", "Glow", "#")) or leaves  # leaf cards are open like the stock ones
                bm = bmesh.new()
                try:
                    bm.from_mesh(mesh)
                    for vertex, coordinate in zip(bm.verts, vertices):
                        vertex.co = coordinate
                    boundary = sum(
                        len(edge.link_faces) == 1
                        and all(v.co.z > .03 for v in edge.verts)
                        for edge in bm.edges
                    )
                    if boundary and not thin:
                        report("FAIL", "open-mesh", model, obj.name,
                               boundary, "edges")
                    closed = bool(bm.faces) and all(
                        len(edge.link_faces) == 2 for edge in bm.edges
                    )
                    if closed:
                        # Signed tetrahedron volumes, using transformed model coordinates.
                        volume = sum(
                            a[0] * (b[1] * c[2] - b[2] * c[1])
                            + a[1] * (b[2] * c[0] - b[0] * c[2])
                            + a[2] * (b[0] * c[1] - b[1] * c[0])
                            for a, b, c in triangles
                        ) / 6
                        if volume < 0:
                            report("WARN" if thin else "FAIL", "inside-out",
                                   model, obj.name)
                finally:
                    bm.free()

                if obj.name.startswith(("Rock", "Boulder")):
                    for material in mesh.materials:
                        if material and "Wood" in material.name:
                            report("WARN", "rock-material", model,
                                   obj.name, material.name)
            finally:
                evaluated.to_mesh_clear()
        if has_entrance and steps:
            # the first raised floor a beaver meets must start at the footprint edge, so the path joins with no gap
            y0, z0 = min(steps)
            if y0 > .1:
                report("WARN", "entrance-gap", model, f"floor z={z0:.2f} starts {y0:.2f} in from the edge")
        if total_triangles > 8000 or len(materials) > 8:
            report("WARN", "budget", model, total_triangles, len(materials))
        print("STATS", model, total_triangles, len(materials), flush=True)

    print(f"DESIGN CHECK: {counts['FAIL']} FAIL, {counts['WARN']} WARN "
          f"over {models} models", flush=True)
    if counts["FAIL"]:
        # Blender may swallow SystemExit; explicitly preserve the requested exit code.
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)


if __name__ == "__main__":
    main()
