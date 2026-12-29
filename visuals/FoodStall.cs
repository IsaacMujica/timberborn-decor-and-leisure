using System;
using System.Collections.Generic;
using System.Linq;
using Bindito.Core;
using Timberborn.BaseComponentSystem;
using Timberborn.BlockSystem;
using Timberborn.BlueprintSystem;
using Timberborn.Emptying;
using Timberborn.Goods;
using Timberborn.InventoryNeedSystem;
using Timberborn.InventorySystem;
using Timberborn.Persistence;
using Timberborn.TemplateInstantiation;
using Timberborn.WorkSystem;
using Timberborn.Workshops;
using Timberborn.WorldPersistence;

namespace DecorAndLeisure.Visuals
{
    public sealed record DecorAndLeisureFoodStallSpec : ComponentSpec
    {
        [Serialize] public int Slots { get; init; }
        [Serialize] public int AmountPerSlot { get; init; }
        [Serialize] public string DefaultGood { get; init; }
    }

    /// <summary>Food stall: each slot holds one Hunger food; the inventory allows AmountPerSlot of that good per slot.</summary>
    public sealed class DecorAndLeisureFoodStall : BaseComponent, IAwakableComponent, IPersistentEntity, IInitializableGoodDisallower, IFinishedStateListener
    {
        private static readonly ComponentKey StallKey = new ComponentKey("DecorAndLeisureFoodStall");

        private readonly IGoodService _goodService;

        private string[] _slots;

        private int _amountPerSlot;

        private List<string> _foodGoods;

        public event EventHandler<DisallowedGoodsChangedEventArgs> DisallowedGoodsChanged;

        public DecorAndLeisureFoodStall(IGoodService goodService)
        {
            _goodService = goodService;
        }

        public Inventory Inventory { get; private set; }

        public int SlotCount => Slots.Length;

        public List<string> FoodGoods => _foodGoods ??= _goodService.Goods.Where(IsFood).ToList();

        public void Awake()
        {
            // Create the slots now: AllowedAmount reads _amountPerSlot, which CreateSlots sets, so a lazy first read returned 0.
            CreateSlots();
        }

        // Inventory.Initialize leaves the inventory disabled; like GoodConsumingBuilding, enable it only while finished so haulers fill it and beavers eat from it.
        public void OnEnterFinishedState()
        {
            Inventory.Enable();
        }

        public void OnExitFinishedState()
        {
            Inventory.Disable();
        }

        public void Initialize(Inventory inventory)
        {
            Inventory = inventory;
        }

        public string GetSlot(int slot) => Slots[slot];

        public void CycleSlot(int slot)
        {
            string old = Slots[slot];
            int index = old == null ? -1 : FoodGoods.IndexOf(old);
            string next = index + 1 < FoodGoods.Count ? FoodGoods[index + 1] : null;
            Slots[slot] = next;
            if (old != null)
            {
                InvokeDisallowedGoodsChanged(old);
            }
            if (next != null)
            {
                InvokeDisallowedGoodsChanged(next);
            }
        }

        public int AllowedAmount(string goodId)
        {
            return _amountPerSlot * Slots.Count(slotGood => slotGood == goodId);
        }

        public void Save(IEntitySaver entitySaver)
        {
            IObjectSaver saver = entitySaver.GetComponent(StallKey);
            for (int i = 0; i < Slots.Length; i++)
            {
                saver.Set(new PropertyKey<string>("Slot" + i), Slots[i] ?? "");
            }
        }

        public void Load(IEntityLoader entityLoader)
        {
            if (!entityLoader.HasComponent(StallKey))
            {
                return;
            }
            IObjectLoader loader = entityLoader.GetComponent(StallKey);
            for (int i = 0; i < Slots.Length; i++)
            {
                PropertyKey<string> key = new PropertyKey<string>("Slot" + i);
                string goodId = loader.Has(key) ? loader.Get(key) : null;
                Slots[i] = FoodGoods.Contains(goodId) ? goodId : null;
            }
        }

        private string[] Slots
        {
            get
            {
                if (_slots == null)
                {
                    CreateSlots();
                }
                return _slots;
            }
        }

        private void CreateSlots()
        {
            DecorAndLeisureFoodStallSpec spec = GetComponent<DecorAndLeisureFoodStallSpec>();
            _amountPerSlot = spec.AmountPerSlot;
            _slots = new string[spec.Slots];
            if (_slots.Length > 0)
            {
                _slots[0] = FoodGoods.Contains(spec.DefaultGood) ? spec.DefaultGood : FoodGoods.FirstOrDefault();
            }
        }

