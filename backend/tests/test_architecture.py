"""Автотесты по исходникам: AR-02, AR-04, AR-10 (слой 15)."""

from __future__ import annotations

import ast
from pathlib import Path

APPS_ROOT = Path(__file__).resolve().parents[1] / "apps"

# Сигналы Django для бизнес-логики запрещены (AR-04).
_SIGNAL_IMPORTS = {
    "receiver",
    "post_save",
    "pre_save",
    "post_delete",
    "pre_delete",
    "m2m_changed",
}

# Денормализованные имена остатка / итога на моделях учёта (AR-10).
_FORBIDDEN_BALANCE_FIELDS = {
    "balance",
    "quantity_on_hand",
    "qty_on_hand",
    "stock_qty",
    "remaining_qty",
    "on_hand",
    "cached_balance",
    "total_amount",
    "cached_total",
}


def _iter_python_files() -> list[Path]:
    return sorted(
        p
        for p in APPS_ROOT.rglob("*.py")
        if "migrations" not in p.parts and p.name != "__pycache__"
    )


def _module_rel(path: Path) -> str:
    return str(path.relative_to(APPS_ROOT.parent))


def test_ar04_no_django_signals_in_apps() -> None:
    """AR-04: в apps нет receiver / post_save / pre_delete для бизнес-логики."""
    offenders: list[str] = []
    for path in _iter_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if "django.dispatch" in node.module or node.module.endswith("signals"):
                    for alias in node.names:
                        if alias.name in _SIGNAL_IMPORTS or alias.name == "*":
                            offenders.append(f"{_module_rel(path)}: import {alias.name}")
                if node.module == "django.db.models.signals":
                    for alias in node.names:
                        offenders.append(f"{_module_rel(path)}: from signals import {alias.name}")
            if isinstance(node, ast.Attribute) and node.attr in {"connect", "disconnect"}:
                if isinstance(node.value, ast.Name) and node.value.id in {"Signal", "signal"}:
                    offenders.append(f"{_module_rel(path)}: Signal.{node.attr}")
    assert not offenders, "Запрещённые сигналы Django:\n" + "\n".join(offenders)


def test_ar02_stockmovement_created_only_in_stock_service() -> None:
    """AR-02: StockMovement.objects.create только в warehouse/services/stock.py."""
    allowed = (APPS_ROOT / "warehouse" / "services" / "stock.py").resolve()
    offenders: list[str] = []
    for path in _iter_python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "create"
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "objects"
                and isinstance(func.value.value, ast.Name)
                and func.value.value.id == "StockMovement"
            ):
                if path.resolve() != allowed:
                    offenders.append(f"{_module_rel(path)}:{node.lineno}")
    assert not offenders, "StockMovement.objects.create вне stock.py:\n" + "\n".join(offenders)


def test_ar10_no_denormalized_balance_fields_on_models() -> None:
    """AR-10: на моделях нет полей остатка / закешированного итога."""
    model_files = [
        APPS_ROOT / "warehouse" / "models.py",
        APPS_ROOT / "clients" / "models.py",
        APPS_ROOT / "orders" / "models.py",
        APPS_ROOT / "trade" / "models.py",
        APPS_ROOT / "finance" / "models.py",
        APPS_ROOT / "loaners" / "models.py",
    ]
    offenders: list[str] = []
    for path in model_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            if not node.targets:
                continue
            target = node.targets[0]
            if not isinstance(target, ast.Name):
                continue
            name = target.id
            if name in _FORBIDDEN_BALANCE_FIELDS:
                offenders.append(f"{_module_rel(path)}: field {name}")
    assert not offenders, "Денормализованные поля остатка/итога:\n" + "\n".join(offenders)
