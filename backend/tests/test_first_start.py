import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import User
from tests.factories import make_receptionist


def test_init_env_keeps_existing_credentials(tmp_path):
    root = Path(__file__).resolve().parents[2]
    script = tmp_path / "scripts" / "init_env.py"
    script.parent.mkdir()
    script.write_bytes((root / "scripts" / script.name).read_bytes())
    (tmp_path / ".env.example").write_bytes((root / ".env.example").read_bytes())
    subprocess.run([sys.executable, script], check=True)
    env = tmp_path / ".env"
    before = env.read_text()
    values = dict(line.split("=", 1) for line in before.splitlines() if "=" in line)
    assert len(values["SECRET_KEY"]) >= 50
    assert len(values["POSTGRES_PASSWORD"]) >= 32
    assert values["POSTGRES_PASSWORD"] in values["DATABASE_URL"]
    assert values["DEBUG"] == "False"
    if os.name == "posix":
        assert env.stat().st_mode & 0o077 == 0
    assert subprocess.run([sys.executable, script], capture_output=True).returncode != 0
    assert env.read_text() == before


@pytest.mark.django_db
def test_new_admin_prompt_never_replaces_existing_user(monkeypatch):
    answers = iter(["test-password-123"] * 2)
    monkeypatch.setattr(
        "apps.accounts.management.commands.create_admin.getpass", lambda _: next(answers)
    )
    call_command("create_admin", username="initial", new_only=True)
    admin = User.objects.get(username="initial")
    assert admin.groups.filter(name="admin").exists()
    assert admin.check_password("test-password-123")
    other = make_receptionist()
    with pytest.raises(CommandError, match="Логин уже занят"):
        call_command("create_admin", username=other.username, new_only=True)
    assert other.groups.filter(name="receptionist").exists()


def test_role_upgrade_preserves_legacy_env_and_is_repeatable(tmp_path):
    root = Path(__file__).resolve().parents[2]
    script = tmp_path / "scripts" / "init_env.py"
    script.parent.mkdir()
    script.write_bytes((root / "scripts" / script.name).read_bytes())
    env = tmp_path / ".env"
    legacy = "SECRET_KEY=old-key\nPOSTGRES_PASSWORD=old-password"
    env.write_text(legacy)
    env.chmod(0o600)
    subprocess.run([sys.executable, script, "--add-roles"], check=True)
    before = env.read_text()
    assert before.startswith(legacy)
    values = dict(line.split("=", 1) for line in before.splitlines() if "=" in line)
    assert len(values["SC_RUNTIME_PASSWORD"]) >= 32
    assert values["SC_RUNTIME_PASSWORD"] != values["SC_MIGRATE_PASSWORD"]
    subprocess.run([sys.executable, script, "--add-roles"], check=True)
    assert env.read_text() == before