        private bool IsFood(string goodId)
        {
            return _goodService.GetGood(goodId).ConsumptionEffects.Any(effect => effect.NeedId == "Hunger");
        }

        private void InvokeDisallowedGoodsChanged(string goodId)
        {
            DisallowedGoodsChanged?.Invoke(this, new DisallowedGoodsChangedEventArgs(goodId));
        }
    }

    /// <summary>Creates the stall's private inventory: foods only, Givable + Takeable, no public input/output.</summary>
    public sealed class DecorAndLeisureFoodStallInventoryInitializer : IDedicatedDecoratorInitializer<DecorAndLeisureFoodStall, Inventory>
    {
        private static readonly string InventoryComponentName = "DecorAndLeisureFoodStall";

        private readonly InventoryInitializerFactory _inventoryInitializerFactory;

        private readonly InventoryNeedBehaviorInitializer _inventoryNeedBehaviorInitializer;

        public DecorAndLeisureFoodStallInventoryInitializer(InventoryInitializerFactory inventoryInitializerFactory, InventoryNeedBehaviorInitializer inventoryNeedBehaviorInitializer)
        {
            _inventoryInitializerFactory = inventoryInitializerFactory;
            _inventoryNeedBehaviorInitializer = inventoryNeedBehaviorInitializer;
        }

        public void Initialize(DecorAndLeisureFoodStall subject, Inventory decorator)
        {
            DecorAndLeisureFoodStallSpec spec = subject.GetComponent<DecorAndLeisureFoodStallSpec>();
            int capacity = spec.Slots * spec.AmountPerSlot;
            InventoryInitializer inventoryInitializer = _inventoryInitializerFactory.Create(decorator, capacity, InventoryComponentName);
            inventoryInitializer.AddAllowedGoods(subject.FoodGoods.Select(goodId => new StorableGoodAmount(StorableGood.CreateGiveableAndTakeable(goodId), capacity)));
            inventoryInitializer.AddGoodDisallower(subject);
            inventoryInitializer.Initialize();
            _inventoryNeedBehaviorInitializer.AddNeedBehavior(decorator);
        }
    }

    [Context("Game")]
    public sealed class DecorAndLeisureFoodStallConfigurator : Configurator
    {
        protected override void Configure()
        {
            Bind<DecorAndLeisureFoodStall>().AsTransient();
            Bind<DecorAndLeisureFoodStallInventoryInitializer>().AsSingleton();
            MultiBind<TemplateModule>().ToProvider<Templates>().AsSingleton();
        }

        private sealed class Templates : IProvider<TemplateModule>
        {
            private readonly DecorAndLeisureFoodStallInventoryInitializer _inventoryInitializer;

            public Templates(DecorAndLeisureFoodStallInventoryInitializer inventoryInitializer)
            {
                _inventoryInitializer = inventoryInitializer;
            }

            public TemplateModule Get()
            {
                var builder = new TemplateModule.Builder();
                builder.AddDecorator<DecorAndLeisureFoodStallSpec, DecorAndLeisureFoodStall>();
                builder.AddDedicatedDecorator(_inventoryInitializer);
                // Haulers fill and empty the stall: mirrored from GoodConsumingBuildingSystem.cs:402-417 (AutoEmptiable and statuses skipped).
                // Emptiable also brings HaulCandidate and HaulPrioritizable (Emptying.cs:537, Hauling.cs:420); Inventories comes from InventorySystem.cs:1400.
                builder.AddDecorator<DecorAndLeisureFoodStall, Emptiable>();
                // GoodConsumingBuildingSystem.cs:403
                builder.AddDecorator<DecorAndLeisureFoodStall, FillInputHaulBehaviorProvider>();
                // GoodConsumingBuildingSystem.cs:415 (needed by EmptiableHaulBehaviorProvider, Emptying.cs:410-418)
                builder.AddDecorator<DecorAndLeisureFoodStall, EmptyInventoriesWorkplaceBehavior>();
                // GoodConsumingBuildingSystem.cs:416
                builder.AddDecorator<DecorAndLeisureFoodStall, FillInputWorkplaceBehavior>();
                // GoodConsumingBuildingSystem.cs:417
                builder.AddDecorator<DecorAndLeisureFoodStall, RemoveUnwantedStockWorkplaceBehavior>();
                // Beavers eat from the inventory: same as SimpleOutputBuildings.cs:91
                builder.AddDecorator<DecorAndLeisureFoodStall, InventoryNeedBehavior>();
                return builder.Build();
            }
        }
    }
}
