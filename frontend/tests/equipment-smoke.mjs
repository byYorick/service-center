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
  const waitWrite = (path, method = "POST") =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === root + path && response.request().method() === method,
    );
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([
    waitWrite("/auth/login/"),
    page.getByRole("button", { name: "Войти", exact: true }).click(),
  ]);
  assert.equal(login.status(), 200);
  const { access } = await login.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const suffix = randomUUID().slice(0, 8);
  const modelName = `ИБП ${suffix}`;
  await page.getByRole("link", { name: "Оборудование", exact: true }).click();
  await page.getByRole("button", { name: "Добавить запись" }).click();
  const create = page.getByRole("dialog", { name: "Добавить запись" });
  await create.getByLabel("Производитель").fill("Учебный стенд");
  await create.getByLabel("Модель", { exact: true }).fill(modelName);
  await create.getByLabel("Тип", { exact: true }).fill("ИБП");
  const [created] = await Promise.all([
    waitWrite("/equipment-models/"),
    create.getByRole("button", { name: "Сохранить" }).click(),
  ]);
  assert.equal(created.status(), 201, await created.text());
  const model = await created.json();
  const revisionA = await post("/equipment-revisions/", {
    equipment_model: model.id,
    code: "Версия A",
  });
  const revisionB = await post("/equipment-revisions/", {
    equipment_model: model.id,
    code: "Версия B",
  });
  const board = await post("/board-revisions/", {
    equipment_revision: revisionA.id,
    pcb_code: `PCB-${suffix}`,
  });
  const fault = await post("/fault-codes/", {
    equipment_model: model.id,
    equipment_revision: revisionA.id,
    code: "E-17",
    description: "Ошибка для браузерной проверки",
  });
  const warehouseList = await page.request.get(origin + root + "/warehouses/", { headers });
  assert.equal(warehouseList.status(), 200);
  const warehouse = (await warehouseList.json()).results.find((row) => row.kind === "service_main");
  const location = await post("/storage-locations/", {
    warehouse: warehouse.id,
    code: `DEV-${suffix}`,
    kind: "shelf",
    name: "Приём оборудования",
  });
  const devices = `/clients/${fixture.client_id}/devices/`;
  const deviceA = await post(devices, {
    kind: "ИБП",
    serial_number: `A-${suffix}`,
    equipment_model: model.id,
    equipment_revision: revisionA.id,
  });
  const deviceB = await post(devices, {
    kind: "ИБП",
    serial_number: `B-${suffix}`,
    equipment_model: model.id,
    equipment_revision: revisionB.id,
  });
  const orderB = await post("/orders/", { client: fixture.client_id, device: deviceB.id });
  const unknown = await post("/orders/", { client: fixture.client_id, device: fixture.device_id });
  assert.equal(unknown.equipment_revision, null);
  const orderA = await post("/orders/", { client: fixture.client_id, device: deviceA.id });
  await page.goto(origin + `/orders/${orderA.id}`);
  const panel = page.getByText("Оборудование в ремонте", { exact: true });
  await panel.waitFor();
  await page.getByText("Версия A", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Уточнить оборудование" }).click();
  const form = page.getByRole("dialog", { name: "Уточнить оборудование" });
  await select(form, "Плата", board.pcb_code);
  await select(form, "Код ошибки", fault.code);
  await select(form, "Место хранения", location.code);
  const [updated] = await Promise.all([
    waitWrite(`/orders/${orderA.id}/equipment/`, "PATCH"),
    form.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(updated.status(), 200, await updated.text());
  assert.equal((await updated.json()).device_location, location.id);
  await page.getByText(location.code, { exact: true }).waitFor();
  await page.getByRole("link", { name: "История ревизии" }).click();
  await page.getByText("История ревизии", { exact: true }).waitFor();
  await page.getByRole("link", { name: orderA.number, exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: orderB.number, exact: true }).count(), 0);
  assert.equal(await page.getByRole("link", { name: unknown.number, exact: true }).count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    "Chromium подтвердил каталог, хранение устройства и поиск ремонта по конкретной ревизии.",
  );

  async function post(path, data) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }

  async function select(dialog, label, value) {
    const input = dialog.getByLabel(label, { exact: true });
    await input.click();
    await input.fill(value);
    await page.locator(".ant-select-item-option-content").filter({ hasText: value }).click();
  }
} finally {
  await browser.close();
}
