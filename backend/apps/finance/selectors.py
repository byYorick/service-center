from django.db.models import OuterRef, QuerySet, Subquery

from apps.finance.models import CashTransaction


def cash_journal() -> QuerySet[CashTransaction]:
    # Обратная операция может быть вне текущего фильтра или на другой странице.
    reversal = CashTransaction.objects.filter(reverses_id=OuterRef("pk")).order_by("pk")
    return CashTransaction.objects.select_related("user", "payment").annotate(
        reversed_by_id=Subquery(reversal.values("pk")[:1])
    )
