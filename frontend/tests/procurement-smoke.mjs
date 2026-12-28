import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const root = "/api/v1";

try {
  const page = await browser.newPage({ locale: "ru-RU" });
  page.setDefaultTimeout(30000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const waitPost = (path) =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === root + path && response.request().method() === "POST",
    );
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([
    waitPost("/auth/login/"),
    page.getByRole("button", { name: "Войти", exact: true }).click(),
  ]);
  assert.equal(login.status(), 200);
  const { access } = await login.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const supplier = await post("/suppliers/", { name: `Поставка ${randomUUID().slice(0, 8)}` });
  const order = await post("/orders/", {
    client: fixture.client_id,
    device: fixture.device_id,
    defect_declared: "Сценарий снабжения",
  });
  const needs = `/orders/${order.id}/part-requirements/`;
  const requirement = await post(needs, { part: fixture.part, quantity: "3" });
  const expected = new Date(Date.now() + 3 * 86400000).toISOString().slice(0, 10);
  const part = await get(`/parts/${fixture.part}/`);
  await page.goto(origin + "/procurement?tab=offers");
  await page.getByRole("button", { name: "Добавить предложение" }).click();
  const offer = page.getByRole("dialog", { name: "Новое предложение" });
  await selectEntity(offer, "Поставщик", supplier.name);
  await selectEntity(offer, "Номенклатура", part.article);
  await offer.getByLabel("Артикул поставщика").fill("BROWSER-OFFER");
  await offer.getByLabel("Цена за единицу").fill("10");
  await offer.getByLabel("Упаковка").fill("4");
  await offer.getByLabel("Кратность").fill("2");
  await offer.getByLabel("Доставка").fill("5");
  await offer.getByLabel("Наличие").fill("0");
  await offer.getByLabel("Действует по").fill(expected);
  await offer.getByLabel("Источник данных").fill("Тестовый прайс");
  const [savedOffer] = await Promise.all([
    waitPost("/supplier-offers/"),
    offer.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(savedOffer.status(), 201, await savedOffer.text());
  const saved = await savedOffer.json();
  assert.equal(saved.available_quantity, "0.000");
  await offer.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Сравнить предложения" }).click();
  const comparison = page.getByRole("dialog", { name: "Сравнить предложения" });
  await selectEntity(comparison, "Номенклатура", part.article);
  await comparison.getByLabel("Количество").fill("3");
  await comparison.getByRole("button", { name: "Сравнить", exact: true }).click();
  const quote = comparison.getByRole("row").filter({ hasText: supplier.name });
  await quote.getByText("45.00 RUB", { exact: true }).waitFor();
  await quote.getByText("Не хватает", { exact: true }).waitFor();

  const plan = await post("/purchase-requests/", {
    supplier: supplier.id,
    expected_on: expected,
    items: [{ part: fixture.part, requirement: requirement.id, quantity: "3", offer: saved.id }],
  });
  const path = `/purchase-requests/${plan.id}/`;
  await page.goto(origin + "/orders/" + order.id);
  await page.getByRole("button", { name: "Все этапы", exact: true }).click();
  const route = page.getByRole("dialog", { name: "Маршрут заказа" });
  assert.ok(await route.getByRole("button", { name: /Ожидание запчастей/ }).isDisabled());
  await route.getByRole("button", { name: /^Закупки/ }).click();
  await route.waitFor({ state: "hidden" });
  assert.equal((await get(`/orders/${order.id}/`)).status, "accepted");
  await page.getByRole("link", { name: "Заявки и поставки по заказу" }).click();
  await page.waitForURL(origin + "/procurement?tab=requests&order=" + order.id);
  const row = page.getByRole("row").filter({ hasText: supplier.name });
  await row.getByRole("button", { name: "Подтвердить", exact: true }).click();
  const [confirmed] = await Promise.all([
    waitPost(path + "confirm/"),
    page
      .getByRole("dialog", { name: "Подтвердить заявку?" })
      .getByRole("button", { name: "Подтвердить", exact: true })
      .click(),
  ]);
  assert.equal(confirmed.status(), 200, await confirmed.text());
  await row.getByRole("button", { name: "Оформить приход" }).click();
  const receipt = page.getByRole("dialog", { name: /Фактический приход/ });
  await receipt.getByLabel("Получено, до 4").fill("1");
  await receipt.getByLabel("Себестоимость, ₽").fill("25");
  const [drafted] = await Promise.all([
    waitPost(path + "receipts/"),
    receipt.getByRole("button", { name: "Создать черновик прихода" }).click(),
  ]);
  assert.equal(drafted.status(), 201, await drafted.text());
  assert.ok(drafted.request().headers()["idempotency-key"]);
  const { id } = await drafted.json();
  const purchasePath = `/purchases/${id}/`;
  await page.waitForURL(origin + `/purchases/${id}`);
  assert.equal((await get(purchasePath)).cash_transaction_id, null);
  assert.equal((await get(path)).items[0].received, "0.000");
  await page.getByRole("button", { name: "Провести", exact: true }).click();
  const [posted] = await Promise.all([
    waitPost(purchasePath + "post/"),
    page.locator(".ant-popconfirm").getByRole("button", { name: "Провести", exact: true }).click(),
  ]);
  assert.equal(posted.status(), 200, await posted.text());
  const purchase = await posted.json();
  assert.ok(purchase.cash_transaction_id);
  const received = (await get(path)).items[0];
  assert.equal(received.received, "1.000");
  assert.equal(received.quantity, "4.000");
  const need = (await get(needs)).find(({ id }) => id === requirement.id);
  assert.equal(need.reservations[0].reserved, "1.000");
  assert.equal(need.reservations[0].lot, purchase.items[0].lot);
  await page.goto(origin + "/procurement");
  await page.getByRole("button", { name: "Импорт документов", exact: true }).click();
  const importDialog = page.getByRole("dialog", { name: "Импорт документов и справочников" });
  await importDialog.getByText("Черновики закупок", { exact: true }).waitFor();
  const importPath = "/document-imports/";
  const csv = Buffer.from(
    "sku,supplier,document_number,date,unit_cost,quantity\n" +
      `${part.sku},${supplier.id},BROWSER-DRAFT,${expected},2.75,2\n`,
  );
  const [inspected] = await Promise.all([
    waitPost(importPath),
    importDialog.locator('input[type="file"]').setInputFiles({
      name: "draft.csv",
      mimeType: "text/csv",
      buffer: csv,
    }),
  ]);
  assert.equal(inspected.status(), 200, await inspected.text());
  const apply = importDialog.getByRole("button", { name: "Применить импорт" });
  assert.equal(await apply.isDisabled(), true);
  const [checked] = await Promise.all([
    waitPost(importPath),
    importDialog.getByRole("button", { name: "Проверить без записи" }).click(),
  ]);
  assert.equal(checked.status(), 200, await checked.text());
  assert.deepEqual((await checked.json()).errors, []);
  await importDialog.getByText("Проверка пройдена. Подтвердите применение.").waitFor();
  const [applied] = await Promise.all([waitPost(importPath), apply.click()]);
  assert.equal(applied.status(), 200, await applied.text());
  assert.equal((await applied.json()).applied, 1);
  await importDialog.getByText("Применено строк: 1").waitFor();
  await page.goto(origin + "/purchases/new");
  await selectEntity(page, "Поставщик", supplier.name);
  const addLine = async (quantity) => {
    const picker = page.locator("form.ant-form-inline").getByRole("combobox").first();
    await picker.fill(part.article);
    await page
      .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
      .filter({ hasText: part.article })
      .first()
      .click();
    await page.getByPlaceholder("Кол-во", { exact: true }).fill(quantity);
    await page.getByPlaceholder("Себест.", { exact: true }).fill("10.50");
    await page.getByRole("button", { name: "Добавить", exact: true }).click();
    await page.getByRole("row").filter({ hasText: part.article }).waitFor();
  };
  await addLine("2");
  const documentField = page.getByLabel("Номер документа поставщика", { exact: true });
  const comment = page.getByLabel("Комментарий", { exact: true });
  const invoice = "INV-" + randomUUID().slice(0, 6);
  const old = await post("/purchases/", {
    supplier: supplier.id,
    document_number: invoice,
    items: [{ part: part.id, condition: "new", quantity: "1", unit_cost: "10.50" }],
  });
  await documentField.fill(invoice.toLowerCase());
  const link = page.locator(".purchase-invoice-links a");
  await link.waitFor();
  assert.equal(await link.getAttribute("href"), "/purchases/" + old.id);
  assert.equal(await link.getAttribute("target"), "_blank");
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/duplicate.png" });
  const [existing] = await Promise.all([page.waitForEvent("popup"), link.click()]);
  await existing.getByText("Закупка #" + old.id, { exact: true }).waitFor();
  await existing.close();
  assert.equal(await documentField.inputValue(), invoice.toLowerCase());
  await page.getByRole("button", { name: "Добавить комментарий" }).click();
  await comment.fill("Доставка в мастерскую");
  await page.getByRole("button", { name: "Свернуть комментарий" }).click();
  const [created] = await Promise.all([
    waitPost("/purchases/"),
    page.getByRole("button", { name: "Создать черновик", exact: true }).click(),
  ]);
  assert.equal(created.status(), 201, await created.text());
  const draft = await created.json();
  await page.waitForURL(origin + "/purchases/" + draft.id);
  const draftPath = "/purchases/" + draft.id + "/";
  assert.equal(draft.comment, "Доставка в мастерскую");
  assert.equal(draft.document_number, invoice.toLowerCase());
  await comment.waitFor();
  assert.equal(await comment.inputValue(), draft.comment);
  await link.waitFor();
  assert.equal(await link.count(), 1);
  assert.equal(await link.getAttribute("href"), "/purchases/" + old.id);
  await documentField.fill(invoice + "0");
  await link.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Свернуть комментарий" }).click();
  await page
    .getByRole("row")
    .filter({ hasText: part.article })
    .getByRole("button", { name: "Удалить", exact: true })
    .click();
  assert.ok(await page.getByRole("button", { name: "Провести", exact: true }).isDisabled());
  await addLine("3");
  const [updated] = await Promise.all([
    page.waitForResponse(
      (r) => r.request().method() === "PATCH" && new URL(r.url()).pathname === root + draftPath,
    ),
    page.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(updated.status(), 200, await updated.text());
  const revised = await get(draftPath);
  assert.equal(revised.items.length, 1);
  assert.equal(revised.comment, draft.comment);
  assert.equal(revised.document_number, invoice + "0");
  await page.reload();
  await comment.waitFor();
  await page.getByRole("button", { name: "Сохранить", exact: true }).waitFor();
  await page.waitForFunction(() => !document.body.innerText.includes("Проверяем номер"));
  assert.equal(await link.count(), 0);
  assert.equal(revised.items[0].quantity, "3.000");
  assert.equal(revised.items[0].unit_cost, "10.50");
  assert.equal(revised.cash_transaction_id, null);
  const own = await post("/parts/", {
    article: "REPAIR-" + randomUUID(),
    name: "Контроллер питания для проверки адресного резерва",
  });
  const main = (await get("/warehouses/")).results.find((w) => w.kind === "service_main");
  const lot = await post("/stock/openings/", {
    part: own.id,
    warehouse: main.id,
    quantity: "2",
    unit_cost: "10.00",
    sale_price: "50.00",
  });
  const extra = await post(needs, { part: own.id, quantity: "3" });
  const pathNeed = needs + extra.id + "/";
  const [reservation] = await post(pathNeed + "reserve/", { lot: lot.lot_id, quantity: "1" });
  const operation = pathNeed + "reservations/" + reservation.id + "/";
  for (const action of ["issue", "use"]) {
    const changed = await page.request.post(origin + root + operation + action + "/", {
      headers,
      data: { quantity: "1" },
    });
    assert.equal(changed.status(), 200, await changed.text());
  }
  await page.goto(origin + "/orders/" + order.id + "?tab=stock");
  const supply = page.getByRole("link", { name: "Заявки и поставки по заказу" });
  await supply.waitFor();
  assert.equal(await supply.getAttribute("href"), "/procurement?tab=requests&order=" + order.id);
  await page.goto(origin + "/orders/" + order.id + "?tab=work");
  const rowNeed = page.getByRole("row").filter({ hasText: own.article });
  await rowNeed.getByText("Не хватает 1", { exact: true }).waitFor();
  await rowNeed.getByRole("button", { name: "Списать сразу" }).click();
  const quick = page.getByRole("dialog", { name: "Списать сразу" });
  assert.equal(await quick.getByLabel("Количество", { exact: true }).inputValue(), "1");
  const attempts = [];
  await page.route("**" + root + pathNeed + "reserve-and-use/", async (route) => {
    attempts.push(route.request().headers()["idempotency-key"]);
    if (attempts.length > 1) return route.continue();
    const response = await route.fetch();
    assert.ok(response.ok(), await response.text());
    return route.fulfill({ status: 503, body: "lost response" });
  });
  await quick.getByRole("button", { name: "Списать сразу" }).dblclick();
  await quick.waitFor({ state: "hidden" });
  assert.equal(attempts.length, 2);
  assert.ok(attempts[0] && attempts[0] === attempts[1]);
  await page.reload();
  await rowNeed.getByRole("button", { name: "Заявка под заказ" }).click();
  const requestModal = page.getByRole("dialog", { name: "Новая заявка на закупку" });
  await selectEntity(requestModal, "Поставщик", supplier.name);
  await requestModal.getByLabel("Ожидаемая дата").fill(expected);
  const [ordered] = await Promise.all([
    waitPost("/purchase-requests/"),
    requestModal.getByRole("button", { name: "Создать заявку" }).click(),
  ]);
  assert.equal(ordered.status(), 201, await ordered.text());
  const line = ordered.request().postDataJSON().items[0];
  assert.equal(line.requirement, extra.id);
  assert.equal(line.expected_shortage, "1.000");
  await rowNeed.getByText(/Заявка №.*Черновик/).waitFor();
  assert.equal(await rowNeed.getByRole("button", { name: "Заявка под заказ" }).count(), 0);
  assert.deepEqual(errors, []);
  console.log("Chromium подтвердил импорт черновика, заявку, приход, кассу и резерв по партии.");

  async function selectEntity(dialog, label, query) {
    const picker = dialog.getByLabel(label, { exact: true });
    await picker.press("ArrowDown");
    await picker.fill(query);
    await page
      .locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content:visible",
      )
      .filter({ hasText: query })
      .click();
  }

  async function get(path) {
    const response = await page.request.get(origin + root + path, { headers });
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  }

  async function post(path, data) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }
} catch (error) {
  if (process.env.SHOTS)
    await browser
      .contexts()[0]
      ?.pages()[0]
      ?.screenshot({ path: process.env.SHOTS + "/procurement-error.png" });
  throw error;
} finally {
  await browser.close();
}
