import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const suffix = randomUUID().slice(0, 8);
const phone = "900" + String(parseInt(suffix, 16) % 10000000).padStart(7, "0");
const root = "/api/v1";
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const button = (name, scope = page) => scope.getByRole("button", { name, exact: true });
  const field = (name, scope = page) => scope.getByLabel(name, { exact: true });
  const dialog = (name) => page.getByRole("dialog", { name, exact: true });
  async function save(path, element, method = "POST") {
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) => new URL(r.url()).pathname === root + path && r.request().method() === method,
      ),
      element.click(),
    ]);
    assert.ok(response.ok(), await response.text());
    return response.json();
  }
  await page.goto(origin + "/login");
  await field("Логин").fill("browser_ci");
  await field("Пароль").fill("browser-ci-test-password");
  const login = await save("/auth/login/", button("Войти"));
  await page.waitForURL(origin + "/");
  const headers = { Authorization: "Bearer " + login.access };
  async function post(path, data) {
    const res = await page.request.post(origin + root + path, { data, headers });
    assert.equal(res.status(), 201, await res.text());
    return res.json();
  }
  await page.goto(origin + "/orders/intake");
  await button("Новый клиент").click();
  const person = dialog("Новый клиент");
  await field("ФИО", person).fill("Приёмка " + suffix);
  await field("Телефон", person).fill("8" + phone);
  const client = await save("/clients/", button("Создать", person));
  assert.equal(client.phone, "+7" + phone);
  await person.waitFor({ state: "hidden" });
  const path = "/clients/" + client.id;
  async function device(serial, index) {
    await button("Новое оборудование").nth(index).click();
    const form = dialog("Новое оборудование");
    await field("Тип", form).fill("ИБП");
    await field("Серийный номер", form).fill(serial);
    const item = await save(path + "/devices/", button("Создать", form));
    await form.waitFor({ state: "hidden" });
    return item;
  }
  const first = await device("SN-A-" + suffix, 0);
  await field("Неисправность со слов клиента").fill("Нет питания");
  await page.getByRole("button", { name: /Ещё аппарат/ }).click();
  const second = await device("SN-B-" + suffix, 1);
  await field("Неисправность со слов клиента").nth(1).fill("Шум");
  await field("Оценка за каждый аппарат").fill("150,50");
  await field("Свои условия для аппарата 2").check();
  await field("Оценка аппарата").fill("275,25");
  const result = await save("/orders/", button("Принять (2)"));
  assert.deepEqual(
    result.items.map((o) => o.device),
    [first.id, second.id],
  );
  const order = result.items[0];
  for (const item of result.items) {
    const pdf = await page.request.get(
      origin + root + "/documents/acceptance_receipt/" + item.id + ".pdf",
      { headers },
    );
    assert.equal(pdf.status(), 200);
    assert.equal((await pdf.body()).subarray(0, 4).toString(), "%PDF");
    const png = await page.request.get(
      origin + root + "/labels/preview/?template=order&object_id=" + item.id,
      { headers },
    );
    assert.equal(png.status(), 200);
    assert.equal((await png.body()).subarray(1, 4).toString(), "PNG");
  }
  assert.equal(order.estimate, "150.50");
  assert.equal(result.items[1].estimate, "275.25");
  assert.ok(order.technician);
  assert.equal(result.items[1].technician, order.technician);
  await page.getByText("Принято аппаратов · 2").waitFor();
  assert.equal(await page.getByRole("button", { name: /Квитанция/ }).count(), 2);
  await page.getByRole("link", { name: order.number, exact: true }).click();
  await button("Изменить").first().click();
  await field("Неисправность со слов клиента").fill("Не включается");
  const corrected = await save("/orders/" + order.id + "/", button("Сохранить реквизиты"), "PATCH");
  assert.equal(corrected.defect_declared, "Не включается");
  await page.goto(origin + path + "?tab=devices");
  await page
    .getByRole("row")
    .filter({ hasText: first.serial_number })
    .getByText("Повторная приёмка")
    .click();
  await page
    .locator("main .ant-select-selection-item")
    .filter({ hasText: first.serial_number })
    .waitFor();
  await button("Новый клиент").click();
  await field("Телефон", person).fill("+7 " + phone);
  await button("Выбрать клиента", person).click();
  await button("Новое оборудование").click();
  await field("Серийный номер", dialog("Новое оборудование")).fill(first.serial_number);
  await button("Выбрать аппарат").click();
  await field("Неисправность со слов клиента").fill("Повторная проверка");
  await button("К заказам").click();
  await button("Остаться").click();
  assert.equal(await field("Неисправность со слов клиента").inputValue(), "Повторная проверка");
  await button("К заказам").click();
  await button("Уйти без сохранения").click();
  await page.waitForURL(origin + "/orders");
  const warehouse = await post(path + "/warehouses/", {
    name: "Объект " + suffix,
    code: "C-" + suffix,
  });
  const part = await post("/parts/", { article: "INT-" + suffix, name: "Кабель " + suffix });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(origin + path + "/receipts/new");
  async function choose(label, text) {
    const input = field(label);
    await input.click();
    await input.fill(text);
    await page.locator(".ant-select-item-option:visible").filter({ hasText: text }).first().click();
  }
  await choose("Склад клиента", warehouse.name);
  await choose("Номенклатура", part.article);
  await field("Количество").fill("2,5");
  await field("Цена клиента").fill("10,50");
  const receipt = await save("/client-receipts/", button("Провести приход"));
  assert.equal(receipt.items[0].quantity, "2.500");
  await page.getByText("← К складу клиента").click();
  await page.getByText("В ремонт", { exact: true }).first().click();
  await choose("Заказ клиента", order.number);
  await field("Количество").fill("1,5");
  const transfer = await save(path + "/stock/take-for-repair/", button("Забрать"));
  assert.equal(transfer.movements.length, 2);
  await button("Возврат").first().click();
  await choose("Склад клиента", warehouse.name);
  await field("Количество").fill("0,5");
  const returned = await save(path + "/stock/return/", button("Вернуть"));
  assert.equal(returned.movements.length, 2);
  await page.getByText("Сверка остатков", { exact: true }).click();
  await page.getByText("Итоги за период").waitFor();
  await field("Склад").click();
  await page
    .locator(".ant-select-item-option:visible")
    .filter({ hasText: warehouse.name })
    .first()
    .click();
  await button("Применить").click();
  const draft = await save("/inventories/", button("Создать акт сверки"));
  assert.equal(draft.items.length, 1);
  assert.equal(draft.items[0].owner, client.id);
  assert.equal(draft.items[0].expected_quantity, "1.500");
  assert.deepEqual(errors, []);
  console.log(
    "Проверены групповая и повторная приёмка, совпадения, исправление, выход, приход, передача, возврат и сверка.",
  );
} finally {
  await browser.close();
}
