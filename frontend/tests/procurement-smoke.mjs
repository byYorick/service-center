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
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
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
  await page.goto(origin + "/procurement?tab=requests");
  const row = page.getByRole("row").filter({ hasText: supplier.name });
  await row.getByRole("button", { name: "Подтвердить", exact: true }).click();
  const [confirmed] = await Promise.all([
    waitPost(path + "confirm/"),
    page
      .locator(".ant-popconfirm")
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
  assert.deepEqual(errors, []);
  console.log("Chromium подтвердил заявку, частичный приход, кассу и резерв по полученной партии.");

  async function selectEntity(dialog, label, query) {
    const picker = dialog.getByLabel(label, { exact: true });
    await picker.click();
    await picker.fill(query);
    await page.locator(".ant-select-item-option-content").filter({ hasText: query }).click();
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
} finally {
  await browser.close();
}
