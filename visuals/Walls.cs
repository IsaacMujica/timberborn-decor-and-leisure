using Bindito.Core;
using Timberborn.BlockSystem;
using Timberborn.BlueprintSystem;
using Timberborn.PathSystem;
using System.Linq;

namespace DecorAndLeisure.Visuals
{
    /// <summary>Marks a wall panel that beavers cannot cross (the blocking itself is in the blueprint's blocked edges).</summary>
    public sealed record DecorAndLeisureSolidWallSpec : ComponentSpec;

    /// <summary>A solid wall can't be placed over a path. Only previews are checked, so saved towns load unchanged.</summary>
    public sealed class DecorAndLeisureWallValidator : IBlockObjectValidator
    {
        private readonly IBlockService _blockService;

        public DecorAndLeisureWallValidator(IBlockService blockService)
        {
            _blockService = blockService;
        }

        public bool IsValid(BlockObject blockObject, out string errorMessage)
        {
            errorMessage = null;
            if (!blockObject.IsPreview || !blockObject.HasComponent<DecorAndLeisureSolidWallSpec>()
                || !_blockService.GetObjectsWithComponentAt<PathSpec>(blockObject.Coordinates).Any())
            {
                return true;
            }
            errorMessage = "A solid wall can't go on a path. Use a door or arch wall there.";
            return false;
        }
    }

    [Context("Game")]
    [Context("MapEditor")]
    public sealed class DecorAndLeisureWallConfigurator : Configurator
    {
        protected override void Configure()
        {
            MultiBind<IBlockObjectValidator>().To<DecorAndLeisureWallValidator>().AsSingleton();
        }
    }
}
