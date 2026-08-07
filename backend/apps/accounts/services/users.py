from __future__ import annotations

from django.contrib.auth.models import Group
from django.db import transaction

from apps.accounts.models import User
from apps.accounts.roles import ROLE_NAMES
from apps.common.exceptions import BusinessRuleViolation


def _get_role_group(*, role: str) -> Group:
    if role not in ROLE_NAMES:
        raise BusinessRuleViolation(
            f"Неизвестная роль: {role}",
            code="invalid_role",
            rule="",
            fields={"role": ["Допустимы: admin, receptionist, technician, storekeeper"]},
        )
    try:
        return Group.objects.get(name=role)
    except Group.DoesNotExist as exc:
        raise BusinessRuleViolation(
            f"Группа роли «{role}» не найдена. Примените миграции.",
            code="role_group_missing",
            rule="",
        ) from exc


def _assign_role(*, user: User, role: str) -> None:
    group = _get_role_group(role=role)
    # Одна основная роль: убираем другие ролевые группы.
    role_groups = Group.objects.filter(name__in=ROLE_NAMES)
    user.groups.remove(*role_groups)
    user.groups.add(group)


@transaction.atomic
def create_user(
    *,
    username: str,
    password: str,
    full_name: str = "",
    phone: str = "",
    role: str,
    is_active: bool = True,
) -> User:
    if User.objects.filter(username=username).exists():
        raise BusinessRuleViolation(
            "Пользователь с таким логином уже существует",
            code="username_taken",
            rule="",
            fields={"username": ["Логин уже занят"]},
        )
    user = User(
        username=username,
        full_name=full_name,
        phone=phone,
        is_active=is_active,
    )
    user.set_password(password)
    user.save()
    _assign_role(user=user, role=role)
    return user


@transaction.atomic
def update_user(
    *,
    user: User,
    full_name: str | None = None,
    phone: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    password: str | None = None,
) -> User:
    if full_name is not None:
        user.full_name = full_name
    if phone is not None:
        user.phone = phone
    if is_active is not None:
        user.is_active = is_active
    if password:
        user.set_password(password)
    user.save()
    if role is not None:
        _assign_role(user=user, role=role)
    return user
