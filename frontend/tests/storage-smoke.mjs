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
    .first()
    .waitFor();

  const label = await page.request.get(
    origin + root + `/labels/preview/?template=location&object_id=${first.id}`,
    { headers },
  );
  assert.equal(label.status(), 200);
  assert.equal((await label.body()).subarray(1, 4).toString(), "PNG");
  // Карантин и списание брака с причиной на узком экране.
  const locations = await page.request.get(
    origin + root + "/storage-locations/?kind=quarantine&warehouse=" + warehouse.id,
    { headers },
  );
  const quarantine = (await locations.json()).results[0];
  const held = await post("/stock/openings/", {
    part: part.id,
    warehouse: warehouse.id,
    location: quarantine.id,
    quantity: "1.5",
    comment: "Нужна проверка",
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(origin + "/stock/locations/" + quarantine.id);
  await page
    .getByRole("row")
    .filter({ hasText: held.lot_barcode })
    .getByRole("button", { name: "Списать брак" })
    .click();
  const scrap = page.getByRole("dialog", { name: "Списание брака" });
  await scrap.getByLabel("Количество").fill("0,5");
  await scrap.getByRole("button", { name: "Списать брак" }).click();
  await scrap.getByText("Опишите дефект").waitFor();
  await scrap.getByLabel("Причина брака").fill("Пробой");
  const [written] = await Promise.all([
    wait("/stock/write-offs/batch/", "POST"),
    scrap.getByRole("button", { name: "Списать брак" }).click(),
  ]);
  assert.equal(written.status(), 201, await written.text());
  const movement = (await written.json()).movements[0];
  assert.equal(movement.quantity, "-0.500");
  assert.equal(movement.comment, "Брак: Пробой");
  await scrap.waitFor({ state: "hidden" });

  const draft = await post("/inventories/", { warehouse: warehouse.id });
  const path = "/inventories/" + draft.id + "/";
  await page.goto(origin + "/stock" + path.slice(0, -1));
  const add = page.getByRole("button", { name: "Добавить строку" });
  async function count(cell, fact) {
    const lot = page.getByLabel("Партия", { exact: true });
    await lot.click();
    await lot.fill(received.lot_barcode);
    await page
      .locator(".ant-select-item-option")
      .filter({ hasText: received.lot_barcode })
      .first()
      .click();
    await page.getByRole("button", { name: new RegExp(cell.code) }).click();
    await page.getByPlaceholder("Факт").fill(fact);
    const [saved] = await Promise.all([wait(path + "lines/", "PUT"), add.click()]);
    assert.equal(saved.status(), 200, await saved.text());
    assert.ok(saved.request().headers()["idempotency-key"]);
    await page.getByLabel("Факт " + received.lot_barcode + " " + cell.code).waitFor();
  }
  await count(first, "3");
  const firstFact = page.getByLabel("Факт " + received.lot_barcode + " " + first.code);
  await firstFact.fill("2,5");
  await count(second, "2");
  assert.equal(await firstFact.inputValue(), "2.5");
  await page
    .getByRole("row")
    .filter({ hasText: second.code })
    .getByRole("button", { name: "Пересчитать" })
    .click();
  await Promise.all([
    wait(path + "lines/", "PUT"),
    page.getByRole("button", { name: "Подтвердить", exact: true }).click(),
  ]);
  await page.getByRole("button", { name: "Только расхождения" }).click();
  assert.equal(await firstFact.inputValue(), "2.5");
  await page.getByRole("button", { name: "Провести", exact: true }).click();
  const [applied] = await Promise.all([
    wait(path + "apply/", "POST"),
    page.locator(".ant-popconfirm").getByRole("button", { name: "Провести", exact: true }).click(),
  ]);
  assert.equal(applied.status(), 200, await applied.text());
  assert.deepEqual(
    (await applied.json()).movements.map((m) => [m.location, m.quantity]),
    [[first.id, "-0.500"]],
  );
  // Оформление начального остатка с потерей ответа и повтором.
  await page.setViewportSize({ width: 1366, height: 900 });
  async function selectField(name, text) {
    const input = page.getByLabel(name, { exact: true });
    await input.click();
    await input.fill(text);
    const listId = await input.getAttribute("aria-controls");
    await page
      .locator(`.ant-select-dropdown:has([id="${listId}"]) .ant-select-item-option`)
      .filter({ hasText: text })
      .first()
      .click();
  }
  await page.goto(origin + "/stock/openings");
  await selectField("Номенклатура", part.article);
  await selectField("Склад", warehouse.name);
  await selectField("Адрес размещения", first.code);
  await page.getByLabel("Количество", { exact: true }).fill("1,5");
  await page.getByLabel("Себестоимость единицы").fill("3,25");
  const retries = [];
  const openingLots = [];
  await page.route("**/stock/openings/", async (route) => {
    retries.push(route.request().headers()["idempotency-key"]);
    const real = await route.fetch();
    openingLots.push((await real.json()).lot_id);
    if (retries.length === 1) return route.fulfill({ status: 503, body: "" });
    return route.fulfill({ response: real });
  });
  await page.getByRole("button", { name: "Оприходовать" }).click();
  await page.waitForURL(/\/stock\/lots\/\d+$/);
  assert.ok(retries[0]);
  assert.ok(openingLots[0]);
  assert.deepEqual(openingLots, [openingLots[0], openingLots[0]]);
  assert.deepEqual(retries, [retries[0], retries[0]]);
  await page.unroute("**/stock/openings/");
  await page.goto(origin + "/stock/transfers");
  await selectField("Номенклатура", part.article);
  await selectField("Со склада", warehouse.name);
  await selectField("На склад", warehouse.name);
  await selectField("С адреса", first.code);
  await selectField("На адрес", second.code);
  await page.getByLabel("Количество", { exact: true }).fill("1,5");
  await page.getByText(received.lot_barcode, { exact: true }).waitFor();
  await page.getByText("Вручную", { exact: true }).click();
  const take = page.getByLabel("Взять из партии " + received.lot_barcode);
  await take.fill("1");
  const moveButton = page.getByRole("button", { name: "Переместить", exact: true });
  await moveButton.click();
  await page.getByText("Сумма по партиям должна совпадать с количеством перемещения").waitFor();
  await take.fill("1,5");
  const [moved] = await Promise.all([wait("/stock/transfers/", "POST"), moveButton.click()]);
  assert.equal(moved.status(), 201, await moved.text());
  assert.deepEqual(
    (await moved.json()).movements.map((m) => m.quantity),
    ["-1.500", "1.500"],
  );
  assert.deepEqual(errors, []);
  console.log(
    "Проверены сканер, этикетка, ввод с повтором, перемещения, списание брака и пересчёт с проведением.",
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
