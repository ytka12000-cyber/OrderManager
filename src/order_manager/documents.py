"""Самодостаточный HTML-документ заказа для просмотра и печати браузером."""

from html import escape
from pathlib import Path

from .domain import rub


def _text(value: object) -> str:
    return escape(str(value), quote=True)


def _line_html(index: int, line: dict) -> str:
    duration = f" · {line['delivery_days']} дн." if line["delivery_days"] else ""
    return (
        f"<tr><td>{index}</td><td><strong>{_text(line['product_name'])}</strong>"
        f"<small>{_text(line['product_description'])}</small></td>"
        f"<td>{_text(line['quantity'])} {_text(line['unit'])}</td>"
        f"<td>{rub(line['price_cents'])}</td><td>{rub(line['amount_cents'])}</td>"
        f"<td>{_text(line['method_name'])}{duration}</td><td>{rub(line['delivery_cents'])}</td></tr>"
    )


def order_html(order: dict) -> str:
    """Render a saved order, using the recorded values for each line."""
    rows = "".join(_line_html(index, line) for index, line in enumerate(order["lines"], 1))
    return f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Заказ №{order['id']:06d}</title><style>
*{{box-sizing:border-box}}body{{font:14px/1.5 'Segoe UI',Arial,sans-serif;color:#17243a;
margin:40px auto;padding:0 24px;max-width:1120px}}h1{{font-size:30px;margin-bottom:4px}}
.muted,small{{color:#52637a}}small{{display:block;max-width:260px;white-space:pre-wrap}}
.customer{{margin:28px 0;padding:18px 0;border-top:1px solid #ccd5e2;border-bottom:1px solid #ccd5e2}}
table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;vertical-align:top;
padding:11px 8px;border:1px solid #dce2eb}}th{{background:#edf2f8}}tr{{break-inside:avoid}}
.totals{{margin:24px 0 24px auto;max-width:350px}}.totals p{{display:flex;justify-content:space-between}}
.grand{{font-size:20px;font-weight:700;border-top:2px solid #17243a;padding-top:12px}}
button{{padding:10px 20px;background:#234bc4;color:white;border:0;border-radius:6px;cursor:pointer}}
@media print{{body{{margin:0;max-width:none;padding:0;font-size:10pt}}button{{display:none}}
thead{{display:table-header-group}}@page{{size:A4 landscape;margin:14mm}}}}
</style></head><body>
<button onclick="window.print()">Печать / сохранить в PDF</button>
<h1>Заказ №{order['id']:06d}</h1><div class="muted">Дата покупки: {_text(order['purchase_date'])}</div>
<div class="customer"><strong>{_text(order['customer_name'])}</strong><br>
Адрес: {_text(order['customer_address'])}<br>Телефон: {_text(order['customer_phone'])}<br>
Контактное лицо: {_text(order['customer_contact'])}</div>
<table><thead><tr><th>№</th><th>Товар</th><th>Количество</th><th>Цена</th><th>Сумма товаров</th>
<th>Доставка / срок</th><th>Стоимость доставки</th></tr></thead><tbody>{rows}</tbody></table>
<div class="totals"><p><span>Товары</span><span>{rub(order['goods_cents'])}</span></p>
<p><span>Доставка</span><span>{rub(order['delivery_cents'])}</span></p>
<p class="grand"><span>Итого</span><span>{rub(order['total_cents'])}</span></p></div>
<p class="muted">Условия зафиксированы при подтверждении заказа. Сроки доставки ориентировочные.
Стоимость доставки указана за всю соответствующую позицию заказа.</p>
</body></html>"""


def export_order(order: dict, path: Path | str) -> Path:
    target = Path(path)
    target.write_text(order_html(order), encoding="utf-8")
    return target
