using System.Collections.Generic;
using System.Collections.Immutable;
using System.Linq;
using Bindito.Core;
using Timberborn.BaseComponentSystem;
using Timberborn.CoreUI;
using Timberborn.DropdownSystem;
using Timberborn.EntityPanelSystem;
using Timberborn.GoodsUI;
using UnityEngine;
using UnityEngine.UIElements;

namespace DecorAndLeisure.Visuals
{
    /// <summary>Entity panel: one stock dropdown (icon and name) per food slot, with the amount in stock.</summary>
    public sealed class DecorAndLeisureFoodStallFragment : IEntityPanelFragment
    {
        private const int SlotLimit = 3;

        private readonly GoodDescriber _goodDescriber;

        private readonly VisualElementLoader _visualElementLoader;

        private readonly DropdownItemsSetter _dropdownItemsSetter;

        private DecorAndLeisureFoodStall _stall;

        private VisualElement _root;

        private VisualElement[] _rows;

        private Dropdown[] _dropdowns;

        public DecorAndLeisureFoodStallFragment(GoodDescriber goodDescriber, VisualElementLoader visualElementLoader, DropdownItemsSetter dropdownItemsSetter)
        {
            _goodDescriber = goodDescriber;
            _visualElementLoader = visualElementLoader;
            _dropdownItemsSetter = dropdownItemsSetter;
        }

        public VisualElement InitializeFragment()
        {
            _root = new VisualElement();
            _rows = new VisualElement[SlotLimit];
            _dropdowns = new Dropdown[SlotLimit];
            for (int i = 0; i < SlotLimit; i++)
            {
                // The stock recipe panel, so the box, font and list look like the game's own.
                _rows[i] = _visualElementLoader.LoadVisualElement("Game/EntityPanel/ManufactoryFragment");
                _dropdowns[i] = _rows[i].Q<Dropdown>("Recipes");
                string title = "Food " + (i + 1);
                _rows[i].Query<Label>().Where(label => !IsInDropdown(label)).ForEach(label => label.text = title);
                _root.Add(_rows[i]);
            }
            return _root;
        }

        private static bool IsInDropdown(VisualElement element)
        {
            for (VisualElement e = element; e != null; e = e.parent)
            {
                if (e is Dropdown)
                {
                    return true;
                }
            }
            return false;
        }

        public void ShowFragment(BaseComponent entity)
        {
            _stall = entity.GetComponent<DecorAndLeisureFoodStall>();
            _root.style.display = _stall != null ? DisplayStyle.Flex : DisplayStyle.None;
            if (_stall == null)
            {
                return;
            }
            for (int i = 0; i < SlotLimit; i++)
            {
                _rows[i].style.display = i < _stall.SlotCount ? DisplayStyle.Flex : DisplayStyle.None;
                if (i < _stall.SlotCount)
                {
                    _dropdownItemsSetter.SetItems(_dropdowns[i], (IExtendedDropdownProvider)new SlotProvider(_stall, i, _goodDescriber));
                }
            }
        }

        public void ClearFragment()
        {
            if (_stall != null)
            {
                foreach (Dropdown dropdown in _dropdowns)
                {
                    dropdown.ClearItems();
                }
            }
            _stall = null;
        }

        public void UpdateFragment()
        {
            if (_stall == null)
            {
                return;
            }
            for (int i = 0; i < _stall.SlotCount && i < SlotLimit; i++)
            {
                _dropdowns[i].UpdateSelectedValue();
            }
        }

        private sealed class SlotProvider : IExtendedDropdownProvider
        {
            private const string Empty = "";

            private readonly DecorAndLeisureFoodStall _stall;

            private readonly int _slot;

            private readonly GoodDescriber _goodDescriber;

            public SlotProvider(DecorAndLeisureFoodStall stall, int slot, GoodDescriber goodDescriber)
            {
                _stall = stall;
                _slot = slot;
                _goodDescriber = goodDescriber;
                Items = new List<string> { Empty }.Concat(stall.FoodGoods).ToList();
            }

            public IReadOnlyList<string> Items { get; }

            public string GetValue() => _stall.GetSlot(_slot) ?? Empty;

            public void SetValue(string value) => _stall.SetSlot(_slot, value == Empty ? null : value);

            public string FormatDisplayText(string value, bool selected)
            {
                if (value == Empty)
                {
                    return "Empty";
                }
                string name = _goodDescriber.GetDescribedGood(value).DisplayName.ToString();
                if (!selected || _stall.Inventory == null)
                {
                    return name;
                }
                return name + " (" + _stall.Inventory.AmountInStock(value) + ")";
            }

            public Sprite GetIcon(string value) => value == Empty ? null : _goodDescriber.GetDescribedGood(value).Icon;

            public ImmutableArray<string> GetItemClasses(string value) => ImmutableArray<string>.Empty;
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
