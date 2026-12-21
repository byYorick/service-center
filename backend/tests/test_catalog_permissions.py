from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.clients.permissions import CanDeactivateClient
from apps.orders.permissions import CanDeactivateWorkType
from apps.trade.permissions import CanDeactivateSupplier
from apps.warehouse.permissions import CanDeactivatePart


@pytest.mark.parametrize(
    ("permission", "model"),
    [
        (CanDeactivateClient, "clients.client"),
        (CanDeactivateWorkType, "orders.worktype"),
        (CanDeactivateSupplier, "trade.supplier"),
        (CanDeactivatePart, "warehouse.part"),
    ],
)
def test_deactivation_checks_only_permissions_for_this_catalog(permission, model):
    app, name = model.split(".")
    user = Mock(is_authenticated=True)
    request = SimpleNamespace(user=user, method="DELETE")
    check = permission().has_permission
    for action in ("change", "delete"):
        user.has_perm.side_effect = {f"{app}.{action}_{name}"}.__contains__
        assert check(request, None)
    user.has_perm.side_effect = {f"{app}.view_{name}", "other.delete_client"}.__contains__
    assert not check(request, None)
    user.is_authenticated = False
    user.has_perm.side_effect = None
    user.has_perm.return_value = True
    assert not check(request, None)
