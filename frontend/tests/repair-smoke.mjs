import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const api = "/api/v1";
  const responseFor = (endpoint, method, status) =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === api + endpoint &&
        response.request().method() === method &&
        (status === undefined || response.status() === status),
    );

  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const login = responseFor("/auth/login/", "POST");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  const signedIn = await login;
  assert.equal(signedIn.status(), 200);
  const { access } = await signedIn.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const openOrder = await acceptDevice();
  const orderPath = `/orders/${openOrder.id}`;
  await expectPdf("Квитанция", "acceptance_receipt", openOrder.id);
  await post(orderPath + "/transition/", { to_status: "in_repair" }, 200);
  await post(orderPath + "/works/", { work_type: fixture.work, quantity: "1" }, 201);
  await post(orderPath + "/parts/", { lot: fixture.lot, quantity: "1", price: "50.00" }, 201);
  await post(orderPath + "/transition/", { to_status: "quality_check" }, 200);
  const templates = await page.request.get(origin + api + "/quality/templates/", { headers });
  assert.equal(templates.status(), 200);
  const basic = (await templates.json()).results.find((row) => row.code === "basic");
  await post(
    orderPath + "/quality/",
    {
      template: basic.id,
      results: basic.items.map(({ code }) => ({ item_code: code, status: "pass" })),
    },
    201,
  );
  await post(orderPath + "/transition/", { to_status: "ready" }, 200);

  const payments = await payAfterGatewayError(openOrder.id);
  assert.equal(payments.count, 1);
  assert.equal(payments.results[0].amount, "150.00");
  await issueOrder(openOrder);
  await page.goto(origin + orderPath);
  await expectPdf("Акт работ", "work_act", openOrder.id);
  assert.deepEqual(errors, []);
  console.log("Браузерный сценарий прошёл от приёмки до выдачи с одним платежом при повторе.");

  async function acceptDevice() {
    await page.goto(origin + "/orders/intake");
    await chooseOption("Поиск по имени или телефону", fixture.client, fixture.client);
    await chooseOption("Оборудование", fixture.device);
    const accepted = responseFor("/orders/", "POST");
    await page.getByRole("button", { name: "Принять", exact: true }).click();
    const response = await accepted;
    assert.equal(response.status(), 201, await response.text());
    const order = (await response.json()).items[0];
    await page.waitForURL(origin + `/orders/${order.id}`);
    return order;
  }

  async function chooseOption(placeholder, label, query) {
    const combo = page.locator(".ant-select").filter({ hasText: placeholder }).locator("input");
    await combo.click();
    if (query) await combo.fill(query);
    await page.locator(".ant-select-item-option-content").filter({ hasText: label }).click();
  }

  async function post(path, data, expected) {
    const response = await page.request.post(origin + api + path, { data, headers });
    assert.equal(response.status(), expected, await response.text());
    return response.json();
  }

  async function expectPdf(button, type, id) {
    await page.getByRole("button", { name: "Печать", exact: true }).click();
    const [response] = await Promise.all([
      responseFor(`/documents/${type}/${id}.pdf`, "GET"),
      page.getByRole("button").filter({ hasText: button }).click(),
    ]);
    assert.equal(response.status(), 200);
    assert.equal((await response.body()).subarray(0, 5).toString(), "%PDF-");
  }

  async function payAfterGatewayError(id) {
    const path = `/orders/${id}/payments/`;
    const keys = [];
    await page.goto(origin + `/orders/${id}`);
    await page.route(`**${api}${path}`, async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      keys.push(route.request().headers()["idempotency-key"]);
      if (keys.length > 1) return route.continue();
      const completed = await route.fetch();
      assert.equal(completed.status(), 201);
      await route.fulfill({ status: 503, body: "temporary gateway interruption" });
    });

    const paid = responseFor(path, "POST", 201);
    await page.getByRole("button", { name: "Принять оплату", exact: true }).click();
    const modal = page.getByRole("dialog", { name: "Принять оплату" });
    await modal.getByLabel("Сумма", { exact: true }).fill("150.00");
    await modal.getByRole("button", { name: "Принять", exact: true }).click();
    await paid;
    assert.equal(keys.length, 2);
    assert.ok(keys[0]);
    assert.equal(keys[0], keys[1]);
    await page.unroute(`**${api}${path}`);

    const response = await page.request.get(origin + api + path, { headers });
    assert.equal(response.status(), 200);
    return response.json();
  }

  async function issueOrder(order) {
    await page.goto(origin + "/orders/issue");
    const row = page.getByRole("row").filter({ hasText: order.number });
    await row.getByRole("checkbox").check();
    const issued = responseFor("/orders/bulk-transition/", "POST");
    await page.getByRole("button", { name: "Выдать (1)", exact: true }).click();
    const response = await issued;
    assert.equal(response.status(), 200);
    const confirmed = response.request().postDataJSON().expected[order.id];
    assert.equal(confirmed.status, "ready");
    assert.equal(confirmed.debt, "0.00");
    assert.deepEqual((await response.json()).succeeded, [order.id]);
  }
} finally {
  await browser.close();
}
