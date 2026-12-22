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
const mark = "103-" + suffix;
const sku = "MK-" + suffix;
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
  const supplier = await post("suppliers", { name: "Радиодетали " + suffix });
  const warehouse = (await get("warehouses/?page_size=200")).results.find(
    (w) => w.kind === "service_main",
  ).id;
  const category = (await get("part-categories/?search=SMD")).results.find(
    (c) => c.name === "SMD-резисторы",
  );
  const parts = [];
  for (const [i, tol] of ["1", "5", "0.5"].entries()) {
    const housing = i === 2 ? "1206" : "0805";
    const p = await post("parts", {
      category_id: category.id,
      min_stock: i === 1 ? "10" : "0",
      sale_price: "4.50",
      name: "Резистор 10 кОм " + tol + "% " + housing,
      card: {
        manufacturer_name: ["Yageo", "Vishay", "KOA"][i],
        component: {
          markings: [mark],
          package: housing,
          parameters: [
            { code: "sc_r", number: "10", unit: "kΩ" },
            { code: "sc_tol", number: tol, unit: "%" },
            { code: "sc_p", number: i === 2 ? "250" : "125", unit: "mW" },
          ],
        },
      },
    });
    const loc = await post("storage-locations", {
      warehouse,
      code: "R-" + (12 + i) + "-" + suffix,
      kind: "cell",
      name: "Ячейка " + i,
    });
    await post("stock/openings", {
      warehouse,
      location: loc.id,
      part: p.id,
      quantity: ["31", "8", "104"][i],
    });
    parts.push(p);
  }
  await page.goto(origin + "/purchases/new");
  await field("Поставщик").fill(supplier.name);
  await page
    .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
    .filter({ hasText: supplier.name })
    .click();
  await field("Кол-во").fill("17");
  await field("Себестоимость").fill("2,50");
  await page.getByRole("combobox", { name: "Номенклатура", exact: true }).fill(mark);
  await page.locator(".quick-part").filter({ hasText: "Свободно 31 из 31" }).waitFor();
  await page.getByText("Уточнить характеристики", { exact: true }).click();
  const panel = page.getByRole("dialog", { name: "Подбор по складу" });
  await panel.getByText("Свободно 104 из 104 шт").waitFor();
  assert.equal(await field("Поиск детали").inputValue(), mark);
  await panel.getByText("Свободно 8 из 8 шт").waitFor();
  assert.equal(await panel.locator(".picker-card").count(), 3);
  assert.ok((await panel.locator(".picker-different").count()) >= 3);
  for (const width of [1440, 390, 1280]) {
    await page.setViewportSize({ width, height: 910 });
    await page.waitForTimeout(300);
    assert.ok(await panel.evaluate((n) => n.scrollWidth <= n.clientWidth + 1));
    if (process.env.SHOTS)
      await page.screenshot({ path: process.env.SHOTS + "/repeat-" + width + ".png" });
  }
  await field("Корпус детали").fill("0805");
  await panel.getByText("Найдено 2").waitFor();
  await page.getByRole("combobox", { name: "Характеристика", exact: true }).fill("Допуск");
  await page
    .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
    .filter({ hasText: "Допуск" })
    .first()
    .click();
  await field("Значение параметра").fill("1");
  await panel.getByText("Найдено 1").waitFor();
  await button("Выбрать " + parts[0].article).click();
  assert.equal(await field("Кол-во").inputValue(), "17");
  assert.equal(await field("Цена продажи").inputValue(), "3.75");
  await button("Привязать артикул").click();
  await field("Новый артикул поставщика").fill(sku);
  await button("Привязать").click();
  await page.locator(".purchase-vendor .ant-tag").filter({ hasText: sku }).waitFor();
  await button("Добавить").click();
  await page.getByRole("combobox", { name: "Номенклатура", exact: true }).fill(sku);
  await page.locator(".quick-part").filter({ hasText: sku }).first().click();
  await page
    .locator(".purchase-entry .ant-select-selection-item")
    .filter({ hasText: parts[0].article })
    .waitFor();
  await button("Подбор по складу").click();
  await field("Поиск детали").fill(mark);
  await button("Выбрать " + parts[1].article).click();
  await button("Привязать артикул").click();
  await field("Новый артикул поставщика").fill(sku);
  await button("Привязать").click();
  await page.getByRole("alert").filter({ hasText: parts[0].article }).waitFor();
  assert.equal((await get("parts/" + parts[1].id + "/component/")).vendor_codes.length, 0);
  const empty = await post("parts", {
    category_id: category.id,
    name: "Резистор 10 кОм 2% 0603",
    sale_price: "3.80",
    card: { component: { markings: [mark], package: "0603" } },
  });
  await page.goto(origin + "/parts?search=" + mark);
  const rows = page.locator(".ant-table-tbody tr.ant-table-row");
  const byPart = (p) => rows.filter({ hasText: p.article });
  await byPart(empty).getByText("Нет остатков").waitFor();
  await byPart(parts[1]).getByText("Мин. 10 шт").waitFor();
  await byPart(parts[2]).getByText("104 шт").waitFor();
  const loc = byPart(parts[0]).getByRole("link", { name: /^R-12-/ });
  assert.match(await loc.getAttribute("href"), /^\/stock\/locations\/\d+$/);
  for (const width of [1440, 1280, 1200, 1024, 992, 768, 390, 360]) {
    await page.setViewportSize({ width, height: 930 });
    await page.waitForTimeout(300);
    await byPart(parts[0]).getByText(/31 шт/).waitFor();
    assert.ok(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
      "overflow " + width,
    );
    assert.ok(
      await page
        .locator(".ant-table-content")
        .evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
      "table overflow " + width,
    );
    if (process.env.SHOTS)
      await page.screenshot({ path: process.env.SHOTS + "/catalog-" + width + ".png" });
  }
  await page.setViewportSize({ width: 1440, height: 940 });
  await page.locator("thead").getByText("Свободно", { exact: true }).click();
  await rows.first().filter({ hasText: empty.article }).waitFor();
  async function filterStock(label, expected) {
    await page.getByRole("combobox", { name: "Наличие в каталоге" }).press("ArrowDown");
    await page
      .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
      .getByText(label, { exact: true })
      .click();
    await page.waitForFunction(
      (count) => document.querySelectorAll(".ant-table-tbody tr.ant-table-row").length === count,
      expected,
    );
  }
  await filterStock("Есть свободные", 3);
  await filterStock("Нет свободных", 1);
  await byPart(empty).waitFor();
  await filterStock("Ниже минимума", 1);
  await byPart(parts[1]).waitFor();
  await filterStock("Все позиции", 4);
  await loc.click();
  await page.waitForURL(/\/stock\/locations\/\d+$/);
  assert.deepEqual(errors, []);
  console.log(
    "Проверены подбор, привязка артикула, остатки в каталоге, фильтры и переход к ячейке.",
  );
} catch (error) {
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/repeat-error.png" });
  throw error;
} finally {
  await browser.close();
}
