# More Leisure & Decor

Formerly Decor and Leisure. It is the same mod under a new name, so your towns and buildings stay as they are.

More Leisure & Decor is a Timberborn mod with 71 decorations, plants, great trees and leisure buildings for Folktails and Iron Teeth. They use the game's own needs, so beavers enjoy them like stock buildings.

[Steam Workshop page](https://steamcommunity.com/sharedfiles/filedetails/?id=3860155030) · [mod.io page](https://mod.io/g/timberborn/m/decor-and-leisure) · [All my Timberborn mods](https://github.com/IsaacMujica/timberborn-mods)

![Great trees in the Folktails and Iron Teeth styles](screens/08-trees.jpg)

## What it does for players

- 19 leisure buildings, from a Hot Spring to a Ferris Wheel.
- 12 garden plants and great trees.
- 23 decorations.
- Kits with 5 roofs, 6 walls, 5 dams and a walkable deck.
- A model for each faction: rustic timber and thatch for Folktails, riveted metal and heavy beams for Iron Teeth.

## Requirements

- Timberborn 1.1.2.9 or newer
- [Harmony](https://steamcommunity.com/sharedfiles/filedetails/?id=3284904751), [Package Beaver](https://github.com/IsaacMujica/timberborn-package-beaver) 0.8.1.0 or newer and [Package Animation](https://github.com/IsaacMujica/timberborn-package-animation) 0.2.0.2 or newer
- Optional: [Better Toolbar](https://github.com/IsaacMujica/timberborn-better-toolbar) 0.6.8 or newer

**Safe to remove:** save once with 0.30.6 or newer, then remove the mod, and the save still loads. Each finished building becomes the closest base game building of the same type. Put the mod back before saving again and your buildings return. If you save without the mod, the replacements stay. Construction sites are not replaced.

## How it works

This describes version 0.44.4. The mod is made of blueprints and models, plus three small code libraries: one makes it safe to remove, one gives the buildings their own toolbar group, and one (`visuals/`) runs the food stand, the walls, the fire, the entrance paths and the store levels. The last uses Harmony.

### Leisure and wellbeing (19)
- **Water:** Bathhouse (powered, with a roof you can build on), Hot Spring
- **Mud:** Mud Spa, Mud Ring
- **Logs:** Sauna Cabin, Bonfire Hall
- **Power:** Ferris Wheel, Music Pavilion
- **Extract:** Aroma Lounge, Tonic Bar
- **Health:** Hospital (6 beds), Open-Air Ward (the same beds without walls), Beaver Gym (tooth care, scratching, tail paint and a jogging track)
- **Social:** Story Circle, Berry Stall, Lookout (two floors, beavers walk up the stairs), Swing Set, Scratching Post, Rooftop Garden

The Ferris Wheel needs power and turns while beavers ride it. The Tonic Bar serves water too. The Bathhouse and the Sauna Cabin let out steam while beavers are inside, and the Mud Spa bubbles.

The **Berry Stall** is a street-food stand. You pick up to three foods in its panel, haulers bring 10 of each, and hungry beavers eat there.

Every leisure building has a seat or spot for each visitor it allows. Buildings that use goods take the same goods as the stock building for that need, for example Antidote for Folktails and Extract for Iron Teeth in the Hospital. They hold 100 hours of supply, and the goods you see in the building rise and fall in three steps with what is left.

### Plants and great trees (12)
- **Garden plants:** Cloud Pine, Hedge Row, Boxwood Balls, Spiral Topiary, Flowering Shrub, Shrub Drift. Built from logs and planks, like the stock Shrub.
- **Great trees:** Ancient Oak, Baobab, Great Banyan, Great Cedar, Weeping Willow, Giant Redwood. They are four to seven tiles tall, need Dirt for their planting bed, and beautify a wider area.

### Decoration (23)
Planter Box, Garden Pergola, Topiary, Carved Totem, Flower Arch, Mushroom Ring, Wind Chime (turns in the wind), Climbing Vine, Path Lamp, Banner Pole, Street Pillar, Bench Row, Rooftop Planter, Chimney, Garden Lantern, Twin Lamp, Rooftop Lantern, String Lights, Lantern Arch, Log Bench, Picnic Table, Porch Swing, Planter Bench.

### Building kits (17)
- **Roofs (5):** Gable, Hip, Tent, Sawtooth and Garden roofs to put on top of buildings. Each counts as a small rooftop decoration for the beavers next to it.
- **Walls (6):** Plank, Window, Door, Arch, Banner and Trellis panels. Plank, Window, Banner and Trellis block beavers and can't go on paths.
- **Dams (5):** Carved Dam, Dam Wall, Planted Dam, Block Dam, Lamp Wall
- **Paths (1):** Garden Deck, a walkable deck

![Dams and the Garden Deck in both styles](screens/14-dams.jpg)

### Materials
The models name the game's own materials, such as its tree bark, and the game draws them. No game textures are included.

## Settings

None. The buildings have their own group in the toolbar, "More Leisure & Decor". With Better Toolbar installed they stay in the game's groups instead, where its filters sort them. You can mirror each building with F when placing it.

## Works with other mods

- It adds needs to the game's need lists with append files, so other mods that add needs keep working.
- Beavers use their own poses at the Bathhouse, Sauna Cabin, Mud Spa, scratching posts and Berry Stall (Package Beaver).
- It loads without errors next to about 20 other mods in a large save.
- Eight buildings have names that start with DL in the files, because other mods, such as Folktails Village Decor, use the same names: Picnic Table, Flower Arch, Log Bench, Stone Dam, Stone Lantern, Ferris Wheel, Chimney and Wall Banner. Towns saved with the old names keep these buildings.
- When the toolbar has more groups than fit on the screen, it gets a second row.

## Known limits

- Not yet confirmed in game: wall panels inside the Gym and Open-Air Ward.
- English and Spanish text only.

## Build it yourself

The `DecorAndLeisure` folder is the mod: blueprints, models, icons and texts. To play from this repository, build the three small DLLs below, put them in that folder, and copy the folder to `Documents\Timberborn\Mods`. You need the .NET SDK and your own copy of Timberborn. The game's files are not included here.

**Safe removal.** Without this DLL the mod works, but removing it can leave your save with missing buildings. [How safe removal works](removal/README.md).

```powershell
dotnet build removal/SafeRemoval.csproj -c Release -p:AssemblyName=DecorAndLeisure.SafeRemoval -p:StandInMap=standins.txt -p:TimberbornManagedDirectory="<your Timberborn folder>/Timberborn_Data/Managed"
```

**Toolbar group.** Without this DLL the buildings stay in the game's own toolbar groups.

```powershell
dotnet build toolbar-group/DecorAndLeisure.ToolbarGroup.csproj -c Release -p:TimberbornManagedDirectory="<your Timberborn folder>/Timberborn_Data/Managed"
```

**Food stand, walls and more.** Without this DLL the Berry Stall serves no food, walls don't block, and the fire, entrance paths and store levels are missing.

```powershell
dotnet build visuals/DecorAndLeisure.Visuals.csproj -c Release -p:TimberbornManagedDirectory="<your Timberborn folder>/Timberborn_Data/Managed" -p:HarmonyDll="<path of 0Harmony.dll in the Harmony mod>"
```

Each DLL is written to `bin/Release/netstandard2.1` in its own folder.

**Models, icons and blueprints.** Only needed to change a building. You need Blender 5.3 with the Timbermesh plugin, and Python 3 with Pillow. Run these in order, because the second one uses files that the first one writes:

```powershell
blender -b --factory-startup -noaudio --python tools/build_models.py -- DecorAndLeisure
python tools/build_blueprints.py DecorAndLeisure
```

`tools/check_mod.py` and `tools/check_design.py` check the result before you start the game. Each explains its use at the top. `toolbar-group/build.sh` runs the blueprint script, the toolbar and visuals builds and the checks in one go, in Git Bash. The tools also hold the storage models, which now ship with [More Attached Storage](https://github.com/IsaacMujica/timberborn-attached-storage).

## Report a problem

Post in the Discussions tab of the [Workshop page](https://steamcommunity.com/sharedfiles/filedetails/?id=3860155030) and attach your full log:

1. Close the game right after the problem happens, because the log is replaced each time the game starts.
2. Press Win+R, paste `%USERPROFILE%\AppData\LocalLow\Mechanistry\Timberborn` and press Enter.
3. Take `Player.log`, or `Player-prev.log` if you already restarted the game.
4. If the game showed an error window, also take the newest zip from `Documents\Timberborn\Error reports`.
5. Upload the files to a file host and paste the link in your post, with what you were doing and your mod list.

## About

- Version described: 0.44.4. The version history is in the Workshop page's Change Notes.
- Made with the help of AI: AI tools were used to write, test and document this mod.
- Licence: [MIT](LICENSE). You may reuse and change this code if you keep the copyright notice. It covers this repository only, not the game or other mods.
- This is a fan-made mod. It is not made or endorsed by Mechanistry.
