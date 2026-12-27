"""Импорт независимой технической документации без создания заказов."""

import csv
import json
import re
import zlib
from hashlib import file_digest, sha256
from io import StringIO
from pathlib import Path, PurePosixPath
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.validators import URLValidator
from django.db import transaction

from apps.common.private_files import private_open, read_attachment
from apps.knowledge.models import LibraryDocument
from apps.knowledge.services.files import invalid_file

MIB = 1024**2
TYPES = {".pdf", ".jpg", ".jpeg", ".png", ".txt"}
validate_url = URLValidator(schemes=["https", "http"])


def path_for(key):
    return Path(settings.MEDIA_ROOT) / "private" / "library" / key.hex


def normalize(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def fail(message):
    raise invalid_file("file", message)


def metadata(row, name):
    def field(key, limit):
        value = row.get(key, "")
        if not isinstance(value, str) or len(value) > limit or "\x00" in value:
            fail(f"Проверьте поле {key} в каталоге.")
        value.encode("utf-8")
        return value.strip()

    source = field("url", 1500) or field("source", 1500)
    if source:
        validate_url(source)
    return {
        "title": field("title", 300) or Path(name).stem or source[:300],
        "category": field("cat", 120),
        "kind": field("kind", 120) or ("Документ" if name else "Ссылка"),
        "codes": field("codes", 4000),
        "page_hints": field("hits", 500),
        "source": source,
    }


def entries(archive, limit):
    items = archive.infolist()
    if len(items) > 4000 or sum(x.file_size for x in items) > limit * MIB:
        fail(f"В ZIP допустимо до 4000 записей и {limit} МиБ после распаковки.")
    names = set()
    for item in items:
        name = item.filename
        path = PurePosixPath(name)
        if (
            item.orig_filename != name
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in name
            or ":" in name
            or name in names
            or item.flag_bits & 1
            or item.file_size > 50 * MIB
            or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            or len(path.name) > 255
            or any(ord(c) < 32 for c in name)
        ):
            fail("Проверьте пути, размер, шифрование и повторяющиеся имена файлов ZIP.")
        names.add(name)
    return names


def manifest(archive, names):
    if "catalog.json" in names:
        if archive.getinfo("catalog.json").file_size > 5 * MIB:
            fail("Слишком большой catalog.json.")
        rows = json.loads(archive.read("catalog.json").decode("utf-8-sig"))
        if (
            not isinstance(rows, list)
            or len(rows) > 5000
            or any(isinstance(r, dict) and "_note" in r for r in rows)
        ):
            fail("Ожидается список до 5000 документов в catalog.json.")
        return rows
    # Архивы дополнительных подборок содержат только таблицу источников.
    result = []
    for name in sorted(names):
        if not name.endswith(".csv") or archive.getinfo(name).file_size > 5 * MIB:
            continue
        reader = csv.DictReader(StringIO(archive.read(name).decode("utf-8-sig")), delimiter=";")
        fields = set(reader.fieldnames or [])
        if not fields.intersection({"Файл", "Путь", "Файлы", "Модель"}):
            continue
        for row in reader:
            if len(result) >= 5000:
                fail("Слишком много строк каталога.")
            if "Модель и симптом" in fields:
                if row.get("Описание") and row.get("Модель и симптом"):
                    result.append(
                        {
                            "title": row["Модель и симптом"],
                            "kind": "Опыт ремонта",
                            "url": (row.get("Источники") or "").split(" | ")[0],
                            "_note": "\n".join(
                                [
                                    row["Модель и симптом"],
                                    row.get("Статус") or "",
                                    row["Описание"],
                                    row.get("Источники") or "",
                                ]
                            ),
                        }
                    )
                for photo in (row.get("Файлы") or "").split(" | "):
                    if photo:
                        if len(result) >= 5000:
                            fail("Слишком много строк каталога.")
                        result.append(
                            {
                                "path": photo,
                                "title": row["Модель и симптом"],
                                "kind": "Фото и схемы",
                                "url": (row.get("Источники") or "").split(" | ")[0],
                            }
                        )
                continue
            path = row.get("Файл") or row.get("Путь")
            if not path and row.get("Модель"):
                path = row["Модель"] + ".pdf"
            if path:
                result.append(
                    {
                        "path": path,
                        "url": (
                            row.get("Документ")
                            if "Модель и документ" in fields
                            else row.get("URL") or row.get("Источник")
                        )
                        or "",
                        "title": row.get("Модель и документ")
                        or row.get("Модель")
                        or row.get("Документ")
                        or "",
                        "kind": row.get("Назначение") or row.get("Тип") or "",
                        "cat": row.get("Раздел") or "",
                        "sha256": row.get("SHA-256") or "",
                        "hits": row.get("Страницы PDF по ключевым словам") or "",
                        "codes": row.get("Коды в тексте (автопоиск)") or "",
                    }
                )
    return result


def records(archive, limit):
    names = entries(archive, limit)
    seen = set()
    for row in manifest(archive, names):
        if not isinstance(row, dict) or not isinstance(row.get("path", ""), str):
            fail("Неверная запись каталога.")
        name = row.get("path", "")
        if "_note" in row:
            note = row["_note"]
            if not isinstance(note, str) or name:
                fail("Некорректное описание.")
            yield row, "repair.txt", None
            continue
        if not name:
            yield row, "", None
            continue
        if name not in names or name in seen:
            fail("В каталоге повторный путь или отсутствующий файл.")
        seen.add(name)
        yield row, name, archive
    for name in sorted(names - seen - {"SHA256SUMS.txt", "catalog.json"}):
        yield {}, name, archive


def checked_bytes(name, raw):
    ext = Path(name).suffix.lower()
    if not raw or len(raw) > 50 * MIB:
        fail("Нужен непустой документ до 50 МиБ.")
    if ext == ".pdf":
        if not re.match(rb"%PDF-[12]\.\d[ \t]*[\r\n]", raw) or not raw.rstrip().endswith(b"%%EOF"):
            fail(f"Некорректный PDF — {name}")
    elif ext == ".txt":
        if b"\0" in raw:
            fail("Нужен текст UTF-8.")
        raw.decode("utf-8-sig")
    else:
        _, _, raw = read_attachment(SimpleUploadedFile(name, raw), error=invalid_file)
    return raw


def _intact(path: Path, digest: str) -> bool:
    try:
        with path.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest() == digest
    except FileNotFoundError:
        return False


def _write_document(*, doc: LibraryDocument, raw: bytes, written: list[Path], created: bool) -> str:
    if not created:
        old = path_for(doc.storage_key)
        if _intact(old, doc.digest):
            return "duplicates"
        # Новый ключ сохраняет старую запись при откате любого файла в архиве.
        doc.storage_key = uuid4()
        doc.size = len(raw)
        doc.save(update_fields=["storage_key", "size"])
        transaction.on_commit(lambda: old.unlink(missing_ok=True), robust=True)
    dest = path_for(doc.storage_key)
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(dest, "xb", opener=private_open) as out:
        written.append(dest)
        out.write(raw)
    return "created" if created else "restored"


def store_document(user, row, name, raw, written, model):
    filename = PurePosixPath(name).name
    values = metadata(row, filename)
    if name:
        if row.get("sha256") and row["sha256"] != sha256(raw).hexdigest():
            fail(f"Не совпала контрольная сумма — {filename}")
        raw = checked_bytes(filename, raw)
        digest = sha256(raw).hexdigest()
    else:
        if not values["source"]:
            fail("Для записи без файла нужна ссылка.")
        digest = sha256(("url:" + values["source"]).encode()).hexdigest()
    text = " ".join(
        [values["title"], values["category"], values["kind"], values["codes"], filename]
    )
    if name.lower().endswith(".txt"):
        text += " " + raw[:64000].decode("utf-8-sig", errors="ignore")
    doc, created = LibraryDocument.objects.select_for_update().get_or_create(
        digest=digest,
        defaults={
            **values,
            "imported_by": user,
            "filename": filename,
            "size": len(raw),
            "storage_key": uuid4() if name else None,
            "search_text": normalize(text),
        },
    )
    if model:
        doc.equipment_models.add(model)
    if bool(doc.storage_key) != bool(name):
        fail("Совпали идентификаторы ссылки и документа. Проверьте содержимое файла.")
    if name:
        return _write_document(doc=doc, raw=raw, written=written, created=created)
    return "created" if created else "duplicates"


def import_documents(*, user, file, model=None, kind="", source="", limit=100):
    written = []
    stats = {"created": 0, "restored": 0, "duplicates": 0, "skipped": 0}

    def save(row, name, archive):
        if name.lower().endswith(".html") and row.get("url"):
            name = ""
            archive = None
        if name and (name.endswith("/") or Path(name).suffix.lower() not in TYPES):
            stats["skipped"] += 1
            return
        if source and not (row.get("url") or row.get("source")):
            row["source"] = source
        if kind:
            row["kind"] = kind
        if "_note" in row:
            raw = row["_note"].encode()
        elif archive:
            raw = archive.read(name)
        else:
            raw = file.read(50 * MIB + 1) if name else b""
        status = store_document(user, row, name, raw, written, model)
        stats[status] += 1

    try:
        with transaction.atomic():
            if file.name.lower().endswith(".zip"):
                with ZipFile(file) as archive:
                    for row, name, container in records(archive, limit):
                        save(row, name, container)
            else:
                save({}, Path(file.name).name, None)
            if not (stats["created"] or stats["restored"] or stats["duplicates"]):
                fail("Нет поддерживаемых документов или ссылок.")
    except Exception as exc:
        for path in written:
            path.unlink(missing_ok=True)
        if isinstance(
            exc,
            (
                ValueError,
                ValidationError,
                BadZipFile,
                EOFError,
                NotImplementedError,
                zlib.error,
                RecursionError,
                csv.Error,
            ),
        ):
            raise invalid_file("file", "Проверьте архив, формат каталога, UTF-8 и ссылки.") from exc
        raise
    return stats
