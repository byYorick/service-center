from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from PIL import Image

from apps.common.exceptions import BusinessRuleViolation
from apps.common.private_files import private_open, read_attachment
from apps.equipment.models import BoardImage, BoardRevision
from apps.orders.selectors import orders_visible_to


def invalid(field, message):
    return BusinessRuleViolation(
        message, code="invalid_board_map", rule="D05", fields={field: [message]}
    )


def path_for(key):
    return Path(settings.MEDIA_ROOT) / "private" / "boards" / key.hex


def add_image(*, board, user, file, source, confirmed):
    if not confirmed:
        raise invalid("confirmed", "Подтвердите право на фото и отсутствие данных клиента.")
    name, mime_type, raw = read_attachment(file, error=invalid)
    if not mime_type.startswith("image/"):
        raise invalid("file", "Для карты платы допустимы только JPEG и PNG.")
    with Image.open(BytesIO(raw)) as photo:
        width, height = photo.size
    digest = sha256(raw).hexdigest()
    path = None
    try:
        with transaction.atomic():
            board = BoardRevision.objects.select_for_update().get(pk=board.pk)
            latest = board.images.first()
            if latest and latest.sha256 == digest:
                return latest
            usage = board.images.aggregate(count=Count("pk"), size=Sum("size", default=0))
            if usage["count"] >= 30 or usage["size"] + len(raw) > 100 * 1024 * 1024:
                raise invalid("file", "Лимит карты платы — 30 фото общим объёмом до 100 МиБ.")
            row = board.images.create(
                version=latest.version + 1 if latest else 1,
                filename=name,
                width=width,
                height=height,
                mime_type=mime_type,
                storage_key=uuid4(),
                size=len(raw),
                sha256=digest,
                source=source,
                author=user,
            )
            destination = path_for(row.storage_key)
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(destination, "xb", opener=private_open) as handle:
                path = destination
                handle.write(raw)
            return row
    except Exception:
        if path is not None:
            path.unlink(missing_ok=True)
        raise


def add_marker(*, image, user, position, x, y, part=None, measurement=None):
    if measurement is not None:
        order_id = measurement.revision.entry.order_id
        if (
            not orders_visible_to(user=user)
            .filter(pk=order_id, board_revision_id=image.board_id)
            .exists()
        ):
            raise invalid("measurement", "Выберите измерение доступного заказа этой ревизии платы.")
    try:
        with transaction.atomic():
            image = BoardImage.objects.select_for_update().get(pk=image.pk)
            if image.components.count() >= 250:
                raise invalid("position", "Для одной версии фото допустимо до 250 позиций.")
            return image.components.create(
                position=position.upper(), x=x, y=y, part=part, measurement=measurement, author=user
            )
    except IntegrityError as exc:
        raise invalid("position", "На этой версии фото позиция уже отмечена.") from exc
