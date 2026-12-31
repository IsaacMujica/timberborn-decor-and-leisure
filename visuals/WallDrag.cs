using System;
using System.Collections.Generic;
using System.Linq;
using HarmonyLib;
using Timberborn.AreaSelectionSystem;
using Timberborn.BlockSystem;
using Timberborn.Coordinates;
using Timberborn.ModManagerScene;
using Timberborn.TemplateSystem;

namespace DecorAndLeisure.Visuals
{
    /// <summary>The game turns each dragged piece to face along the drag line, which lines thin walls up one behind
    /// another. Walls are turned a quarter so they join side by side.</summary>
    public sealed class DecorAndLeisureWallDrag : IModStarter
    {
        public void StartMod(IModEnvironment modEnvironment)
        {
            new Harmony("Isaac.DecorAndLeisure.walls").Patch(
                AccessTools.Method(typeof(AreaPicker), "GetPlacements"),
                postfix: new HarmonyMethod(typeof(DecorAndLeisureWallDrag), nameof(Turn)));
        }

        private static void Turn(PlaceableBlockObjectSpec __0, Orientation __1, ref IEnumerable<Placement> __result)
        {
            var name = __0.GetSpec<TemplateSpec>()?.TemplateName ?? "";
            if (!name.StartsWith("Wall", StringComparison.Ordinal) && !name.StartsWith("DLWall", StringComparison.Ordinal))
            {
                return;
            }
            var placements = __result.ToList();
            __result = placements.Count < 2 ? placements : placements.Select(p =>
            {
                var side = p.Orientation.RotateClockwise();
                // Keep the player's facing when it already stands side on to this stretch of the line.
                if (__1 == side || __1 == p.Orientation.RotateCounterclockwise())
                {
                    side = __1;
                }
                return new Placement(p.Coordinates, side, p.FlipMode);
            }).ToList();
        }
    }
}
