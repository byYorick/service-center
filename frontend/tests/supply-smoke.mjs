import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";

import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));

const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const root = "/api/v1";

try {
  const page = await browser.newPage({ locale: "ru-RU", viewport: { width: 1440, height: 1550 } });
  page.setDefaultTimeout(30000);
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

  const suffix = randomUUID().slice(0, 7);
  const supplier = await post("/suppliers/", { name: "Радиодетали " + suffix });
  const names = ["Резистор 10 кОм 0603", "Конденсатор 100 нФ 0805"];
  const parts = [];
  for (const [index, name] of names.entries()) {
    const item = await post("/parts/", {
      article: "SUP-" + suffix + "-" + index,
      name,
      min_stock: "3",
      card: { component: { target_stock: "5" } },
    });
    parts.push(item);
  }
  const button = (container, name) => container.getByRole("button", { name, exact: true });
  async function shot(container, name) {
    if (process.env.SHOTS)
      await container.screenshot({
        path: process.env.SHOTS + "/" + name + ".png",
        animations: "disabled",
      });
  }
  await page.goto(origin + "/procurement?tab=offers");
  await button(page, "Загрузить прайс XLSX / CSV").click();
  const dialog = page.getByRole("dialog");
  const valid = new Date(Date.now() + 86400000 * 7).toISOString().slice(0, 10);
  const observed = new Date(Date.now() - 86400000).toISOString();
  const csv =
    "SKU;Поставщик;Артикул поставщика;Цена;Валюта;Упаковка;Наличие;Доставка;Срок поставки;Дата проверки;Действует по;Источник\n" +
    parts
      .map((p, i) =>
        [
          p.sku,
          supplier.id,
          "RD-" + i,
          "4,50",
          "RUB",
          "4",
          "150",
          "10",
          "2",
          observed,
          valid,
          "Прайс",
        ].join(";"),
      )
      .join("\n");
  const upload = dialog.locator('input[type="file"]');
  await upload.setInputFiles({
    name: "supplier.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv),
  });
  await button(dialog, "Проверить без записи").click();
  await dialog.getByText("Проверка пройдена. Подтвердите применение.").waitFor();
  await shot(dialog, "price-list");
  await button(dialog, "Применить импорт").click();
  await dialog.getByText("Применено строк: 2").waitFor();
  await page.goto(origin + "/procurement");
  const search = page.getByPlaceholder("Артикул, маркировка или название");
  await search.fill(suffix);
  await search.press("Enter");
  for (const p of parts)
    await page.getByRole("row").filter({ hasText: p.article }).getByRole("checkbox").check();
  await button(page, "Сравнить корзину (2)").click();
  await button(dialog, "Рассчитать корзины").click();
  await dialog.getByText("82.00", { exact: true }).waitFor();
  await dialog.locator(".ant-table-row-expand-icon").first().click();
  await dialog.getByText("RD-0", { exact: true }).waitFor();
  await shot(dialog, "basket");
  await button(dialog, "В заявку").click();
  await dialog.getByText("Количество доступно у поставщика").first().waitFor();
  assert.equal(await dialog.getByLabel("Количество", { exact: true }).first().inputValue(), "8");
  await shot(dialog, "request");
  const [created] = await Promise.all([
    waitPost("/purchase-requests/"),
    button(dialog, "Создать заявку").click(),
  ]);
  assert.equal(created.status(), 201, await created.text());
  const request = await created.json();
  assert.equal(request.items.length, 2);
  assert.ok(request.items.every((r) => r.offer && r.quantity === "8.000"));
  const path = "/purchase-requests/" + request.id + "/";
  const row = page.getByRole("row").filter({ hasText: supplier.name });
  await button(row, "Изменить").click();
  await dialog.getByLabel("Комментарий").fill("Две позиции");
  const [revised] = await Promise.all([
    waitPost(path + "revise/"),
    button(dialog, "Сохранить изменения").click(),
  ]);
  assert.equal(revised.status(), 200, await revised.text());
  await button(row, "Подтвердить").click();
  await button(page.getByRole("dialog", { name: "Подтвердить заявку?" }), "Подтвердить").click();
  await button(row, "Оформить приход").click();
  await button(dialog, "Пропустить").last().click();
  await dialog.getByLabel("Получено, до 8").first().fill("2");
  await dialog.getByLabel("Себестоимость, ₽").first().fill("6,50");
  assert.equal(await dialog.getByLabel("Цена продажи, ₽").first().inputValue(), "9.75");
  await dialog.getByLabel("Наценка").first().fill("30");
  assert.equal(await dialog.getByLabel("Цена продажи, ₽").first().inputValue(), "8.45");
  await dialog.getByLabel("Цена продажи, ₽").first().fill("9,00");
  await shot(dialog, "receipt");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.setViewportSize({ width: 390, height: 2200 });
  await shot(dialog, "receipt-mobile");
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1));
  const [receipt] = await Promise.all([
    waitPost(path + "receipts/"),
    button(dialog, "Создать черновик прихода").click(),
  ]);
  assert.equal(receipt.status(), 201, await receipt.text());
  const draft = await receipt.json();
  assert.equal(draft.items.length, 1);
  assert.equal(draft.items[0].quantity, "2.000");
  assert.equal(draft.items[0].sale_price, "9.00");
  assert.equal(draft.cash_transaction_id, null);
  assert.deepEqual(errors, []);
  console.log("Прайс, дефицит, корзина, изменение заявки и частичный приход проверены.");
  async function post(path, data) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), 201, await response.text());
    return response.json();
  }
} catch (error) {
  if (process.env.SHOTS)
    await browser
      .contexts()[0]
      ?.pages()[0]
      ?.screenshot({ path: process.env.SHOTS + "/supply-error.png" });
  throw error;
} finally {
  await browser.close();
}
