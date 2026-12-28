import assert from "node:assert/strict";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const errors = [];
async function login(username) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, hasTouch: true });
  page.setDefaultTimeout(15000);
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill(username);
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  await page.getByRole("button", { name: "Войти", exact: true }).tap();
  await page.waitForURL(origin + "/");
  return page;
}

const nav = (page) => page.getByRole("navigation", { name: "Основная навигация" });
const more = (page) => nav(page).getByRole("button", { name: "Ещё" });
const sections = (page) => page.getByRole("navigation", { name: "Разделы сервиса" });
const link = (scope, name) => scope.getByRole("link", { name, exact: true });
async function checkBar(page, width, height, labels) {
  await page.setViewportSize({ width, height });
  const bar = nav(page);
  if (width >= 992) {
    await page.locator(".work-nav").waitFor();
    assert.equal(await bar.count(), 0);
    return;
  }
  await bar.waitFor();
  await page.evaluate(
    () =>
      new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  );
  const buttons = await bar.locator("a,button").evaluateAll((nodes) =>
    nodes.map((node) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return {
        text: node.innerText.trim(),
        x,
        y,
        width,
        height,
        visible: node.contains(document.elementFromPoint(x + width / 2, y + height / 2)),
      };
    }),
  );
  assert.deepEqual(
    buttons.map((b) => b.text),
    labels,
  );
  for (const b of buttons) {
    assert.ok(
      b.visible &&
        b.width >= 44 &&
        b.height >= 44 &&
        b.y >= height - 70 &&
        b.y + b.height <= height &&
        b.x >= 0 &&
        b.x + b.width <= width + 1,
      JSON.stringify(b),
    );
  }
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
}
try {
  const page = await login("browser_ci");
  const bar = nav(page);
  const admin = ["Главная", "Заказы", "Приёмка", "Склад", "Ещё"];
  await link(bar, "Приёмка").tap();
  const notes = page.getByLabel("Неисправность со слов клиента");
  await notes.waitFor();
  for (const mode of ["light", "dark"]) {
    if (mode === "dark") await page.getByRole("button", { name: "Тёмная тема" }).tap();
    assert.equal(await page.locator("html").getAttribute("data-mode"), mode);
    for (const width of [1366, 1024, 992, 991, 768, 390, 360, 320]) {
      await checkBar(page, width, width === 320 ? 640 : 844, admin);
    }
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await checkBar(page, 320, 640, admin);
    const accept = await page.getByRole("button", { name: "Принять", exact: true }).boundingBox();
    assert.ok(accept.y + accept.height <= (await bar.boundingBox()).y);
    await more(page).tap();
    const menu = sections(page);
    await menu.waitFor();
    await link(menu, "Сотрудники").scrollIntoViewIfNeeded();
    assert.ok(
      await menu.evaluate((node) =>
        [node, node.parentElement, ...node.querySelectorAll("a")].every(
          (el) => el.scrollWidth <= el.clientWidth + 1,
        ),
      ),
    );
    await page.keyboard.press("Escape");
    await menu.waitFor({ state: "hidden" });
    await link(bar, "Приёмка").tap();
    await page.waitForFunction(() => window.scrollY === 0);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.locator("#client").fill("Клиент проверки ремонта");
  await page
    .locator(".ant-select-item-option:visible")
    .filter({ hasText: "Клиент проверки ремонта" })
    .first()
    .tap();
  await page
    .getByRole("group", { name: "Оборудование клиента" })
    .getByRole("button", { name: /SC-BROWSER-TEST/ })
    .tap();
  await page.getByRole("button", { name: /Ещё аппарат/ }).tap();
  await page.getByLabel("Свои условия для аппарата 2").check();
  await page.getByLabel("Оценка аппарата").fill("275,25");
  await notes.first().fill("Проверка перехода");
  await link(bar, "Приёмка").tap();
  await link(bar, "Склад").tap();
  await page.getByRole("button", { name: "Остаться" }).tap();
  assert.equal(await notes.first().inputValue(), "Проверка перехода");
  await link(bar, "Склад").tap();
  await page.getByRole("button", { name: "Уйти с черновиком" }).tap();
  await page.waitForURL(origin + "/stock");
  await bar.locator('a[href="/stock"][aria-current="page"]').waitFor();
  assert.equal(await link(bar, "Склад").getAttribute("aria-current"), "page");
  await page.goBack();
  await page.getByRole("button", { name: "Продолжить" }).tap();
  assert.equal(await notes.first().inputValue(), "Проверка перехода");
  assert.equal(await page.getByLabel("Оценка аппарата").inputValue(), "275,25");
  await link(bar, "Заказы").tap();
  await page.getByRole("button", { name: "Уйти без сохранения" }).tap();
  await page.waitForURL(origin + "/orders");
  await page.route("**/api/v1/orders/?**", (route) =>
    route.fulfill({
      json: {
        count: 1,
        results: [
          {
            id: 1,
            number: "TEST-01",
            client: 1,
            client_name: "Клиент",
            device_label: "ИБП",
            total: "150.50",
            debt: "150.50",
            status: "ready",
          },
        ],
      },
    }),
  );
  await more(page).tap();
  await link(sections(page), "Выдача").tap();
  await page.waitForURL(origin + "/orders/issue");
  await page.locator("main input[type=checkbox]").last().check();
  const review = page.getByRole("button", { name: /Проверить \(1\)/ });
  await review.waitFor();
  const rect = await review.boundingBox();
  assert.ok(rect.y + rect.height <= (await bar.boundingBox()).y);
  await review.tap();
  await page.getByRole("button", { name: "Выдать (1)" }).scrollIntoViewIfNeeded();
  await link(bar, "Главная").tap();
  await page.waitForURL(origin + "/");
  await more(page).tap();
  await link(sections(page), "Клиенты").tap();
  await page.waitForURL(origin + "/clients");
  await bar.locator('button[aria-current="page"]').waitFor();
  assert.equal(await more(page).getAttribute("aria-current"), "page");
  await page.close();

  for (const name of ["browser_tech", "browser_stock", "browser_reception"]) {
    const tech = await login(name);
    const reception = name === "browser_reception";
    await checkBar(tech, 320, 640, reception ? admin : ["Главная", "Заказы", "Склад", "Ещё"]);
    await more(tech).tap();
    await sections(tech).waitFor();
    for (const label of [
      "Сотрудники",
      "Настройки печати",
      ...(reception ? [] : ["Приёмка", "Выдача"]),
    ]) {
      assert.equal(await link(sections(tech), label).count(), 0);
    }
    await link(sections(tech), "Остатки").tap();
    await tech.waitForURL(origin + "/stock");
    await tech.close();
  }
  assert.deepEqual(errors, []);
  console.log("Проверены нижняя навигация, роли, темы, выдача и возврат к черновику.");
} finally {
  await browser.close();
}
