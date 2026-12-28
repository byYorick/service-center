import assert from "node:assert/strict";
import { chromium } from "playwright";
const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
try {
  const context = await browser.newContext();
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const button = (name) => page.getByRole("button", { name, exact: true });
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const login = button("Войти");
  let rejectLogin;
  const rejected = new Promise((resolve) => {
    rejectLogin = resolve;
  });
  await page.route(
    "**/api/v1/auth/login/",
    async (route) => {
      await rejected;
      await route.fulfill({ status: 400, body: "Bad Request" });
    },
    { times: 1 },
  );
  try {
    await Promise.all([page.waitForRequest("**/api/v1/auth/login/"), login.click()]);
    assert.ok(await login.isDisabled());
    assert.equal(await login.getAttribute("aria-busy"), "true");
  } finally {
    rejectLogin();
  }
  await page.getByText("Не удалось войти (HTTP 400).", { exact: true }).waitFor();
  assert.ok(await login.isEnabled());
  await login.click();
  await page.waitForURL(origin + "/");
  const shortcuts = page.getByRole("navigation", { name: "Быстрые действия" });
  for (const [label, href] of [
    ["Приёмка", "/orders/intake"],
    ["Ремонт", "/orders?status_group=open"],
    ["Выдача", "/orders/issue"],
  ]) {
    assert.equal(
      await shortcuts.getByRole("link", { name: new RegExp(label) }).getAttribute("href"),
      href,
    );
  }
  await button("Тёмная тема").click();
  await page.reload();
  await button("Светлая тема").waitFor();
  assert.equal(await page.locator("html").getAttribute("data-mode"), "dark");
  await button("Только мои").click();
  await page.getByRole("button", { name: "Только мои", pressed: true }).waitFor();
  assert.match(await page.locator(".queue-heading a").getAttribute("href"), /technician=\d+/);
  await button("Ждём детали").click();
  await page.getByRole("button", { name: "Ждём детали", pressed: true }).waitFor();
  await page.reload();
  await button("Ждём детали").waitFor();
  assert.equal(await button("Ждём детали").getAttribute("aria-pressed"), "true");
  assert.equal(await button("Только мои").getAttribute("aria-pressed"), "true");
  await page.goto(origin + "/cash");
  await page.getByRole("button", { name: /Ручная операция/ }).click();
  const manual = page.getByRole("dialog");
  await manual.getByLabel("Сумма", { exact: true }).fill("25,35");
  await manual.getByLabel("Основание", { exact: true }).fill("Проверка сторно");
  const [created] = await Promise.all([
    page.waitForResponse((response) => response.url().endsWith("/cash/manual/")),
    button("Провести").click(),
  ]);
  assert.equal(created.status(), 201);
  const transaction = await created.json();
  assert.equal(transaction.amount, "25.35");
  const original = page.locator("tr[data-row-key='" + transaction.id + "']");
  await original.getByRole("button", { name: "Сторно", exact: true }).click();
  await page
    .getByRole("dialog")
    .getByText(/Основание исходной операции/)
    .waitFor();
  await page.getByLabel("Причина сторно").fill("Ошибочная операция");
  const [reversed] = await Promise.all([
    page.waitForResponse((response) =>
      response.url().endsWith("/cash/" + transaction.id + "/reverse/"),
    ),
    button("Сторнировать").click(),
  ]);
  assert.equal(reversed.status(), 201);
  const reversal = await reversed.json();
  assert.equal(reversal.comment, "Ошибочная операция");
  await original.getByText("Отменено операцией №" + reversal.id, { exact: true }).waitFor();
  assert.equal(await original.getByRole("button", { name: "Сторно" }).count(), 0);
  const orders = [1, 2, 3].map((id) => ({
    id,
    number: "TEST-0" + id,
    client: id,
    client_name: "Иванов",
    device_label: "Аппарат",
    total: "500.00",
    debt: "100.00",
    status: "ready",
  }));
  await page.route(/\/api\/v1\/orders\/[123]\/$/, (route) => {
    const row = orders[Number(route.request().url().split("/").at(-2)) - 1];
    return route.fulfill({
      json: {
        ...row,
        device_serial_number: "SN-" + row.id,
        completeness: "Кабель",
        navigation: {
          blocked: row.id === 3 ? { issued: "Не возвращена подмена" } : {},
          can_issue_with_debt: false,
        },
      },
    });
  });
  let fail = true;
  await page.route("**/api/v1/orders/?**", (route) =>
    route.fulfill(
      fail
        ? { status: 503, json: { detail: "Ошибка" } }
        : { json: { count: orders.length, results: orders } },
    ),
  );
  await page.goto(origin + "/orders/issue");
  await page.getByText("Не удалось загрузить очередь", { exact: true }).waitFor();
  assert.equal(await page.getByText("Нет готовых к выдаче заказов").count(), 0);
  fail = false;
  await button("Повторить").click();
  const marks = page.locator("tbody tr[data-row-key] input[type=checkbox]");
  await marks.first().check();
  const sw = page.getByRole("switch");
  await sw.click();
  await page.locator("main textarea").fill("Только первый заказ");
  await marks.nth(1).check();
  assert.equal(await sw.isChecked(), false);
  assert.equal(await page.locator("main textarea").inputValue(), "");
  await marks.first().uncheck();
  assert.ok(await button("Выдать (1)").isDisabled());
  await sw.click();
  await page.locator("main textarea").fill("Только второй заказ");
  orders[1].debt = "90.00";
  await button("Выдать (1)").click();
  await page.getByText("Данные изменились. Проверьте выбор заново.").first().waitFor();
  assert.equal(await sw.isChecked(), false);
  await marks.first().check();
  await marks.nth(2).check();
  await page.getByText("Не возвращена подмена").waitFor();
  const messages = page.locator("#issue-review details");
  assert.equal(await messages.count(), 3);
  assert.match(await messages.first().textContent(), /TEST-01/);
  assert.doesNotMatch(await messages.first().textContent(), /TEST-02/);
  const payments = [];
  await page.route("**/api/v1/orders/*/payments/", (route) => {
    const id = Number(new URL(route.request().url()).pathname.split("/").at(-3));
    payments.push(id);
    if (id === 1) {
      orders[0].debt = "0.00";
      return route.fulfill({ status: 201, json: {} });
    }
    return route.fulfill({ status: 400, json: { detail: "Ошибка оплаты" } });
  });
  await page.getByRole("button", { name: /Оплатить долг/ }).click();
  await button("Принять оплату").click();
  await page.getByText(/TEST-02.*Отклонён/).waitFor();
  await page.getByText(/TEST-03.*Не отправлен/).waitFor();
  assert.deepEqual(payments, [1, 2]);
  await page.unroute("**/api/v1/orders/*/payments/");
  const replay = [];
  await page.route("**/api/v1/orders/*/payments/", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: [] });
    replay.push(route.request().headers()["idempotency-key"]);
    return route.fulfill({ status: 503, json: { detail: "Связь прервана" } });
  });
  await page.getByRole("button", { name: /Оплатить долг/ }).click();
  await button("Принять оплату").click();
  await page.getByText("Сверьте оплату заказа TEST-02").waitFor();
  assert.ok(await page.getByRole("button", { name: /Оплатить долг/ }).isDisabled());
  assert.equal(replay.length, 2);
  assert.ok(replay[0] && replay[0] === replay[1]);
  await page.unroute("**/api/v1/orders/*/payments/");
  await page.unroute("**/api/v1/orders/?**");
  await page.unroute(/\/api\/v1\/orders\/[123]\/$/);

  await page.goto(origin + "/orders/intake");
  const client = page.locator("main .ant-select").first();
  await client.click();
  await page.locator(".ant-select-item-option-content").first().click();
  await page.getByRole("button", { name: /Ещё аппарат/ }).click();
  const notes = page.getByPlaceholder("БП, сумка…");
  await notes.first().fill("Первый аппарат");
  await notes.nth(1).fill("Второй аппарат");
  await client.hover();
  await client.locator(".ant-select-clear").click();
  await button("Отмена").click();
  assert.equal(await notes.nth(1).inputValue(), "Второй аппарат");
  await button("К заказам").click();
  await button("Остаться").click();
  assert.equal(await notes.first().inputValue(), "Первый аппарат");
  await button("К заказам").click();
  await button("Уйти без сохранения").click();
  await page.waitForURL(origin + "/orders");

  const board = "/orders?view=board&status_group=open";
  await page.goto(origin + board);
  await page.locator("#orders-board a").first().click();
  await page.getByRole("tab", { name: "Диагностика", exact: true }).click();
  await page.waitForURL(/tab=diagnostics/);
  const detail = new URL(page.url()).pathname;
  await page.getByRole("link", { name: /К списку заказов/ }).click();
  await page.waitForURL(origin + board);

  for (const route of [
    "/",
    board,
    "/clients",
    "/work-types",
    "/cash",
    "/orders/intake",
    "/orders/issue",
    "/parts",
    "/stock",
    "/orders",
    detail,
  ]) {
    await page.goto(origin + route);
    await page.waitForLoadState("networkidle");
    await page.locator("main").waitFor();
    for (const width of [360, 390, 768, 1280, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
      const measured = await page.evaluate(() => document.documentElement.scrollWidth);
      assert.ok(measured <= width, route + " " + width + " → " + measured);
      const overflow = await page
        .locator(".ant-table-content, .ant-table-body, #orders-board")
        .evaluateAll((nodes) =>
          nodes.some((node) => node.clientWidth > 0 && node.scrollWidth > node.clientWidth + 1),
        );
      assert.ok(!overflow, "Горизонтальная прокрутка внутри " + route + " при ширине " + width);
    }
  }
  await page.setViewportSize({ width: 320, height: 640 });
  for (const route of ["/orders/intake", "/print-jobs"]) {
    await page.goto(origin + route);
    const field =
      route === "/orders/intake"
        ? page.getByLabel("Обещанный срок")
        : page.locator(".ant-picker-range input").first();
    await field.click();
    const calendar = page.locator(".ant-picker-dropdown:visible .ant-picker-panel-container");
    await calendar.waitFor();
    await calendar.evaluate(async (node) => {
      const popup = node.closest(".ant-picker-dropdown");
      await Promise.all(popup.getAnimations().map((animation) => animation.finished));
    });
    const bounds = await calendar.boundingBox();
    assert.ok(
      bounds &&
        bounds.x >= 0 &&
        bounds.x + bounds.width <= 320 &&
        bounds.y >= 0 &&
        bounds.y + bounds.height <= 640,
      "Календарь выходит за границы экрана " + route,
    );
    await page.keyboard.press("Escape");
  }

  for (const path of [
    "/orders/1bad",
    "/stock/lots/1.5",
    "/clients/1e2",
    "/sales/9007199254740993",
  ]) {
    await page.goto(origin + path);
    await page.getByText(/Некорректный идентификатор/).waitFor();
  }
  // Выход на общем рабочем месте завершает сеанс и во второй вкладке.
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(origin + "/");
  const second = await context.newPage();
  second.on("pageerror", (error) => errors.push(error.message));
  await second.goto(origin + "/users");
  await second.getByText("Добавить", { exact: true }).waitFor();
  await second.evaluate(() => sessionStorage.setItem("intake-draft", "test"));
  await page.getByRole("button", { name: /Выйти/ }).click();
  for (const tab of [page, second]) {
    await tab.getByLabel("Логин", { exact: true }).waitFor();
  }
  assert.equal(await second.evaluate(() => sessionStorage.getItem("intake-draft")), null);
  assert.deepEqual(errors, []);
  console.log(
    "Проверены касса, сторно, очередь, подтверждение долга, частичная оплата и шесть размеров экрана.",
  );
} finally {
  await browser.close();
}
