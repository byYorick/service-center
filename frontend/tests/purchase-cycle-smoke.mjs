import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1440, height: 910 }, locale: "ru-RU" });
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const button = (name) => page.getByRole("button", { name, exact: true });
const field = (name) => page.getByLabel(name, { exact: true });
const suffix = randomUUID().slice(0, 5);
const api = origin + "/api/v1/";
try {
  await page.goto(origin + "/login");
  await field("Логин").fill("browser_ci");
  await field("Пароль").fill("browser-ci-test-password");
  const [login] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/auth/login/")),
    button("Войти").click(),
  ]);
  const headers = { Authorization: "Bearer " + (await login.json()).access };
  await page.waitForURL(origin + "/");
  async function post(url, data) {
    const res = await page.request.post(api + url + "/", { data, headers });
    assert.equal(res.status(), 201, await res.text());
    return res.json();
  }
  async function get(url) {
    const res = await page.request.get(api + url, { headers });
    assert.equal(res.status(), 200);
    return res.json();
  }
  async function shot(name, width = 1440) {
    await page.setViewportSize({ width, height: 920 });
    if (name.startsWith("purchase-list")) {
      await page.locator(".ant-notification-notice").first().waitFor({ state: "hidden" });
      await page
        .locator(width < 600 ? ".purchase-list-card" : "tr.ant-table-row")
        .filter({ hasText: invoice })
        .waitFor();
      await page.locator(".ant-spin-spinning").first().waitFor({ state: "hidden" });
    }
    await page.waitForTimeout(300);
    assert.ok(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
      name,
    );
    if (process.env.SHOTS)
      await page.screenshot({
        path: process.env.SHOTS + "/" + name + ".png",
        fullPage: false,
      });
  }
  const supplier = await post("suppliers", { name: "Электроника " + suffix });
  const category = (await get("part-categories/?search=SMD")).results.find(
    (c) => c.name === "SMD-резисторы",
  );
  const part = await post("parts", {
    category_id: category.id,
    name: "Резистор 10 кОм 1% 0805",
    sale_price: "3.60",
    card: { component: { package: "0805", markings: ["103"] } },
  });
  const invoice = "НК-" + suffix;
  const dialog = page.getByRole("dialog");
  await page.goto(origin + "/purchases/new");
  await field("Поставщик").fill(supplier.name);
  await page
    .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
    .filter({ hasText: supplier.name })
    .click();
  await field("Номер документа поставщика").fill(invoice);
  await page.getByRole("combobox", { name: "Номенклатура", exact: true }).fill(part.article);
  await page.locator(".quick-part").filter({ hasText: part.article }).click();
  await button("Расчёт по накладной").click();
  await dialog.getByText("Упаковками", { exact: true }).click();
  await field("Упаковок").fill("2");
  await field("В упаковке").fill("50");
  await field("Цена по накладной").press("ArrowDown");
  await page
    .locator(".ant-select-dropdown:visible")
    .getByText("За упаковку", { exact: true })
    .click();
  await field("Сумма по накладной").fill("120,01");
  await dialog.getByText(/Сумма не делится/).waitFor();
  assert.ok(await button("Перенести в строку").isDisabled());
  await field("Сумма по накладной").fill("120");
  await dialog.getByText(/На склад поступит 100 шт/).waitFor();
  await shot("calculator");
  await button("Перенести в строку").click();
  await dialog.waitFor({ state: "hidden" });
  assert.equal(await field("Кол-во").inputValue(), "100");
  assert.equal(await field("Себестоимость").inputValue(), "2.40");
  assert.equal(await field("Цена продажи").inputValue(), "3.60");
  await button("Добавить").click();
  await page.getByText("2 уп. × 50 шт", { exact: true }).waitFor();
  await field("Кол-во").fill("4");
  await button("Очистить строку").waitFor();
  assert.ok(await button("Создать черновик").isDisabled());
  await button("Очистить строку").click();
  await page.getByRole("link", { name: /К списку/ }).click();
  await button("Остаться").click();
  await shot("lines");
  // Сервер сохранил черновик, но при первом запросе браузер получил ошибку шлюза.
  let savedId;
  let firstKey;
  await page.route(api + "purchases/", async (route) => {
    if (route.request().method() !== "POST" || savedId) return route.continue();
    firstKey = route.request().headers()["idempotency-key"];
    const first = await route.fetch();
    savedId = (await first.json()).id;
    await route.fulfill({ status: 504, body: "" });
  });
  const [created] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.url() === api + "purchases/" && r.request().method() === "POST" && r.status() !== 504,
    ),
    button("Создать черновик").click(),
  ]);
  assert.equal(created.status(), 201);
  assert.ok(firstKey);
  assert.equal(created.request().headers()["idempotency-key"], firstKey);
  const draft = await created.json();
  assert.equal(draft.id, savedId);
  assert.equal(draft.items[0].pack_size, "50.000");
  assert.equal(draft.total, "240.00");
  assert.equal(draft.cash_transaction_id, null);
  await page.waitForURL(origin + "/purchases/" + draft.id);
  await page.getByText("Закупка #" + draft.id, { exact: true }).waitFor();
  await page.getByText("2 уп. × 50 шт", { exact: true }).waitFor();
  await button("Изменить").click();
  await button("Расчёт по накладной").click();
  assert.equal(await field("Упаковок").inputValue(), "2");
  await field("Цена по накладной").press("ArrowDown");
  await page
    .locator(".ant-select-dropdown:visible")
    .getByText("За всю строку", { exact: true })
    .click();
  await field("Сумма по накладной").fill("250");
  await button("Перенести в строку").click();
  assert.equal(await field("Цена продажи").inputValue(), "3.60");
  await button("Применить изменения").click();
  await page
    .getByText(/К оплате/)
    .getByText("250,00 ₽")
    .waitFor();
  await page.evaluate(() => window.scrollTo(0, 0));
  await button("Провести").click();
  const confirm = page.locator(".ant-popconfirm");
  await confirm.getByText(/Из кассы будет списано 250/).waitFor();
  await shot("post");
  await confirm.getByRole("button", { name: "Провести" }).click();
  await dialog.getByText("Этикетки закупки").waitFor();
  const posted = await get("purchases/" + draft.id + "/");
  assert.ok(posted.cash_transaction_id);
  assert.equal(posted.total, "250.00");
  assert.equal(posted.items[0].pack_size, "50.000");
  assert.ok(posted.items[0].lot);
  await button("Этикетка ячейки").click();
  await button("Изменить макет").click();
  const editor = page.getByRole("dialog", { name: /Редактор этикетки/ });
  await editor.getByLabel("Строка 1", { exact: true }).fill("A-03-12");
  await editor.getByLabel("Строка 3", { exact: true }).fill("10 кОм · 1% · 0805");
  const preview = editor.getByRole("img", { name: "Макет этикетки" }).first();
  await preview.waitFor();
  await page.locator(".ant-notification-notice").first().waitFor({ state: "hidden" });
  await shot("cell-label");
  await editor.locator(".ant-modal-close").click();
  await editor.waitFor({ state: "hidden" });
  await page
    .getByRole("dialog", { name: /Печать этикетки/ })
    .getByRole("button", { name: "Закрыть", exact: true })
    .last()
    .click();
  await button("Этикетка ячейки").waitFor();
  await page.route("**/labels/print/", (route) =>
    route.fulfill({ json: { id: 1, status: "queued" }, status: 201 }),
  );
  await page.getByText("Рулон 30×20 мм установлен").click();
  await button("Все партии (1)").click();
  await page.getByText(/В очереди 1/).waitFor();
  const series = page.getByRole("dialog", { name: "Этикетки закупки" });
  await series.locator(".ant-modal-close").click();
  await series.waitFor({ state: "hidden" });
  await page.getByRole("link", { name: /К списку/ }).click();
  await field("Поиск закупок").fill(invoice);
  await field("Поиск закупок").press("Enter");
  await page.waitForURL((url) => url.searchParams.get("search") === invoice);
  const row = page.locator("tr.ant-table-row").filter({ hasText: supplier.name });
  await row.waitFor();
  await shot("purchase-list-mobile", 390);
  await shot("purchase-list");
  await row.click();
  await button("Отменить проведение").click();
  const voidButton = dialog.getByRole("button", { name: "Отменить проведение" });
  await field("Причина отмены").fill("  ");
  assert.ok(await voidButton.isDisabled());
  await field("Причина отмены").fill("Дублирование накладной");
  const [voided] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url() === api + "purchases/" + draft.id + "/void/" &&
        response.request().method() === "POST",
    ),
    voidButton.click(),
  ]);
  assert.equal(voided.status(), 200);
  await page
    .locator(".ant-descriptions")
    .getByText("Дублирование накладной", { exact: true })
    .waitFor();
  assert.equal((await get("purchases/" + draft.id + "/")).status, "voided");
  await page.getByRole("link", { name: /К списку/ }).click();
  await page.waitForURL((url) => url.searchParams.get("search") === invoice);
  await row.getByText("Отменена", { exact: true }).waitFor();
  await button("Сбросить").click();
  const extra = await post("purchases", {
    supplier: supplier.id,
    items: [{ part: part.id, condition: "new", quantity: "1", unit_cost: "1.00" }],
  });
  await page.goto(origin + "/purchases/" + extra.id);
  await button("Удалить").filter({ hasText: "Удалить" }).click();
  const [removed] = await Promise.all([
    page.waitForResponse(
      (r) => r.request().method() === "DELETE" && r.url() === api + "purchases/" + extra.id + "/",
    ),
    confirm.getByRole("button", { name: "Удалить", exact: true }).click(),
  ]);
  assert.equal(removed.status(), 204);
  await page.waitForURL(origin + "/purchases");
  assert.deepEqual(errors, []);
  console.log(
    "Проверены упаковки, цены, черновик, проведение, макет, ответ очереди печати, фильтры, отмена и удаление.",
  );
} catch (error) {
  if (process.env.SHOTS)
    await page.screenshot({ path: process.env.SHOTS + "/cycle-error.png", fullPage: true });
  throw error;
} finally {
  await browser.close();
}
