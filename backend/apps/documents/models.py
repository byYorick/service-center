from django.db import models


class DocumentType(models.TextChoices):
    """Печатные формы PDF (слой 13). Значения совпадают с `{type}` в URL."""

    ACCEPTANCE_RECEIPT = "acceptance_receipt", "Квитанция о приёме"
    ACCEPTANCE_ACT = "acceptance_act", "Акт приёмки оборудования"
    WORK_ACT = "work_act", "Акт выполненных работ"
    TECHNICAL_CONCLUSION = "technical_conclusion", "Техническое заключение"
    LOANER_ISSUE_ACT = "loaner_issue_act", "Акт выдачи подмены"
    LOANER_RETURN_ACT = "loaner_return_act", "Акт возврата подмены"
    EXCHANGE_ACT = "exchange_act", "Акт обмена"
    SALE_RECEIPT = "sale_receipt", "Товарный чек"
    SALE_RETURN_WAYBILL = "sale_return_waybill", "Накладная на возврат"
    CONSIGNMENT_USAGE_REPORT = "consignment_usage_report", "Отчёт об использовании давальческих"
    CLIENT_STOCK_RECONCILIATION = "client_stock_reconciliation", "Акт сверки склада клиента"
    TEARDOWN_ACT = "teardown_act", "Акт разборки"


# Тип закрытия заказа → предлагаемый документ (уровень 4 плана).
CLOSURE_DOCUMENT_TYPE: dict[str, str] = {
    "repair": DocumentType.WORK_ACT,
    "exchange": DocumentType.EXCHANGE_ACT,
}
