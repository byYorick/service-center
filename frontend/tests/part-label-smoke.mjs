import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const root = "/api/v1";
const suffix = randomUUID().slice(0, 8).toUpperCase();

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const wait = (path, method = "GET") =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === root + path && response.request().method() === method,
    );

  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([
    wait("/auth/login/", "POST"),
    page.getByRole("button", { name: "Войти" }).click(),
  ]);
  assert.equal(login.status(), 200);
  const { access } = await login.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const warehouses = await page.request.get(origin + root + "/warehouses/?page_size=200", {
    headers,
  });
  assert.equal(warehouses.status(), 200);
  const warehouse = (await warehouses.json()).results.find((item) => item.kind === "service_main");
  assert.ok(warehouse);

  const first = await createLocation(`CI-A-${suffix}`);
  const categories = await page.request
    .get(origin + root + "/part-categories/?page_size=200", { headers })
    .then((r) => r.json());
  const category = categories.results.find((c) => c.name === "SMD-резисторы");
  const btn = (name) => page.getByRole("button", { name, exact: true });
  const field = (name) => page.getByLabel(name, { exact: true });
  await page.goto(origin + "/parts?category=" + category.id);
  for (const mode of ["Вручную", "По категории"]) {
    await page.getByRole("button", { name: /Добавить позицию/ }).click();
    await page.locator(".part-cell-mode").getByText(mode, { exact: true }).click();
    await page.locator("#part-title").fill("Деталь " + suffix + mode);
    if (mode === "Вручную") await field("Адрес ячейки").fill("test-" + suffix);
    const [saved] = await Promise.all([wait("/parts/", "POST"), btn("Создать").click()]);
    assert.equal(saved.status(), 201, await saved.text());
    const row = await saved.json();
    if (mode === "Вручную") assert.deepEqual(row.cell_codes, ["TEST-" + suffix]);
    else assert.match(row.cell_codes[0], /^R-\d{3,}$/);
    await page.locator("#part-title").waitFor({ state: "hidden" });
  }
  const resistors = [];
  for (const housing of ["0603", "0805"]) {
    await page.getByRole("button", { name: /Добавить позицию/ }).click();
    await page.locator(".part-cell-mode").getByText("По номиналу", { exact: true }).click();
    await field("Сопротивление").fill("4700");
    await field("Корпус").fill(housing);
    const [saved] = await Promise.all([wait("/parts/", "POST"), btn("Создать").click()]);
    assert.equal(saved.status(), 201, await saved.text());
    const row = await saved.json();
    assert.equal(row.package, housing);
    assert.deepEqual(row.cell_codes, ["R-4700-OHM"]);
    resistors.push(row);
    await page.locator("#part-title").waitFor({ state: "hidden" });
  }
  assert.notEqual(resistors[0].sku, resistors[1].sku);
  await page.getByRole("button", { name: /Добавить позицию/ }).click();
  await page.getByRole("combobox", { name: "Место хранения", exact: true }).fill(first.code);
  await page.locator(".ant-select-item-option").filter({ hasText: first.code }).first().click();
  await page.locator("#part-title").fill("Резистор 10 кОм");
  await page.route("**/labels/parts/*/preview/", async (route) => {
    const r = await route.fetch();
    assert.equal(r.status(), 200);
    await route.fulfill({ response: r, json: { ...(await r.json()), device: "GP-1224T" } });
  });
  await page.route("**/labels/parts/*/print/", (route) =>
    route.fulfill({ status: 201, json: { status: "printed" } }),
  );
  const [created] = await Promise.all([
    wait("/parts/", "POST"),
    page.getByText("Создать и печатать", { exact: true }).click(),
  ]);
  assert.equal(created.status(), 201, await created.text());
  const part = await created.json();
  const detail = await page.request
    .get(origin + root + "/parts/" + part.id + "/component/", { headers })
    .then((r) => r.json());
  assert.equal(detail.storage_locations[0].id, first.id);
  const image = page.getByAltText("Предпросмотр этикетки", { exact: true });
  await image.waitFor();
  await btn("Изменить макет").click();
  assert.equal(await field("Строка 1").inputValue(), first.code);
  for (const [size, px] of [
    ["20 × 20", 160],
    ["15 × 15", 120],
  ]) {
    await page.getByText(size, { exact: true }).click();
    await page.waitForFunction(
      (w) => document.querySelector('img[alt="Макет этикетки"]')?.naturalWidth === w,
      px,
    );
  }
  await field("Строка 3").fill("0805 · 1 %");
  await btn("Выше 3").click();
  assert.equal(await field("Строка 2").inputValue(), "0805 · 1 %");
  await btn("Сохранить шаблон").click();
  await page.getByAltText("Макет этикетки").waitFor();
  if (process.env.SHOTS) {
    await page.getByText("Оформление сохранено", { exact: false }).waitFor({ state: "hidden" });
    await page.screenshot({ path: process.env.SHOTS + "/editor.png" });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(300);
  assert.ok(
    await page
      .locator(".ant-modal-body")
      .last()
      .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
  );
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/mobile.png" });
  await btn("К печати").click();
  await image.waitFor();
  assert.deepEqual(await image.evaluate((i) => [i.naturalWidth, i.naturalHeight]), [120, 120]);
  const [request] = await Promise.all([
    page.waitForRequest((r) => r.url().endsWith("/print/")),
    btn("Печать").click(),
  ]);
  assert.equal(request.postDataJSON().media, "15x15");
  assert.equal(request.postDataJSON().lines[0].text, first.code);
  assert.deepEqual(errors, []);
  console.log("Проверены ячейка, создание, форматы, макет и запрос печати.");
  async function createLocation(code) {
    return post("/storage-locations/", {
      warehouse: warehouse.id,
      code,
      kind: "cell",
      name: "Ячейка CI",
    });
  }

  async function post(path, data) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }
} finally {
  await browser.close();
}
