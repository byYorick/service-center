const labels: Record<string, string> = {
  sku: "Внутренний артикул",
  supplier: "ID поставщика",
  vendor_sku: "Артикул поставщика",
  url: "Страница товара",
  date: "Дата",
  document_number: "Номер документа",
  unit_cost: "Себестоимость",
  unit: "Единица измерения",
  quantity: "Количество",
  sale_price: "Цена продажи",
  condition: "Состояние",
  warehouse: "Код склада",
  location: "Ячейка",
  owner: "ID владельца",
  client_unit_price: "Цена клиента",
  comment: "Комментарий",
  replacement_sku: "Артикул аналога",
  board: "ID ревизии платы",
  conditions: "Условия",
  source: "Источник",
  unit_price: "Цена за единицу",
  currency: "Валюта",
  delivery_cost: "Доставка",
  pack_size: "Упаковка",
  minimum_quantity: "Мин. заказ",
  order_multiple: "Кратность",
  available_quantity: "Наличие",
  lead_days: "Срок, дней",
  observed_at: "Дата проверки",
  valid_until: "Действует по",
};
export function label(field: string) {
  return labels[field] ?? field;
}
const aliases: Record<string, string> = {
  артикул: "sku",
  поставщик: "supplier",
  "ед. изм.": "unit",
  "кол-во": "quantity",
  "количество в упаковке": "pack_size",
  "минимальный заказ": "minimum_quantity",
  "срок поставки": "lead_days",
  остаток: "available_quantity",
  "срок действия": "valid_until",
  склад: "warehouse",
  "номер накладной": "document_number",
  "дата документа": "date",
  "артикул производителя": "mpn",
};
export function guessMapping(headers: string[], fields: string[]) {
  const mapping: Record<string, string> = {};
  for (const header of headers) {
    const name = header.toLowerCase().trim();
    const match = fields.find(
      (key) =>
        key === name ||
        label(key).toLowerCase() === name ||
        key === aliases[name] ||
        (name === "цена" && ["unit_cost", "unit_price"].includes(key)),
    );
    if (match) mapping[header] = match;
  }
  return mapping;
}
