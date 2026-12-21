import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1616, height: 940 } });
page.setDefaultTimeout(7500);
const button = (name) => page.getByRole("button", { name, exact: true });
const field = (name) => page.getByLabel(name, { exact: true });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const article = "SC-" + randomUUID().slice(0, 6);
const checkWidth = async (width) => {
  await page.setViewportSize({ width, height: 940 });
  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
  assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
    "overflow " + width,
  );
  if (process.env.SHOTS)
    await page.screenshot({ path: process.env.SHOTS + "/line-" + width + ".png", fullPage: true });
};
try {
  await page.goto(origin + "/login");
  await field("Логин").fill("browser_ci");
  await field("Пароль").fill("browser-ci-test-password");
  await button("Войти").click();
  await page.waitForURL(origin + "/");
  await page.goto(origin + "/purchases/new");
  await button("Новая номенклатура").click();
  const modal = page.getByRole("dialog");
  await modal.getByLabel("Артикул").fill(article);
  await modal.getByLabel("Наименование").fill("Конденсатор керамический 100 нФ 50 В X7R 0805");
  await modal.getByLabel("Цена продажи").fill("25,30");
  await button("Создать").click();
  await modal.waitFor({ state: "hidden" });
  await page.locator(".purchase-entry").getByText(article, { exact: false }).first().waitFor();
  await field("Кол-во").fill("0");
  await button("Добавить").click();
  await page.getByText("Больше 0, до 3 знаков после запятой").waitFor();
  await field("Кол-во").fill("2,5");
  await field("Себестоимость").fill("10,20");
  await button("Добавить").click();
  const line = page.getByRole("row").filter({ hasText: article });
  await line.getByText("2,5", { exact: true }).waitFor();
  await page.getByText("25,50 ₽", { exact: true }).waitFor();
  const table = page.locator(".purchase-lines table");
  assert.ok(
    await table.evaluate((t) =>
      [...t.rows].every((row) =>
        [...row.cells].every((cell, i) => cell.offsetLeft === t.rows[0].cells[i].offsetLeft),
      ),
    ),
  );
  for (const width of [1616, 1366, 1280, 1024, 768, 390, 360]) await checkWidth(width);
  await button("Изменить").click();
  await field("Кол-во").fill("4");
  await button("Применить изменения").click();
  await page.getByText("40,80 ₽", { exact: true }).waitFor();
  await button("Изменить").click();
  await field("Кол-во").fill("5");
  await button("Отменить изменения").click();
  await page.getByText("40,80 ₽", { exact: true }).waitFor();
  await button("Удалить").click();
  await page.getByText("Позиции закупки · 0").waitFor();
  await page.goto(origin + "/parts");
  await field("Поиск по каталогу").fill(article);
  await field("Поиск по каталогу").press("Enter");
  await page.getByText(article, { exact: true }).first().waitFor();
  await checkWidth(375);
  await checkWidth(1440);
  assert.deepEqual(errors, []);
} catch (error) {
  if (process.env.SHOTS)
    await page.screenshot({ path: process.env.SHOTS + "/failure.png", fullPage: true });
  throw error;
} finally {
  await browser.close();
}
