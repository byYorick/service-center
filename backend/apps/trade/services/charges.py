"""Денежные поправки к закупке. Итог округляется один раз на документ."""

from decimal import ROUND_HALF_UP, Decimal, localcontext

CENT = Decimal("0.01")


def allocate(amount, weights):
    """Метод наибольших остатков. При равенстве сохраняем порядок строк."""
    cents = int(amount * 100)
    total = sum(weights)
    if not cents or not total:
        return [Decimal("0.00") for _ in weights]
    quotients = [divmod(cents * w, total) for w in weights]
    result = [int(x) for x, _ in quotients]
    order = sorted(range(len(weights)), key=lambda i: -quotients[i][1])
    for i in order[: cents - sum(result)]:
        result[i] += 1
    return [CENT * x for x in result]


def breakdown(purchase):
    with localcontext() as ctx:
        ctx.prec = 50
        return _calculate(purchase, sorted(purchase.items.all(), key=lambda i: i.pk))


def _calculate(doc, items):
    weights = [i.unit_cost * i.quantity for i in items]
    gross = sum(weights, Decimal(0)).quantize(CENT, ROUND_HALF_UP)
    net = gross - doc.discount
    total = net + doc.freight
    reasons = []
    if net < 0 or (net == 0 and doc.freight):
        reasons.append("Проверьте скидку и ненулевую базу распределения.")
    if doc.carrier_cost or doc.payment_review:
        reasons.append("Сверьте отдельную оплату с кассой. Проведение до сверки заблокировано.")
    if total > Decimal("9999999999.99"):
        reasons.append("Сумма превышает допустимую.")
    discounts = allocate(doc.discount, weights)
    bases = [max(Decimal(0), w - d) for w, d in zip(weights, discounts, strict=True)]
    shares = allocate(doc.freight, bases)
    lines = []
    for i, w, d, f in zip(items, weights, discounts, shares, strict=True):
        target = w - d + f
        unit = (target / i.quantity).quantize(CENT, ROUND_HALF_UP)
        delta = target - unit * i.quantity
        if delta or unit < 0 or unit > Decimal("9999999999.99"):
            reasons.append(
                f"{i.part.article} · расхождение {delta:f} ₽. Проверьте сумму и фасовку. "
                "Себестоимость единицы должна быть точной до копейки."
            )
        lines.append(
            dict(
                id=i.pk,
                article=i.part.article,
                goods=str(w),
                discount=str(d),
                freight=str(f),
                unit=str(unit),
                amount=str(target),
                difference=str(delta),
            )
        )
    return dict(
        goods=str(gross),
        discount=str(doc.discount),
        freight=str(doc.freight),
        carrier_cost=str(doc.carrier_cost),
        payment_review=doc.payment_review,
        supplier=str(total),
        cash=None if reasons else str(total),
        lines=lines,
        errors=reasons,
    )
