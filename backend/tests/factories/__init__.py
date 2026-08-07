from tests.factories.catalogs import (
    ClientFactory,
    DeviceFactory,
    OrganizationFactory,
    PartCategoryFactory,
    PartFactory,
    SupplierFactory,
    WarehouseFactory,
    WorkTypeFactory,
)
from tests.factories.loaners import LoanerIssueFactory, LoanerItemFactory
from tests.factories.orders import (
    OrderPartFactory,
    OrderWorkFactory,
    RepairOrderFactory,
    StatusChangeFactory,
)
from tests.factories.purchases import PurchaseFactory, PurchaseItemFactory
from tests.factories.teardowns import TeardownFactory, TeardownItemFactory
from tests.factories.users import (
    UserFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
)
from tests.factories.warehouse import (
    InventoryFactory,
    InventoryItemFactory,
    StockLotFactory,
    consignment_zone_warehouse,
    exchange_fund_warehouse,
    service_main_warehouse,
)

__all__ = [
    "ClientFactory",
    "DeviceFactory",
    "InventoryFactory",
    "InventoryItemFactory",
    "LoanerIssueFactory",
    "LoanerItemFactory",
    "OrderPartFactory",
    "OrderWorkFactory",
    "OrganizationFactory",
    "PartCategoryFactory",
    "PartFactory",
    "PurchaseFactory",
    "PurchaseItemFactory",
    "RepairOrderFactory",
    "StatusChangeFactory",
    "StockLotFactory",
    "SupplierFactory",
    "TeardownFactory",
    "TeardownItemFactory",
    "UserFactory",
    "WarehouseFactory",
    "WorkTypeFactory",
    "consignment_zone_warehouse",
    "exchange_fund_warehouse",
    "make_admin",
    "make_receptionist",
    "make_storekeeper",
    "make_technician",
    "service_main_warehouse",
]
