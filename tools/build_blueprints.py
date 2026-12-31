"""Write blueprints, collections, localization and manifest for the Decor & Leisure mod.

Run: python build_blueprints.py <mod_root>
Structure follows the official BerryJam template; spec field names match game 1.1.2.9 blueprints.
First batch reuses stock needs only (variety, no extra wellbeing).
"""
import json, os, re, sys

ROOT = sys.argv[1]
FACTIONS = ["Folktails", "IronTeeth"]


def blocks(n, occupations, below="GroundOrStackable", stackable="None"):
    b = {"MatterBelow": below, "Occupations": occupations, "Stackable": stackable,
         "OccupyAllBelow": False, "Underground": False}
    return [dict(b) for _ in range(n)]


SIZED_STORES = [(1, 1, 2), (1, 1, 3), (1, 2, 1), (1, 2, 2), (2, 2, 1), (3, 1, 1), (3, 1, 3), (3, 3, 1)]


def box(cx, cy, cz, sx, sy, sz):
    return {"Center": {"X": cx, "Y": cy, "Z": cz}, "Size": {"X": sx, "Y": sy, "Z": sz}}


NAVFREE = {"BlockObjectNavMeshSettingsSpec": {"NoAutoWalls": True, "GenerateFloorsOnStackable": False, "EdgeGroups": [],
                                             "UnblockedCoordinates": [], "BlockedEdges": []}}


LIGHT = {"NightTimeLightControllerSpec": {}, "CustomizableIlluminatorSpec": {}}  # stock Lantern set


def attach(aid, prefab, pos, rot_y=0.0, scale=1.0, rot_x=0.0):
    """One stock TemplateAttachmentsSpec entry (stock prefabs used by path, like stock buildings do).
    pos is Unity space: X = model x, Y = height, Z = model y."""
    return {"AttachmentId": aid, "Prefab": prefab, "Parent": "#Finished",
            "Position": {"X": pos[0], "Y": pos[1], "Z": pos[2]}, "Rotation": {"X": rot_x, "Y": rot_y, "Z": 0.0},
            "Scale": {"X": scale, "Y": scale, "Z": scale}, "CreateInstantly": True}


FACTION_TAG = {"Folktails": "Folktails", "IronTeeth": "Iron Teeth"}


def faction_text(desc, f):
    """Keep only faction f's parts of a shared description: "(Iron Teeth: x)" asides and "Folktails: ..." sentences."""
    mine = FACTION_TAG[f]
    other = [t for k, t in FACTION_TAG.items() if k != f][0]
    desc = re.sub(r"\s*\((%s): ([^)]*)\)" % re.escape(other), "", desc)
    desc = re.sub(r"\s*\((%s): ([^)]*)\)" % re.escape(mine), r", \2", desc)
    out = []
    for s in re.split(r"(?<=\.)\s+", desc.strip()):
        m = re.match(r"(Folktails|Iron Teeth): (.*)", s)
        if not m:
            out.append(s)
        elif m.group(1) == mine:
            out.append(m.group(2)[:1].upper() + m.group(2)[1:])
    return " ".join(out)


assert faction_text("A. Folktails: satisfies X. Iron Teeth: satisfies Y.", "IronTeeth") == "A. Satisfies Y."
assert faction_text("Oak (Iron Teeth: on steel). B.", "Folktails") == "Oak. B."
assert faction_text("Oak (Iron Teeth: on steel). B.", "IronTeeth") == "Oak, on steel. B."


def DAM(height, levee=False):
    """Stock Dam (0.65) or Levee (1.0) water specs."""
    d = {"BlockObjectNavMeshSettingsSpec": {"NoAutoWalls": False, "GenerateFloorsOnStackable": True, "EdgeGroups": [],
                                            "UnblockedCoordinates": [], "BlockedEdges": []},
         "WaterObstacleSpec": {"Coordinates": [{"X": 0, "Y": 0}]},
         "FinishableWaterObstacleSpec": {"Height": height}}
    if levee:
        d["SoilBarrierSpec"] = {"BlockAboveMoisture": True, "BlockFullMoisture": False, "BlockContamination": False}
    else:
        d["FinishableHorizontalWaterObstacleSpec"] = {"Obstacles": [{"X": 0, "Y": 0, "Z": 0}]}
    return d


def wind_specs(rotor, tower, rotor_axis):
    """Same component set as the stock Weathervane: rotor spins with the wind, tower turns to face it."""
    return {"WindRotationAnimatorSpec": {"WindRotators": [{"TransformName": rotor, "RotationAxis": rotor_axis,
                                                           "RotationSpeed": 350.0}],
                                         "Tower": {"TransformName": tower, "RotationAxis": {"X": 0.0, "Y": 1.0, "Z": 0.0},
                                                   "RotationSpeed": 150.0}},
            "WeathervaneSpec": {}, "BlockableBuildingWindAnimatorSpec": {},
            "WaterObjectSpec": {"WaterCoordinates": {"X": 0, "Y": 0, "Z": 0}}, "FloodableBuildingSpec": {},
            "BlockableFloodableObjectSpec": {}}


FREE_TOP = "Floor, Bottom, Corners, Path, Middle"
# Hours of supply a building stores on site (stock uses 20 to 100; the Decontamination Pod uses 100).
SUPPLY_HOURS = 100  # every occupation but "Top": wall panels share these tiles
# roof parts are one '#RoofMisc' node (build_models ROOF_SPLIT): hidden while the player views this building's floors
ROOF_SPLIT = {"Bathhouse", "MudSpa", "SaunaCabin", "BonfireHall", "MusicPavilion", "AromaLounge", "TonicBar", "Hospital", "BerryStall", "Lookout"}

