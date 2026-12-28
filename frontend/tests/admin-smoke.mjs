import { readFile } from "node:fs/promises";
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
  const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
  const field = (name) => page.getByLabel(name, { exact: true });
  const go = (path) => page.goto(origin + path);
  const name = "operator" + randomUUID().replaceAll("-", "").slice(0, 12);
  await go("/users");
  await page.getByText("Добавить", { exact: true }).click();
  await field("Логин").fill(name);
  await field("Пароль").fill("demo-test-1234");
  await field("Повторите пароль").fill("different");
  await button("Создать").click();
  await page.getByText("Пароли не совпадают").waitFor();
  await field("Повторите пароль").fill("demo-test-1234");
  const [created] = await Promise.all([response("/users/"), button("Создать").click()]);
  const employee = await created.json();
  assert.equal(employee.role, "receptionist");
  await field("Найти сотрудника").fill(name);
  await field("Найти сотрудника").press("Enter");
  await page.getByRole("row").filter({ hasText: name }).getByText("Изменить").click();
  await field("Активен").click();
  await page.getByText(/сотрудник потеряет доступ/).waitFor();
  await Promise.all([
    response("/users/" + employee.id + "/", "PATCH"),
    button("Сохранить").click(),
  ]);
  assert.equal((await get("/users/" + employee.id + "/")).is_active, false);
  const disabledLogin = await page.request.post(base + "/auth/login/", {
    data: { username: name, password: "demo-test-1234" },
  });
  assert.equal(disabledLogin.status(), 401);
  assert.equal((await disabledLogin.json()).code, "user_inactive");
  await go("/settings/company");
  const previous = await get("/company-settings/");
  try {
    await field("Наименование").fill("Сервис " + name);
    await field("Телефон").fill("8 900 111-22-33");
    await field("Гарантия по умолчанию, дней").fill("63");
    await field("Условия хранения").fill("Хранение по договору");
    await Promise.all([response("/company-settings/", "PATCH"), button("Сохранить").click()]);
    const company = await get("/company-settings/");
    assert.equal(company.phone, "+79001112233");
    const order = await post("/orders/", { client: fixture.client_id, device: fixture.device_id });
    assert.equal(order.warranty_days, 63);
  } finally {
    const { name, phone, default_warranty_days, storage_terms } = previous;
    assert.ok(
      (
        await page.request.patch(base + "/company-settings/", {
          headers,
          data: { name, phone, default_warranty_days, storage_terms },
        })
      ).ok(),
    );
  }
  await page.keyboard.press("Control+k");
  await field("Запрос поиска").fill(fixture.device);
  await field("Запрос поиска").press("Enter");
  await page.locator('[role="dialog"] a[href^="/orders/"]').first().waitFor();
  await field("Запрос поиска").fill("x");
  assert.equal(await page.locator('[role="dialog"] a').count(), 0);
  await page.keyboard.press("Escape");
  // На стенде нет диспетчера печати Windows. Подставляем только список очередей.
  const printer = await get("/printer/settings/");
  assert.equal(printer.queue, "");
  const queue = "GP-1224T CI";
  const queues = [
    { name: queue, driver: "TSPL", port: "USB001", recommended: true, documents: false },
  ];
  await page.route(
    base + "/printer/settings/",
    (route) => route.fulfill({ json: { ...printer, windows: true, printers: [] } }),
    { times: 1 },
  );
  await go("/settings/printing");
  await page.getByText("Сохранённый принтер — не выбран").waitFor();
  const selfTest = page.getByRole("button", { name: /Самопроверка/ });
  assert.ok(await selfTest.isDisabled());

  // Сохранённая очередь видна интерфейсу. Самопроверка идёт на настоящий API без принтера.
  await page.route(
    base + "/printer/settings/",
    (route) => route.fulfill({ json: { ...printer, windows: true, queue, printers: queues } }),
    { times: 1 },
  );
  await page.getByText("Обновить список", { exact: true }).click();
  await page.getByText("Сохранённый принтер — " + queue).waitFor();
  const [check] = await Promise.all([response("/printer/self-test/"), selfTest.click()]);
  const result = await check.json();
  assert.equal(result.ok, false);
  assert.equal(result.device, "Не настроен");
  await page.getByText(result.detail, { exact: true }).waitFor();
  await page.getByText(result.device, { exact: true }).waitFor();
  await go("/stock/lots/" + fixture.lot);
  await page.getByText("Печать этикетки", { exact: true }).click();
  await page.getByAltText("Предпросмотр этикетки").waitFor();
  await field("Количество копий").fill("101");
  assert.ok(await button("Печать").isDisabled());
  await field("Количество копий").fill("3");
  const jobs = [];
  await page.route("**/api/v1/labels/print/", async (route) => {
    const result = await route.fetch();
    assert.equal(result.status(), 201);
    jobs.push((await result.json()).id);
    if (jobs.length === 1) await route.abort("failed");
    else await route.fulfill({ response: result });
  });
  await Promise.all([response("/labels/print/"), button("Печать").click()]);
  assert.equal(jobs.length, 2);
  assert.ok(jobs[0]);
  assert.equal(jobs[0], jobs[1]);
  await go("/print-jobs?status=failed");
  const row = page.locator(`tbody tr[data-row-key="${jobs[0]}"]`);
  await row.getByText("3", { exact: true }).waitFor();
  const [retried] = await Promise.all([
    response("/print-jobs/" + jobs[0] + "/retry/"),
    page.waitForEvent("dialog").then(async (dialog) => {
      assert.equal(dialog.type(), "confirm");
      assert.match(dialog.message(), /Проверьте выход ленты и размер рулона/);
      await dialog.accept();
    }),
    row.getByText("Повторить").click(),
  ]);
  assert.equal((await retried.json()).id, jobs[0]);
  await button("Сбросить").click();
  await page.waitForURL(origin + "/print-jobs");
  await go("/reports/orders-by-status");
  await page.locator('a[href*="accepted_from"]').first().waitFor();
  await field("С").fill("2099-12-01");
  assert.ok(await button("Excel").isDisabled());
  await button("Показать").click();
  await page.getByText("Дата окончания раньше начала периода").waitFor();
  await button("Сбросить").click();
  const [download] = await Promise.all([page.waitForEvent("download"), button("Excel").click()]);
  assert.match(download.suggestedFilename(), /\.xlsx$/);
  await page.locator('a[href*="accepted_from"]').first().click();
  await page
    .getByText(/Принят с /)
    .first()
    .waitFor();
  await button("Сбросить").click();
  await page.waitForURL(origin + "/orders");
  await page.setViewportSize({ width: 390, height: 820 });
  await go("/cash?method=cash&date_from=2025-01-03");
  await button("Сбросить").click();
  await page.waitForURL(origin + "/cash");
  const techLogin = await page.request.post(base + "/auth/login/", {
    data: { username: "browser_tech", password: "browser-ci-test-password" },
  });
  assert.equal(techLogin.status(), 200);
  await go("/reports/gross-margin");
  await page.getByText("Нет доступа к отчёту с себестоимостью", { exact: true }).waitFor();
  await go("/reports");
  await page.getByText("Заказы по статусам", { exact: true }).waitFor();
  assert.equal(await page.locator('a[href="/reports/gross-margin"]').count(), 0);
  assert.deepEqual(errors, []);
  console.log("Проверены сотрудники, организация, поиск, печать, отчёты и выгрузка.");
} finally {
  await browser.close();
}
