import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ locale: "ru-RU", viewport: { width: 1616, height: 940 } });
page.setDefaultTimeout(7500);
const button = (name) => page.getByRole("button", { name, exact: true });
const field = (name) => page.getByLabel(name, { exact: true });
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const vendor = "SC-" + randomUUID().slice(0, 6);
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
  const [login] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/auth/login/")),
    button("Войти").click(),
  ]);
  const headers = { Authorization: "Bearer " + (await login.json()).access };
  const supplier = await page.request.post(origin + "/api/v1/suppliers/", {
    headers,
    data: { name: vendor },
  });
  assert.equal(supplier.status(), 201);
  await page.waitForURL(origin + "/");
  await page.goto(origin + "/purchases/new");
  async function pick(name, term) {
    await field(name).fill(term);
    await page
      .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
      .filter({ hasText: term })
      .first()
      .click();
  }
  await pick("Поставщик", vendor);
  await button("Новая номенклатура").click();
  const modal = page.getByRole("dialog");
  await pick("Категория", "Керамические конденсаторы");
  await field("Ёмкость").fill("0,1");
  await field("Напряжение").fill("50");
  await field("Диэлектрик").fill("X7R");
  await field("Корпус").fill("0805");
  await field("Диапазон температур").fill("-55");
  await field("Диапазон температур до").fill("125");
  await field("Артикул поставщика").fill(vendor);
  assert.match(await field("Наименование").inputValue(), /0,1 µF.*50 V.*X7R.*0805/);
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/card.png" });
  await modal.getByLabel("Наименование").fill("Конденсатор керамический 100 нФ 50 В X7R 0805");
  await modal.getByLabel("Цена продажи").fill("25,30");
  const [created] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/parts/") && r.request().method() === "POST"),
    button("Создать").click(),
  ]);
  assert.equal(created.status(), 201, await created.text());
  const { article } = await created.json();
  assert.match(article, /^C-\d{6}$/);
  await modal.waitFor({ state: "hidden" });
  await page.locator(".purchase-entry").getByText(article, { exact: false }).first().waitFor();
  await field("Кол-во").fill("0");
  await button("Добавить").click();
  await page.getByText("Больше 0, до 3 знаков после запятой").waitFor();
  await field("Кол-во").fill("2,5");
  await field("Себестоимость").fill("10,20");
  assert.equal(await field("Цена продажи").inputValue(), "15.30");
  await field("Наценка").fill("25");
  assert.equal(await field("Цена продажи").inputValue(), "12.75");
  await field("Цена продажи").fill("20");
  await field("Себестоимость").fill("11");
  assert.equal(await field("Цена продажи").inputValue(), "20");
  await field("Себестоимость").fill("10,20");
  await button("Добавить").click();
  const line = page.getByRole("row").filter({ hasText: article });
  await line.getByText("2,5", { exact: true }).waitFor();
  await page.getByText("25,50 ₽", { exact: true }).waitFor();
  const newName = "Электроника " + vendor;
  const phone = "900" + String(parseInt(vendor.slice(3), 16) % 10000000).padStart(7, "0");
  const selected = page.locator(".ant-select-selection-item");
  await field("Номер документа поставщика").fill("Т-001");
  await button("Добавить комментарий").click();
  await field("Комментарий").fill("Проверить допуск");
  await button("Свернуть комментарий").click();
  await button("Показать комментарий").waitFor();
  await button("Добавить поставщика").click();
  await modal.getByLabel("Наименование").fill(newName);
  await modal.getByLabel("Телефон").fill("8 " + phone);
  await modal.getByLabel("Контактное лицо").fill("Мария");
  await modal.getByLabel("Сайт").fill("shop.example.org");
  await modal.getByLabel("Комментарий").fill("Доставка в мастерскую");
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/supplier.png" });
  const [supplierCreated] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/suppliers/") && r.request().method() === "POST"),
    button("Создать").click(),
  ]);
  assert.equal(supplierCreated.status(), 201);
  const added = await supplierCreated.json();
  assert.equal(added.website, "https://shop.example.org");
  await button("Сменить").click();
  await modal.waitFor({ state: "hidden" });
  await selected.filter({ hasText: newName }).waitFor();
  await button("Добавить поставщика").click();
  await modal.getByLabel("Наименование").fill(vendor.toLowerCase());
  await button("Создать").click();
  await button("Выбрать").click();
  await button("Сменить").click();
  await modal.waitFor({ state: "hidden" });
  await selected.filter({ hasText: new RegExp("^" + vendor + "$") }).waitFor();
  await button("Добавить поставщика").click();
  await modal.getByLabel("Наименование").fill("Филиал " + vendor);
  await modal.getByLabel("Телефон").fill("+7" + phone);
  await button("Создать").click();
  await button("К полям").waitFor();
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/supplier-match.png" });
  await button("К полям").click();
  assert.equal(await modal.getByLabel("Наименование").inputValue(), "Филиал " + vendor);
  await button("Создать").click();
  await button("Создать нового").click();
  await button("Сменить").click();
  await modal.waitFor({ state: "hidden" });
  await selected.filter({ hasText: "Филиал " + vendor }).waitFor();
  await button("Добавить поставщика").click();
  await modal.getByLabel("Наименование").fill("Отмена");
  await modal.getByRole("button", { name: "Отмена" }).click();
  await modal.waitFor({ state: "hidden" });
  await pick("Поставщик", newName);
  await button("Оставить прежнего").click();
  await selected.filter({ hasText: "Филиал " + vendor }).waitFor();
  await button("Показать комментарий").click();
  assert.equal(await field("Комментарий").inputValue(), "Проверить допуск");
  await button("Свернуть комментарий").click();
  assert.equal(await field("Номер документа поставщика").inputValue(), "Т-001");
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
  await field("Поиск по каталогу").fill(vendor);
  await field("Поиск по каталогу").press("Enter");
  await page.getByText(article, { exact: true }).first().waitFor();
  await checkWidth(375);
  await checkWidth(1440);
  await button("Действия — " + article).click();
  await button("Изменить").click();
  assert.equal(await field("Диэлектрик").inputValue(), "X7R");
  assert.equal(await field("Диапазон температур").inputValue(), "-55");
  assert.equal(await field("Диапазон температур до").inputValue(), "125");
  await field("Диэлектрик").fill("C0G");
  await button("Сохранить").click();
  await modal.waitFor({ state: "hidden" });
  await page
    .getByRole("row")
    .filter({ hasText: article })
    .getByRole("button", { name: /Конденсатор/ })
    .click();
  await page.getByText("C0G", { exact: true }).first().waitFor();
  await page.evaluate(() => {
    window.print = () => {
      throw new Error("Unexpected browser print");
    };
  });
  await page.route("**/labels/parts/*/preview/", async (route) => {
    const response = await route.fetch();
    assert.equal(response.status(), 200);
    await route.fulfill({ response, json: { ...(await response.json()), device: "GP-1224T" } });
  });
  await button("Этикетка 30 × 20 мм").click();
  await button("Изменить макет").click();
  await field("Строка 1").fill("А-03-12");
  await field("Строка 2").fill("Керамика 0805");
  await field("Строка 3").fill("100 нФ · 50 В · C0G");
  await button("Сохранить шаблон").click();
  await page.waitForTimeout(process.env.SHOTS ? 5000 : 350);
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/label.png" });
  await button("К печати").click();
  const image = page.getByAltText("Предпросмотр этикетки", { exact: true });
  await image.waitFor();
  assert.deepEqual(
    await image.evaluate(async (img) => {
      await img.decode();
      return [img.naturalWidth, img.naturalHeight];
    }),
    [240, 160],
  );
  await field("Количество копий").fill("101");
  const send = page
    .getByRole("dialog")
    .filter({ hasText: "Печать этикетки · 30" })
    .getByRole("button", { name: "Печать", exact: true });
  assert.ok(await send.isDisabled());
  await field("Количество копий").fill("2");
  await page.route("**/labels/parts/*/print/", (route) =>
    route.fulfill({ status: 201, json: { status: "printed" } }),
  );
  const [job] = await Promise.all([
    page.waitForRequest((r) => r.url().endsWith("/print/") && r.url().includes("/labels/parts/")),
    send.click(),
  ]);
  const data = job.postDataJSON();
  assert.equal(data.copies, 2);
  assert.equal(data.device, "GP-1224T");
  assert.deepEqual(
    data.lines.slice(0, 3).map((line) => line.text),
    ["А-03-12", "Керамика 0805", "100 нФ · 50 В · C0G"],
  );
  await send.waitFor({ state: "hidden" });
  await page.goto(origin + "/suppliers?search=" + encodeURIComponent(newName));
  const contact = page.getByRole("row").filter({ hasText: newName });
  await contact.getByRole("link", { name: "shop.example.org" }).waitFor();
  await contact.getByRole("button", { name: "Изменить" }).click();
  assert.equal(await modal.getByLabel("Комментарий").inputValue(), "Доставка в мастерскую");
  await modal.getByLabel("Сайт").fill("https://store.example.org");
  await button("Сохранить").click();
  await contact.getByRole("link", { name: "store.example.org" }).waitFor();
  assert.deepEqual(errors, []);
  console.log("Проверены закупка, поставщики, совпадения, карточка детали и этикетка.");
} catch (error) {
  if (process.env.SHOTS)
    await page.screenshot({ path: process.env.SHOTS + "/failure.png", fullPage: true });
  throw error;
} finally {
  await browser.close();
}
