using Bindito.Core;
using Timberborn.BaseComponentSystem;
using Timberborn.BlueprintSystem;
using Timberborn.Buildings;
using Timberborn.EnterableSystem;
using Timberborn.TemplateInstantiation;
using Timberborn.TickSystem;

namespace DecorAndLeisure.Visuals
{
    /// <summary>Marks a fire that burns only while beavers are inside.</summary>
    public sealed record DecorAndLeisureBonfireSpec : ComponentSpec;

    public sealed class DecorAndLeisureBonfire : TickableComponent, IAwakableComponent
    {
        private Fire _fire;

        private Enterable _enterable;

        private bool? _burning;

        public void Awake()
        {
            _fire = GetComponent<Fire>();
            _enterable = GetComponent<Enterable>();
        }

        // Compared on tick, not on events: the stock flood handling also enables the fire when the building finishes.
        public override void Tick()
        {
            bool occupied = _enterable.NumberOfEnterersInside > 0;
            if (occupied == _burning)
            {
                return;
            }
            _burning = occupied;
            if (occupied)
            {
                _fire.Enable();
            }
            else
            {
                _fire.Disable();
            }
        }
    }

    [Context("Game")]
    public sealed class DecorAndLeisureBonfireConfigurator : Configurator
    {
        protected override void Configure()
        {
            Bind<DecorAndLeisureBonfire>().AsTransient();
            MultiBind<TemplateModule>().ToProvider(Module).AsSingleton();
        }

        private static TemplateModule Module()
        {
            var builder = new TemplateModule.Builder();
            builder.AddDecorator<DecorAndLeisureBonfireSpec, DecorAndLeisureBonfire>();
            return builder.Build();
        }
    }
}
