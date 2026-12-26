import assert from "node:assert/strict";
import { chromium } from "playwright";
const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
try {
  const page = await browser.newPage({ locale: "ru-RU", viewport: { width: 1440, height: 1100 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.setDefaultTimeout(20000);
  const button = (name) => page.getByRole("button", { name, exact: true });
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  await button("Войти").click();
  await page.waitForURL(origin + "/");
  const items = Array.from({ length: 10 }, (_, i) => ({
    id: i + 1,
    part: 1,
    part_article: "R" + i,
    part_name: "Резистор",
    part_unit: "шт",
    lot: 101 + i,
    quantity: "10.000",
    unit_cost: "1.00",
    line_total: "10.00",
    pack_size: "5.000",
    condition: "new",
    request_item: null,
  }));
  const doc = {
    id: 98765,
    status: "posted",
    supplier: 1,
    supplier_name: "Поставщик",
    date: "2026-01-02",
    document_number: "PRINT-10",
    created_by_name: "Оператор",
    posted_at: "2026-01-02T10:00:00Z",
    comment: "",
    items,
    total: "100.00",
    charges: null,
  };
  await page.route("**/api/v1/purchases/98765/", (r) => r.fulfill({ json: doc }));
  await page.route("**/api/v1/purchases/98765/print-addresses/", (r) =>
    r.fulfill({
      json: items.map((item, i) => ({
        lot_id: item.lot,
        part: 1,
        location_id: 1 + (i % 3),
        code: "A" + (i % 3),
        name: "Ячейка",
        category: null,
      })),
    }),
  );
  const ids = [],
    retries = [];
  await page.route("**/api/v1/labels/print/", (r) => {
    const { object_id } = r.request().postDataJSON();
    ids.push(object_id);
    return r.fulfill({
      status: 201,
      json: { id: object_id, status: object_id === 106 ? "failed" : "printed" },
    });
  });
  await page.route("**/api/v1/print-jobs/*/retry/", (r) => {
    retries.push(Number(r.request().url().split("/").at(-3)));
    return r.fulfill({ json: { id: 106, status: "printed" } });
  });
  await page.goto(origin + "/purchases/98765");
  await button("Печать этикеток").click();
  const modal = page.getByRole("dialog", { name: "Этикетки закупки" });
  async function mode(label) {
    await modal.locator(".ant-select").first().click();
    await page.locator(".ant-select-dropdown:visible").getByText(label, { exact: true }).click();
  }
  await mode("Уникальные адреса");
  await modal.getByText("3 шт.", { exact: true }).waitFor();
  await mode("По упаковкам");
  await modal.getByText("20 шт.", { exact: true }).waitFor();
  await mode("По партиям");
  assert.ok(await button("Все партии (10)").isDisabled());
  await modal.getByText("Рулон 30×20 мм установлен").click();
  await button("Все партии (10)").click();
  await button("Повторить строку").waitFor();
  assert.deepEqual(ids, [101, 102, 103, 104, 105, 106]);
  page.once("dialog", (d) => d.accept());
  await button("Повторить строку").click();
  await modal.getByText(/Отправлено 6/).waitFor();
  await button("Продолжить с неотправленных").click();
  await modal.getByText(/Отправлено 10/).waitFor();
  assert.deepEqual(
    ids,
    items.map((i) => i.lot),
  );
  assert.deepEqual(retries, [106]);
  assert.deepEqual(errors, []);
  console.log("Проверены 3 адреса, 20 упаковок, 10 партий и повтор шестой строки.");
} finally {
  await browser.close();
}
