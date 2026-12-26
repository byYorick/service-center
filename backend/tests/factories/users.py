from functools import cache

import factory
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group

from apps.accounts.models import User
from apps.accounts.roles import (
    ROLE_ADMIN,
    ROLE_RECEPTIONIST,
    ROLE_STOREKEEPER,
    ROLE_TECHNICIAN,
)


@cache
def _default_test_password() -> str:
    # Только фикстуры. Для явно заданных паролей проверяем обычный путь set_password.
    return make_password("password123")


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"user{n}")
    full_name = factory.LazyAttribute(lambda o: f"Сотрудник {o.username}")
    phone = ""
    is_active = True

    @factory.post_generation
    def password(self, create, extracted, **kwargs):
        if extracted is None:
            self.password = _default_test_password()
        else:
            self.set_password(extracted)
        if create:
            self.save(update_fields=["password"])

    @factory.post_generation
    def role(self, create, extracted, **kwargs):
        if not create:
            return
        role_name = extracted or ROLE_RECEPTIONIST
        group, _ = Group.objects.get_or_create(name=role_name)
        self.groups.set([group])
        self.save()


def make_admin(**kwargs) -> User:
    return UserFactory(role=ROLE_ADMIN, **kwargs)


def make_receptionist(**kwargs) -> User:
    return UserFactory(role=ROLE_RECEPTIONIST, **kwargs)


def make_technician(**kwargs) -> User:
    return UserFactory(role=ROLE_TECHNICIAN, **kwargs)


def make_storekeeper(**kwargs) -> User:
    return UserFactory(role=ROLE_STOREKEEPER, **kwargs)
