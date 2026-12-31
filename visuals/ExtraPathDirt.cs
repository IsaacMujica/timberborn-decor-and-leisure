using System.Collections.Immutable;
using Bindito.Core;
using Timberborn.BaseComponentSystem;
using Timberborn.BlockSystem;
using Timberborn.BlueprintSystem;
using Timberborn.PathSystem;
using Timberborn.TemplateInstantiation;
using UnityEngine;

namespace DecorAndLeisure.Visuals
{
    public sealed record DecorAndLeisureExtraPathDirtSpec : ComponentSpec
    {
        // local tiles in pairs: outside, inside, outside, inside, ... (DrivewayModelsSpec is internal to the game)
        [Serialize] public ImmutableArray<Vector3Int> Cells { get; init; }
    }

    /// <summary>Path dirt beyond the one entrance (second front tile, back side, a door without use).
    /// The game only draws a driveway where a path "connects"; this enforces that for the blueprint's custom driveways.
    /// Looks only: it adds no entrance and no walkable link.</summary>
    public sealed class DecorAndLeisureExtraPathDirt : BaseComponent, IAwakableComponent, IPathConnectionEnforcer
    {
        private BlockObject _blockObject;

        public void Awake() => _blockObject = GetComponent<BlockObject>();

        public bool CanConnectPath(Vector3Int origin, Vector3Int target)
        {
            var cells = GetComponent<DecorAndLeisureExtraPathDirtSpec>().Cells;
            for (var i = 0; i + 1 < cells.Length; i += 2)
            {
                var outside = _blockObject.TransformCoordinates(cells[i]);
                var inside = _blockObject.TransformCoordinates(cells[i + 1]);
                if ((origin == inside && target == outside) || (origin == outside && target == inside))
                {
                    return true;
                }
            }
            return false;
        }
    }

    [Context("Game")]
    [Context("MapEditor")]
    public sealed class DecorAndLeisureExtraPathDirtConfigurator : Configurator
    {
        protected override void Configure()
        {
            Bind<DecorAndLeisureExtraPathDirt>().AsTransient();
            MultiBind<TemplateModule>().ToProvider(Templates).AsSingleton();
        }

        private static TemplateModule Templates()
        {
            var builder = new TemplateModule.Builder();
            builder.AddDecorator<DecorAndLeisureExtraPathDirtSpec, DecorAndLeisureExtraPathDirt>();
            return builder.Build();
        }
    }
}
