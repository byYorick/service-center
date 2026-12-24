import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const button = (name) => page.getByRole("button", { name, exact: true });
const base = origin + "/api/v1";
const response = (path, method = "POST") =>
  page.waitForResponse((r) => r.url() === base + path && r.request().method() === method && r.ok());

try {
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([response("/auth/login/"), button("Войти").click()]);
  await page.waitForURL(origin + "/");
  const headers = { Authorization: "Bearer " + (await login.json()).access };
  const get = async (path) => (await page.request.get(base + path, { headers })).json();
  const post = async (path, data) => {
    const result = await page.request.post(base + path, { headers, data });
    assert.equal(result.status(), 201, await result.text());
    return result.json();
  };
  const warehouse = (await get("/warehouses/")).results.find((row) => row.kind === "service_main");
  const article = "TEST-SALE-" + randomUUID().slice(0, 8);
  const part = await post("/parts/", { article, name: "Проверка продажи" });
  const opening = () =>
    post("/stock/openings/", {
      part: part.id,
      warehouse: warehouse.id,
      quantity: "2",
      unit_cost: "10.00",
      sale_price: "50.00",
    });
  const first = await opening(),
    second = await opening();
  await page.goto(origin + "/sales/new");
  const [created] = await Promise.all([response("/sales/"), button("Открыть прилавок").click()]);
  const path = "/sales/" + (await created.json()).id + "/";
  const scan = page.getByPlaceholder(/Сканер \/ штрихкод партии/);
  const discount = page.getByLabel("Скидка", { exact: true });
  await discount.fill("2,005");
  await button("Сохранить").click();
  await page.getByText("Укажите скидку с точностью до копеек").waitFor();
  await discount.fill("2,00");
  await scan.fill("2" + first.lot_id);
  await scan.press("Enter");
  await page.getByText("Укажите полный штрихкод партии").waitFor();
  assert.equal((await get(path)).items.length, 0);

  const keys = [];
  await page.route("**/api/v1" + path + "items/", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      assert.equal((await route.fetch()).status(), 201);
      return route.fulfill({ status: 503, body: "" });
    }
    await route.continue();
  });
  await scan.fill("");
  await scan.pressSequentially(first.lot_barcode);
  await scan.press("Enter");
  await page.getByText("Добавлена партия " + first.lot_barcode).waitFor();
  assert.ok(keys[0]);
  assert.deepEqual(keys, [keys[0], keys[0]]);
  assert.equal((await get(path)).items.length, 1);
  assert.equal(await discount.inputValue(), "2,00");
  assert.ok(await button("Провести").isDisabled());
  await page.getByText("Партия вручную", { exact: true }).click();
  const partInput = page.getByLabel("Номенклатура", { exact: true });
  await partInput.fill(article);
  await page.locator(".ant-select-item-option-content").filter({ hasText: article }).click();
  for (const row of [first, second]) {
    await page.getByLabel("Взять из партии " + row.lot_barcode).fill("0,5");
  }
  const [added] = await Promise.all([response(path + "items/"), button("Добавить").click()]);
  assert.equal((await added.json()).count, 2);
  await page.getByText("Позиция добавлена", { exact: true }).waitFor();
  const [saved] = await Promise.all([response(path, "PATCH"), button("Сохранить").click()]);
  const draft = await saved.json();
  assert.equal(draft.total, "98.00");
  await button("Провести").click();
  const [posted] = await Promise.all([
    response(path + "post/"),
    page.locator(".ant-popconfirm").getByRole("button", { name: "Провести" }).click(),
  ]);
  assert.equal(posted.request().postDataJSON().expected_updated_at, draft.updated_at);
  assert.equal((await posted.json()).paid, "98.00");
  await button("Позже").click();
  await button("Возврат").click();
  const quantities = page.getByLabel(/Вернуть из партии/);
  await quantities.nth(0).fill("0,5");
  await quantities.nth(1).fill("ошибка");
  await button("Оформить возврат").click();
  await page.getByText(/Проверьте количество по каждой партии/).waitFor();
  assert.equal((await get(path)).returns.length, 0);
  await quantities.nth(1).fill("");
  await Promise.all([response(path + "returns/"), button("Оформить возврат").click()]);
  await button("Позже").click();
  const sale = await get(path);
  assert.equal(sale.refunded, "24.50");
  assert.equal(sale.paid, "73.50");
  assert.equal((await get("/lots/" + first.lot_id + "/")).balance, "1.000");
  assert.equal((await get("/lots/" + second.lot_id + "/")).balance, "1.500");
  await page.getByText("73,50 ₽", { exact: true }).waitFor();
  const tech = await browser.newPage();
  tech.setDefaultTimeout(15000);
  const adminRequests = [];
  tech.on("request", (request) => {
    if (request.url().startsWith(base + "/users/")) adminRequests.push(request.url());
  });
  await tech.goto(origin + "/login");
  await tech.getByLabel("Логин", { exact: true }).fill("browser_tech");
  await tech.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  await tech.getByRole("button", { name: "Войти", exact: true }).click();
  await tech.waitForURL(origin + "/");
  await tech.goto(origin + "/sales");
  await tech.getByRole("link", { name: sale.number, exact: true }).first().waitFor();
  assert.equal(await tech.getByRole("button", { name: "Новая продажа" }).count(), 0);
  assert.deepEqual(adminRequests, []);
  await tech.close();
  assert.deepEqual(errors, []);
  console.log(
    "Проверены сканирование, повтор запроса, несколько партий, скидка, частичный возврат и просмотр мастером.",
  );
} catch (error) {
  console.error(errors, await page.locator("body").innerText());
  throw error;
} finally {
  await browser.close();
}
