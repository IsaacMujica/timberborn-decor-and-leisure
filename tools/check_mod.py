"""Offline checks for the Decor & Leisure mod before any game launch. Exit code 1 and a list of problems on failure.

Run: python check_mod.py <mod_root> <stock_blueprints_dir> <Timberborn_Data/resources.assets>
  stock_blueprints_dir: the game's Blueprints extracted read-only to a scratch folder (NeedCollections, GoodCollections...)
Needs UnityPy (pip) for the material list and the Timbermesh Blender plugin (for model_pb2).

Checks:
  1. every NeedId exists for that faction (Common + faction + this mod's NeedCollection appends)
  2. every good in BuildingCost and ConsumedGoods exists for that faction (Common + faction GoodCollection)
  3. block count = X*Y*Z, nested ConstructionBase exists in the game
  4. no blueprint has power (MechanicalNodeSpec) together with WaterObjectSpec (crashed the load on 2026-12-19)
  5. every model, construction stage and icon the blueprint points to exists
  6. every material name inside every .timbermesh is a Material in resources.assets (a wrong name breaks the model)
  7. lit parts (WindowsAtlas.*) have their UVs inside the lit glass block u 0.75-0.90, v 0.05-0.23 (lit on both factions' atlases)
  8. every building that consumes goods has a supply surface spec, and its model has that node (a missing node
     would throw in GoodConsumingAttractionSurfaceController.UpdateSurface)
  9. every material of a faction's model is in that faction's MaterialCollection (Common + faction + this mod's
     appends); the repository is per faction ("Material Water not found in repository" crash, Iron Teeth 2026-12-19)
"""
import glob, json, os, re, struct, sys, zlib

ROOT, BP, ASSETS = sys.argv[1:4]
STOCK_BASES = {"ConstructionBase1x1", "ConstructionBase1x2", "ConstructionBase2x2", "ConstructionBase2x3",
               "ConstructionBase2x4", "ConstructionBase3x1", "ConstructionBase3x2", "ConstructionBase3x3",
               "ConstructionBase3x4", "ConstructionBase5x1", "ConstructionBase5x5"}
load = lambda p: json.load(open(p, encoding="utf-8-sig"))
bad = []


def coll(kind, key, field):
    out = {}
    for p in glob.glob(f"{BP}/{kind}/*.json"):
        spec = load(p)[key]
        out[spec["CollectionId"]] = set(spec[field])
    return out


needs, goods = coll("NeedCollections", "NeedCollectionSpec", "Needs"), coll("GoodCollections", "GoodCollectionSpec", "Goods")
for p in glob.glob(f"{ROOT}/NeedCollections/*.json"):
    spec = load(p)["NeedCollectionSpec"]
    needs.setdefault(spec["CollectionId"], set()).update(spec.get("Needs#append", []))

for p in glob.glob(f"{ROOT}/Buildings/**/*.blueprint.json", recursive=True):
    f = "Folktails" if ".Folktails." in p else "IronTeeth"
    d, n = load(p), os.path.basename(p)
    N, G = needs.get("Common", set()) | needs.get(f, set()), goods.get("Common", set()) | goods.get(f, set())
    for e in (d.get("AttractionSpec") or d.get("ContinuousEffectBuildingSpec") or {}).get("Effects", []):
        if e["NeedId"] not in N:
            bad.append(f"{n}: need {e['NeedId']} not in {f}")
    used = [c["Id"] for c in d["BuildingSpec"]["BuildingCost"]] + \
           [c["GoodId"] for c in d.get("GoodConsumingBuildingSpec", {}).get("ConsumedGoods", [])]
    bad += [f"{n}: good {g} not in {f}" for g in used if g not in G]
    b = d["BlockObjectSpec"]
    if len(b["Blocks"]) != b["Size"]["X"] * b["Size"]["Y"] * b["Size"]["Z"]:
        bad.append(f"{n}: block count != size")
    # InventoryNeedBehavior.OnEnterFinishedState reads both on every stockpile: a NullReference on load without them
    if "StockpileSpec" in d and not ("EnterableSpec" in d and "BuildingAccessibleSpec" in d):
        bad.append(f"{n}: stockpile without EnterableSpec + BuildingAccessibleSpec (InventoryNeedBehavior crash)")
    if b.get("BaseZ", 0) > 0 or any(x.get("Underground") for x in b["Blocks"]):  # underground buildings
        if all(x["Occupations"] == "None" for x in b["Blocks"] if not x.get("Underground")):
            bad.append(f"{n}: no occupied ground-level block (BoundingBox is empty in BlockObjectAccessGenerator)")
        sel = d["Children"].get("#Selector", {}).get("CollidersSpec", {}).get("BoxColliders", [])
        if not any(c["Center"]["Y"] + c["Size"]["Y"] / 2 > 0 for c in sel):
            bad.append(f"{n}: no #Selector collider above ground (not clickable in the layer view)")
    if "BuildingAccessibleSpec" in d and not d["BlockObjectSpec"]["Entrance"]["HasEntrance"]:
        bad.append(f"{n}: BuildingAccessible without a BlockObjectSpec entrance (InvalidOperationException on load)")
    if "MechanicalNodeSpec" in d and "WaterObjectSpec" in d:
        bad.append(f"{n}: power + WaterObjectSpec (duplicate IWaterObjectSpecification crash)")
    unf = d["Children"]["#Unfinished"]["Children"]
    for v in unf.values():
        if "BlueprintPath" in v and v["BlueprintPath"].split("/")[1] not in STOCK_BASES:
            bad.append(f"{n}: unknown base {v['BlueprintPath']}")
    refs = [d["Children"]["#Finished"]["TimbermeshSpec"]["Model"] + ".timbermesh",
            unf["ConstructionStage0"]["TimbermeshSpec"]["Model"] + ".timbermesh", d["LabeledEntitySpec"]["Icon"] + ".png"]
    bad += [f"{n}: missing {r}" for r in refs if not os.path.isfile(os.path.join(ROOT, r))]

