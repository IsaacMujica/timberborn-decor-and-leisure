using Bindito.Core;
using Timberborn.BaseComponentSystem;
using Timberborn.EntityPanelSystem;
using Timberborn.GoodsUI;
using UnityEngine.UIElements;

namespace DecorAndLeisure.Visuals
{
    /// <summary>Entity panel rows: one button per food slot, showing the good and the amount in stock; a click cycles the slot.</summary>
    public sealed class DecorAndLeisureFoodStallFragment : IEntityPanelFragment
    {
        private const int ButtonCount = 3;

        private readonly GoodDescriber _goodDescriber;

        private DecorAndLeisureFoodStall _stall;

        private VisualElement _root;

        private Button[] _buttons;

        public DecorAndLeisureFoodStallFragment(GoodDescriber goodDescriber)
        {
            _goodDescriber = goodDescriber;
        }

        public VisualElement InitializeFragment()
        {
            _root = new VisualElement();
            _root.Add(new Label("Food"));
            _buttons = new Button[ButtonCount];
            for (int i = 0; i < ButtonCount; i++)
            {
                int slot = i;
                _buttons[i] = new Button(() =>
                {
                    _stall.CycleSlot(slot);
                    UpdateFragment();
                });
                _root.Add(_buttons[i]);
            }
            return _root;
        }

        public void ShowFragment(BaseComponent entity)
        {
            _stall = entity.GetComponent<DecorAndLeisureFoodStall>();
            _root.style.display = _stall != null ? DisplayStyle.Flex : DisplayStyle.None;
            UpdateFragment();
        }

        public void ClearFragment()
        {
            _stall = null;
        }

        public void UpdateFragment()
        {
            if (_stall == null)
            {
                return;
            }
            for (int i = 0; i < ButtonCount; i++)
            {
                _buttons[i].style.display = i < _stall.SlotCount ? DisplayStyle.Flex : DisplayStyle.None;
                if (i >= _stall.SlotCount)
                {
                    continue;
                }
                string goodId = _stall.GetSlot(i);
                int stock = _stall.Inventory != null ? _stall.Inventory.AmountInStock(goodId ?? "") : 0;
                _buttons[i].text = goodId == null
                    ? "Empty"
                    : _goodDescriber.GetDescribedGood(goodId).DisplayName + " (" + stock + ")";
            }
        }
    }

    [Context("Game")]
    public sealed class DecorAndLeisureFoodStallFragmentConfigurator : Configurator
    {
        protected override void Configure()
        {
            Bind<DecorAndLeisureFoodStallFragment>().AsSingleton();
            MultiBind<EntityPanelModule>().ToProvider<EntityPanelModuleProvider>().AsSingleton();
        }

        private sealed class EntityPanelModuleProvider : IProvider<EntityPanelModule>
        {
            private readonly DecorAndLeisureFoodStallFragment _fragment;

            public EntityPanelModuleProvider(DecorAndLeisureFoodStallFragment fragment)
            {
                _fragment = fragment;
            }

            public EntityPanelModule Get()
            {
                var builder = new EntityPanelModule.Builder();
                builder.AddBottomFragment(_fragment);
                return builder.Build();
            }
        }
    }
}
