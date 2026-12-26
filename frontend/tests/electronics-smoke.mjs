import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const suffix = randomUUID().slice(0, 8);
const base = origin + "/api/v1";

try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [signedIn] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.url() === base + "/auth/login/" && response.request().method() === "POST",
    ),
    page.getByRole("button", { name: "Войти", exact: true }).click(),
  ]);
  assert.equal(signedIn.status(), 200);
  const headers = { Authorization: `Bearer ${(await signedIn.json()).access}` };
  await page.waitForURL(origin + "/");

  const sku = `SC-V2-${suffix}`;
  const part = await call("POST", "/parts/", 201, { data: { article: sku, name: sku } });
  const alternate = await call("POST", "/parts/", 201, {
    data: { article: sku + "R", name: sku + "R" },
  });
  await call("POST", "/part-alternatives/", 201, {
    data: { part: part.id, replacement: alternate.id, source: "Паспорт компонента" },
  });
  const kit = await call("POST", "/repair-kits/", 201, {
    data: {
      code: `ci-${suffix}`,
      name: `Комплект ${suffix}`,
      items: [{ part: part.id, quantity: "1" }],
    },
  });
  assert.equal(kit.version, 1);
  await page.goto(origin + "/parts");
  await page.getByLabel("Поиск по каталогу").fill(sku);
  await page.getByLabel("Поиск по каталогу").press("Enter");
  await page.getByRole("button", { name: sku, exact: true }).click();
  const component = page.getByRole("dialog", { name: sku, exact: true });
  await component.getByText("Кандидат", { exact: true }).waitFor();
  await component.getByRole("button", { name: "Сравнить", exact: true }).click();
  await page.getByRole("dialog", { name: `Сравнение с ${sku}R` }).waitFor();
  await page.goto(origin + "/parts");
  await page.getByRole("button", { name: "Комплекты ремонта", exact: true }).click();
  const kits = page.getByRole("dialog", { name: "Комплекты ремонта" });
  await kits.getByRole("combobox").click();
  await page.getByText(`${kit.code} · Комплект ${suffix} · версия 1`, { exact: true }).click();
  await kits.getByRole("columnheader", { name: "Свободно на основном складе" }).waitFor();
  const availability = await call("GET", `/repair-kits/${kit.id}/availability/`, 200);
  assert.equal(availability[0].available, "0.000");

  const cases = await call("GET", "/repair-cases/", 200);
  assert.ok(cases.results.length);
  const revisions = `/repair-cases/${cases.results[0].id}/revisions/`;
  const symptom = `Неравномерный запуск ${suffix}`;
  const version = await call("POST", revisions, 201, {
    data: {
      symptom,
      cause: "Контакт",
      action: "Восстановлен контакт",
      outcome: "Годен",
      source: "Стенд",
    },
  });
  const pdf = Buffer.from("%PDF-1.7\n% synthetic schematic\n%%EOF\n");
  const file = await call("POST", `${revisions}${version.id}/files/`, 201, {
    multipart: {
      file: { name: "schematic-ci.pdf", mimeType: "application/pdf", buffer: pdf },
      kind: "schematic",
      source: "Тестовая схема",
      compatibility: "Ревизия теста",
      rights_confirmed: "true",
    },
  });
  await call("POST", `${revisions}${version.id}/state/`, 200, { data: { operation: "review" } });
  await call("POST", `${revisions}${version.id}/state/`, 200, {
    data: { operation: "publish", confirmed_anonymized: true },
  });
  await page.goto(origin + "/knowledge");
  const row = page.locator(".ant-card").filter({ hasText: symptom });
  await row.getByRole("button", { name: "Версии и файлы" }).click();
  await page
    .getByRole("dialog", { name: "Версии случая ремонта" })
    .getByText(file.filename)
    .waitFor();

  const model = await call("POST", "/equipment-models/", 201, {
    data: { name: `Стенд ${suffix}`, manufacturer: "Проверка", kind: "ИБП" },
  });
  const revision = await call("POST", "/equipment-revisions/", 201, {
    data: { equipment_model: model.id, code: "CI" },
  });
  const board = await call("POST", "/board-revisions/", 201, {
    data: { equipment_revision: revision.id, pcb_code: `CI-${suffix}` },
  });
  const photoBytes = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAFAAAAAoCAIAAADmAupWAAAATElEQVR4nO3PAQ0AIRDAsOf9qztFuIBktAq2NTPfS/7bAacZrjNcZ7jOcJ3hOsN1husM1xmuM1xnuM5wneE6w3WG6wzXGa4zXGe4bgO0KgLGuW+eywAAAABJRU5ErkJggg==",
    "base64",
  );
  const photo = await call("POST", `/board-revisions/${board.id}/photos/`, 201, {
    multipart: {
      file: { name: "board-ci.png", mimeType: "image/png", buffer: photoBytes },
      source: "Тестовый образец",
      confirmed: "true",
    },
  });
  await call("POST", `/board-revisions/${board.id}/photos/${photo.id}/markers/`, 201, {
    data: { position: "Q17", x: "0.125000", y: "0.750000", part: part.id },
  });
  await page.goto(origin + "/equipment");
  await page.getByRole("tab", { name: "Платы", exact: true }).click();
  await page
    .getByRole("row")
    .filter({ hasText: `CI-${suffix}` })
    .getByRole("button", { name: "Карта платы" })
    .click();
  const map = page.getByRole("dialog", { name: "Карта платы" });
  await map.getByRole("img", { name: "Фото платы с позициями компонентов" }).waitFor();
  await map.getByText("0.125000 · 0.750000", { exact: true }).waitFor();

  await page.goto(origin + "/reports");
  await page.getByRole("button", { name: "Аналитика ремонтов и склада" }).click();
  const report = page.getByRole("dialog", { name: "Аналитика ремонтов и склада" });
  await report.getByText("Кассовая выручка", { exact: true }).waitFor();
  await page.goto(origin + "/procurement?tab=offers");
  await page.getByRole("button", { name: "Проверить выгрузку API" }).click();
  await page
    .getByRole("dialog", { name: "Предложения из API поставщика" })
    .getByRole("button", { name: "Выбрать JSON" })
    .waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "Chromium проверил аналоги, комплекты, версии знаний, карту платы, аналитику и просмотр выгрузки.",
  );

  async function call(method, path, status, options = {}) {
    const response = await page.request.fetch(base + path, { method, headers, ...options });
    assert.equal(response.status(), status, `${method} ${path}: ${await response.text()}`);
    return response.json();
  }
} finally {
  await browser.close();
}