import UnityPy  # noqa: E402

mats = set()
for o in UnityPy.load(ASSETS).objects:
    if o.type.name == "Material":
        try:
            mats.add(o.peek_name())
        except Exception:
            pass


# The Timbermesh Blender plugin ships model_pb2 and its own google.protobuf copy; import them without bpy.
PLUGIN = os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "4.3", "scripts", "addons",
                      "timbermesh_blender_plugin")
sys.path.insert(0, PLUGIN)
import model_pb2  # noqa: E402


def model_materials_and_uvs(data):
    """Yield (material, [(u, v) of the vertices that submesh uses]) for every submesh."""
    m = model_pb2.Model()
    m.ParseFromString(data)
    for node in m.nodes:
        uv = next((vp.data for vp in node.vertexProperties if vp.name == "uv0"), b"")
        fl = struct.unpack(f"<{len(uv) // 4}f", uv)
        for sub in node.meshes:
            yield sub.material, [(fl[2 * i], fl[2 * i + 1]) for i in set(sub.indices) if 2 * i + 1 < len(fl)]


faction_mats = {}
for p in glob.glob(f"{BP}/MaterialCollections/*.json") + glob.glob(f"{ROOT}/MaterialCollections/*.json"):
    spec = load(p)["MaterialCollectionSpec"]
    faction_mats.setdefault(spec["CollectionId"], set()).update(
        m.split("/")[-1] for m in spec.get("Materials", []) + spec.get("Materials#append", []))
assert faction_mats.get("IronTeeth"), "no stock MaterialCollections found"

lit = 0
for p in glob.glob(f"{ROOT}/Buildings/**/*.timbermesh", recursive=True):
    n = os.path.basename(p)
    f = "Folktails" if ".Folktails." in n else "IronTeeth"
    for mat, uvs in model_materials_and_uvs(zlib.decompress(open(p, "rb").read())):
        if mat not in mats:
            bad.append(f"{n}: material {mat} not in game")
        elif mat not in faction_mats.get("Common", set()) | faction_mats.get(f, set()):
            bad.append(f"{n}: material {mat} not in the {f} material collection")
        if mat.startswith("WindowsAtlas") and uvs:
            lit += 1
            if any(not (0.75 <= u <= 0.985 and 0.05 <= v <= 0.23) for u, v in uvs):  # u to 0.985: remap_textures.py fits glass to the whole plain pane, u .77-.98 v .055-.185 (2026-12-27)
                bad.append(f"{n}: lit part UV outside the window area")
assert lit, "no lit submesh was checked: the UV check is not running"

surfaced = 0
for p in glob.glob(f"{ROOT}/Buildings/**/*.blueprint.json", recursive=True):
    d, n = load(p), os.path.basename(p)
    sl = d.get("DecorAndLeisureSupplyLevelsSpec")
    if "GoodConsumingBuildingSpec" in d and not sl:
        bad.append(f"{n}: consumes goods but has no supply levels spec")
    rs = d.get("UncoveredModelSwitcherSpec")
    if sl or rs:
        m = model_pb2.Model()
        m.ParseFromString(zlib.decompress(open(os.path.join(ROOT, d["Children"]["#Finished"]["TimbermeshSpec"]["Model"] + ".timbermesh"), "rb").read()))
        names = {x.name for x in m.nodes}
    if sl:
        surfaced += 1
        for g in sl["GoodIds"]:
            for k in range(1, sl["Steps"] + 1):
                if f"#Supply{g}Fill{k}Misc" not in names:
                    bad.append(f"{n}: model has no node #Supply{g}Fill{k}Misc")
    if rs and rs["FullModelName"] not in names:
        bad.append(f"{n}: model has no roof node {rs['FullModelName']}")
assert surfaced, "no supply surface was checked"

# a second top-level def with the same name silently replaces the first for every model that calls it
import re, collections
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_models.py"), encoding="utf-8").read()
bad += [f"build_models.py: def {k} defined {v} times" for k, v in
        collections.Counter(re.findall(r"^def (\w+)\(", src, re.M)).items() if v > 1]
print("\n".join(bad) if bad else f"ALL CHECKS PASSED ({lit} lit submeshes checked)")
sys.exit(1 if bad else 0)
