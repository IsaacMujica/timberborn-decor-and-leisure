using System.Collections.Immutable;
using Bindito.Core;
using Timberborn.BaseComponentSystem;
using Timberborn.BlockSystem;
using Timberborn.BlueprintSystem;
using Timberborn.Common;
using Timberborn.GoodConsumingBuildingSystem;
using Timberborn.TemplateInstantiation;
using Timberborn.TickSystem;
using UnityEngine;

namespace DecorAndLeisure.Visuals
{
    public sealed record DecorAndLeisureSupplyLevelsSpec : ComponentSpec
    {
        [Serialize] public ImmutableArray<string> GoodIds { get; init; }
        [Serialize] public int Steps { get; init; }
    }

    /// <summary>Shows supply-store fill steps "#Supply{good}Fill{k}Misc" (k = 1..Steps) for the share of each good in stock.</summary>
    public sealed class DecorAndLeisureSupplyLevels : TickableComponent, IAwakableComponent, IFinishedStateListener
    {
        private GoodConsumingBuilding _building;
        private DecorAndLeisureSupplyLevelsSpec _spec;
        private GameObject[][] _nodes;
        private int[] _shown;

        public void Awake()
        {
            _building = GetComponent<GoodConsumingBuilding>();
            _spec = GetComponent<DecorAndLeisureSupplyLevelsSpec>();
            _nodes = new GameObject[_spec.GoodIds.Length][];
            _shown = new int[_spec.GoodIds.Length];
            for (int i = 0; i < _nodes.Length; i++)
            {
                _nodes[i] = new GameObject[_spec.Steps];
                for (int k = 0; k < _spec.Steps; k++)
                    _nodes[i][k] = GameObject.FindChild($"#Supply{_spec.GoodIds[i]}Fill{k + 1}Misc");
                _shown[i] = -1;
            }
            DisableComponent();
        }

        public void OnEnterFinishedState()
        {
            EnableComponent();
            Tick();
        }

        public void OnExitFinishedState() => DisableComponent();

        public override void Tick()
        {
            var inventory = _building != null ? _building.Inventory : null;
            if (inventory == null) return;
            for (int i = 0; i < _nodes.Length; i++)
            {
                string good = _spec.GoodIds[i];
                int capacity = inventory.LimitedAmount(good);
                int amount = inventory.AmountInStock(good);
                int level = amount <= 0 || capacity <= 0 ? 0
                    : Mathf.Clamp(Mathf.CeilToInt(amount * (float)_spec.Steps / capacity), 1, _spec.Steps);
                if (level == _shown[i]) continue;
                _shown[i] = level;
                for (int k = 0; k < _nodes[i].Length; k++)
                    if (_nodes[i][k] != null) _nodes[i][k].SetActive(k < level);
            }
        }
    }

    [Context("Game")]
    public sealed class DecorAndLeisureVisualsConfigurator : Configurator
    {
        protected override void Configure()
        {
            Bind<DecorAndLeisureSupplyLevels>().AsTransient();
            MultiBind<TemplateModule>().ToProvider<Templates>().AsSingleton();
        }

        private sealed class Templates : IProvider<TemplateModule>
        {
            public TemplateModule Get()
            {
                var builder = new TemplateModule.Builder();
                builder.AddDecorator<DecorAndLeisureSupplyLevelsSpec, DecorAndLeisureSupplyLevels>();
                return builder.Build();
            }
        }
    }
}
