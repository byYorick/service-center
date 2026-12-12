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
  const plan = await post("/purchase-requests/", {
    supplier: supplier.id,
    expected_on: expected,
    items: [{ part: fixture.part, requirement: requirement.id, quantity: "3" }],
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
  await receipt.getByLabel("Получено, до 3").fill("1");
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
  assert.equal(received.quantity, "3.000");
  const need = (await get(needs)).find(({ id }) => id === requirement.id);
  assert.equal(need.reservations[0].reserved, "1.000");
  assert.equal(need.reservations[0].lot, purchase.items[0].lot);
  assert.deepEqual(errors, []);
  console.log("Chromium подтвердил заявку, частичный приход, кассу и резерв по полученной партии.");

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
