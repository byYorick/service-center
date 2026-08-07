import factory
from django.contrib.auth.models import Group

from apps.accounts.models import User
from apps.accounts.roles import (
    ROLE_ADMIN,
    ROLE_RECEPTIONIST,
    ROLE_STOREKEEPER,
    ROLE_TECHNICIAN,
)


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
        raw = extracted if extracted is not None else "password123"
        self.set_password(raw)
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
