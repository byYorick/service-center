"""Разрешить только неприменимое предупреждение Pillow до публикации исправления."""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path


def check(report):
    # https://github.com/advisories/GHSA-rr9w-vmjp-9cg9
    # Ошибка касается целочисленных операций деления и остатка в PIL.ImageMath.
    findings = []
    for package in report["dependencies"]:
        if "skip_reason" in package:
            raise SystemExit(f"Не проверен пакет {package['name']}")
        for issue in package["vulns"]:
            sys.stderr.write(
                f"{package['name']} {package['version']} {issue['id']} {issue['fix_versions']}\n"
            )
            findings.append((package["name"].lower(), package["version"], issue))
    if len(findings) != 1:
        raise SystemExit("Ожидалось ровно одно известное предупреждение")
    name, version, issue = findings[0]
    if (
        (name, version) != ("pillow", "13.0.0")
        or issue["id"] != "CVE-2026-137940"
        or issue["fix_versions"]
    ):
        raise SystemExit("Проверьте уязвимости и обновите зависимости")
    if datetime.now(UTC) >= datetime(2027, 1, 3, tzinfo=UTC):
        raise SystemExit("Истёк срок исключения Pillow. Требуется повторная оценка.")
    for root in ("backend/apps", "backend/config", "scripts"):
        for path in Path(root).rglob("*.py"):
            if path.resolve() == Path(__file__).resolve():
                continue
            if "imagemath" in path.read_text(encoding="utf-8").lower():
                raise SystemExit(f"Проверьте использование ImageMath в {path}")
    sys.stderr.write(
        "::warning::CVE-2026-137940 в Pillow 13.0.0. ImageMath не используется, исправления нет.\n"
    )


if __name__ == "__main__":
    check(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