BUILDINGS = {
    "PlanterBox": dict(size=(1, 1, 1), radius=1, need="Shrub", points=0.64, order=12, science=60,
                       cost=[("Log", 4), ("Plank", 2)], occupations="Bottom, Top, Path, Middle",
                       colliders=[box(0.5, 0.25, 0.5, 0.8, 0.5, 0.8)]),
    "Pergola": dict(size=(2, 2, 1), radius=1, need="Roof", points=0.2, order=36, science=100,
                    cost=[("Log", 6), ("Plank", 4)], occupations="Bottom, Top, Corners, Path, Middle",
                    colliders=[box(1.0, 0.95, 1.0, 2.0, 0.15, 2.0), box(1.0, 0.45, 1.0, 1.9, 0.9, 1.9)]),
    # plant pack (0.28.0): six more shrub options; cost about a stock Shrub (Log 12). Small plants cost no Dirt: Dirt needs
    # the DirtExcavator (science 2000), so only the big-tree tier asks for it
    "CloudPine": dict(size=(1, 1, 2), radius=1, need="Shrub", points=0.64, order=160, science=120,
                      cost=[("Log", 8), ("Plank", 4)], occupations="Bottom, Top, Path, Middle",
                      colliders=[box(0.5, 0.1, 0.5, 0.76, 0.2, 0.76), box(0.5, 1.0, 0.5, 0.7, 1.4, 0.7)]),
    "HedgeRow": dict(size=(1, 1, 1), radius=1, need="Shrub", points=0.64, order=161, science=80, layout="Line",
                     cost=[("Log", 6), ("Plank", 4)], occupations="Bottom, Top, Path, Middle",
                     colliders=[box(0.5, 0.35, 0.5, 1.0, 0.7, 0.66)]),
    "BoxwoodBalls": dict(size=(1, 1, 1), radius=1, need="Shrub", points=0.64, order=162, science=60,
                         cost=[("Log", 6), ("Plank", 4)], occupations="Bottom, Top, Path, Middle",
                         colliders=[box(0.5, 0.25, 0.5, 0.84, 0.5, 0.6)]),
    "SpiralTopiary": dict(size=(1, 1, 2), radius=1, need="Shrub", points=0.64, order=163, science=150,
                          cost=[("Log", 8), ("Plank", 4)], occupations="Bottom, Top, Path, Middle",
                          colliders=[box(0.5, 0.15, 0.5, 0.52, 0.3, 0.52), box(0.5, 1.0, 0.5, 0.5, 1.4, 0.5)]),
    "FlowerShrub": dict(size=(1, 1, 1), radius=1, need="Shrub", points=0.64, order=164, science=100,
                        cost=[("Log", 6), ("Plank", 4)], occupations="Bottom, Top, Path, Middle",
                        colliders=[box(0.5, 0.35, 0.5, 0.74, 0.7, 0.74)]),
    "ShrubDrift": dict(size=(2, 2, 1), radius=1, need="Shrub", points=0.64, order=165, science=150,
                       cost=[("Log", 20)], occupations="Bottom, Top, Path, Middle",
                       colliders=[box(1.0, 0.25, 1.0, 1.9, 0.5, 1.9)]),
    # great trees (0.29.0): the higher plant tier. Landmark trees with a wide Shrub reach; they cost Dirt, so they
    # come with the DirtExcavator tier. Checked against the base game 2026-12-20: radius 3 and Shrub 0.64 as
    # the stock BeaverStatue; Dirt 3-4 per tile as stock TerrainBlock; science 2000+ so they unlock with the DirtExcavator.
    "AncientOak": dict(size=(3, 3, 5), radius=3, need="Shrub", points=0.64, order=170, science=2200,
                       cost=[("Log", 60), ("Plank", 20), ("Dirt", 30)], occupations="Bottom, Top, Corners, Path, Middle",
                       colliders=[box(1.5, 1.0, 1.5, 0.9, 2.0, 0.9), box(1.5, 3.1, 1.5, 3.0, 1.4, 3.0)]),
    "Baobab": dict(size=(2, 2, 5), radius=3, need="Shrub", points=0.64, order=171, science=2000,
                   cost=[("Log", 50), ("Dirt", 16)], occupations="Bottom, Top, Corners, Path, Middle",
                   colliders=[box(1.0, 1.7, 1.0, 1.4, 3.4, 1.4), box(1.0, 3.8, 1.0, 2.0, 0.6, 2.0)]),
    "GreatBanyan": dict(size=(3, 3, 4), radius=3, need="Shrub", points=0.64, order=172, science=2400,
                        cost=[("Log", 60), ("Plank", 20), ("Dirt", 30)], occupations="Bottom, Top, Corners, Path, Middle",
                        colliders=[box(1.5, 1.3, 1.5, 0.7, 2.6, 0.7), box(1.5, 2.7, 1.5, 3.0, 0.8, 3.0)]),
    "GreatCedar": dict(size=(2, 2, 6), radius=3, need="Shrub", points=0.64, order=173, science=2400,
                       cost=[("Log", 55), ("Plank", 10), ("Dirt", 16)], occupations="Bottom, Top, Corners, Path, Middle",
                       colliders=[box(1.0, 2.7, 1.0, 0.5, 5.4, 0.5), box(1.0, 3.0, 1.0, 1.9, 4.4, 1.9)]),
    "WeepingWillow": dict(size=(3, 3, 4), radius=3, need="Shrub", points=0.64, order=174, science=2200,
                          cost=[("Log", 55), ("Plank", 15), ("Dirt", 30)], occupations="Bottom, Top, Corners, Path, Middle",
                          colliders=[box(1.5, 1.1, 1.5, 0.7, 2.2, 0.7), box(1.5, 2.6, 1.5, 2.8, 1.6, 2.8)]),
    "GiantRedwood": dict(size=(2, 2, 7), radius=3, need="Shrub", points=0.64, order=175, science=2800,
                         cost=[("Log", 60), ("Plank", 10), ("Dirt", 16)], occupations="Bottom, Top, Corners, Path, Middle",
                         colliders=[box(1.0, 3.2, 1.0, 1.2, 6.4, 1.2), box(1.0, 5.1, 1.0, 1.3, 3.0, 1.3)]),
    "Topiary": dict(size=(1, 1, 2), radius=1, need="Shrub", points=0.64, order=14, science=80,
                    cost=[("Log", 6), ("Plank", 2)], occupations="Bottom, Top, Path, Middle",
                    colliders=[box(0.5, 0.17, 0.5, 0.6, 0.34, 0.6), box(0.5, 1.1, 0.5, 0.45, 0.9, 0.45)]),
    "CarvedTotem": dict(size=(1, 1, 2), radius=3, need="BeaverStatue", points=0.64, order=52, science=400,
                        cost=[("Log", 30), ("Plank", 10)], occupations="Bottom, Top, Path, Middle",
                        colliders=[box(0.5, 0.07, 0.5, 0.7, 0.14, 0.7), box(0.5, 1.0, 0.5, 0.45, 1.8, 0.45)]),
    "StoryCircle": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 1), need="Campfire",
                        points=0.6, order=12, science=150, capacity=6, cost=[("Log", 20), ("Plank", 5)],
                        occupations="Bottom, Corners, Path, Middle", below="Ground",
                        entrance=(1, -1, 0), access=(1.5, 0.0, 0.7),
                        colliders=[box(1.5, 0.1, 1.5, 3.0, 0.2, 3.0)]),
    # ---- batch 3 ----
    "ScratchingPost": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(1, 1, 1), need="Scratcher",
                           points=0.6, order=72, science=100, capacity=1, cost=[("Log", 5), ("Plank", 5)],
                           occupations="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.12, 0.25),
                           slot=("Spot", "Scratching"), flippable=True,
                           colliders=[box(0.5, 0.6, 0.75, 0.4, 1.2, 0.4)]),
    "RooftopGarden": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1),
                          need="RooftopTerrace", points=0.6, order=22, science=200, capacity=4,
                          cost=[("Log", 12), ("Plank", 8)], occupations="Bottom, Corners, Path, Middle",
                          below="Stackable", entrance=(0, -1, 0), access=(0.5, 0.0, 0.4),
                          colliders=[box(1.0, 0.15, 1.0, 2.0, 0.3, 2.0)]),
    "GardenDeck": dict(folder="Paths", group="Paths", size=(2, 2, 1), radius=1, need="Shrub", points=0.64,
                       order=45, science=250, cost=[("Log", 8), ("Plank", 12)], occupations="Top, Corners",
                       stackable="BlockObject", finishable_on_site=True,
                       extra={"BlockObjectNavMeshSettingsSpec": {"NoAutoWalls": True, "GenerateFloorsOnStackable": True,
                                                                 "EdgeGroups": [], "UnblockedCoordinates": [],
                                                                 "BlockedEdges": []}},
                       colliders=[box(1.0, 0.94, 1.0, 2.0, 0.1, 2.0)]),
    "BerryStall": dict(kind="foodstall", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1),
                       order=14, science=300, capacity=3, cost=[("Log", 10), ("Plank", 10)],
                       occupations="Bottom, Corners, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                       slot=("Spot", "ForcedIdle"),
                       colliders=[box(1.0, 0.3, 1.5, 1.9, 0.6, 0.9), box(1.0, 1.4, 1.45, 2.1, 0.2, 1.2)]),
    "FlowerArch": dict(size=(1, 1, 2), radius=2, need="Shrub", points=0.64, order=16, science=120,
                       cost=[("Log", 4), ("Plank", 4)], occupations="Top, Corners", upper="Top, Corners",
                       extra={"BlockObjectNavMeshSettingsSpec": {"NoAutoWalls": True, "GenerateFloorsOnStackable": False,
                                                                 "EdgeGroups": [], "UnblockedCoordinates": [],
                                                                 "BlockedEdges": []}},
                       colliders=[box(0.08, 0.8, 0.5, 0.1, 1.6, 0.1), box(0.92, 0.8, 0.5, 0.1, 1.6, 0.1),
                                  box(0.5, 1.75, 0.5, 1.0, 0.2, 0.1)]),
    "MushroomRing": dict(size=(2, 2, 1), radius=2, need="Shrub", points=0.64, order=18, science=150,
                         cost=[("Log", 12)], occupations="Bottom, Corners, Path, Middle",
                         colliders=[box(1.0, 0.3, 1.0, 1.8, 0.6, 1.8)]),
    # ---- animated: wind-driven rotors, same component set as the stock Weathervane ----
    "WindChime": dict(size=(1, 1, 2), radius=3, need="Weathervane", need_by={"IronTeeth": "Bell"}, points=0.32,
                      order=48, science=300, cost=[("Log", 4), ("Plank", 6)], occupations="Bottom, Top, Path, Middle",
                      extra_by={f: (lambda ft: {"WindRotationAnimatorSpec": {"WindRotators": [{"TransformName": "#WindChimeRotorMisc",
                 "RotationAxis": {"X": 0.0, "Y": 0.0, "Z": 1.0} if ft else {"X": 0.0, "Y": 1.0, "Z": 0.0},
                 "RotationSpeed": 350.0}],
                 "Tower": {"TransformName": "#WindChimeTowerMisc", "RotationAxis": {"X": 0.0, "Y": 1.0, "Z": 0.0},
                           "RotationSpeed": 150.0}},
             "WeathervaneSpec": {}, "BlockableBuildingWindAnimatorSpec": {},
             "WaterObjectSpec": {"WaterCoordinates": {"X": 0, "Y": 0, "Z": 0}}, "FloodableBuildingSpec": {},
             "BlockableFloodableObjectSpec": {}})(f == "Folktails") for f in ("Folktails", "IronTeeth")},
                      colliders=[box(0.5, 0.06, 0.5, 0.55, 0.12, 0.55), box(0.5, 0.85, 0.5, 0.12, 1.5, 0.12)]),
    # ---- two floors: seats upstairs and downstairs, two beavers walk the stairs (patrolling slots) ----
    "Lookout": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2), need="RooftopTerrace",
                    points=0.6, order=24, science=400, capacity=7, cost=[("Log", 30), ("Plank", 20)],
                    occupations="Bottom, Corners, Path, Middle", upper="Bottom, Corners, Path, Middle",
                    entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                    extra={"PatrollingSlotInitializerSpec": {"PatrollingSlots": [
                        {"BaseMovementSpeed": 0.6, "MaxRandomDeviationOfMovementSpeed": 0.1, "SlotKeyword": "Walk",
                         "Animation": "Walking", "WaterSlot": False}]}},
                    colliders=[box(1.5, 1.0, 2.0, 3.0, 0.1, 2.0), box(2.65, 1.0, 0.5, 0.7, 0.1, 1.0),
                               box(1.3, 0.5, 0.65, 2.0, 1.0, 0.6)]),
    # ---- batch 4 ----
    "ClimbingVine": dict(size=(1, 1, 1), radius=1, need="Shrub", points=0.64, order=17, science=60,
                         cost=[("Log", 2), ("Plank", 3)], occupations="Bottom, Path, Middle",
                         colliders=[box(0.5, 0.5, 0.83, 0.8, 1.0, 0.2)]),
    "PathLamp": dict(size=(1, 1, 2), radius=1, need="Lantern", points=0.64, order=31, science=120,
                     cost=[("Log", 2), ("Plank", 4)], occupations="Top, Corners", upper="Top, Corners",
                     extra={**NAVFREE, "NightTimeLightControllerSpec": {}, "CustomizableIlluminatorSpec": {}},
                     colliders=[box(0.09, 0.85, 0.9, 0.12, 1.7, 0.12), box(0.3, 1.68, 0.9, 0.5, 0.08, 0.08)]),
    "BannerPole": dict(size=(1, 1, 2), radius=3, need="Weathervane", need_by={"IronTeeth": "Bell"}, points=0.32,
                       order=49, science=200, cost=[("Log", 3), ("Plank", 4)], occupations="Bottom, Top, Path, Middle",
                       extra_by={f: wind_specs("#BannerRotorMisc", "#BannerTowerMisc", {"X": 0.0, "Y": 1.0, "Z": 0.0})
                                 for f in ("Folktails", "IronTeeth")},
                       colliders=[box(0.5, 0.05, 0.5, 0.5, 0.1, 0.5), box(0.5, 0.9, 0.5, 0.14, 1.6, 0.14)]),
    "SwingSet": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1), need="Carousel",
                     need_by={"IronTeeth": "ExercisePlaza"}, points=0.6, order=26, science=250, capacity=3,
                     cost=[("Log", 12), ("Plank", 8)], occupations="Bottom, Corners, Path, Middle",
                     entrance=(0, -1, 0), access=(0.5, 0.0, 0.3), slot=("Spot", "Swinging"),
                     colliders=[box(1.0, 1.25, 1.0, 2.0, 0.12, 0.16), box(0.12, 0.62, 1.0, 0.14, 1.25, 0.8),
                                box(1.88, 0.62, 1.0, 0.14, 1.25, 0.8)]),
    "StreetPillar": dict(size=(1, 1, 2), radius=2, need="BeaverStatue", points=0.2, order=54, science=150,
                         cost=[("Log", 6), ("Plank", 6)], occupations="Top, Corners", upper="Top, Corners", extra=NAVFREE,
                         colliders=[box(0.11, 0.86, 0.89, 0.22, 1.72, 0.22)]),
    "BenchRow": dict(kind="rest", size=(2, 1, 1), order=40, science=100, capacity=4, cost=[("Log", 6), ("Plank", 6)],
                     occupations="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.33),
                     slot=("Bench", "Sitting"), colliders=[box(1.0, 0.18, 0.62, 1.9, 0.36, 0.45),
                                                           box(1.0, 0.55, 0.84, 1.9, 0.4, 0.1)]),
    "WindowPlanter": dict(size=(1, 1, 1), radius=1, need="Shrub", points=0.64, order=19, science=80,
                          cost=[("Log", 2), ("Plank", 2)], occupations="Bottom, Path, Middle", below="Stackable",
                          colliders=[box(0.5, 0.15, 0.5, 0.8, 0.3, 0.4)]),
    "Chimney": dict(size=(1, 1, 1), radius=1, need="Roof", points=0.2, order=38, science=60,
                    cost=[("Log", 2), ("Plank", 3)], occupations="Bottom, Path, Middle", below="Stackable",
                    colliders=[box(0.5, 0.5, 0.5, 0.45, 1.0, 0.45)]),
    "CarvedDam": dict(kind="none", folder="Landscaping", group="Landscaping", layout="Line", size=(1, 1, 1), order=12,
                      science=60, cost=[("Log", 22)], occupations="Bottom, Top, Corners, Path, Middle",
                      stackable="BlockObject",
                      extra={"BlockObjectNavMeshSettingsSpec": {"NoAutoWalls": False, "GenerateFloorsOnStackable": True,
                                                                "EdgeGroups": [], "UnblockedCoordinates": [], "BlockedEdges": []},
                             "WaterObstacleSpec": {"Coordinates": [{"X": 0, "Y": 0}]},
                             "FinishableWaterObstacleSpec": {"Height": 0.65},
                             "FinishableHorizontalWaterObstacleSpec": {"Obstacles": [{"X": 0, "Y": 0, "Z": 0}]}},
                      colliders=[box(0.5, 0.33, 0.5, 0.9, 0.65, 0.9)]),
    "DamWall": dict(kind="none", folder="Landscaping", group="Landscaping", layout="Rectangle", size=(1, 1, 1), order=22,
                    science=150, cost=[("Log", 14)], occupations="Bottom, Top, Corners, Path, Middle",
                    stackable="BlockObject",
                    extra={"BlockObjectNavMeshSettingsSpec": {"NoAutoWalls": False, "GenerateFloorsOnStackable": True,
                                                              "EdgeGroups": [], "UnblockedCoordinates": [], "BlockedEdges": []},
                           "WaterObstacleSpec": {"Coordinates": [{"X": 0, "Y": 0}]},
                           "FinishableWaterObstacleSpec": {"Height": 1.0},
                           "SoilBarrierSpec": {"BlockAboveMoisture": True, "BlockFullMoisture": False,
                                               "BlockContamination": False}},
                    colliders=[box(0.5, 0.51, 0.5, 0.9, 1.02, 0.9)]),
    # ---- batch 5: lanterns, lit arch, dams, benches ----
    "StoneLantern": dict(size=(1, 1, 1), radius=1, need="Lantern", points=0.64, order=32, science=80,
                         cost=[("Log", 2), ("Plank", 3)], occupations="Bottom, Path, Middle", extra=LIGHT,
                         colliders=[box(0.5, 0.45, 0.5, 0.35, 0.9, 0.35)]),
    "TwinLamp": dict(size=(1, 1, 2), radius=2, need="Lantern", points=0.64, order=33, science=160,
                     cost=[("Log", 3), ("Plank", 6)], occupations="Bottom, Top, Path, Middle", extra=LIGHT,
                     colliders=[box(0.5, 0.8, 0.5, 0.14, 1.6, 0.14), box(0.5, 1.4, 0.5, 0.8, 0.4, 0.2)]),
    "RoofLantern": dict(size=(1, 1, 1), radius=1, need="Lantern", points=0.64, order=34, science=100,
                        cost=[("Log", 1), ("Plank", 3)], occupations="Bottom, Path, Middle", below="Stackable",
                        extra=LIGHT, colliders=[box(0.5, 0.4, 0.5, 0.25, 0.8, 0.25)]),
    "StringLights": dict(size=(1, 1, 2), radius=1, need="Lantern", points=0.64, order=35, science=140,
                         cost=[("Log", 2), ("Plank", 4)], occupations="Top, Corners", upper="Top, Corners",
                         extra={**NAVFREE, **LIGHT},
                         colliders=[box(0.06, 0.78, 0.92, 0.1, 1.55, 0.1), box(0.94, 0.78, 0.92, 0.1, 1.55, 0.1)]),
    "LanternArch": dict(size=(1, 1, 2), radius=2, need="Lantern", points=0.64, order=17, science=200,
                        cost=[("Log", 4), ("Plank", 6)], occupations="Top, Corners", upper="Top, Corners",
                        extra={**NAVFREE, **LIGHT},
                        colliders=[box(0.07, 0.85, 0.5, 0.14, 1.7, 0.14), box(0.93, 0.85, 0.5, 0.14, 1.7, 0.14),
                                   box(0.5, 1.77, 0.5, 1.04, 0.14, 0.2)]),
    "DamPlanter": dict(kind="none", folder="Landscaping", group="Landscaping", layout="Line", size=(1, 1, 1), order=13,
                       science=80, cost=[("Log", 22)], occupations="Bottom, Top, Corners, Path, Middle",
                       stackable="BlockObject", extra=DAM(0.65), colliders=[box(0.5, 0.33, 0.5, 0.9, 0.65, 0.9)]),
    "StoneDam": dict(kind="none", folder="Landscaping", group="Landscaping", layout="Line", size=(1, 1, 1), order=14,
                     science=80, cost=[("Log", 20), ("Plank", 4)], occupations="Bottom, Top, Corners, Path, Middle",
                     stackable="BlockObject", extra=DAM(0.65), colliders=[box(0.5, 0.33, 0.5, 0.9, 0.65, 0.9)]),
    "LampWall": dict(kind="none", folder="Landscaping", group="Landscaping", layout="Rectangle", size=(1, 1, 1),
                     order=23, science=200, cost=[("Log", 14), ("Plank", 4)],
                     occupations="Bottom, Top, Corners, Path, Middle", stackable="BlockObject",
                     extra={**DAM(1.0, levee=True), **LIGHT}, colliders=[box(0.5, 0.51, 0.5, 0.9, 1.02, 0.9)]),
    "LogBench": dict(kind="rest", size=(1, 1, 1), order=41, science=40, capacity=2, cost=[("Log", 4)],
                     occupations="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.33),
                     slot=("Bench", "Sitting"), colliders=[box(0.5, 0.2, 0.55, 0.9, 0.4, 0.3)]),
    "PicnicTable": dict(kind="rest", size=(2, 2, 1), order=42, science=120, capacity=4, cost=[("Log", 6), ("Plank", 8)],
                        occupations="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.33),
                        slot=("Bench", "Sitting"), colliders=[box(1.0, 0.28, 1.0, 1.7, 0.56, 1.7)]),
    "PorchSwing": dict(kind="rest", size=(1, 1, 1), order=43, science=100, capacity=1, cost=[("Log", 3), ("Plank", 4)],
                       occupations="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.33),
                       slot=("Spot", "Swinging"),
                       colliders=[box(0.5, 0.6, 0.68, 1.0, 1.2, 0.2)]),
    "PlanterBench": dict(kind="rest", size=(2, 1, 1), order=44, science=120, capacity=2, cost=[("Log", 4), ("Plank", 6)],
                         occupations="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.33),
                         slot=("Bench", "Sitting"),
                         extra={"RangedEffectBuildingSpec": {"EffectRadius": 1}, "ContinuousEffectBuildingSpec": {
                             "Effects": [{"NeedId": "Shrub", "PointsPerHour": 0.64, "SatisfyToMaxValue": False}]}},
                         colliders=[box(1.0, 0.3, 0.6, 1.9, 0.6, 0.5)]),
    # ---- batch 6: leisure buildings that use resources (water, mud, logs, power, extract), 2+ per resource ----
    "Bathhouse": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2), roof=True, power=100,
                      consumes=[("Water", 0.3), ("Log", 0.1)],
                      needs_by={"Folktails": [("Sauna", 0.6), ("WetFur", 0.4)],
                                "IronTeeth": [("SwimmingPool", 0.6), ("WetFur", 0.4)]},
                      order=92, science=1200, capacity=8, cost=[("Log", 40), ("Plank", 40), ("Gear", 15)],
                      occupations="Bottom, Top, Corners, Path, Middle", upper="All",
                      entrance=(1, -1, 0), access=(1.5, 0.0, 0.3), slots=[("Seat", "Sitting"), ("Float", "Floating")],
                      extra={"TemplateAttachmentsSpec": {"Attachments": [
                          attach("SaunaSmoke", "Buildings/Wellbeing/Sauna/SaunaSmoke", (0.45, 0.7, 1.6), 270.0),  # from the stove
                          attach("TubSteam", "Buildings/Wellbeing/Sauna/SaunaSmoke", (0.75, 0.45, 0.5), 270.0),
                          attach("RoofSmoke", "Buildings/Food/Grill/GrillSmoke", (0.45, 2.05, 1.6))]},
                          "EnterableParticleControllerSpec": {"AttachmentIds": ["SaunaSmoke", "TubSteam", "RoofSmoke"]}},
                      colliders=[box(1.5, 0.97, 1.5, 3.0, 1.94, 3.0)]),
    "HotSpring": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 1),
                      consumes=[("Water", 0.3)],
                      needs_by={"Folktails": [("Lido", 0.6), ("WetFur", 0.4)],
                                "IronTeeth": [("SwimmingPool", 0.6), ("WetFur", 0.4)]},
                      order=93, science=500, capacity=8, cost=[("Log", 20), ("Plank", 20), ("Dirt", 10)],
                      occupations="Bottom, Corners, Path, Middle", entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                      slots=[("Seat", "Sitting"), ("Float", "Floating")],
                      colliders=[box(1.5, 0.15, 1.5, 3.0, 0.3, 3.0)]),
    "MudSpa": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1),
                   consumes=[("Dirt", 0.3), ("Water", 0.1)], need="MudPit", need_by={"IronTeeth": "MudBath"},
                   points=0.6, order=152, science=900, capacity=4, cost=[("Log", 20), ("Plank", 15), ("Gear", 5)],
                   occupations="Bottom, Corners, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                   slots=[("Float", "Floating")], colliders=[box(1.0, 0.25, 1.0, 2.0, 0.5, 2.0)],
                   # stock Mud Pit bubbles (stock: rotation X 90); they run while beavers are in the mud
                   extra={"TemplateAttachmentsSpec": {"Attachments": [
                       attach("Bubbles", "Buildings/Wellbeing/MudPit/MudPitBubbles", (1.0, 0.47, 1.05), 0.0, 0.6, 90.0)]},
                       "EnterableParticleControllerSpec": {"AttachmentIds": ["Bubbles"]}}),
    "MudRing": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 1),
                    consumes=[("Dirt", 0.4)], need="MudPit", need_by={"IronTeeth": "ExercisePlaza"}, points=0.6,
                    order=153, science=700, capacity=6, cost=[("Log", 30), ("Plank", 10)],
                    occupations="Bottom, Corners, Path, Middle", entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                    # fixed spots in the mud and a rinse post, no walking slots
                    slots=[("Seat", "Sitting"), ("Float", "Floating"), ("Rinse", "Showering")],
                    extra={"TemplateAttachmentsSpec": {"Attachments": [
                        attach("Bubbles", "Buildings/Wellbeing/MudPit/MudPitBubbles", (1.5, 0.2, 1.95), 0.0, 0.8, 90.0)]},
                        "EnterableParticleControllerSpec": {"AttachmentIds": ["Bubbles"]}},
                    colliders=[box(1.5, 0.1, 1.5, 3.0, 0.2, 3.0)]),
    "SaunaCabin": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1),
                       consumes=[("Log", 0.15)], need="Sauna", need_by={"IronTeeth": "Brazier"}, points=0.6,
                       order=91, science=250, capacity=4, cost=[("Log", 15), ("Plank", 10)],
                       occupations="Bottom, Top, Corners, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                       extra={"TemplateAttachmentsSpec": {"Attachments": [
                           attach("SaunaSmoke", "Buildings/Wellbeing/Sauna/SaunaSmoke", (1.0, 0.0, 1.0), 270.0),
                           attach("ChimneySmoke", "Buildings/Food/Grill/GrillSmoke", (1.5, 1.9, 1.05))]},
                           "EnterableParticleControllerSpec": {"AttachmentIds": ["SaunaSmoke", "ChimneySmoke"]}},
                       colliders=[box(1.0, 0.6, 1.1, 2.0, 1.2, 1.8)]),
    "BonfireHall": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2),
                        consumes=[("Log", 0.3)], need="Campfire", need_by={"IronTeeth": "Brazier"}, points=0.6,
                        order=13, science=400, capacity=8, cost=[("Log", 40), ("Plank", 20)],
                        occupations="Bottom, Corners, Path, Middle", upper="Corners",
                        entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                        extra={"TemplateAttachmentsSpec": {"Attachments": [
                            attach("Fire", "Buildings/Wellbeing/Campfire/CampfireFire", (1.5, 0.1, 1.5)),
                            attach("Smoke", "Buildings/Wellbeing/Sauna/SaunaSmoke", (1.5, 0.45, 1.5), 270.0)]},
                            # flames and smoke only while beavers are inside (visuals mod Bonfire.cs)
                            "DecorAndLeisureBonfireSpec": {},
                            "EnterableParticleControllerSpec": {"AttachmentIds": ["Smoke"]},
                            "FireSpec": {"AttachmentId": "Fire", "HasLight": True},
                            "IlluminatorLightObjectsSpec": {"AttachmentIds": ["Fire"]}},
                        colliders=[box(1.5, 1.6, 1.5, 3.2, 0.4, 3.2), box(1.5, 0.2, 1.5, 1.0, 0.4, 1.0)]),
    "FerrisWheel": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 2, 3), power=200,
                        need="Carousel", need_by={"IronTeeth": "WindTunnel"}, points=0.6, order=112, science=900,
                        capacity=8, cost=[("Plank", 40), ("Gear", 30), ("MetalBlock", 10)],
                        occupations="Bottom, Corners, Path, Middle", upper="Middle",
                        entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                        # the wheel is moved by Package Animation (MOTION below)
                        colliders=[box(1.5, 1.6, 1.0, 2.8, 2.8, 0.3), box(1.5, 0.1, 0.6, 2.0, 0.2, 1.0)]),
    "MusicPavilion": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2), power=100,
                          need="DanceHall", need_by={"IronTeeth": "DancePit"}, points=0.6, order=114,
                          consumes_by={"IronTeeth": [("Water", 0.2)]}, science=800,
                          capacity=6, cost=[("Plank", 30), ("Gear", 20), ("Log", 10)],
                          occupations="Bottom, Corners, Path, Middle", upper="Corners",
                          entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                          slots_by={"Folktails": [("Spot", "Dancing")], "IronTeeth": [("Spot", "Jumping")]},
                          colliders=[box(1.5, 0.08, 1.5, 3.0, 0.16, 3.0), box(1.5, 1.7, 1.5, 3.0, 0.5, 3.0)]),
    "AromaLounge": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1),
                        consumes=[("Extract", 0.1)], need="ContemplationSpot", need_by={"IronTeeth": "Massager"},
                        points=0.6, order=101, science=500, capacity=4, cost=[("Plank", 15), ("Log", 10)],
                        occupations="Bottom, Corners, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                        colliders=[box(1.0, 0.15, 1.0, 2.0, 0.3, 2.0), box(1.0, 1.25, 1.0, 2.0, 0.1, 2.0)]),
    "TonicBar": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(2, 2, 1),
                     consumes=[("Extract", 0.15)], need="Agora", need_by={"IronTeeth": "Motivatorium"}, points=0.6,
                     order=102, science=600, capacity=3, cost=[("Plank", 20), ("Log", 10), ("Gear", 5)],
                     occupations="Bottom, Corners, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                     colliders=[box(1.0, 0.45, 1.4, 1.8, 0.9, 0.4), box(1.0, 1.4, 1.2, 2.1, 0.1, 1.6)]),
    # ---- hospital: the next step after the stock Medical Bed (same spec set, six beds, faster healing) ----
    "Hospital": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2),
                     consumes_by={"Folktails": [("Antidote", 0.1)], "IronTeeth": [("Extract", 0.1)]},
                     needs=[("Injury", 0.03), ("BadwaterContamination", 0.034)],
                     order=51, science=600, capacity=6, cost=[("Log", 30), ("Plank", 30), ("Gear", 10)],
                     occupations="Bottom, Top, Corners, Path, Middle", upper="All",
                     entrance=(1, -1, 0), access=(1.5, 0.0, 0.3), slots=[("Spot", "Sleeping")],
                     extra={"EnterableIlluminatorSpec": {}, "StatusHidingEnterableSpec": {},
                            "EntererNeedSuspendingBuildingSpec": {"NeedSuspender": {
                                "SuspendableNeedIds": ["Sleep", "Shelter"]}}},
                     colliders=[box(1.5, 0.9, 1.6, 3.0, 1.8, 2.8)]),
    # open-air version of the Hospital: same healing, no walls or roof, so the patients can be watched
    "OpenWard": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2), roof=True, roof_occ=FREE_TOP,
                     consumes_by={"Folktails": [("Antidote", 0.1)], "IronTeeth": [("Extract", 0.1)]},
                     needs=[("Injury", 0.03), ("BadwaterContamination", 0.034)],
                     order=52, science=600, capacity=6, cost=[("Log", 30), ("Plank", 30), ("Gear", 10)],
                     occupations="Bottom, Corners, Path, Middle", upper="Corners",
                     entrance=(1, -1, 0), access=(1.5, 0.0, 0.3), slots=[("Spot", "Sleeping")],
                     extra={"EnterableIlluminatorSpec": {}, "StatusHidingEnterableSpec": {},
                            "EntererNeedSuspendingBuildingSpec": {"NeedSuspender": {
                                "SuspendableNeedIds": ["Sleep", "Shelter"]}}},
                     colliders=[box(1.5, 0.9, 1.6, 3.0, 1.8, 2.8)]),
    # ---- roof kit: decoration that only goes on a stackable top (Gym, Open-Air Ward, Bathhouse, stock Barrack) ----
    "RoofGable": dict(kind="none", folder="Roofs", size=(3, 3, 1), below="Stackable", order=60, science=60,
                         cost=[("Log", 4), ("Plank", 10)], occupations="Bottom, Top, Corners, Middle",
                         colliders=[box(1.5, 0.45, 1.5, 3.0, 0.9, 3.0)]),
    "RoofHip": dict(kind="none", folder="Roofs", size=(3, 3, 1), below="Stackable", order=61, science=60,
                       cost=[("Log", 4), ("Plank", 10)], occupations="Bottom, Top, Corners, Middle",
                       colliders=[box(1.5, 0.45, 1.5, 3.0, 0.9, 3.0)]),
    "RoofTent": dict(kind="none", folder="Roofs", size=(3, 3, 1), below="Stackable", order=62, science=60,
                        cost=[("Log", 4), ("Plank", 10)], occupations="Bottom, Top, Corners, Middle",
                        colliders=[box(1.5, 0.45, 1.5, 3.0, 0.9, 3.0)]),
    "RoofSawtooth": dict(kind="none", folder="Roofs", size=(3, 3, 1), below="Stackable", order=63, science=60,
                            cost=[("Log", 4), ("Plank", 10)], occupations="Bottom, Top, Corners, Middle",
                            colliders=[box(1.5, 0.45, 1.5, 3.0, 0.9, 3.0)]),
    "RoofGarden": dict(kind="none", folder="Roofs", size=(3, 3, 1), below="Stackable", order=64, science=60,
                          cost=[("Log", 4), ("Plank", 10)], occupations="Bottom, Top, Corners, Middle",
                          colliders=[box(1.5, 0.45, 1.5, 3.0, 0.9, 3.0)]),
    # ---- wall kit: 1x1x2 panels that only occupy "Top", so they fit inside Gym / Open-Air Ward tiles or on open ground ----
    "WallPlank": dict(kind="none", folder="Walls", size=(1, 1, 2), layout="Line", order=70, science=40,
                         cost=[("Log", 1), ("Plank", 3)], occupations="Top", upper="Top", flippable=True,
                         colliders=[box(0.5, 0.99, 0.06, 1.0, 1.98, 0.12)]),
    "WallWindow": dict(kind="none", folder="Walls", size=(1, 1, 2), layout="Line", order=71, science=40,
                          cost=[("Log", 1), ("Plank", 3)], occupations="Top", upper="Top", flippable=True,
                          colliders=[box(0.5, 0.99, 0.06, 1.0, 1.98, 0.12)]),
    "WallDoor": dict(kind="none", folder="Walls", size=(1, 1, 2), layout="Line", order=72, science=40,
                        cost=[("Log", 1), ("Plank", 3)], occupations="Top", upper="Top", flippable=True,
                        colliders=[box(0.5, 0.99, 0.06, 1.0, 1.98, 0.12)]),
    "WallArch": dict(kind="none", folder="Walls", size=(1, 1, 2), layout="Line", order=73, science=40,
                        cost=[("Log", 1), ("Plank", 3)], occupations="Top", upper="Top", flippable=True,
                        colliders=[box(0.5, 0.99, 0.06, 1.0, 1.98, 0.12)]),
    "WallBanner": dict(kind="none", folder="Walls", size=(1, 1, 2), layout="Line", order=74, science=40,
                          cost=[("Log", 1), ("Plank", 3)], occupations="Top", upper="Top", flippable=True, extra={"DecalSupplierSpec": {"Category": "Banners"}, "DecalSupplierBuildingIconSpec": {"IconRendererName": "#WallBanner"}, "FlippableDecalSpec": {"DecalName": "#WallBanner"}},
                          colliders=[box(0.5, 0.99, 0.06, 1.0, 1.98, 0.12)]),
    "WallTrellis": dict(kind="none", folder="Walls", size=(1, 1, 2), layout="Line", order=75, science=40,
                           cost=[("Log", 1), ("Plank", 3)], occupations="Top", upper="Top", flippable=True,
                           colliders=[box(0.5, 0.99, 0.06, 1.0, 1.98, 0.12)]),
    # ---- gym: teeth grindstones, scratching posts, a tail-painting chair (stock Detailer specs) and a jogging lane ----
    # Every visit applies all effects (AttractionSpec), like one trip to the Grindstone, Scratcher and Detailer.
    # No SatisfyToMaxValue here: AttractionNeedBehavior.Decide releases a beaver at once when a max-value need is
    # already full, and the need picker does not check that, so beavers with good teeth looped on the Gym (0.31.3 fix).
    # Small storages that fit beside or on top of buildings (MatterBelow GroundOrStackable, like stock storage).
    "SupplyTank": dict(kind="storage", folder="Storage", group="Storage", size=(2, 2, 1), order=75, science=80,
                       cost=[("Plank", 20), ("Gear", 5)], sound="Tank", occupations="Bottom, Top, Corners, Path, Middle",
                       entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                       storage={"StockpileSpec": {"MaxCapacity": 120, "WhitelistedGoodType": "Liquid"},
                                "StockpilePlaneVisualizerSpec": {"StockpilePlaneVisualizations": [{
                                    "CenterOffset": {"X": 0.0, "Y": 0.0, "Z": 0.0}, "MovementRange": {"X": 0.12, "Y": 0.8},
                                    "GoodVisualizationId": "Liquid", "GoodVisualizationVariant": "2x2"}]},
                                "StockpileIlluminatorSpec": {}},
                       colliders=[box(1.0, 0.45, 1.0, 2.0, 0.9, 2.0)]),
    "SupplyShed": dict(kind="storage", folder="Storage", group="Storage", size=(2, 2, 1), order=76, science=60,
                       cost=[("Log", 10), ("Plank", 10)], sound="Pile", occupations="Bottom, Top, Corners, Path, Middle",
                       entrance=(0, -1, 0), access=(0.5, 0.0, 0.3), finishable_on_site=True,
                       storage={"StockpileSpec": {"MaxCapacity": 80, "WhitelistedGoodType": "Pileable"},
                                "StockpileGoodPileVisualizerSpec": {"CenterOffset": {"X": 0.5, "Y": 0.5, "Z": 0.05},
                                    "GoodPileVisualizations": ["Log", "Plank", "TreatedPlank", "ScrapMetal", "MetalBlock"]},
                                "StockpilePlaneVisualizerSpec": {"StockpilePlaneVisualizations": [{
                                    "CenterOffset": {"X": 0.0, "Y": 0.0, "Z": 0.0}, "MovementRange": {"X": 0.05, "Y": 0.6},
                                    "GoodVisualizationId": "Dirt", "GoodVisualizationVariant": "2x2"}]}},
                       colliders=[box(1.0, 0.03, 1.0, 2.0, 0.06, 2.0), box(1.0, 0.3, 1.94, 2.0, 0.6, 0.1)]),
    # Ground blocks leave "Floor" free (like the stock Sauna), so an underground storage can sit under any of them.
    # 1x1 underground storages: one underground block (like the stock UndergroundPile's lower layer) and nothing at ground
    # level, so a building can stand on top; with the Attached Supply mod they feed the building above.
    # Haulers reach them from the tile in front (entrance at ground level). One per good type, because a
    # stockpile takes a single type. Only the liquid cistern is kept: underground storage is for water.
    **{n: dict(kind="storage", underground=True, folder="Storage", group="Storage", size=(1, 1, 2), order=o, science=150,
               cost=c, sound=snd, occupations="None", entrance=(0, -1, 1), access=(0.5, 1.0, 0.3),
               storage={"StockpileSpec": {"MaxCapacity": 100, "WhitelistedGoodType": t}, "StockpileIlluminatorSpec": {}},
               colliders=[box(0.5, -0.475, 0.5, 1.0, 1.05, 1.0)])
       for n, t, o, snd, c in (("UndergroundCistern", "Liquid", 78, "Tank", [("Plank", 8), ("Gear", 3)]),
                               ("UndergroundValve", "Liquid", 79, "Tank", [("Plank", 6), ("Gear", 4)]),
                               ("UndergroundLarder", "Box", 87, "Pile", [("Plank", 10), ("Gear", 2)]),
                               ("UndergroundBin", "Pileable", 88, "Pile", [("Plank", 10), ("Log", 4)]))},
    # Rooftop water tank: sits on a roof (MatterBelow Stackable, like the Chimney) and, with Attached Storage, adds its
    # 100 to the building below; no entrance, haulers fill it through that building.
    "RoofCistern": dict(kind="storage", folder="Storage", group="Storage", size=(1, 1, 1), order=80, science=150,
                        cost=[("Plank", 8), ("Gear", 2)], sound="Tank", occupations="Bottom, Path, Middle",
                        below="Stackable", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                        storage={"StockpileSpec": {"MaxCapacity": 100, "WhitelistedGoodType": "Liquid"},
                                 "StockpileIlluminatorSpec": {}},
                        colliders=[box(0.5, 0.45, 0.5, 0.8, 0.9, 0.8)]),
    # Side water tank: a tall cylinder that stands against a building wall, like a pet water bottle hung on a cage
    # The flat back with its brackets is the north edge (local Y=1): rotate it
    # to face the building. With Attached Storage it feeds the building it touches; no entrance.
    "SideCistern": dict(kind="storage", folder="Storage", group="Storage", size=(1, 1, 2), order=81, science=150,
                        cost=[("Plank", 10), ("Gear", 2)], sound="Tank", occupations="Bottom, Path, Middle",
                        upper="Bottom, Path, Middle", entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                        storage={"StockpileSpec": {"MaxCapacity": 150, "WhitelistedGoodType": "Liquid"},
                                 "StockpileIlluminatorSpec": {}},
                        colliders=[box(0.5, 0.9, 0.6, 0.8, 1.8, 0.8)]),
    # Attached storage for pileable goods (boxes, pallets, free to mix ideas). Like the cisterns they
    # have no entrance: with Attached Storage each one feeds the building it touches, and haulers fill it through that
    # building. Flat-backed ones (LeanToRack) turn their back, the north edge (local Y=1), toward the building.
    # Every good type of the game (Liquid, Pileable, Box) gets a side, a roof and an underground version. Box goods (food, gears) go in crates and sacks; pileable ones (logs, planks) on racks.
    **{n: dict(kind="storage", folder="Storage", group="Storage", size=sz, order=o, science=sc, cost=c, sound="Pile",
               occupations="Bottom, Path, Middle", upper="Bottom, Path, Middle", below=bl, entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
               storage={"StockpileSpec": {"MaxCapacity": cap, "WhitelistedGoodType": t},
                        "StockpileIlluminatorSpec": {}}, colliders=col)
       for n, t, sz, o, sc, c, bl, cap, col in (
           ("CrateStack", "Box", (1, 1, 1), 82, 80, [("Plank", 8)], "GroundOrStackable", 60, [box(0.5, 0.42, 0.5, 0.9, 0.84, 0.9)]),
           ("PalletLoad", "Box", (1, 1, 1), 83, 80, [("Plank", 6), ("Log", 2)], "GroundOrStackable", 50, [box(0.5, 0.3, 0.5, 0.9, 0.6, 0.9)]),
           ("RoofCrate", "Box", (1, 1, 1), 85, 120, [("Plank", 8), ("Gear", 1)], "Stackable", 40, [box(0.5, 0.35, 0.5, 0.8, 0.7, 0.8)]),
           ("LeanToRack", "Pileable", (1, 1, 2), 84, 150, [("Plank", 12), ("Log", 4)], "GroundOrStackable", 100, [box(0.5, 0.9, 0.55, 1.0, 1.8, 0.9)]),
           ("RoofLogRack", "Pileable", (1, 1, 1), 86, 120, [("Plank", 6), ("Log", 4)], "Stackable", 40, [box(0.5, 0.3, 0.5, 0.9, 0.6, 0.9)]))},
    # Sized storage modules: every size from 1 to 3 with one dimension equal to 1. Sizes that
    # differ only by rotation (2x1 vs 1x2, 1x3 vs 3x1) are one building, turned with the rotate key; footprints are
    # laid out as 1x2 and 3x1 because the game has construction bases for those and not for 2x1 or 1x3.
    **{f"{k}Store{x}x{y}x{z}": dict(kind="storage", folder="Storage", group="Storage", size=(x, y, z),
                                   order=100 + 10 * i + j, science=60 * max(x, y, z),
                                   cost=[("Plank", 3 * x * y * z), (extra, max(1, x * y * z // 3))], sound=snd,
                                   occupations="Bottom, Path, Middle", upper="Bottom, Path, Middle",
                                   entrance=(0, -1, 0), access=(0.5, 0.0, 0.3),
                                   storage={"StockpileSpec": {"MaxCapacity": 30 * x * y * z, "WhitelistedGoodType": t},
                                            "StockpileIlluminatorSpec": {}},
                                   colliders=[box(x / 2, z * 0.45, y / 2, x * 0.9, z * 0.9, y * 0.9)])
       for i, (k, t, extra, snd) in enumerate((("Tank", "Liquid", "Gear", "Tank"), ("Crate", "Box", "Gear", "Pile"),
                                              ("Rack", "Pileable", "Log", "Pile")))
       for j, (x, y, z) in enumerate(SIZED_STORES)},
    "Gym": dict(kind="attraction", folder="Wellbeing", group="Wellbeing", size=(3, 3, 2), roof=True, roof_occ=FREE_TOP, consumes=[("Extract", 0.2)],
                needs_by={"Folktails": [("ChippedTeeth", 0.5), ("Scratcher", 0.6), ("Detailer", 0.6)],
                          "IronTeeth": [("ChippedTeeth", 0.5), ("Scratcher", 0.6), ("Detailer", 0.6),
                                        ("ExercisePlaza", 0.6)]},
                order=135, science=1000, capacity=10, cost=[("Log", 20), ("Plank", 40), ("Gear", 15)],
                occupations="Bottom, Corners, Path, Middle", upper="Corners",
                entrance=(1, -1, 0), access=(1.5, 0.0, 0.3),
                slots_by={"Folktails": [("Sharpen", "Working"), ("Scratch", "Scratching"), ("Detail", "Detailing"),
                                        ("Seat", "Sitting")],
                          "IronTeeth": [("Sharpen", "Working"), ("Scratch", "Scratching"), ("Detail", "Detailing"),
                                        ("Exercise", "Exercising")]},
                extra={"DecalSupplierSpec": {"Category": "Tails"},
                       "DecalSupplierBuildingIconSpec": {"IconRendererName": "#GymDecalIcon"},
                       "EnterableTailDecalApplierSpec": {},
                       "PatrollingSlotInitializerSpec": {"PatrollingSlots": [
                           {"BaseMovementSpeed": 1.0, "MaxRandomDeviationOfMovementSpeed": 0.1, "SlotKeyword": "Jog",
                            "Animation": "Walking", "WaterSlot": False}]}},
                colliders=[box(1.5, 0.05, 1.5, 3.0, 0.1, 3.0), box(1.5, 1.7, 1.5, 3.2, 0.3, 3.2)]),
}
# Balance pass 2026-12-20: costs reviewed against the base game's own rates. Keys override BUILDINGS entries: "all" for both
# factions, then the faction. "cap" sets the StockpileSpec MaxCapacity (rule: 30 per tile per level).
# The storage buildings moved to the Attached Storage mod (2026-12-20), with the same template IDs. Their
# definitions stay here as the source for that mod, but Decor and Leisure no longer builds or ships them.
MOVED_TO_ATTACHED_STORAGE = {n: d for n, d in BUILDINGS.items() if d.get("kind") == "storage"}
BUILDINGS = {n: d for n, d in BUILDINGS.items() if n not in MOVED_TO_ATTACHED_STORAGE}


def _store_sci(cap):  # science by capacity, not length
    return 100 if cap <= 60 else 120 if cap <= 90 else 150 if cap <= 120 else 250


BALANCE = {
    # wellbeing: costs and supplies matched to the stock building with the same need
    "SwingSet": {"Folktails": dict(cost=[("Log", 10), ("Plank", 15), ("Gear", 10)], science=600),
                 "IronTeeth": dict(cost=[("Log", 10), ("Plank", 10), ("ScrapMetal", 4)], science=400)},
    "MusicPavilion": {"Folktails": dict(cost=[("Plank", 20), ("Gear", 15), ("TreatedPlank", 15), ("MetalBlock", 5)], science=1200),
                      "IronTeeth": dict(cost=[("Plank", 30), ("Gear", 20), ("MetalPart", 6)], science=1200)},
    "Gym": {"all": dict(consumes=[("Extract", 0.6)], cost=[("Log", 20), ("Plank", 40), ("Gear", 15), ("MetalBlock", 10), ("TreatedPlank", 10)])},
    "Hospital": {"IronTeeth": dict(consumes_by={"Folktails": [("Antidote", 0.1)], "IronTeeth": [("Extract", 0.3)]},
                                   cost=[("Log", 30), ("Plank", 30), ("Gear", 10), ("MetalBlock", 5)])},
    "MudSpa": {"Folktails": dict(cost=[("Log", 20), ("Plank", 15), ("Gear", 5), ("TreatedPlank", 10)]),
               "IronTeeth": dict(cost=[("Log", 15), ("TreatedPlank", 15), ("Gear", 5)], science=1200)},
    "MudRing": {"Folktails": dict(cost=[("Log", 20), ("Plank", 10), ("Dirt", 20), ("TreatedPlank", 20)], science=1200),
                "IronTeeth": dict(cost=[("Log", 20), ("Plank", 10), ("Dirt", 20)])},
    "BonfireHall": {"all": dict(consumes=[("Log", 0.1)], science=200, capacity=12, need_by={"IronTeeth": "Campfire"})},
    "SaunaCabin": {"all": dict(need_by={"IronTeeth": "Massager"})},
    "BerryStall": {"all": dict(capacity=6, science=150)},
    "Bathhouse": {"all": dict(capacity=12, science=500),
                  "IronTeeth": dict(cost=[("Log", 40), ("TreatedPlank", 30), ("Gear", 15)])},
    "Lookout": {"all": dict(capacity=12, science=150)},
    "RooftopGarden": {"all": dict(capacity=6, science=60, cost=[("Log", 10), ("Plank", 6)])},
    "AromaLounge": {"Folktails": dict(science=200, consumes=[("Extract", 0.05)])},
    "FerrisWheel": {"all": dict(capacity=8)},
    # decoration: radius-1 plants cost at least a stock Shrub (Log 12); radius 2 needs a second-tier good
    "PlanterBox": {"all": dict(cost=[("Log", 6), ("Plank", 4)])},
    "WindowPlanter": {"all": dict(cost=[("Log", 4), ("Plank", 4)])},
    "ClimbingVine": {"all": dict(cost=[("Log", 4), ("Plank", 4)])},
    "Topiary": {"all": dict(cost=[("Log", 10)])},
    "FlowerArch": {"all": dict(cost=[("Log", 6), ("Plank", 10)], science=200)},
    "MushroomRing": {"all": dict(science=200, cost=[("Log", 14)])},
    "StreetPillar": {"all": dict(cost=[("Log", 20), ("Plank", 10)], science=300)},
    "CarvedTotem": {"IronTeeth": dict(cost=[("Log", 20), ("MetalBlock", 10)])},
    "BannerPole": {"IronTeeth": dict(cost=[("Plank", 8), ("MetalBlock", 2)], science=400)},
    "WindChime": {"Folktails": dict(cost=[("Log", 3), ("Plank", 4), ("MetalBlock", 1)]),
                  "IronTeeth": dict(cost=[("Plank", 8), ("MetalBlock", 2)], science=400)},
    "LanternArch": {"Folktails": dict(cost=[("Log", 4), ("Plank", 4), ("Gear", 1)], science=250),
                    "IronTeeth": dict(cost=[("Log", 4), ("Plank", 4), ("ScrapMetal", 2)], science=250)},
    "TwinLamp": {"Folktails": dict(cost=[("Log", 2), ("Plank", 4), ("Gear", 1)], science=250),
                 "IronTeeth": dict(cost=[("Log", 2), ("Plank", 4), ("ScrapMetal", 2)], science=250)},
    "StoneLantern": {"IronTeeth": dict(cost=[("Plank", 3), ("ScrapMetal", 2)])},
    "StoneDam": {"Folktails": dict(cost=[("Log", 10), ("Dirt", 12)]),
                 "IronTeeth": dict(cost=[("Log", 8), ("Dirt", 8), ("MetalBlock", 2)])},
    # storage: 30 per tile per level; liquid tanks 3 Plank + 2 Gear per 30; crates take Log, not Gear
    "RoofCistern": {"all": dict(cap=30, cost=[("Plank", 3), ("Gear", 2)], science=100)},
    "SideCistern": {"all": dict(cap=60, cost=[("Plank", 6), ("Gear", 4)], science=100)},
    "UndergroundCistern": {"all": dict(cap=60, cost=[("Plank", 10), ("Gear", 7)])},
    "UndergroundValve": {"all": dict(cap=60, cost=[("Plank", 6), ("Gear", 5), ("ScrapMetal", 2)])},
    "UndergroundBin": {"all": dict(cap=60, cost=[("Log", 2), ("Plank", 4), ("Gear", 2)], science=400)},
    "UndergroundLarder": {"all": dict(cap=60, science=400)},
    "CrateStack": {"all": dict(cap=30, cost=[("Plank", 4)])},
    "PalletLoad": {"all": dict(cap=30, cost=[("Plank", 3), ("Log", 1)])},
    **{f"{k}Store{x}x{y}x{z}": {"all": dict(science=_store_sci(30 * x * y * z), cost=(
        [("Plank", 3 * x * y * z), ("Log", max(1, x * y * z // 3))] if k != "Tank" else
        [("Plank", 3 * x * y * z), ("Gear", 2 * x * y * z)]))}
       for k in ("Tank", "Crate", "Rack") for x, y, z in SIZED_STORES},
    # 270-capacity Iron Teeth tanks are riveted steel: worked MetalBlock like the stock LargeTank. Folktails tanks are
    # coopered wood with hoops (ScrapMetal from the metal-share rule); Folktails get MetalBlock late.
    **{f"TankStore{x}x{y}x{z}": {"all": dict(science=_store_sci(270), cost=[("Plank", 27), ("Gear", 18)]),
                                 "IronTeeth": dict(cost=[("Plank", 27), ("Gear", 18), ("MetalBlock", 4)])}
       for x, y, z in SIZED_STORES if x * y * z >= 9},
    # Roof toppers give the Roof need like every stock roof (Roof1x1-3x2: Roof 0.2, radius 1, Roof3x2 science 150).
    **{n: {"all": dict(kind="aura", radius=1, need="Roof", points=0.2, science=150)}
       for n in ("RoofGable", "RoofHip", "RoofTent", "RoofSawtooth", "RoofGarden")},
    # design calls checked against the base game (2026-12-20)
    "OpenWard": {"all": dict(cost=[("Log", 20), ("Plank", 15)], capacity=4, science=300, needs=[("Injury", 0.03)],
                             consumes_by={}, consumes=None)},  # open-air field ward: cheaper tier, Injury only
    "DamWall": {"all": dict(cost=[("Log", 12)], science=120)},  # same job as the stock Levee, same price
    "TonicBar": {"Folktails": dict(cost=[("Log", 30), ("Plank", 40), ("Gear", 10)], science=800, consumes=[("Extract", 0.2), ("Water", 1.0)],
                                   needs=[("Agora", 0.6), ("Thirst", 0.33)]),
                 "IronTeeth": dict(cost=[("Plank", 20), ("Gear", 25), ("TreatedPlank", 10)], science=1200,
                                   consumes=[("Water", 1.0)], power=50,  # stock Motivatorium is powered; water is what it pours
                                   needs=[("Motivatorium", 0.6), ("Thirst", 0.33)])},
}


# Metal share of each storage model's triangles (Folktails, Iron Teeth), measured 2026-12-20 from the timbermesh files.
# A storage that uses metal in its design must cost metal goods. Rule: under 15% is trim and costs nothing; 15-49% adds ScrapMetal = cap/60 (min 1);
# 50%+ swaps ceil(cap/30) Plank for ScrapMetal. Re-measure when a storage model changes.
METAL_SHARE = {
    "CrateStack": (0, 61),
    "CrateStore1x1x2": (0, 82),
    "CrateStore1x1x3": (0, 83),
    "CrateStore1x2x1": (0, 74),
    "CrateStore1x2x2": (0, 84),
    "CrateStore2x2x1": (0, 75),
    "CrateStore3x1x1": (0, 78),
    "CrateStore3x1x3": (0, 85),
    "CrateStore3x3x1": (0, 77),
    "LeanToRack": (4, 23),
    "PalletLoad": (0, 19),
    "RackStore1x1x2": (0, 33),
    "RackStore1x1x3": (0, 26),
    "RackStore1x2x1": (0, 50),
    "RackStore1x2x2": (0, 33),
    "RackStore2x2x1": (0, 35),
    "RackStore3x1x1": (0, 57),
    "RackStore3x1x3": (0, 39),
    "RackStore3x3x1": (0, 33),
    "RoofCistern": (35, 100),
    "RoofCrate": (23, 76),
    "RoofLogRack": (0, 39),
    "SideCistern": (55, 91),
    "SupplyShed": (0, 43),
    "SupplyTank": (47, 61),
    "TankStore1x1x2": (58, 82),
    "TankStore1x1x3": (69, 86),
    "TankStore1x2x1": (42, 80),
    "TankStore1x2x2": (63, 87),
    "TankStore2x2x1": (36, 72),
    "TankStore3x1x1": (45, 83),
    "TankStore3x1x3": (74, 92),
    "TankStore3x3x1": (36, 72),
    "UndergroundBin": (9, 25),
    "UndergroundCistern": (28, 43),
    "UndergroundLarder": (2, 47),
    "UndergroundValve": (40, 53)
}


def metal_cost(name, f, cost, cap):
    share = METAL_SHARE.get(name, (0, 0))[0 if f == "Folktails" else 1]
    cost = [list(c) for c in cost if c[0] != "ScrapMetal"]
    if any(g in ("MetalBlock",) for g, _ in cost) or share < 15:
        return [tuple(c) for c in cost]
    if share < 50:
        return [tuple(c) for c in cost] + [("ScrapMetal", max(1, round(cap / 60)))]
    n = -(-cap // 30)
    for c in cost:
        if c[0] == "Plank":
            c[1] = max(1, c[1] - n)
    return [tuple(c) for c in cost] + [("ScrapMetal", n)]


def balanced(name, f, d):
    o = {**BALANCE.get(name, {}).get("all", {}), **BALANCE.get(name, {}).get(f, {})}
    if not o:
        return d
    d = {**d, **{k: v for k, v in o.items() if k not in ("cap", "need_by")}}
    if "need_by" in o:
        d["need_by"] = {**d.get("need_by", {}), **o["need_by"]}
    if "cap" in o:
        d["storage"] = {**d["storage"], "StockpileSpec": {**d["storage"]["StockpileSpec"], "MaxCapacity": o["cap"]}}
    return d


def with_metal(name, f, d):
    if d.get("kind") != "storage" or "storage" not in d:
        return d
    return {**d, "cost": metal_cost(name, f, d["cost"], d["storage"]["StockpileSpec"]["MaxCapacity"])}


# Stock needs this mod adds to a faction that lacks them (Folktails has no Scratcher need in the base game).
NEED_APPENDS = {"Folktails": ["Scratcher"]}

LOC = {
    "enUS": {
        "PlanterBox": ("Planter Box", "A wooden box of soil with a few hardy shrubs. Satisfies the same need as a Shrub.",
                       "\"Small enough to fit between the houses, green enough to make them homes.\""),
        "Pergola": ("Garden Pergola", "An open frame of slats overgrown with vines. Satisfies the same need as a Roof.",
                    "\"Half roof, half garden, all shade.\""),
        "AncientOak": ("Ancient Oak", "A great old oak with buttress roots and a crown three tiles wide (Iron Teeth: clipped and propped on steel). Satisfies the same need as a Shrub, over a wide area.", '"It was here before the first dam."'),
        "Baobab": ("Baobab", "A huge bottle-trunked tree with a small flat crown. Satisfies the same need as a Shrub, over a wide area.", '"Stores water like a beaver stores logs."'),
        "GreatBanyan": ("Great Banyan", "A broad flat canopy held up by a ring of root pillars (Iron Teeth: trained down steel columns). Satisfies the same need as a Shrub, over a wide area.", '"One tree, many trunks, one big shade."'),
        "GreatCedar": ("Great Cedar", "A tall cedar with flat tiers of foliage (Iron Teeth: square plates and guy wires). Satisfies the same need as a Shrub, over a wide area.", '"Every tier is a century."'),
        "WeepingWillow": ("Weeping Willow", "A leaning willow with curtains of leaves hanging to the ground. Satisfies the same need as a Shrub, over a wide area.", '"Best spot for a quiet nap."'),
        "GiantRedwood": ("Giant Redwood", "The tallest tree: a flared red column with a narrow crown high above. Satisfies the same need as a Shrub, over a wide area.", '"Look up. Further. Further."'),
        "CloudPine": ("Cloud Pine", "A little tree clipped into flat cloud pads on bare branches. Satisfies the same need as a Shrub.", '"Patience, pruned."'),
        "HedgeRow": ("Hedge Row", "A clipped hedge with a cloud top. Drag it in a line to edge a path or a garden. Satisfies the same need as a Shrub.", '"Good hedges make good neighbors."'),
        "BoxwoodBalls": ("Boxwood Balls", "A trough with three clipped bushes of different sizes. Satisfies the same need as a Shrub.", '"Big, medium, small. Everyone finds their size."'),
        "SpiralTopiary": ("Spiral Topiary", "A tall potted shrub clipped into a spiral. Satisfies the same need as a Shrub.", '"It took three summers and one very steady paw."'),
        "FlowerShrub": ("Flowering Shrub", "A round shrub full of blooms, in a woven basket. Satisfies the same need as a Shrub.", '"Smells like spring, even in a drought."'),
        "ShrubDrift": ("Shrub Drift", "A garden bed with a loose drift of bushes and a few stepping stones (Iron Teeth: a clipped grid). Satisfies the same need as a Shrub.", '"A small wild corner, on purpose."'),
        "Topiary": ("Topiary", "A potted shrub clipped into three neat balls. Satisfies the same need as a Shrub.",
                    "\"Somebody spent a whole season on this. Nobody dares to ask who.\""),
        "CarvedTotem": ("Carved Totem", "A pole carved with three beaver faces. Satisfies the same need as a Beaver Statue.",
                        "\"Grandmother, mother, daughter, and a tail for the one still coming.\""),
        "StoryCircle": ("Story Circle", "Logs around an old stump where beavers gather to swap tales. Satisfies the same need as a Campfire.",
                        "\"Every story starts the same way: before the drought...\""),
        "ScratchingPost": ("Scratching Post", "A sturdy post for a good back scratch. One beaver at a time. Satisfies the Scratcher need.",
                           "\"The bark on the north side is the best. Everyone knows that.\""),
        "RooftopGarden": ("Rooftop Garden", "Raised beds and stools on top of a building or platform. Satisfies the same need as a Rooftop Terrace.",
                          "\"Closer to the sun, farther from the floods.\""),
        "GardenDeck": ("Garden Deck", "A raised deck on overgrown stilts. Beavers can walk and build on top of it.",
                       "\"The ivy holds it up. The planks are just for show.\""),
        "BerryStall": ("Berry Stall", "A street-food stand. Haulers stock it with up to 3 foods you pick in its panel, and hungry beavers eat there.",
                       "\"First handful is free. The gossip costs extra.\""),
        "FlowerArch": ("Flower Arch", "An arch that stands over a path, letting beavers walk right through it. Satisfies the same need as a Shrub.",
                       "\"Walk under it twice and you are officially in a good mood.\""),
        "MushroomRing": ("Mushroom Ring", "A ring of big mushrooms on a mossy patch. Satisfies the same need as a Shrub.",
                         "\"Do not step inside. Nobody knows why, but do not.\""),
        "WindChime": ("Wind Chime", "Turns into the wind and spins, ringing softly. Folktails: satisfies the Weathervane need. Iron Teeth: satisfies the Bell need.",
                      "\"You can hear the weather change before you see it.\""),
        "Lookout": ("Lookout", "A two-floor platform. Beavers sit upstairs to enjoy the view, rest in the shade below, and stroll up and down the stairs. Satisfies the same need as a Rooftop Terrace.",
                    "\"From up here the river looks almost polite.\""),
        "ClimbingVine": ('Climbing Vine', 'A trellis with climbing plants that fits against walls and corners. Satisfies the same need as a Shrub.', '"Give it a wall and a summer, and it will take both."'),
        "PathLamp": ('Path Lamp', 'A lamp post on the corner of a tile with an arm over the path. Beavers walk underneath. Lights up at night and satisfies the same need as a Lantern.', '"Nobody gets lost on the way home anymore. Mostly."'),
        "BannerPole": ('Banner Pole', 'A banner that turns to face the wind, topped with a spinning vane. Folktails: satisfies the Weathervane need. Iron Teeth: satisfies the Bell need.', '"It tells you where the wind is going, and that it is proud to be here."'),
        "SwingSet": ('Swing Set', 'Three swings under a sturdy frame. Folktails: satisfies the same need as a Carousel. Iron Teeth: satisfies the same need as an Exercise Plaza.', '"Higher! No, not that high."'),
        "StreetPillar": ('Street Pillar', 'A tall pillar on the corner of a tile, leaving the path free. Frames streets and gives a small Beaver Statue bonus.', '"It holds up nothing at all, and does it beautifully."'),
        "BenchRow": ('Bench Row', 'A long bench for four along a path. Beavers stop here to rest, like on a Bench.', '"Four seats, five opinions."'),
        "WindowPlanter": ('Rooftop Planter', 'A flower box placed on top of houses and other buildings. Satisfies the same need as a Shrub.', '"The view from the window got a lot greener."'),
        "Chimney": ('Chimney', 'A chimney stack placed on top of houses and other buildings. Satisfies the same need as a Roof.', '"It makes the house look lived in, even when it is not."'),
        "CarvedDam": ('Carved Dam', 'A dam with a decorated face. Holds water up to the same height as a Dam.', '"Somebody carved a face in it. The river is not impressed."'),
        "DamWall": ('Dam Wall', 'A full-height wall with a walkway on top. Holds water like a Levee.', '"Built to keep the river out and the gossip in."'),
        "StoneLantern": ('Garden Lantern', 'A low lantern on a small column. Lights up at night and satisfies the same need as a Lantern.', '"Just bright enough to find the berries, not bright enough to find the dishes."'),
        "TwinLamp": ('Twin Lamp', 'A tall post with two lanterns on a crossbar. Lights up at night and satisfies the same need as a Lantern, over a wider area.', '"Twice the light, half the arguments about who left it on."'),
        "RoofLantern": ('Rooftop Lantern', 'A lantern placed on top of houses and other buildings. Lights up at night and satisfies the same need as a Lantern.', '"So the night shift can find its way home across the roofs."'),
        "StringLights": ('String Lights', 'Small lamps strung between two corner posts over a path. Lights up at night and satisfies the same need as a Lantern.', '"Every street looks like a festival, even on a Tuesday."'),
        "LanternArch": ('Lantern Arch', 'An arch over a path with three hanging lanterns. Beavers walk underneath. Lights up at night and satisfies the same need as a Lantern.', '"Walk through it and you feel like you arrived somewhere."'),
        "DamPlanter": ('Planted Dam', 'A dam topped with a flower bed. Holds water up to the same height as a Dam.', '"The river stops here, and so do the bees."'),
        "StoneDam": ('Block Dam', 'A dam of staggered blocks with a capstone. Holds water up to the same height as a Dam.', '"Every block was carried by hand, and every beaver mentions it."'),
        "LampWall": ('Lamp Wall', 'A full-height wall with buttresses and a lantern on top. Holds water like a Levee and lights up at night.', '"Keeps the water out and shows you where it is."'),
        "LogBench": ('Log Bench', 'A simple bench for two. Beavers stop here to rest, like on a Bench.', '"One log, two beavers, zero complaints."'),
        "PicnicTable": ('Picnic Table', 'A table with two benches for four. Beavers stop here to rest, like on a Bench.', '"Bring your own berries."'),
        "PorchSwing": ('Porch Swing', 'A covered hanging seat that sways gently. One beaver rests here at a time.', '"The best seat in the colony, and everybody knows it."'),
        "Bathhouse": ('Bathhouse', 'A two-room bathhouse: a steam room heated by a powered boiler and a warm tub on the porch. Uses Water and Logs and needs power. Its flat roof can hold paths and buildings. Folktails: satisfies the Sauna and Wet Fur needs. Iron Teeth: satisfies the Swimming Pool and Wet Fur needs.', '"Steam below, a garden on the roof, and nobody in a hurry."'),
        "HotSpring": ('Hot Spring', 'A warm pool among rocks with a small bathing deck. Uses Water. Folktails: satisfies the Lido and Wet Fur needs. Iron Teeth: satisfies the Swimming Pool and Wet Fur needs.', '"The water is warm. Nobody asks why."'),
        "MudSpa": ('Mud Spa', 'A covered tub of warm mud for four. Uses Dirt and Water. Folktails: satisfies the Mud Pit need. Iron Teeth: satisfies the Mud Bath need.', '"Go in brown, come out browner, feel wonderful."'),
        "MudRing": ('Mud Ring', 'A roped ring full of mud where beavers wade and wrestle while the others cheer from the benches. Uses Dirt. Folktails: satisfies the Mud Pit need. Iron Teeth: satisfies the Exercise Plaza need.', '"No winners, only very muddy beavers."'),
        "SaunaCabin": ('Sauna Cabin', 'A small log cabin with a wood stove. Uses Logs. Folktails: satisfies the Sauna need. Iron Teeth: satisfies the Massager need.', '"Throw another log on. And another."'),
        "BonfireHall": ('Bonfire Hall', 'A big roof over a fire pit, with benches all around. Uses Logs. Satisfies the Campfire need.', '"Rain or shine, the fire is always on."'),
        "FerrisWheel": ('Ferris Wheel', 'A small wheel with gondolas that turns while beavers ride it. Needs power. Folktails: satisfies the Carousel need. Iron Teeth: satisfies the Wind Tunnel need.', '"From the top you can see the next drought coming. Best not to look."'),
        "MusicPavilion": ('Music Pavilion', 'A round stage under a domed roof, with a powered music box. Needs power. Folktails: beavers dance here and it satisfies the Dance Hall need. Iron Teeth: beavers jump here and it satisfies the Dance Pit need and uses Water.', '"It only knows three songs. Everybody knows all three."'),
        "AromaLounge": ('Aroma Lounge', 'Cushions, hanging plants and burners of fragrant extract. Uses Extract. Folktails: satisfies the Contemplation Spot need. Iron Teeth: satisfies the Massager need.', '"Breathe in. Breathe out. Forget the river for a while."'),
        "TonicBar": ('Tonic Bar', 'A counter with stools that serves fizzy tonics and water (restores Thirst, uses Water). Folktails: brews them from Extract and satisfies the Agora need. Iron Teeth: a powered mixer churns them (needs power) and it satisfies the Motivatorium need.', '"One tonic and you will have opinions about everything."'),
        "WallPlank": ('Plank Wall', 'A wall panel along one side of a tile; rotate it to pick the side. Fits inside the Beaver Gym and the Open-Air Ward, or anywhere on open ground. Beavers cannot cross it and it cannot be placed on a path.', '"A wall is just a fence that tried harder."'),
        "WallWindow": ('Window Wall', 'A wall panel with a window that glows at night (Folktails: with a flower box). Fits inside the Beaver Gym and the Open-Air Ward. Beavers cannot cross it and it cannot be placed on a path.', '"For looking in. Or out. Mostly in."'),
        "WallDoor": ('Door Wall', 'A wall panel with a door and a little lamp. Beavers can walk through it, so it may stand on a path. Fits inside the Beaver Gym and the Open-Air Ward.', '"Knock first. Then gnaw."'),
        "WallArch": ('Arch Wall', 'An open archway panel. Fits inside the Beaver Gym and the Open-Air Ward. Beavers can walk through it, so it may stand on a path.', '"Fancy enough to walk under, open enough to see through."'),
        "WallBanner": ('Banner Wall', 'A wall panel showing a picture you choose, like the Square Banner. Fits inside the Beaver Gym and the Open-Air Ward. Beavers cannot cross it and it cannot be placed on a path.', '"Your colony, your colors."'),
        "SupplyTank": ('Supply Tank', 'A low open vat for liquids: Water, Extract, Antidote and more. Small enough to sit beside a building or on its roof; with the Attached Supply mod it feeds the building it touches.', '"Fill to the second hoop. Never past it."'),
        "SupplyShed": ('Supply Shed', 'A fenced yard for piled goods such as Logs and Dirt. Small enough to sit beside a building or on its roof; with the Attached Supply mod it feeds the building it touches.', '"Everything in its pile."'),
        "UndergroundValve": ('Underground Valve Cistern', 'The same one-tile water well, sealed under a flat round valve cover that sits flush with the ground. Holds 100. Build it under a building: with the Attached Supply mod it feeds the building on top. Haulers fill it through that building.', '"Turn left to fill. Or right. Ask the plumber."'),
        "CrateStack": ('Crate Stack', 'Three plank crates stacked beside a building. Holds 60 boxed goods (food, gears and more). With the Attached Storage mod it feeds the building it touches. Haulers fill it through that building.', '"Third crate from the bottom. Always the bottom one."'),
        "PalletLoad": ('Pallet Load', 'A wooden pallet stacked with sacks and a crate, tied down with rope. Holds 50 boxed goods (food, gears and more). With the Attached Storage mod it feeds the building it touches. Haulers fill it through that building.', '"Lift with your tail, not your back."'),
        "LeanToRack": ('Lean-to Rack', 'A roofed shelf that leans against the wall of a building, with logs and planks on two shelves. Holds 100 pileable goods (logs, planks, dirt, metal). Turn its back toward the building. With the Attached Storage mod it feeds that building. Haulers fill it through that building.', '"Dry, tidy and within paw reach."'),
        "RoofCrate": ('Rooftop Crate', 'A lidded storage crate on a timber skid, placed on the roof of a building. Holds 40 boxed goods (food, gears and more). With the Attached Storage mod it feeds the building below. Haulers fill it through that building.', '"The attic, but outside."'),
        "RoofLogRack": ('Rooftop Log Rack', 'Logs and planks stacked between timber chocks on the roof of a building. Holds 40 pileable goods (logs, planks, dirt, metal). With the Attached Storage mod it feeds the building below. Haulers fill it through that building.', '"Firewood with a view."'),
        "UndergroundLarder": ('Underground Larder', 'A one-tile stone cellar for boxed goods (food, gears and more), shut with a flat wooden trapdoor flush with the ground. Holds 100. Build it under a building: with the Attached Storage mod it feeds the building on top. Haulers fill it through that building.', '"Cool enough for berries, dark enough for secrets."'),
        "UndergroundBin": ('Underground Bin', 'A one-tile timber-lined pit for pileable goods (logs, planks, dirt, metal), shut with a flat trapdoor flush with the ground. Holds 100. Build it under a building: with the Attached Storage mod it feeds the building on top. Haulers fill it through that building.', '"Out of sight, out of the rain."'),
        **{f"{k}Store{x}x{y}x{z}": (f"{name} {x}×{y}×{z}", f"{what} Holds {30 * x * y * z}. With the Attached Storage mod it feeds the building it touches. Haulers fill it through that building.", flav)
           for k, name, what, flav in (("Tank", "Water Tank", "Round tanks for liquids (water, extract, syrup and more).", '"Measure twice, pour once."'),
                                       ("Crate", "Crate Store", "Stacked crates and sacks for boxed goods (food, gears and more).", '"A place for everything."'),
                                       ("Rack", "Log Rack", "A timber rack for pileable goods (logs, planks, dirt, metal).", '"Stacked, not scattered."'))
           for x, y, z in SIZED_STORES},
        "SideCistern": ('Side Tank', 'A tall round water tank that stands against the wall of a building, with a feed pipe into it at the bottom. Holds 150. Turn its flat back toward the building. With the Attached Storage mod it feeds that building. Haulers fill it through that building.', '"Like a water bottle for a very large hamster."'),
        "RoofCistern": ('Rooftop Cistern', 'A one-tile water tank on legs that stands on the roof of a building. Holds 100. With the Attached Storage mod it feeds the building below. Haulers fill it through that building.', '"Gravity does the plumbing."'),
        "UndergroundCistern": ('Underground Cistern', 'A one-tile lined well for liquids: Water, Extract, Antidote and more. Holds 100. Build it under a building: with the Attached Supply mod it feeds the building on top. Haulers fill it through that building.', '"Cool, dark and always full. Hopefully."'),
        "WallTrellis": ('Trellis Wall', 'A see-through lattice with climbing vines. Fits inside the Beaver Gym and the Open-Air Ward. Beavers cannot cross it and it cannot be placed on a path.', '"The plants are holding it up. Probably."'),
        "RoofGable": ('Gable Roof', 'A pitched roof to put on top of a roof-ready building (Beaver Gym, Open-Air Ward, Bathhouse). Satisfies the Roof need nearby, like the stock roofs. Swap it for another roof any time.', '"Classic. Sheds rain, keeps secrets."'),
        "RoofHip": ('Hip Roof', 'A four-sided roof with a finial, for roof-ready buildings. Satisfies the Roof need nearby, like the stock roofs.', '"Sloped on every side, so no side feels left out."'),
        "RoofTent": ('Tent Roof', 'A round canvas roof with a flag, for roof-ready buildings. Satisfies the Roof need nearby, like the stock roofs.', '"Looks like a festival. Is a festival."'),
        "RoofSawtooth": ('Sawtooth Roof', 'A workshop roof with three glass strips that glow at night, for roof-ready buildings. Satisfies the Roof need nearby, like the stock roofs.', '"More light inside, more style outside."'),
        "RoofGarden": ('Garden Roof', 'A flat roof with shrubs and a bench, for roof-ready buildings. Satisfies the Roof need nearby, like the stock roofs.', '"Grow up, not out."'),
        "OpenWard": ('Open-Air Ward', 'A cheap field ward: beds under small awnings in the open air, so you can watch your beavers heal. Treats injuries only, twice as fast as a Medical Bed, for up to four beavers, and needs no medicine. Its flat roof can hold a roof or paths.', '"Fresh air is half the cure."'),
        "Hospital": ('Hospital', 'A ward with six beds: the next step after the Medical Bed. Heals injuries twice as fast and also treats badwater contamination. Folktails: uses Antidote as medicine. Iron Teeth: uses Extract as medicine.', '"Rest, broth and a very strict nurse."'),
        "Gym": ('Beaver Gym', 'One stop for fitness and grooming: teeth grindstones, scratching posts, a tail-painting chair and a jogging lane. A visit sharpens teeth and satisfies the Scratcher and Detailer needs (Iron Teeth: also the Exercise Plaza need). Uses Extract for the paint.', '"Sharp teeth, clean back, fancy tail. Ready for anything."'),
        "PlanterBench": ('Planter Bench', 'A bench for two between two planters. Beavers rest here, and it satisfies the same need as a Shrub.', '"Sit among the leaves and pretend you are a shrub."'),
    },
    "esES": {
        "PlanterBox": ("Jardinera", "Una caja de madera con tierra y algunos arbustos. Satisface la misma necesidad que un Arbusto.",
                       "\"Cabe entre las casas y las convierte en hogares.\""),
        "Pergola": ("Pérgola de jardín", "Un armazón abierto de listones cubierto de enredaderas. Satisface la misma necesidad que un Tejado.",
                    "\"Mitad tejado, mitad jardín, toda sombra.\""),
        "AncientOak": ("Roble ancestral", "Un gran roble viejo con raíces contrafuerte y una copa de tres casillas (Iron Teeth: recortado y apuntalado con acero). Satisface la misma necesidad que un Arbusto, en un área amplia.", '"Estaba aquí antes del primer dique."'),
        "Baobab": ("Baobab", "Un árbol enorme de tronco en forma de botella con una copa plana y pequeña. Satisface la misma necesidad que un Arbusto, en un área amplia.", '"Guarda agua como un castor guarda troncos."'),
        "GreatBanyan": ("Gran baniano", "Una copa ancha y plana sostenida por un anillo de pilares de raíces (Iron Teeth: guiadas por columnas de acero). Satisface la misma necesidad que un Arbusto, en un área amplia.", '"Un árbol, muchos troncos, una gran sombra."'),
        "GreatCedar": ("Gran cedro", "Un cedro alto con pisos planos de follaje (Iron Teeth: placas cuadradas y tensores). Satisface la misma necesidad que un Arbusto, en un área amplia.", '"Cada piso es un siglo."'),
        "WeepingWillow": ("Sauce llorón", "Un sauce inclinado con cortinas de hojas que cuelgan hasta el suelo. Satisface la misma necesidad que un Arbusto, en un área amplia.", '"El mejor lugar para una siesta."'),
        "GiantRedwood": ("Secuoya gigante", "El árbol más alto: una columna roja ensanchada con una copa estrecha en lo alto. Satisface la misma necesidad que un Arbusto, en un área amplia.", '"Mira arriba. Más. Más."'),
        "CloudPine": ("Pino nube", "Un arbolito recortado en planchas de nube sobre ramas desnudas. Satisface la misma necesidad que un Arbusto.", '"Paciencia, podada."'),
        "HedgeRow": ("Seto", "Un seto recortado con copa de nube. Arrástralo en línea para bordear un camino o un jardín. Satisface la misma necesidad que un Arbusto.", '"Buenos setos hacen buenos vecinos."'),
        "BoxwoodBalls": ("Bolas de boj", "Una jardinera con tres arbustos recortados de distintos tamaños. Satisface la misma necesidad que un Arbusto.", '"Grande, mediano, pequeño. Cada uno encuentra su tamaño."'),
        "SpiralTopiary": ("Topiario en espiral", "Un arbusto alto en maceta recortado en espiral. Satisface la misma necesidad que un Arbusto.", '"Tomó tres veranos y una pata muy firme."'),
        "FlowerShrub": ("Arbusto florido", "Un arbusto redondo lleno de flores, en una cesta tejida. Satisface la misma necesidad que un Arbusto.", '"Huele a primavera, incluso en sequía."'),
        "ShrubDrift": ("Macizo de arbustos", "Un cantero con arbustos sueltos y algunas piedras para pisar (Iron Teeth: una cuadrícula recortada). Satisface la misma necesidad que un Arbusto.", '"Un rincón salvaje, a propósito."'),
        "Topiary": ("Topiario", "Un arbusto en maceta recortado en tres bolas. Satisface la misma necesidad que un Arbusto.",
                    "\"Alguien pasó una temporada entera en esto. Nadie se atreve a preguntar quién.\""),
        "CarvedTotem": ("Tótem tallado", "Un poste tallado con tres caras de castor. Satisface la misma necesidad que una Estatua de castor.",
                        "\"Abuela, madre, hija, y una cola para la que aún viene.\""),
        "StoryCircle": ("Círculo de cuentos", "Troncos alrededor de un viejo tocón donde los castores se reúnen a contar historias. Satisface la misma necesidad que una Fogata.",
                        "\"Toda historia empieza igual: antes de la sequía...\""),
        "ScratchingPost": ("Rascador", "Un poste firme para rascarse bien la espalda. Un castor a la vez. Satisface la necesidad de Rascador.",
                           "\"La corteza del lado norte es la mejor. Todos lo saben.\""),
        "RooftopGarden": ("Jardín en la azotea", "Bancales y taburetes sobre un edificio o plataforma. Satisface la misma necesidad que una Terraza.",
                          "\"Más cerca del sol, más lejos de las crecidas.\""),
        "GardenDeck": ("Terraza de jardín", "Una plataforma elevada sobre pilotes cubiertos de hiedra. Se puede caminar y construir encima.",
                       "\"La hiedra la sostiene. Las tablas son de adorno.\""),
        "BerryStall": ("Puesto de bayas", "Un puesto de comida callejera. Los acarreadores lo llenan con hasta 3 comidas que eliges en su panel, y los castores con hambre comen ahí.",
                       "\"El primer puñado es gratis. El chisme se cobra aparte.\""),
        "FlowerArch": ("Arco de flores", "Un arco que se levanta sobre un camino; los castores pueden pasar por debajo. Satisface la misma necesidad que un Arbusto.",
                       "\"Pasa dos veces por debajo y ya estás de buen humor.\""),
        "MushroomRing": ("Anillo de setas", "Un anillo de setas grandes sobre musgo. Satisface la misma necesidad que un Arbusto.",
                         "\"No entres al círculo. Nadie sabe por qué, pero no entres.\""),
        "WindChime": ("Campanilla de viento", "Gira hacia el viento y da vueltas sonando suave. Folktails: satisface la necesidad de Veleta. Iron Teeth: satisface la necesidad de Campana.",
                      "\"Se oye cambiar el tiempo antes de verlo.\""),
        "Lookout": ("Mirador", "Una plataforma de dos pisos. Los castores se sientan arriba a mirar el paisaje, descansan a la sombra abajo y suben y bajan por la escalera. Satisface la misma necesidad que una Terraza.",
                    "\"Desde aquí arriba el río parece casi educado.\""),
        "ClimbingVine": ('Enredadera', 'Un enrejado con plantas trepadoras que cabe junto a muros y esquinas. Satisface la misma necesidad que un Arbusto.', '"Dale un muro y un verano, y se quedará con los dos."'),
        "PathLamp": ('Farol de camino', 'Un farol en la esquina de la casilla con un brazo sobre el camino. Los castores pasan por debajo. Se enciende de noche y satisface la misma necesidad que un Farol.', '"Ya nadie se pierde de camino a casa. Casi nadie."'),
        "BannerPole": ('Mástil con estandarte', 'Un estandarte que gira hacia el viento, con una veleta giratoria en la punta. Folktails: satisface la necesidad de Veleta. Iron Teeth: satisface la necesidad de Campana.', '"Te dice hacia dónde va el viento, y que está orgulloso de estar aquí."'),
        "SwingSet": ('Columpios', 'Tres columpios bajo un marco firme. Folktails: satisface la misma necesidad que un Carrusel. Iron Teeth: satisface la misma necesidad que una Plaza de ejercicio.', '"¡Más alto! No, tan alto no."'),
        "StreetPillar": ('Pilar de calle', 'Un pilar alto en la esquina de la casilla que deja libre el camino. Enmarca calles y da un pequeño bono de Estatua de castor.', '"No sostiene nada, y lo hace de maravilla."'),
        "BenchRow": ('Banca larga', 'Una banca larga para cuatro junto a un camino. Los castores descansan aquí, como en un Banco.', '"Cuatro asientos, cinco opiniones."'),
        "WindowPlanter": ('Jardinera de techo', 'Una jardinera que se coloca sobre casas y otros edificios. Satisface la misma necesidad que un Arbusto.', '"La vista desde la ventana se puso mucho más verde."'),
        "Chimney": ('Chimenea', 'Una chimenea que se coloca sobre casas y otros edificios. Satisface la misma necesidad que un Techo.', '"Hace que la casa parezca habitada, aunque no lo esté."'),
        "CarvedDam": ('Presa tallada', 'Una presa con la cara decorada. Retiene el agua a la misma altura que una Presa.', '"Alguien le talló una cara. Al río no le impresiona."'),
        "DamWall": ('Muro de presa', 'Un muro de altura completa con pasarela arriba. Retiene el agua como un Dique.', '"Hecho para dejar el río afuera y los chismes adentro."'),
        "StoneLantern": ('Farol de jardín', 'Un farol bajo sobre una pequeña columna. Se enciende de noche y satisface la misma necesidad que un Farol.', '"Ilumina lo justo para encontrar las bayas, no los platos sucios."'),
        "TwinLamp": ('Farol doble', 'Un poste alto con dos faroles en un travesaño. Se enciende de noche y satisface la misma necesidad que un Farol, en un área mayor.', '"El doble de luz, la mitad de peleas por quién la dejó encendida."'),
        "RoofLantern": ('Farol de techo', 'Un farol que se coloca sobre casas y otros edificios. Se enciende de noche y satisface la misma necesidad que un Farol.', '"Para que el turno de noche vuelva a casa por los tejados."'),
        "StringLights": ('Guirnalda de luces', 'Pequeñas luces colgadas entre dos postes en las esquinas, sobre un camino. Se enciende de noche y satisface la misma necesidad que un Farol.', '"Cada calle parece una fiesta, aunque sea martes."'),
        "LanternArch": ('Arco de faroles', 'Un arco sobre un camino con tres faroles colgantes. Los castores pasan por debajo. Se enciende de noche y satisface la misma necesidad que un Farol.', '"Cruzarlo da la sensación de haber llegado a algún lugar."'),
        "DamPlanter": ('Presa con flores', 'Una presa coronada con un cantero de flores. Retiene el agua a la misma altura que una Presa.', '"El río se detiene aquí, y las abejas también."'),
        "StoneDam": ('Presa de bloques', 'Una presa de bloques escalonados con remate. Retiene el agua a la misma altura que una Presa.', '"Cada bloque se cargó a mano, y cada castor lo menciona."'),
        "LampWall": ('Muro con farol', 'Un muro de altura completa con contrafuertes y un farol arriba. Retiene el agua como un Dique y se enciende de noche.', '"Mantiene el agua afuera y te muestra dónde está."'),
        "LogBench": ('Banco de tronco', 'Un banco sencillo para dos. Los castores descansan aquí, como en un Banco.', '"Un tronco, dos castores, cero quejas."'),
        "PicnicTable": ('Mesa de picnic', 'Una mesa con dos bancos para cuatro. Los castores descansan aquí, como en un Banco.', '"Trae tus propias bayas."'),
        "PorchSwing": ('Columpio de porche', 'Un asiento colgante techado que se mece suave. Descansa un castor a la vez.', '"El mejor asiento de la colonia, y todos lo saben."'),
        "Bathhouse": ('Casa de baños', 'Una casa de baños de dos ambientes: un cuarto de vapor calentado por una caldera con energía y una tina tibia en el porche. Usa Agua y Troncos y necesita energía. Su techo plano admite caminos y edificios. Folktails: satisface las necesidades de Sauna y Pelaje mojado. Iron Teeth: satisface las necesidades de Piscina y Pelaje mojado.', '"Vapor abajo, un jardín en el techo y nadie con prisa."'),
        "HotSpring": ('Aguas termales', 'Una poza tibia entre rocas con una pequeña plataforma de baño. Usa Agua. Folktails: satisface las necesidades de Lido y Pelaje mojado. Iron Teeth: satisface las necesidades de Piscina y Pelaje mojado.', '"El agua está tibia. Nadie pregunta por qué."'),
        "MudSpa": ('Spa de barro', 'Una tina techada de barro tibio para cuatro. Usa Tierra y Agua. Folktails: satisface la necesidad de Fosa de barro. Iron Teeth: satisface la necesidad de Baño de barro.', '"Entras café, sales más café y te sientes de maravilla."'),
        "MudRing": ('Ring de barro', 'Un ring con cuerdas lleno de barro donde los castores chapotean y luchan mientras los demás animan desde las bancas. Usa Tierra. Folktails: satisface la necesidad de Fosa de barro. Iron Teeth: satisface la necesidad de Plaza de ejercicio.', '"No hay ganadores, solo castores muy embarrados."'),
        "SaunaCabin": ('Cabaña sauna', 'Una pequeña cabaña de troncos con estufa de leña. Usa Troncos. Folktails: satisface la necesidad de Sauna. Iron Teeth: satisface la necesidad de Masajeador.', '"Echa otro tronco. Y otro."'),
        "BonfireHall": ('Salón de la fogata', 'Un gran techo sobre un fogón, con bancas alrededor. Usa Troncos. Satisface la necesidad de Fogata.', '"Llueva o haga sol, el fuego siempre está encendido."'),
        "FerrisWheel": ('Noria', 'Una pequeña noria con góndolas que gira mientras tiene energía. Necesita energía. Folktails: satisface la necesidad de Carrusel. Iron Teeth: satisface la necesidad de Túnel de viento.', '"Desde arriba se ve venir la próxima sequía. Mejor no mirar."'),
        "MusicPavilion": ('Pabellón de música', 'Un escenario redondo bajo un techo de cúpula, con una caja de música con energía. Necesita energía. Folktails: los castores bailan y satisface la necesidad de Salón de baile. Iron Teeth: los castores saltan y satisface la necesidad de Fosa de baile y usa Agua.', '"Solo sabe tres canciones. Todos se saben las tres."'),
        "AromaLounge": ('Salón de aromas', 'Cojines, plantas colgantes y quemadores de extracto aromático. Usa Extracto. Folktails: satisface la necesidad de Lugar de contemplación. Iron Teeth: satisface la necesidad de Masajeador.', '"Inhala. Exhala. Olvida el río un rato."'),
        "TonicBar": ('Bar de tónicos', 'Una barra con taburetes que sirve tónicos burbujeantes. Folktails: los prepara con Extracto y satisface la necesidad de Ágora. Iron Teeth: una mezcladora a motor los bate (necesita energía) y satisface la necesidad de Motivatorio.', '"Un tónico y tendrás opinión sobre todo."'),
        "WallPlank": ('Pared de tablas', 'Un panel de pared en un lado de una casilla; gíralo para elegir el lado. Cabe dentro del Gimnasio castor y de la Sala al aire libre, o en cualquier terreno libre. Solo decorativo.', '"Una pared es una cerca que se esforzó más."'),
        "WallWindow": ('Pared con ventana', 'Un panel de pared con una ventana que brilla de noche (Folktails: con jardinera). Cabe dentro del Gimnasio castor y de la Sala al aire libre. Solo decorativo.', '"Para mirar hacia dentro. O hacia fuera. Sobre todo hacia dentro."'),
        "WallDoor": ('Pared con puerta', 'Un panel de pared con una puerta y un farolito. Solo decorativo: los castores siguen usando la entrada del edificio. Cabe dentro del Gimnasio castor y de la Sala al aire libre.', '"Primero toca. Luego roe."'),
        "WallArch": ('Pared con arco', 'Un panel con un arco abierto. Cabe dentro del Gimnasio castor y de la Sala al aire libre. Solo decorativo.', '"Lo bastante elegante para pasar por debajo, lo bastante abierto para ver a través."'),
        "WallBanner": ('Pared con estandarte', 'Un panel de pared con una imagen que tú eliges, como el Estandarte cuadrado. Cabe dentro del Gimnasio castor y de la Sala al aire libre. Solo decorativo.', '"Tu colonia, tus colores."'),
        "SupplyTank": ('Tanque de suministro', 'Una cuba baja y abierta para líquidos: Agua, Extracto, Antídoto y más. Cabe junto a un edificio o sobre su techo; con el mod Attached Supply abastece al edificio que toca.', '"Llenar hasta el segundo aro. Nunca más."'),
        "SupplyShed": ('Cobertizo de suministro', 'Un patio cercado para mercancías apiladas como Troncos y Tierra. Cabe junto a un edificio o sobre su techo; con el mod Attached Supply abastece al edificio que toca.', '"Cada cosa en su montón."'),
        "UndergroundValve": ('Cisterna subterránea con válvula', 'El mismo pozo de agua de una casilla, sellado bajo una tapa de válvula redonda y plana, a ras del suelo. Guarda 100. Constrúyela bajo un edificio: con el mod Attached Supply abastece al edificio de encima. Los transportistas la llenan a través de ese edificio.', '"Gira a la izquierda para llenar. O a la derecha. Pregunta al fontanero."'),
        "CrateStack": ('Pila de cajas', 'Tres cajas de tablones apiladas junto a un edificio. Guarda 60 bienes en caja (comida, engranajes y más). Con el mod Attached Storage abastece al edificio que toca. Los transportistas la llenan a través de ese edificio.', '"La tercera caja empezando por abajo. Siempre la de abajo."'),
        "PalletLoad": ('Palé cargado', 'Un palé de madera con sacos y una caja, atados con cuerda. Guarda 50 bienes en caja (comida, engranajes y más). Con el mod Attached Storage abastece al edificio que toca. Los transportistas lo llenan a través de ese edificio.', '"Levanta con la cola, no con la espalda."'),
        "LeanToRack": ('Estante adosado', 'Un estante con tejadillo apoyado en la pared de un edificio, con troncos y tablones en dos baldas. Guarda 100 bienes apilables (troncos, tablones, tierra, metal). Gira su parte trasera hacia el edificio. Con el mod Attached Storage abastece a ese edificio. Los transportistas lo llenan a través de ese edificio.', '"Seco, ordenado y a mano."'),
        "RoofCrate": ('Caja de tejado', 'Una caja de almacenaje con tapa sobre un patín de madera, colocada en el tejado de un edificio. Guarda 40 bienes en caja (comida, engranajes y más). Con el mod Attached Storage abastece al edificio de debajo. Los transportistas la llenan a través de ese edificio.', '"El desván, pero fuera."'),
        "RoofLogRack": ('Leñero de tejado', 'Troncos y tablones apilados entre calzos de madera sobre el tejado de un edificio. Guarda 40 bienes apilables (troncos, tablones, tierra, metal). Con el mod Attached Storage abastece al edificio de debajo. Los transportistas lo llenan a través de ese edificio.', '"Leña con vistas."'),
        "UndergroundLarder": ('Despensa subterránea', 'Un sótano de piedra de una casilla para bienes en caja (comida, engranajes y más), cerrado con una trampilla plana de madera a ras del suelo. Guarda 100. Constrúyela bajo un edificio: con el mod Attached Storage abastece al edificio de encima. Los transportistas la llenan a través de ese edificio.', '"Bastante fresca para las bayas, bastante oscura para los secretos."'),
        "UndergroundBin": ('Foso subterráneo', 'Un foso de una casilla revestido de madera para bienes apilables (troncos, tablones, tierra, metal), cerrado con una trampilla plana a ras del suelo. Guarda 100. Constrúyelo bajo un edificio: con el mod Attached Storage abastece al edificio de encima. Los transportistas lo llenan a través de ese edificio.', '"Lejos de la vista, lejos de la lluvia."'),
        **{f"{k}Store{x}x{y}x{z}": (f"{name} {x}×{y}×{z}", f"{what} Guarda {30 * x * y * z}. Con el mod Attached Storage abastece al edificio que toca. Los transportistas lo llenan a través de ese edificio.", flav)
           for k, name, what, flav in (("Tank", "Depósito", "Depósitos redondos para líquidos (agua, extracto, sirope y más).", '"Mide dos veces, vierte una."'),
                                       ("Crate", "Almacén de cajas", "Cajas y sacos apilados para bienes en caja (comida, engranajes y más).", '"Un sitio para cada cosa."'),
                                       ("Rack", "Estante de troncos", "Un estante de madera para bienes apilables (troncos, tablones, tierra, metal).", '"Apilado, no esparcido."'))
           for x, y, z in SIZED_STORES},
        "SideCistern": ('Tanque lateral', 'Un depósito de agua alto y redondo que se apoya en la pared de un edificio, con un tubo de alimentación abajo. Guarda 150. Gira su parte plana hacia el edificio. Con el mod Attached Storage abastece a ese edificio. Los transportistas lo llenan a través de ese edificio.', '"Como un bebedero para un hámster muy grande."'),
        "RoofCistern": ('Cisterna de tejado', 'Un depósito de agua de una casilla, sobre patas, que se coloca en el tejado de un edificio. Guarda 100. Con el mod Attached Storage abastece al edificio de debajo. Los transportistas lo llenan a través de ese edificio.', '"La gravedad hace de fontanera."'),
        "UndergroundCistern": ('Cisterna subterránea', 'Un pozo revestido de una casilla para líquidos: Agua, Extracto, Antídoto y más. Guarda 100. Constrúyelo bajo un edificio: con el mod Attached Supply abastece al edificio de encima. Los transportistas lo llenan a través de ese edificio.', '"Fresca, oscura y siempre llena. Ojalá."'),
        "WallTrellis": ('Pared de celosía', 'Una celosía con enredaderas a través de la que se ve. Cabe dentro del Gimnasio castor y de la Sala al aire libre. Solo decorativo.', '"Las plantas la sostienen. Probablemente."'),
        "RoofGable": ('Techo a dos aguas', 'Un techo inclinado para poner sobre un edificio preparado para techos (Gimnasio castor, Sala al aire libre, Casa de baños). Satisface la necesidad de Techo cerca, como los techos del juego. Cámbialo por otro techo cuando quieras.', '"Clásico. Escurre la lluvia y guarda secretos."'),
        "RoofHip": ('Techo a cuatro aguas', 'Un techo de cuatro lados con remate, para edificios preparados para techos. Satisface la necesidad de Techo cerca, como los techos del juego.', '"Inclinado por todos lados, para que ningún lado se sienta excluido."'),
        "RoofTent": ('Techo de carpa', 'Un techo redondo de lona con bandera, para edificios preparados para techos. Satisface la necesidad de Techo cerca, como los techos del juego.', '"Parece una feria. Es una feria."'),
        "RoofSawtooth": ('Techo de diente de sierra', 'Un techo de taller con tres franjas de vidrio que brillan de noche, para edificios preparados para techos. Satisface la necesidad de Techo cerca, como los techos del juego.', '"Más luz dentro, más estilo fuera."'),
        "RoofGarden": ('Techo jardín', 'Un techo plano con arbustos y un banco, para edificios preparados para techos. Satisface la necesidad de Techo cerca, como los techos del juego.', '"Crecer hacia arriba, no hacia los lados."'),
        "OpenWard": ('Sala al aire libre', 'Una sala de campaña barata: camas bajo pequeños toldos al aire libre, para ver cómo se curan tus castores. Solo trata heridas, el doble de rápido que una Cama médica, hasta cuatro castores, y no necesita medicina. Su techo plano puede llevar un techo o caminos.', '"El aire fresco es media cura."'),
        "Hospital": ('Hospital', 'Una sala con seis camas: el siguiente paso después de la Cama médica. Cura las heridas el doble de rápido y también trata la contaminación por agua mala. Folktails: usa Antídoto como medicina. Iron Teeth: usa Extracto como medicina.', '"Reposo, caldo y una enfermera muy estricta."'),
        "Gym": ('Gimnasio castor', 'Todo en uno para el estado físico y el aseo: piedras de afilar dientes, postes rascadores, una silla para pintar colas y una pista para trotar. Una visita afila los dientes y satisface las necesidades de Rascador y Detallista (Iron Teeth: también la de Plaza de ejercicio). Usa Extracto para la pintura.', '"Dientes afilados, espalda limpia, cola elegante. Listo para todo."'),
        "PlanterBench": ('Banco con jardineras', 'Un banco para dos entre dos jardineras. Los castores descansan aquí, y satisface la misma necesidad que un Arbusto.', '"Siéntate entre las hojas y finge que eres un arbusto."'),
    },
}


# Construction bases that exist in game 1.1.2.9 (StreamingAssets Blueprints.zip, ConstructionBases/).
STOCK_BASES = {"ConstructionBase1x1", "ConstructionBase1x2", "ConstructionBase2x2", "ConstructionBase2x3",
               "ConstructionBase2x4", "ConstructionBase3x1", "ConstructionBase3x2", "ConstructionBase3x3",
               "ConstructionBase3x4", "ConstructionBase5x1", "ConstructionBase5x5"}


# Water is only in the Folktails material collection; Iron Teeth crashed on load ("Material Water not found in
# repository", 2026-12-19 22:28). Append the stock asset path so Iron Teeth models can use it too.
MATERIAL_APPENDS = {"IronTeeth": ["Materials/Goods/Water"]}


# Names other Workshop mods also use (checked 2026-12-25). Same path: the game merges both blueprints into one mixed
# building; Picnic Table and Flower Arch with Folktails Village Decor 0.9.1 (3832872210) then crash on toolbar hover
# ("Number of thresholds (1) is not equal to number of stages"). Same template name only: the game throws "Duplicate
# template name" on load. Folktails Village Decor: PicnicTable, FlowerArch, LogBench. Japanese Stone Waterworks
# (3833222532): StoneDam. Castoro Pack (3857785985): StoneLantern. Ferris Wheel (3331500753): FerrisWheel.
# Chimney (3620567731): Chimney. Timber Empires (3814012422): WallBanner.
# These get their own folder, template names and text keys; the old template name stays as a backward-compatible name.
# Keep in step with CLASH in build_models.py.
CLASH = {"PicnicTable", "FlowerArch", "LogBench", "StoneDam", "StoneLantern", "FerrisWheel", "Chimney", "WallBanner"}


def own_name(name):
    return f"DL{name}" if name in CLASH else name


def folder_of(name):
    return f"Buildings/{BUILDINGS[name].get('folder', 'Decoration')}/{own_name(name)}"


def rename_root_node(path, name):
    """Gives the model's root node the file's own name (DL...); Folktails Village Decor's models use the same root names."""
    import zlib
    sys.path.insert(0, os.path.join(os.environ["APPDATA"], "Blender Foundation", "Blender", "4.3", "scripts", "addons",
                                    "timbermesh_blender_plugin"))  # as in check_mod.py
    import model_pb2
    m = model_pb2.Model()
    with open(path, "rb") as fh:
        m.ParseFromString(zlib.decompress(fh.read()))
    root = m.nodes[0]
    if root.name.startswith(name + "."):
        root.name = own_name(name) + root.name[len(name):]
        with open(path, "wb") as fh:
            fh.write(zlib.compress(m.SerializeToString()))


def move_clash_folders():
    """Moves the models of a CLASH building into its own folder under its own file names and drops old blueprints and icons.
    The game also keys on file names: with the 0.31.1 names (own folder, Village Decor's file names) the second of the two
    buildings used in a game threw InvalidCastException in ComponentCache.GetCachedComponent (2026-12-25)."""
    for name in CLASH:
        new = os.path.join(ROOT, folder_of(name))
        for old in (os.path.join(ROOT, f"Buildings/{BUILDINGS[name].get('folder', 'Decoration')}/{name}"), new):
            if not os.path.isdir(old):
                continue
            os.makedirs(new, exist_ok=True)
            for fn in os.listdir(old):
                if fn.endswith(".timbermesh"):
                    own = own_name(name) + fn[len(name):] if fn.startswith(name + ".") else fn
                    os.replace(os.path.join(old, fn), os.path.join(new, own))
                    rename_root_node(os.path.join(new, own), name)
                elif not fn.startswith(own_name(name)):
                    os.remove(os.path.join(old, fn))  # old blueprints and icons; written again under the new names
            if old != new:
                os.rmdir(old)


SLOTS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "slot_counts.json")))  # from build_models


def blueprint(name, f, d):
    n = SLOTS.get(f"{name}.{f}")
    if d.get("capacity") and n is not None and d["capacity"] > n:
        # more visitors than model slots crashes a save on load (FixedSlotManager.ValidateSlots), so cap at the slots
        print(f"CAPACITY {name}.{f}: {d['capacity']} -> {n} (model slots)")
        d = dict(d, capacity=n)
    x, y, z = d["size"]
    base = f"ConstructionBase{x}x{y}"
    if base not in STOCK_BASES:  # the game has no base for some sizes (e.g. 2x1); a missing one crashes the load
        base = "ConstructionBase1x1"
    folder = folder_of(name)
    bp = {
        "BuildingSpec": {"SelectionSoundName": d.get("sound", "Default"), "LoopingSoundName": "",
                         "BuildingCost": [{"Id": i, "Amount": a} for i, a in d["cost"]],
                         "ScienceCost": d["science"], "PlaceFinished": False,
                         "FinishableWithBeaversOnSite": d.get("finishable_on_site", False), "DrawRangeBoundsOnIt": False},
        "BuildingModelSpec": {"FinishedModelName": "#Finished", "UnfinishedModelName": "#Unfinished",
                              "FinishedUncoveredModelName": "", "UndergroundModelName": "",
                              "ConstructionModeModel": "Finished", "UndergroundModelDepth": 0},
        "TemplateSpec": {"TemplateName": f"{own_name(name)}.{f}",
                         "BackwardCompatibleTemplateNames": [f"{name}.{f}"] if name in CLASH else [],
                         "RequiredFeatureToggle": "", "DisablingFeatureToggle": ""},
        "BlockObjectSpec": {"Size": {"X": x, "Y": y, "Z": z}, "Blocks": tall_blocks(x, y, z, d),
                            "Entrance": entrance(d),
                            "BaseZ": 0, "Overridable": False, "Flippable": d.get("flippable", True)},
        "PlaceableBlockObjectSpec": {"ToolGroupId": d.get("group", "Decoration"), "ToolOrder": d["order"], "ToolShape": "Square",
                                     "Layout": d.get("layout", "Single"),
                                     "CustomPivot": {"HasCustomPivot": False, "Coordinates": {"X": 0.0, "Y": 0.0, "Z": 0.0}},
                                     "CanBeAttachedToTerrainSide": False, "DevModeTool": False},
        "LabeledEntitySpec": {"DisplayNameLocKey": f"Building.{own_name(name)}.DisplayName",
                              "DescriptionLocKey": f"Building.{own_name(name)}.{f}.Description",
                              "FlavorDescriptionLocKey": f"Building.{own_name(name)}.FlavorDescription",
                              "Icon": f"{folder}/{own_name(name)}{f}Icon"},
        "ConstructionSiteProgressVisualizerSpec": {"ProgressThresholds": [0.0]},
        "Children": {
            "#Finished": {"TimbermeshSpec": {"Model": f"{folder}/{own_name(name)}.{f}.Model"},
                          "CollidersSpec": {"BoxColliders": d["colliders"], "SphereColliders": [], "CapsuleColliders": []}},
            "#Unfinished": {"Children": {
                f"{base}#nested": {"BlueprintPath": f"ConstructionBases/{base}/{base}.blueprint"},
                "ConstructionStage0": {
                    "TimbermeshSpec": {"Model": f"{folder}/{own_name(name)}.{f}.ConstructionStage0.Model"},
                    "CollidersSpec": {"BoxColliders": [box(x / 2, 0.05, y / 2, x, 0.1, y)],
                                      "SphereColliders": [], "CapsuleColliders": []}}}},
        },
    }
    needs = d.get("needs_by", {}).get(f) or d.get("needs") or [(d.get("need_by", {}).get(f, d.get("need")), d.get("points", 0))]
    effect = [{"NeedId": e[0], "PointsPerHour": e[1], "SatisfyToMaxValue": len(e) > 2 and e[2]} for e in needs]
    slots = d.get("slots_by", {}).get(f) or d.get("slots") or [d.get("slot", ("Seat", "Sitting"))]
    if d.get("kind") in ("attraction", "foodstall"):  # same spec set as the stock seated attractions (Campfire)
        if d["kind"] == "attraction":
            bp["AttractionSpec"] = {"Effects": effect}
        else:  # Hunger street food: eating at a stocked inventory (DecorAndLeisure.Visuals FoodStall)
            bp["DecorAndLeisureFoodStallSpec"] = {"Slots": 3, "AmountPerSlot": 10, "DefaultGood": "Berries"}
        bp.update({
            "FixedSlotManagerSpec": {},
            "TransformSlotInitializerSpec": {"Slots": [{"SlotKeyword": k, "Animation": a, "Inanimate": False,
                                                        "RandomizeYRotation": False, "WaterSlot": False} for k, a in slots]},
            "EnterableSpec": {"OperatingState": "Finished", "LimitedCapacityFinished": True,
                              "CapacityFinished": d["capacity"], "LimitedCapacityUnfinished": False, "CapacityUnfinished": 0},
            "BuildingAccessibleSpec": {"LocalAccess": dict(zip("XYZ", d["access"])), "ForceOneFinalAccess": False},
        })
    elif d.get("kind") == "rest":  # same spec set as the stock Bench
        bp.update({
            "TransformSlotInitializerSpec": {"Slots": [{"SlotKeyword": d["slot"][0], "Animation": d["slot"][1],
                                                        "Inanimate": False, "RandomizeYRotation": False, "WaterSlot": False}]},
            "EnterableSpec": {"OperatingState": "Finished", "LimitedCapacityFinished": True,
                              "CapacityFinished": d["capacity"], "LimitedCapacityUnfinished": False, "CapacityUnfinished": 0},
            "FixedSlotManagerSpec": {}, "RestPlaceSpec": {},
            "BuildingAccessibleSpec": {"LocalAccess": dict(zip("XYZ", d["access"])), "ForceOneFinalAccess": False},
        })
    elif d.get("kind") == "none":  # functional pieces (dams): no aura
        pass
    elif d.get("kind") == "storage":  # stock storage set (SmallTank / SmallPile)
        bp.update(d["storage"])
        # Every stockpile needs both specs (InventoryNeedBehavior.OnEnterFinishedState throws a NullReference without)
        # and BuildingAccessible needs a BlockObjectSpec entrance (InvalidOperationException on load without), so the
        # attached storages keep one; the Attached Storage mod closes their own deliveries so haulers go through the host.
        bp["EnterableSpec"] = {"OperatingState": "Finished", "LimitedCapacityFinished": False, "CapacityFinished": 0,
                               "LimitedCapacityUnfinished": False, "CapacityUnfinished": 0}
        bp["BuildingAccessibleSpec"] = {"LocalAccess": dict(zip("XYZ", d.get("access") or (0.5, 0.5, 0.0))),
                                        "ForceOneFinalAccess": False}
        if d.get("underground"):  # same spec set as the stock UndergroundPile, scaled to its footprint
            # Stackable so the building above counts as standing on it, whether or not the game keeps the ground voxel
            bp["BlockObjectSpec"]["Blocks"] = [dict(b, Underground=True) for b in blocks(x * y, "None", "Ground", "BlockObject")] + \
                blocks(x * y, "Floor", "Any")  # ground-level block: the game builds accesses from base-level occupied blocks (empty bounds crash), and Floor is the part most buildings leave free
            bp["BlockObjectSpec"]["BaseZ"] = 1
            bp["BuildingModelSpec"].update({"UndergroundModelName": "#Underground", "UndergroundModelDepth": 2})
            bp["BuildingTerrainCutoutSpec"] = {"CutoutTiles": [{"X": i, "Y": j, "Z": 1} for i in range(x) for j in range(y)]}
            bp["MapBottomGroundCutoffSpec"] = {"Targets": [f"{name}.{f}.Model"]}
            bp["UndergroundDepthDescriberSpec"] = {"Depth": 2}
            bp["Children"]["#Underground"] = {"TimbermeshSpec": {"Model": f"{folder}/{name}.{f}.Underground"}}
            # BuildingModel always disables #Underground colliders and, while unfinished or blocked, #Finished ones too
            # (Timberborn.Buildings.BuildingModel.ToggleModelVisibility), so in the layer view nothing was clickable.
            # A collider-only child it doesn't manage keeps the shaft selectable at every layer (stock Lever does the same).
            # it pokes 0.1 above ground: the selection raycast only counts hits closer than the terrain it picks
            bp["Children"]["#Selector"] = {"CollidersSpec": {"BoxColliders": [box(x / 2, -0.45, y / 2, x, 1.1, y)],
                                                             "SphereColliders": [], "CapsuleColliders": []}}
    else:
        bp.update({"RangedEffectBuildingSpec": {"EffectRadius": d["radius"]},
                   "ContinuousEffectBuildingSpec": {"Effects": effect}})
    # Each need uses the same supply its stock building uses; consumes_by sets it per faction.
    consumes = d.get("consumes_by", {}).get(f) or d.get("consumes")
    if consumes:  # stock Sauna / MudBath good-consuming attraction set
        bp["GoodConsumingAttractionSpec"] = {}
        bp["GoodConsumingBuildingSpec"] = {"FullInventoryWorkHours": SUPPLY_HOURS, "ConsumedGoods": [
            {"GoodId": g, "GoodPerHour": r} for g, r in consumes]}
        # the model's supply stores show 1-3 steps of goods for the real stock (DecorAndLeisure.Visuals SupplyLevels)
        bp["DecorAndLeisureSupplyLevelsSpec"] = {"GoodIds": [g for g, r in consumes], "Steps": 3}
    if name in ROOF_SPLIT and not (name == "Lookout" and f != "Folktails"):  # Iron Teeth lookout has no roof
        bp["UncoveredModelSwitcherSpec"] = {"FullModelName": "#RoofMisc", "UncoveredModelName": "#RoofUncoveredMisc"}
    if d.get("power"):  # stock MudBath / Carousel power set; shafts connect under every ground tile and at the edges
        bp.update({"MechanicalBuildingSpec": {}, "MechanicalConnectorTargetSpec": {}, "EnterableIlluminatorSpec": {},
                   "MechanicalNodeSpec": {"PowerOutput": 0, "PowerInput": d["power"], "IsShaft": False},
                   "TransputProviderSpec": {"Transputs": transputs(x, y), "IgnoreRotation": False}})
        if consumes:
            bp["PoweredGoodConsumingBuildingSpec"] = {}
    if d.get("roof"):  # flat roof others can build on, like the stock Barrack
        bp["BlockObjectNavMeshSettingsSpec"] = {"NoAutoWalls": False, "GenerateFloorsOnStackable": True, "EdgeGroups": [],
                                                "UnblockedCoordinates": [], "BlockedEdges": []}
    if d.get("entrance"):  # dirt between the path and the building, as on the stock Bench
        bp["DrivewayModelsSpec"] = {"Driveways": [{"Driveway": "LongCenter" if name in LONG_DRIVEWAY else "NarrowCenter",
                                                   "HasCustomCoordinates": False, "CustomCoordinates": {"X": 0, "Y": 0, "Z": 0},
                                                   "CustomDirection": "Down", "DrivewayMode": "Unidirectional"}]}
    wall_rules(name, bp)
    if name in EXTRA_DIRT:  # path dirt beyond the entrance: (outside tile, direction); DecorAndLeisure.Visuals draws it
        cells = []
        for (ox, oy), way in EXTRA_DIRT[name]:
            bp.setdefault("DrivewayModelsSpec", {"Driveways": []})["Driveways"].append(
                {"Driveway": "LongCenter" if name in LONG_DRIVEWAY else "NarrowCenter", "HasCustomCoordinates": True,
                 "CustomCoordinates": {"X": ox, "Y": oy, "Z": 0}, "CustomDirection": way, "DrivewayMode": "Unidirectional"})
            dy = 1 if way == "Down" else -1
            cells += [{"X": ox, "Y": oy, "Z": 0}, {"X": ox, "Y": oy + dy, "Z": 0}]
        bp["DecorAndLeisureExtraPathDirtSpec"] = {"Cells": cells}
    bp.update(d.get("extra", {}))
    bp.update(d.get("extra_by", {}).get(f, {}))
    return bp


# open ground up to 0.8 deep behind the entrance: the long driveway; everything else gets the 0.5 deep one
LONG_DRIVEWAY = {"BerryStall", "TonicBar", "SwingSet", "MudRing"}
FRONT2 = [((1, -1), "Down")]  # the second front tile of a two wide building
EXTRA_DIRT = {**{n: FRONT2 for n in ("BenchRow", "PlanterBench", "SwingSet", "BerryStall", "TonicBar", "AromaLounge",
                                      "RooftopGarden")},
              "PicnicTable": FRONT2 + [((0, 2), "Up"), ((1, 2), "Up")],  # benches on both sides
              "Baobab": [((0, -1), "Down"), ((1, -1), "Down")]}  # a door only: two patches meet in front of it


SOLID_WALLS = {"WallPlank", "WallWindow", "WallTrellis", "WallBanner", "DLWallBanner"}  # beavers can't cross
DRAG_WALLS = SOLID_WALLS | {"WallDoor", "WallArch", "CarvedDam", "StoneDam", "DLStoneDam", "DamPlanter"}


def wall_rules(name, bp):
    """Walls drag like paths (WallDrag.cs turns them side by side); solid panels block their tile side (both floors) and refuse path tiles (visuals Walls.cs)."""
    if name in DRAG_WALLS:
        bp["PlaceableBlockObjectSpec"]["Layout"] = "TwoSegmentLine"
    if name in SOLID_WALLS:
        edges = []
        for z in (0, 1):
            a, b = {"X": 0, "Y": 0, "Z": z}, {"X": 0, "Y": -1, "Z": z}
            edges += [{"Group": "", "Start": s, "End": e} for s, e in ((a, b), (b, a))]
        bp["BlockObjectNavMeshSettingsSpec"] = {"NoAutoWalls": False, "GenerateFloorsOnStackable": False,
                                                "EdgeGroups": [], "UnblockedCoordinates": [], "BlockedEdges": edges}
        bp["DecorAndLeisureSolidWallSpec"] = {}


def transputs(x, y):
    out = []
    for i in range(x):
        for j in range(y):
            dirs = [n for n, c in (("Down", j == 0), ("Left", i == 0), ("Up", j == y - 1), ("Right", i == x - 1)) if c]
            out.append({"Coordinates": {"X": i, "Y": j, "Z": 0}, "Directions": ", ".join(dirs + ["Bottom"]),
                        "ReverseRotation": False})
    return out


def tall_blocks(x, y, z, d):
    below = d.get("below", "GroundOrStackable")
    st = d.get("stackable", "None")
    if z == 1:
        return blocks(x * y, d["occupations"], below, st)
    # stock 1x1x2 decor (BeaverStatue, Lantern): lower block as given, upper block sits on it
    upper = blocks(x * y * (z - 1), d.get("upper", "Floor, Bottom, Path, Middle"), "Any")
    if d.get("roof"):  # top layer: stackable like the stock Barrack, so buildings and paths go on the roof
        upper[-x * y:] = blocks(x * y, d.get("roof_occ", "All"), "Any", "BlockObject")
    return blocks(x * y, d["occupations"], below, st) + upper


def entrance(d):
    e = d.get("entrance")
    return {"HasEntrance": bool(e), "Coordinates": dict(zip("XYZ", e or (0, 0, 0)))}


def write(path, obj):
    full = os.path.join(ROOT, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, indent=2, ensure_ascii=False)


CHILD_ANIMATIONS = {"Dancing", "Detailing", "Exercising", "Floating", "FloatingSleeping", "ForcedIdle", "ForcedSwimming",
                    "Jumping", "Massaging", "Punching", "Scratching", "Showering", "Sitting", "Sleeping", "Stepping",
                    "Swimming", "Swinging", "Walking", "Working"}


# Own toolbar group, used only when Better Toolbar is missing (toolbar-group/ToolbarGroup.cs moves the buildings there;
# blueprints keep the game's groups).
GROUP_NAME = {"enUS": "More Leisure & Decor", "esES": "Decoración y ocio"}


def group_icon(raw):
    """Group icon in the mod's style B: a tree, a bench and a lamp traced together from their own part maps, so it
    matches no single building icon. Written to Sprites/DecorAndLeisure/ToolGroup.png with the leaf marker."""
    from PIL import Image
    import sketch_icons, stamp_marker
    canvas = Image.new("RGBA", (448, 448), (0, 0, 0, 0))
    for name, scale, at in (("AncientOak", 0.85, (0, 40)), ("PathLamp", 0.95, (330, 95)), ("LogBench", 0.75, (185, 300))):
        part = Image.open(os.path.join(raw, f"{name}FolktailsIds.png")).convert("RGBA")
        part = part.crop(part.getbbox())
        part = part.resize((round(part.width * scale), round(part.height * scale)), Image.NEAREST)
        canvas.alpha_composite(part, at)
    ids = os.path.join(raw, "ToolGroupIds.png")
    canvas.save(ids)
    sketch_icons.sketch(ids, os.path.join(raw, "ToolGroupSketch.png"))
    os.makedirs(os.path.join(ROOT, "Sprites/DecorAndLeisure"), exist_ok=True)
    stamp_marker.stamp("decor", os.path.join(raw, "ToolGroupSketch.png"), os.path.join(ROOT, "Sprites/DecorAndLeisure/ToolGroup.png"))
    write("Sprites/DecorAndLeisure/ToolGroup.png.meta.json",
          {"generateMipmap": True, "mipmapCount": -1, "ignoreMipmapLimits": True, "textureFormat": "RGB32"})


# Package Animation files (optional mod). The wheel turns one way and each gondola the other, so gondolas stay upright.
MOTION = {
    "FerrisWheel": {"Buildings": ["DLFerrisWheel"], "Parts": [
        {"Node": node, "When": "Inside", "Turn": {"X": 0.0, "Y": 0.0, "Z": z}, "Repeats": "Round", "Every": 10.0}
        for node, z in [("#FerrisRotorMisc", 360.0)] + [(f"#FerrisCart{k}Misc", -360.0) for k in range(8)]]},
    "WallDoor": {"Buildings": ["WallDoor"], "Parts": [{"Node": "#DoorLeaf", "Turn": {"X": 0.0, "Y": 95.0, "Z": 0.0}}],
                 "Opens": 0.4, "Closes": 0.8, "OpenSound": "Environment.PackageAnimation.WoodOpen",
                 "CloseSound": "Environment.PackageAnimation.WoodClose"},
}


def main():
    move_clash_folders()
    write("manifest.json", {"Name": "More Leisure & Decor", "Version": "0.44.4", "Id": "Isaac.DecorAndLeisure",
                            "MinimumGameVersion": "1.1.2.9",
                            "Description": "Extra decorative and leisure buildings for both factions.",
                            # the package mods it uses are required
                            "RequiredMods": [{"Id": "Harmony", "MinimumVersion": "2.4.1"},
                                             # building animations (bathe, wallow, sweat, claw, eat)
                                             {"Id": "LocalAI.BeaverKit", "MinimumVersion": "0.8.1.0"},
                                             # turns the Ferris Wheel and swings the Door Wall
                                             {"Id": "LocalAI.PackageAnimation", "MinimumVersion": "0.2.0.2"}],
                            # List Better Toolbar as optional where its sub-groups apply
                            "OptionalMods": [{"Id": "LocalAI.TimberbornBetterToolbar", "MinimumVersion": "0.6.8.0"}]})
    for name, spec in MOTION.items():
        write(f"PackageAnimation/DecorAndLeisure.{name}.blueprint.json", {"PackageAnimationBuildingsSpec": spec})
    # Beaver Kit action files (Beaver Kit is required); sources in beaver-actions
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "beaver-actions")
    for fn in sorted(os.listdir(src)):
        with open(os.path.join(src, fn), encoding="utf-8") as fh:
            write(f"BeaverActions/{fn}", json.load(fh))
    for f in FACTIONS:
        paths = []
        for name, d in BUILDINGS.items():
            p = f"{folder_of(name)}/{own_name(name)}.{f}.blueprint"
            write(p + ".json", blueprint(name, f, with_metal(name, f, balanced(name, f, d))))
            paths.append(p)
        if f in NEED_APPENDS:
            write(f"NeedCollections/NeedCollection.{f}.blueprint.json",
                  {"NeedCollectionSpec": {"CollectionId": f, "Needs#append": NEED_APPENDS[f]}})
        if f in MATERIAL_APPENDS:  # stock materials the faction's own collection lacks (check_mod check 9)
            write(f"MaterialCollections/MaterialCollection.{f}.blueprint.json",
                  {"MaterialCollectionSpec": {"CollectionId": f, "Materials#append": MATERIAL_APPENDS[f]}})
        write(f"TemplateCollections/TemplateCollection.Buildings.{f}.blueprint.json",
              {"TemplateCollectionSpec": {"CollectionId": f"Buildings.{f}", "Blueprints#append": paths}})
    import stamp_marker  # shared per-mod toolbar marker (green leaf for Decor), stamped on the raw icon renders
    import sketch_icons
    raw = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon_raw")
    for name in BUILDINGS:  # trace each model's part map into a tan line sketch, like the stock toolbar icons
        for f in FACTIONS:
            sketch_icons.sketch(os.path.join(raw, f"{name}{f}Ids.png"), os.path.join(raw, f"{name}{f}Sketch.png"))
    for name in BUILDINGS:
      for f in FACTIONS:
        stamp_marker.stamp("decor", os.path.join(raw, f"{name}{f}Sketch.png"),  # stock-style line sketch (sketch_icons.py)
                           os.path.join(ROOT, f"{folder_of(name)}/{own_name(name)}{f}Icon.png"))
        write(f"{folder_of(name)}/{own_name(name)}{f}Icon.png.meta.json",
              {"generateMipmap": True, "mipmapCount": -1, "ignoreMipmapLimits": True, "textureFormat": "RGB32"})
    group_icon(raw)
    import csv
    for lang, texts in LOC.items():
        texts = {n: t for n, t in texts.items() if n not in MOVED_TO_ATTACHED_STORAGE}
        full = os.path.join(ROOT, "Localizations", f"{lang}.csv")
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["ID", "Text", "Comment"])
            for name, (disp, desc, flavor) in texts.items():
                w.writerow([f"Building.{own_name(name)}.DisplayName", disp, ""])
                for f in FACTIONS:
                    w.writerow([f"Building.{own_name(name)}.{f}.Description", faction_text(desc, f), ""])
                w.writerow([f"Building.{own_name(name)}.FlavorDescription", flavor, ""])
            w.writerow(["DecorAndLeisure.ToolGroup", GROUP_NAME[lang], ""])
    # self-check: every model and icon a blueprint points to exists
    for f in FACTIONS:
        for name in BUILDINGS:
            bp = json.load(open(os.path.join(ROOT, f"{folder_of(name)}/{own_name(name)}.{f}.blueprint.json"), encoding="utf-8"))
            refs = [bp["Children"]["#Finished"]["TimbermeshSpec"]["Model"] + ".timbermesh",
                    bp["Children"]["#Unfinished"]["Children"]["ConstructionStage0"]["TimbermeshSpec"]["Model"] + ".timbermesh",
                    bp["LabeledEntitySpec"]["Icon"] + ".png"]
            nested = bp["Children"]["#Unfinished"]["Children"]
            for k, v in nested.items():
                if "BlueprintPath" in v:
                    assert v["BlueprintPath"].split("/")[1] in STOCK_BASES, f"{name}: unknown base {v['BlueprintPath']}"
            for r in refs:
                assert os.path.isfile(os.path.join(ROOT, r)), f"missing {r}"
            assert not ("MechanicalNodeSpec" in bp and "WaterObjectSpec" in bp), f"{name}: power + WaterObjectSpec crashes"
            # Children enter attractions too, and a slot animation their animator lacks crashes the game
            # (KeyNotFoundException 'ForcedWalking' in PatrollingSlot, 0.30.0). Parameters read from the
            # BeaverChild TimbermeshAnimatorControllerSpec in resources.assets, game 1.1.2.9.
            for spec in ("TransformSlotInitializerSpec", "PatrollingSlotInitializerSpec"):
                for sl in bp.get(spec, {}).get("Slots", bp.get(spec, {}).get("PatrollingSlots", [])):
                    assert sl["Animation"] in CHILD_ANIMATIONS, f"{name}: slot animation {sl['Animation']} crashes for children"
            # Our models carry no Animator: EnterableAnimationController.UpdateAnimatorState then throws an NRE on every
            # speed change while a beaver is inside (seen in game, 2026-12-20).
            # F (flip) must work on every building; stock attractions (Carousel, Sauna, Lido) flip too.
            assert bp["BlockObjectSpec"]["Flippable"], f"{name}: not flippable"
            assert "EnterableAnimationControllerSpec" not in bp, f"{name}: EnterableAnimationControllerSpec needs an animated model"
    print("OK")


main()
