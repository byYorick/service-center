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

  const warehouseList = await page.request.get(origin + root + "/warehouses/", { headers });
  const warehouse = (await warehouseList.json()).results.find((row) => row.kind === "service_main");
  const source = await post("/storage-locations/", {
    warehouse: warehouse.id,
    code: `RES-${randomUUID().slice(0, 8)}`,
    kind: "cell",
    name: "Ячейка резерва",
  });
  const opening = await post("/stock/openings/", {
    part: fixture.part,
    warehouse: warehouse.id,
    location: source.id,
    quantity: "3.000",
    unit_cost: "20.00",
    sale_price: "50.00",
  });
  const order = await post("/orders/", {
    client: fixture.client_id,
    device: fixture.device_id,
    defect_declared: "Сценарий резерва",
    technician: fixture.technician_id,
  });
  const base = `/orders/${order.id}/part-requirements/`;
  const requirement = await post(base, { part: fixture.part, quantity: "3" });
  const path = base + `${requirement.id}/`;
  await page.goto(origin + `/orders/${order.id}`);
  await page.getByRole("tab", { name: "Работы и детали" }).click();
  await page.getByRole("button", { name: "Резерв", exact: true }).click();
  const reserveDialog = page.getByRole("dialog", { name: "Зарезервировать" });
  const address = reserveDialog.getByLabel("Адрес источника");
  await address.click();
  await address.fill(source.code);
  await page.locator(".ant-select-item-option-content").filter({ hasText: source.code }).click();
  const partPicker = reserveDialog.getByLabel("Партия", { exact: true });
  await partPicker.click();
  await page
    .locator(".ant-select-item-option-content")
    .filter({ hasText: opening.lot_barcode })
    .click();
  await reserveDialog.getByLabel("Количество", { exact: true }).fill("4");
  await reserveDialog.getByRole("button", { name: "Зарезервировать", exact: true }).click();
  await reserveDialog.getByText("Укажите не больше 3").waitFor();
  await reserveDialog.getByLabel("Количество", { exact: true }).fill("3,000");
  const [reserved] = await Promise.all([
    waitPost(path + "reserve/"),
    page
      .getByRole("dialog", { name: "Зарезервировать" })
      .getByRole("button", { name: "Зарезервировать", exact: true })
      .click(),
  ]);
  assert.equal(reserved.status(), 201, await reserved.text());
  assert.ok(reserved.request().headers()["idempotency-key"]);
  const [reservation] = await reserved.json();
  assert.equal(reservation.lot, opening.lot_id);
  assert.equal(reservation.reserved, "3.000");
  const distribution = (screen) =>
    screen.getByRole("cell").filter({
      has: screen.getByRole("link", { name: opening.lot_barcode, exact: true }),
    });
  const supply = page
    .getByRole("cell")
    .filter({ has: page.getByText("В резерве", { exact: true }) });
  await supply.getByText("В резерве 3", { exact: true }).waitFor();
  await distribution(page).getByText("В резерве 3", { exact: true }).waitFor();

  const tech = await browser.newPage();
  await tech.goto(origin + "/login");
  await tech.getByLabel("Логин", { exact: true }).fill("browser_tech");
  await tech.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  await tech.getByRole("button", { name: "Войти", exact: true }).click();
  await tech.waitForURL(origin + "/");
  await tech.goto(origin + `/orders/${order.id}`);
  await tech.getByRole("tab", { name: "Работы и детали" }).click();
  await distribution(tech).getByText("В резерве 3", { exact: true }).waitFor();
  assert.equal(await tech.getByRole("button", { name: "Выдать в ремонт", exact: true }).count(), 0);
  await tech.close();
  const action = path + `reservations/${reservation.id}/`;
  await page.getByRole("button", { name: "Выдать в ремонт", exact: true }).click();
  await page
    .getByRole("dialog", { name: "Выдать в ремонт" })
    .getByLabel("Количество", { exact: true })
    .fill("2,0");
  const [issued] = await Promise.all([
    waitPost(action + "issue/"),
    page
      .getByRole("dialog", { name: "Выдать в ремонт" })
      .getByRole("button", { name: "Выдать в ремонт", exact: true })
      .click(),
  ]);
  assert.equal(issued.status(), 200, await issued.text());
  const holding = (await issued.json()).reservation;
  assert.equal(holding.reserved, "1.000");
  assert.equal(holding.issued, "2.000");
  assert.ok(holding.repair_location);
  await page.getByRole("link", { name: "Зона ремонта", exact: true }).waitFor();

  await page.getByRole("button", { name: "Списать в заказ", exact: true }).click();
  await page
    .getByRole("dialog", { name: "Списать в заказ" })
    .getByLabel("Количество", { exact: true })
    .fill("1");
  const [used] = await Promise.all([
    waitPost(action + "use/"),
    page
      .getByRole("dialog", { name: "Списать в заказ" })
      .getByRole("button", { name: "Списать в заказ", exact: true })
      .click(),
  ]);
  assert.equal(used.status(), 200, await used.text());
  const result = await used.json();
  assert.equal(result.reservation.used, "1.000");
  assert.equal(result.part.reservation, reservation.id);
  assert.equal(result.part.price, "50.00");
  assert.equal(result.reservation.issued, "1.000");
  await distribution(page)
    .getByText("В резерве 1 · Выдано 1 · Списано 1", { exact: true })
    .waitFor();
  await page.getByRole("button", { name: "Вернуть на склад", exact: true }).click();
  const [returned] = await Promise.all([
    waitPost(action + "return/"),
    page
      .getByRole("dialog", { name: "Вернуть на склад" })
      .getByRole("button", { name: "Вернуть на склад", exact: true })
      .click(),
  ]);
  assert.equal(returned.status(), 200, await returned.text());
  const final = (await returned.json()).reservation;
  assert.equal(final.returned, "1.000");
  assert.equal(final.issued, "0.000");
  assert.deepEqual(errors, []);
  console.log("Chromium подтвердил резерв, выдачу в отдельную зону и расход запчасти в заказ.");

  async function post(path, data) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }
} finally {
  await browser.close();
}
