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
  const second = await createLocation(`CI-B-${suffix}`);
  const part = await post("/parts/", {
    article: `CI-STOCK-${suffix}`,
    name: "Партия адресной проверки",
  });
  const received = await post("/stock/openings/", {
    part: part.id,
    warehouse: warehouse.id,
    location: first.id,
    quantity: "5",
    unit_cost: "20.00",
  });
  assert.equal(received.movement.location, first.id);

  await page.goto(origin + "/stock");
  await page.getByRole("link", { name: "Места хранения", exact: true }).click();
  await page.waitForURL(origin + "/stock/locations");
  await page.getByRole("heading", { name: "Места хранения" }).waitFor();
  const [scanned] = await Promise.all([
    wait(`/scan/${first.barcode}/`),
    page.evaluate((code) => {
      // USB-сканер отправляет символы одной серией и завершает ввод клавишей Enter.
      for (const key of [...code, "Enter"]) {
        document.body.dispatchEvent(
          new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }),
        );
      }
    }, first.barcode),
  ]);
  assert.equal(scanned.status(), 200);
  await page.waitForURL(origin + `/stock/locations/${first.id}`);

  const row = page.getByRole("row").filter({ hasText: part.article });
  await row.getByRole("button", { name: "Переместить", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Перемещение из ячейки" });
  const toLocation = dialog.getByLabel("Адрес назначения");
  await toLocation.click();
  const [pickedAddress] = await Promise.all([
    wait(`/scan/${second.barcode}/`),
    toLocation.evaluate((input, code) => {
      for (const key of [...code, "Enter"]) {
        input.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      }
    }, second.barcode),
  ]);
  assert.equal(pickedAddress.status(), 200);
  await dialog.getByText(new RegExp(second.code)).waitFor();
  assert.equal(new URL(page.url()).pathname, `/stock/locations/${first.id}`);
  await dialog.getByLabel("Количество").fill("2");
  const [posted] = await Promise.all([
    wait("/stock/transfers/", "POST"),
    dialog.getByRole("button", { name: "Переместить", exact: true }).click(),
  ]);
  assert.equal(posted.status(), 201, await posted.text());
  const result = await posted.json();
  assert.deepEqual(
    result.movements.map((entry) => [entry.location, entry.quantity]),
    [
      [first.id, "-2.000"],
      [second.id, "2.000"],
    ],
  );
  await dialog.waitFor({ state: "hidden" });
  await page
    .getByRole("row")
    .filter({ hasText: part.article })
    .getByText("3", { exact: true })
    .waitFor();
  await page.goto(origin + `/stock/lots/${received.lot_id}`);
  const placements = page.getByRole("region", { name: "Остатки по адресам" });
  await placements
    .getByRole("row")
    .filter({ hasText: second.code })
    .getByText("2", { exact: true })
    .waitFor();

  const label = await page.request.get(
    origin + root + `/labels/preview/?template=location&object_id=${first.id}`,
    { headers },
  );
  assert.equal(label.status(), 200);
  assert.equal((await label.body()).subarray(1, 4).toString(), "PNG");
  assert.deepEqual(errors, []);
  console.log(
    "Сканер открыл ячейку. Chromium подтвердил парное перемещение, остатки по двум ячейкам и PNG этикетки.",
  );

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
