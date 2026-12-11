import assert from "node:assert/strict";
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

  const order = await post("/orders/", {
    client: fixture.client_id,
    device: fixture.device_id,
    defect_declared: "Сценарий резерва",
  });
  const base = `/orders/${order.id}/part-requirements/`;
  const requirement = await post(base, { part: fixture.part, quantity: "1" });
  const path = base + `${requirement.id}/`;
  await page.goto(origin + `/orders/${order.id}`);
  await page.getByRole("button", { name: "Резерв", exact: true }).click();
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
  assert.equal(reservation.lot, fixture.lot);
  assert.equal(reservation.reserved, "1.000");
  await page.getByText("В резерве 1", { exact: true }).waitFor();

  const action = path + `reservations/${reservation.id}/`;
  await page.getByRole("button", { name: "Выдать в ремонт", exact: true }).click();
  const [issued] = await Promise.all([
    waitPost(action + "issue/"),
    page
      .getByRole("dialog", { name: "Выдать в ремонт" })
      .getByRole("button", { name: "Выдать в ремонт", exact: true })
      .click(),
  ]);
  assert.equal(issued.status(), 200, await issued.text());
  const holding = (await issued.json()).reservation;
  assert.equal(holding.reserved, "0.000");
  assert.equal(holding.issued, "1.000");
  assert.ok(holding.repair_location);
  await page.getByRole("link", { name: "Зона ремонта", exact: true }).waitFor();

  await page.getByRole("button", { name: "Списать в заказ", exact: true }).click();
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
  assert.equal(result.reservation.issued, "0.000");
  await page.getByText("Списано 1", { exact: true }).waitFor();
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
