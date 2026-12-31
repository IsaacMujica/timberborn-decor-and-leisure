"""Part maps for toolbar icons: only the parts that read at 112 px, one flat colour per group, so the traced sketch stays clean.
The automatic map (render_icon in build_models.py) draws every rope, stake and cup, which turns to mush at that size.
Run: blender -b decor_models.blend --python icon_parts.py -- <icon_raw dir> [Name...], then sketch_icons.py and stamp_marker.py."""
import colorsys
import re
import sys

import bpy
from mathutils import Vector

out, only = sys.argv[sys.argv.index("--") + 1], sys.argv[sys.argv.index("--") + 2:]
# pattern -> group name (\1 = its number); None = every part on its own
ICONS = {
    ("HotSpring", "IronTeeth"): [("Wall|Sill", "wall"), ("Coping", None), ("Stile", None), ("Water$|PoolBed", "pool"), ("Boiler|Hoop|Flue", "boiler"), ("HotPipe|Pour", "pipe"),
                                 ("ScreenPanel|ScreenTop", "screen"), ("ScreenPost", None), ("Step|Board|Fascia|Bearer", "deck"), ("Grab", None), (r"(LampPost|Lantern)(\d)", r"lamp\2")],
    ("StoryCircle", "Folktails"): [("Ground", None), ("Bench", None), (r"Back", None), ("Hearth", None), ("Stump", None), ("StoryLamp", "lamp")],
    ("StoryCircle", "IronTeeth"): [("Floor", "floor"), ("Seat", None), (r"Back\d", None), ("Drum", "drum"), ("StoryLamp", "lamp"), (r"Post(Lamp)?(\d)", r"post\2")],
    ("MudRing", "Folktails"): [(r"Post\d", None), ("Log|SideLog", None), ("Mud|Lump", "mud"), ("Rope", "rope"), (r"Bench\d", None), ("Sign$", None), ("SignPost", None)],
    ("MudRing", "IronTeeth"): [(r"Post(Cap)?(\d)", r"post\2"), (r"Wall|Side", None), ("Coping", None), ("Mud|Lump", "mud"), ("Rope", "rope"), (r"Bench\d", None), (r"Bell$|BellRim", "bell"), ("BellPost|BellBeam", "frame")],
    ("MushroomRing", "Folktails"): [("Mound", None), ("Stem|Gill", "stem"), ("Cap", None), ("Wart", "wart"), ("Log", "log"), ("Rock", None)],
    ("MushroomRing", "IronTeeth"): [("Front|SideLow|Back|SideHigh|Mid", None), ("Stile", None), ("BedLow", None), ("BedHigh", None), ("Stem|Gill", "stem"), ("Cap", None), ("Pipe", None), ("Nozzle", None)],
    ("RooftopGarden", "Folktails"): [("Floor", "floor"), (r"Bed(\d)", r"bed\1"), ("Soil", None), ("Plant", None), ("Stool", None), ("Table$", None), ("TableLeg", None)],
    ("RooftopGarden", "IronTeeth"): [("Floor", "floor"), ("TroughStrap", None), ("Trough", "trough"), ("Clip", None), (r"Stool\d", None), ("DrumTop", None), ("Drum$", None), (r"Rail\w*?(\d)", r"rail\1")],
    ("ScratchingPost", "Folktails"): [("Base", None), ("Trunk", None), ("Fork", None), ("Rope", "rope"), ("Rock", None), ("Tuft", None)],
    ("ScratchingPost", "IronTeeth"): [("Base", None), ("Upright", None), ("Foot", None), ("Crossbar", None), ("Bristle", None)],
    ("PorchSwing", "Folktails"): [("Foot", None), ("Post", None), ("Brace", None), ("Roof", "roof"), ("Slat", "seat"), ("BackSlat", None), (r"Arm\d", None), ("Rope", None)],
    ("PorchSwing", "IronTeeth"): [("Foot", None), ("Post", None), ("Brace", None), (r"Roof", None), ("Slat", "seat"), ("BackSlat", None), (r"Arm\d", None), ("Rope", None)],
    ("SwingSet", "Folktails"): [("Leg", None), ("TopBeam", None), ("Lash", None), ("Tie", None), ("Rope", "rope"), ("Seat", None), ("Bush", "bush")],
    ("SwingSet", "IronTeeth"): [("Leg", None), ("TopBeam", None), ("Plate", None), ("Tie", None), ("Rope", "rope"), ("Seat", None), ("Pad", None)],
    ("PicnicTable", "Folktails"): [("Leg", None), (r"Top\d", None), ("Bench", None), ("Basket|Fruit", "basket"), ("Jug", None)],
    ("PicnicTable", "IronTeeth"): [("Leg|Foot|Head", None), (r"Top\d", None), ("Bench", None), ("Lamp", "lamp"), ("Tool", "tool")],
    ("CarvedTotem", "Folktails"): [("Rock", None), ("Trunk", None), ("Brow", None), ("Snout", None), ("Eye", None), ("Ear", None), ("Tail$", None), ("Arm", None)],
    ("CarvedTotem", "IronTeeth"): [("Plinth", None), ("Core", None), ("Cog", None), ("Hub", None), ("Neck", None), ("Head|Brow", "head"), ("Jaw", None), ("Tooth", None), ("Eye", None), ("Ear", None), ("Antenna", "ant")],
    ("StoneDam", "Folktails"): [("Block", None), ("Core", None), ("Cap", None)],
    ("StoneDam", "IronTeeth"): [("Block", None), ("Core", None), ("Cap", None), ("Rib", None), ("Strap", None)],
    ("LogBench", "Folktails"): [("Sill", None), ("SeatLog", None), ("BackPost", None), ("Back$", None), ("Mush", "mush")],
    ("LogBench", "IronTeeth"): [(r"(Foot|Front|Rear|Bearer|Arm)(\d)", r"side\2"), (r"Seat\d", None), (r"Back\d", None)],
    ("BenchRow", "Folktails"): [("Sill", None), (r"Seat\d", None), ("BackPost", None), ("Back", None), ("ArmPost|Arm", None)],
    ("BenchRow", "IronTeeth"): [(r"(Foot|Front|Rear|Bearer|Arm)(\d)", r"side\2"), (r"Seat\d", "seat"), (r"Back\d", None), ("Plate", None)],
    ("PlanterBench", "Folktails"): [("Leg", None), (r"Seat\d", "seat"), ("BackPost", None), (r"Back\d", None), ("Tub", None), ("Bush", None), ("Flower", None)],
    ("PlanterBench", "IronTeeth"): [("Leg", None), (r"Seat\d", "seat"), ("BackPost", None), (r"Back\d", None), (r"(Panel|Rim)(\d)", r"box\2"), ("Corner", None), ("Hedge", None)],
    ("StoneLantern", "Folktails"): [("Tier", None), ("Rock0", None), ("LampStile", None), ("LampFloor", None), ("LampGlow", None), ("LampHat", None)],
    ("StoneLantern", "IronTeeth"): [("Plate", None), ("Flange", None), ("Pipe", None), ("Collar", None), ("Seat", None), ("LampGlow", None), ("LampShade|LampKnob", "shade")],
    ("RoofLantern", "Folktails"): [("Skid", None), ("Deck", None), ("Post", None), ("Brace", None), ("LampStile", None), ("LampFloor", None), ("LampGlow", None), ("LampHat", None)],
    ("RoofLantern", "IronTeeth"): [("Plate", None), ("Flange", None), ("Pipe", None), ("Collar", None), ("Stay", None), ("LampGlow", None), ("LampShade|LampKnob", "shade")],
    ("Chimney", "Folktails"): [("Stone", None), ("Crown", "crown"), (r"Pot\d", None), ("PotSoot", None), ("Hat$", None)],
    ("Chimney", "IronTeeth"): [("Firebox", None), ("Corner", None), ("Lid", None), ("Hatch", None), ("Flue$", None), ("Ring", None), ("Hat$", None), ("SideFlue|SideCap", "side")],
    ("StreetPillar", "Folktails"): [("Shaft", None), ("Rope(A|B)", r"rope\1"), ("Capital", None), ("Body", None), ("Head|Ear|Muzzle", "head"), ("Nose|Eye", None), ("Arm", None), ("Carve", None)],
    ("StreetPillar", "IronTeeth"): [("Plinth", None), ("Shaft", None), ("Band", None), ("Capital", None), ("Body", None), ("Head|Ear", "head"), ("Muzzle", None), ("Eye", None), ("PlateMark|Plate", None), ("Bib", None)],
    ("PathLamp", "Folktails"): [("Post", None), ("Rock", None), ("Arm|Hook", "arm"), ("Knee", None), ("LampStile", None), ("LampFloor", None), ("LampGlow", None), ("LampHat", None)],
    ("PathLamp", "IronTeeth"): [("Plate", None), ("Post", None), ("Clamp", None), ("Arm|Hook", "arm"), ("LampGlow", None), ("LampShade|LampKnob", "shade")],
    ("TwinLamp", "Folktails"): [("Post|Top", "post"), ("Rock", None), ("Cross", None), ("Hook", None), ("Knee", None), (r"Lamp\dStile", None), (r"Lamp\dFloor", None), (r"Lamp\dGlow", None), (r"Lamp\dHat", None)],
    ("TwinLamp", "IronTeeth"): [("Plate", None), ("Post", None), ("Clamp|Top", None), (r"(Arm|Hook)(\d)", r"arm\2"), (r"Lamp\dGlow", None), (r"Lamp(\d)(Shade|Knob)", r"shade\1")],
    ("BannerPole", "Folktails"): [("Pole", None), ("Rock", None), ("Lash", "lash"), ("done#BannerTower", "flag"), ("done#BannerRotor", "rotor")],
    ("BannerPole", "IronTeeth"): [("Base", None), ("Pole", None), ("Clamp", None), ("Stay", None), ("done#BannerTower", "flag"), ("done#BannerRotor", "rotor")],
    ("WallPlank", "Folktails"): [("SillStone", None), ("FramePost", None), ("FrameTop", None), (r"Lash(\d)", r"lash\1"), ("Panel", None), ("MidRail", None), ("BraceLow", None), ("Patch", None)],
    ("WallPlank", "IronTeeth"): [("FrameSill", None), ("FramePost", None), ("Inlay", None), ("FrameTop", None), ("Gusset", None), ("Panel", None), ("MidRail", None), ("Strap", None), ("Hub", None)],
    ("WallWindow", "Folktails"): [("SillStone", None), ("FramePost", None), ("FrameTop", None), (r"Lash(\d)", r"lash\1"), ("Lower|Upper|Flank", None), ("Jamb|Head", None), ("WindowSill", None), ("Glass", None), ("Mullion|Transom", None), ("Shutter", None), ("Batten", None), ("FlowerBox", None), ("Flowers", None), ("Bloom", None)],
    ("WallWindow", "IronTeeth"): [("FrameSill", None), ("FramePost", None), ("Inlay", None), ("FrameTop", None), ("Gusset", None), ("Panel", None), ("Ring$", None), ("RingPaint", None), ("Glass", None), ("Mullion|Transom", None), ("WindowSill", None), ("SillStay", None)],
    ("WallDoor", "Folktails"): [("SillStone", None), ("FramePost", None), ("FrameTop", None), (r"Lash(\d)", r"lash\1"), ("Flank|Above", None), (r"Door\d", "door"), ("Trim|Jamb", "trim"), ("Step", None), ("Hinge", None), ("Knob", None), ("Leaf", None), ("LampGlow", None), ("LampHat", None), ("LampArm", None)],
    ("WallDoor", "IronTeeth"): [("FrameSill", None), ("FramePost", None), ("Inlay", None), ("FrameTop", None), ("Gusset", None), ("Flank|Above", None), (r"Door\d", "door"), ("Trim|Jamb", "trim"), ("Step", None), ("PortRing", None), ("PortGlass", None), ("Belt", None), ("Wheel|Rim", "wheel"), ("LampGlow", None), ("LampHat", None), ("LampArm", None)],
    ("WallArch", "Folktails"): [("SillStone", None), ("FramePost", None), ("FrameTop", None), (r"Lash(\d)", r"lash\1"), ("Above", None), (r"Arch\d", "arch"), ("Key", None), ("Corbel", None), ("Vine", None)],
    ("WallArch", "IronTeeth"): [("FrameSill", None), ("FramePost", None), ("Inlay", None), ("FrameTop", None), ("Gusset", None), ("Above", None), (r"Arch\d", "arch"), ("Key", None), ("Corbel", None)],
    ("WallBanner", "Folktails"): [("SillStone", None), ("FramePost", None), ("FrameTop", None), (r"Lash(\d)", r"lash\1"), ("Panel", None), ("(done)?#WallBanner", "flag"), (r"Rod\d", None), ("RodEnd", None), ("Tie", None)],
    ("WallBanner", "IronTeeth"): [("FrameSill", None), ("FramePost", None), ("Inlay", None), ("FrameTop", None), ("Gusset", None), ("Panel", None), ("(done)?#WallBanner", "flag"), (r"Rod\d", None), ("Clamp", None)],
    ("WallTrellis", "Folktails"): [("SillStone", None), ("FramePost", None), ("FrameTop", None), (r"Lash(\d)", r"lash\1"), ("LathA", None), ("Trough", None), ("Vine", r"vine")],
    ("WallTrellis", "IronTeeth"): [("FrameSill", None), ("FramePost", None), ("Inlay", None), ("FrameTop", None), ("Gusset", None), (r"Bar\d", None), (r"Rod\d", None), ("Trough$", None), ("TroughBand", None), ("Hedge", None)],
    ("LampWall", "Folktails"): [("Core", None), ("Pale", None), ("Belt", None), ("Tie", None), ("Walk", None), ("Rock", None), ("LampPost", None), ("LampStile", None), ("LampFloor", None), ("LampGlow", None), ("LampHat", None)],
    ("LampWall", "IronTeeth"): [("Core", None), ("Buttress", None), ("Plate", None), ("Walk", None), ("LampBase", None), ("LampPost", None), ("LampGlow", None), ("LampShade|LampKnob", "shade")],
    ("DamWall", "Folktails"): [("Core", None), ("Log", None), ("Walk", None), ("Stake", None), ("Rope", None), ("Moss", None), ("Rock", None)],
    ("DamWall", "IronTeeth"): [("Core", None), ("Walk", None), ("Foot", None), ("Pier", None), ("Gate", None), ("Hub|Rim|Spoke", "wheel")],
    ("CarvedDam", "Folktails"): [("Core", None), ("Log", None), ("Cap", None), ("Face|Ear", "head"), ("Muzzle", None), ("Eye|Nose", None), ("Tooth", None), ("Moss", None), ("Rock", None)],
    ("CarvedDam", "IronTeeth"): [("Core", None), ("Cap", None), ("Rib", None), ("Pier|Rivet", "pier"), ("BackRib", None), ("Face|Ear", "head"), ("Muzzle", None), ("Eye|Nose", None), ("Tooth", None)],
    ("DamPlanter", "Folktails"): [("Core", None), ("Stone", None), ("Lip", None), ("Side", None), ("Cleat", None), ("Soil", None), ("Bush", None), ("Bloom", None)],
    ("DamPlanter", "IronTeeth"): [("Core", None), ("Lip", None), ("Foot", None), ("Rib", None), ("Panel", None), ("Soil", None), ("Hedge", None)],
}
# the last forty redrawn (0.39.0): one colour per kind of part, small trim left out
LAST40 = 'WindowPlanter SpiralTopiary BoxwoodBalls Topiary HedgeRow CloudPine ShrubDrift FlowerShrub PlanterBox ClimbingVine GiantRedwood Baobab GreatCedar AncientOak GreatBanyan WeepingWillow StringLights WindChime LanternArch FlowerArch RoofHip RoofGable RoofTent RoofSawtooth RoofGarden Pergola GardenDeck BerryStall TonicBar Lookout Gym MusicPavilion FerrisWheel SaunaCabin AromaLounge BonfireHall MudSpa OpenWard Hospital Bathhouse'
for _n in LAST40.split():
    for _f in ("Folktails", "IronTeeth"):
        ICONS[(_n, _f)] = [(r"(?!Rivet|Rope|Cord|Knot|Bulb|Grape|Bubble|Button)(.*?)[\d_]*$", r"\1")]
