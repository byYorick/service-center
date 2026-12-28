import assert from "node:assert/strict";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  page.setDefaultTimeout(20000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const button = (name) => page.getByRole("button", { name, exact: true });
  const login = async (username) => {
    await page.getByLabel("Логин", { exact: true }).fill(username);
    await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
    const [response] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/auth/login/")),
      button("Войти").click(),
    ]);
    assert.equal(response.status(), 200);
    await page.waitForURL((url) => url.pathname !== "/login");
    return (await response.json()).access;
  };
  await page.goto(origin + "/login");
  const dashboard = page.waitForResponse((r) => r.url().endsWith("/reports/dashboard/"));
  await login("browser_ci");
  const snap = await (await dashboard).json();
  const tile = snap.tiles.find((t) => t.key === "revenue_today");
  const period = new URL(tile.href, origin).searchParams;
  assert.ok(period.get("date_from"));
  assert.equal(period.get("date_from"), period.get("date_to"));
  const load = (name) =>
    page.waitForResponse((r) => r.url().includes("/api/v1/reports/" + name + "/?"));
  const [revenue] = await Promise.all([
    load("revenue"),
    page.locator('a[href^="/reports/revenue?"]').click(),
  ]);
  assert.equal((await revenue.json()).cash_revenue, tile.value);
  await page.getByText("Возвращено клиентам").waitFor();
  const [cash] = await Promise.all([
    load("cash"),
    page.getByText("Касса и залоги", { exact: true }).click(),
  ]);
  assert.equal((await cash.json()).revenue, tile.value);
  await page.getByText("Валовая маржа", { exact: true }).click();
  await page.getByText("Структура маржи").waitFor();
  const path = page.url();
  await page.getByText("Выданные заказы", { exact: true }).click();
  await page.waitForURL(/issued_from=/);
  assert.equal(new URL(page.url()).searchParams.get("issued_to"), period.get("date_to"));
  await page.goBack();
  await page.waitForURL(path);
  await page.getByText("Структура маржи").waitFor();
  for (const username of ["browser_reception", "browser_tech", "browser_stock"]) {
    await page.getByRole("button", { name: /Выйти/ }).click();
    const access = await login(username);
    const allowed = username === "browser_stock";
    for (const suffix of ["", "?format=xlsx"]) {
      const response = await page.request.get(origin + "/api/v1/reports/gross-margin/" + suffix, {
        headers: { Authorization: "Bearer " + access },
      });
      assert.equal(response.status(), allowed ? 200 : 403);
    }
    if (page.url() !== path) await page.goto(path);
    await page
      .getByText(allowed ? "Структура маржи" : "Нет доступа к отчёту с себестоимостью", {
        exact: true,
      })
      .waitFor();
    if (!allowed) assert.equal(await button("Excel").count(), 0);
  }
  assert.deepEqual(errors, []);
  console.log("Проверены период, дневная выручка, доступ к марже и Excel для четырёх ролей.");
} finally {
  await browser.close();
}
