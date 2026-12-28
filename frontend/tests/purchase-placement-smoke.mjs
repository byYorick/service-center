import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1440, height: 910 }, locale: "ru-RU" });
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const api = origin + "/api/v1/";
const suffix = randomUUID().slice(0, 6).toUpperCase();

try {
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([
    page.waitForResponse((response) => response.url().endsWith("/auth/login/")),
    page.getByRole("button", { name: "Войти" }).click(),
  ]);
  const headers = { Authorization: "Bearer " + (await login.json()).access };
  await page.waitForURL(origin + "/");

  async function post(path, data) {
    const response = await page.request.post(api + path, { data, headers });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }
  async function get(path) {
    const response = await page.request.get(api + path, { headers });
    assert.equal(response.status(), 200, await response.text());
    return response.json();
  }

  const warehouses = await get("warehouses/?kind=service_main&page_size=20");
  const warehouse = warehouses.results[0];
  const first = await post("storage-locations/", {
    warehouse: warehouse.id,
    code: "PR-A-" + suffix,
    name: "Ячейка A " + suffix,
    kind: "cell",
  });
  const second = await post("storage-locations/", {
    warehouse: warehouse.id,
    code: "PR-B-" + suffix,
    name: "Ячейка B " + suffix,
    kind: "cell",
  });
  const supplier = await post("suppliers/", { name: "Поставщик размещения " + suffix });
  const categories = await get("part-categories/?page_size=50");
  const category = categories.results[0];
  assert.ok(category, "Нужна категория номенклатуры");
  const part = await post("parts/", {
    category_id: category.id,
    name: "Деталь размещения " + suffix,
    sale_price: "20.00",
  });
  const purchase = await post("purchases/", {
    supplier: supplier.id,
    document_number: "ПР-" + suffix,
    items: [
      {
        part: part.id,
        condition: "new",
        quantity: "6",
        unit_cost: "10.00",
        placements: [
          { location: first.id, quantity: "4" },
          { location: second.id, quantity: "2" },
        ],
      },
    ],
  });

  await page.goto(origin + "/purchases/" + purchase.id);
  await page.getByRole("button", { name: "Разместить", exact: true }).waitFor();
  await page
    .getByText("PR-A-" + suffix)
    .first()
    .waitFor();
  await page.getByRole("button", { name: "Провести", exact: true }).click();
  await page.getByRole("button", { name: "Провести", exact: true }).last().click();
  await page.getByText("Закупка проведена").waitFor();
  await page.getByText("PR-A-" + suffix + ":").waitFor();

  const posted = await get("purchases/" + purchase.id + "/");
  const lot = posted.items[0].lot;
  const locations = await get("lots/" + lot + "/locations/");
  const byCode = Object.fromEntries(locations.map((row) => [row.location_code, row.quantity]));
  assert.equal(byCode[first.code], "4.000");
  assert.equal(byCode[second.code], "2.000");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(origin + "/purchases/" + purchase.id);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