CLASH = {"FerrisWheel", "FlowerArch", "PicnicTable", "StoneDam", "LogBench", "StoneLantern", "Chimney", "WallBanner"}  # their models are called DL<Name>
scene = bpy.context.scene
cam = bpy.data.objects.new("IconCam", bpy.data.cameras.new("IconCam"))
scene.collection.objects.link(cam)
cam.data.type = "ORTHO"
scene.camera = cam
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light, scene.display.shading.color_type = "FLAT", "OBJECT"
scene.display.shading.show_shadows = False
scene.render.film_transparent = True
scene.render.resolution_x = scene.render.resolution_y = 448
scene.render.image_settings.file_format, scene.render.image_settings.color_mode = "PNG", "RGBA"
for (name, f), groups in ICONS.items():
    if only and name not in only:
        continue
    coll = bpy.data.collections[f"{'DL' if name in CLASH else ''}{name}.{f}.Model"]
    for c in scene.collection.children:
        c.hide_render = c != coll
    seen, pts = {}, []
    for o in coll.objects:
        if o.type != "MESH":
            continue
        base = o.name.split(".")[0]
        hit = next((m.expand(g) if g else base for pat, g in groups for m in [re.match(pat, base)] if m), None)
        o.hide_render = hit is None or base.startswith("Supply")
        if not o.hide_render:
            k = seen.setdefault(hit, len(seen))
            o.color = (*colorsys.hsv_to_rgb(k * 0.381 % 1, 0.9, 1.0 if k % 2 else 0.45), 1)
            pts += [o.matrix_world @ Vector(v) for v in o.bound_box]
    lo, hi = (Vector([fn(p[i] for p in pts) for i in range(3)]) for fn in (min, max))
    c = (lo + hi) / 2
    cam.data.ortho_scale = (hi - lo).length * 1.02
    side = {"CarvedTotem": 0.35, "BannerPole": 2.0, "LampWall": -0.7}.get(name, 0.7)  # the faces look at the entrance side
    cam.location = c + Vector((side, 1.0, 0.85 if name != "CarvedTotem" else 0.5)).normalized() * 10
    cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = f"{out}/{name}{f}Ids.png"
    bpy.ops.render.render(write_still=True)
