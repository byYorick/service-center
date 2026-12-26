import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const api = "/api/v1";
  const responseFor = (endpoint, method, status) =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === api + endpoint &&
        response.request().method() === method &&
        (status === undefined || response.status() === status),
    );

  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const login = responseFor("/auth/login/", "POST");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  const signedIn = await login;
  assert.equal(signedIn.status(), 200);
  const { access } = await signedIn.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const openOrder = await acceptDevice();
  const orderPath = `/orders/${openOrder.id}`;
  await page.getByRole("button", { name: "Контакт и смета" }).click();
  const contact = page.getByRole("dialog", { name: "Контакт и смета" });
  await contact.getByLabel("Следующее действие").fill("Позвонить по результатам диагностики");
  await contact.getByRole("button", { name: "Сохранить контакт" }).click();
  await contact.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Сверка деталей" }).click();
  const review = page.getByRole("dialog", { name: "Сверка перед выдачей" });
  await review.getByText("Только расхождения").click();
  await review.getByText("Расхождений нет").waitFor();
  await review.locator(".ant-modal-close").click();
  await review.waitFor({ state: "hidden" });
  await expectPdf("Квитанция", "acceptance_receipt", openOrder.id);
  await page.getByRole("button", { name: "Начать диагностику", exact: true }).click();
  await confirmStatus("diagnostics");
  await page.getByRole("button", { name: "На согласование", exact: true }).click();
  await confirmStatus("approval");
  await page.getByRole("button", { name: "Начать ремонт", exact: true }).click();
  await confirmStatus("in_repair");
  await page.setViewportSize({ width: 320, height: 560 });
  const actions = page.getByRole("region", { name: "Действия по этапу" });
  await actions.getByRole("button", { name: "На контроль качества" }).waitFor();
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
  await page.waitForFunction(() => window.scrollY > 0);
  const position = await actions.boundingBox();
  assert.ok(
    position &&
      position.y >= 0 &&
      position.y + position.height <= 560 &&
      position.x + position.width <= 320,
  );
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole("button", { name: "Добавить работу", exact: true }).click();
  const works = page.getByRole("dialog", { name: "Добавить работы" });
  await works.getByLabel("Вид работ", { exact: true }).click();
  await page
    .locator(
      ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
    )
    .filter({ hasText: /\(100,00\s*₽\)/ })
    .first()
    .click();
  await works.locator('input[placeholder="По прайсу"][value="100.00"]').waitFor();
  await works.getByLabel("Цена, ₽").fill("110,50");
  await works.getByLabel("Скидка, ₽").fill("10,50");
  const attempts = [];
  const workRoute = "**" + api + orderPath + "/works/";
  await page.route(workRoute, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    attempts.push(route.request().headers()["idempotency-key"]);
    if (attempts.length > 2) return route.continue();
    if (attempts.length === 1) assert.equal((await route.fetch()).status(), 201);
    await route.fulfill({ status: 503, body: "temporary gateway interruption" });
  });
  await works.getByRole("button", { name: "Добавить", exact: true }).click();
  await page.getByText(/Не удалось добавить работы/).waitFor();
  await Promise.all([
    responseFor(orderPath + "/works/", "POST", 201),
    works.locator(".ant-modal-footer button.ant-btn-primary:not(.ant-btn-loading)").click(),
  ]);
  await works.waitFor({ state: "hidden" });
  assert.ok(attempts[0]);
  assert.deepEqual(attempts, [attempts[0], attempts[0], attempts[0]]);
  await page.unroute(workRoute);
  await post(orderPath + "/parts/", { lot: fixture.lot, quantity: "1", price: "50.00" }, 201);
  await post(orderPath + "/transition/", { to_status: "quality_check" }, 200);
  const templates = await page.request.get(origin + api + "/quality/templates/", { headers });
  assert.equal(templates.status(), 200);
  const basic = (await templates.json()).results.find((row) => row.code === "basic");
  await post(
    orderPath + "/quality/",
    {
      template: basic.id,
      results: basic.items.map(({ code }) => ({ item_code: code, status: "pass" })),
    },
    201,
  );
  await post(orderPath + "/transition/", { to_status: "ready" }, 200);

  const payments = await payAfterGatewayError(openOrder.id);
  assert.equal(payments.count, 1);
  assert.equal(payments.results[0].amount, "150.00");
  await issueOrder(openOrder);
  await page.goto(origin + orderPath);
  await expectPdf("Акт работ", "work_act", openOrder.id);
  await page.getByRole("button", { name: "Хронология заказа" }).click();
  const timeline = page.getByRole("list", { name: "Хронология заказа" });
  await timeline.getByText(/Испытания пройдены/).waitFor();
  await timeline.getByText(/Доплата.*150,00/).waitFor();
  await timeline.getByText(/Готов к выдаче → Выдан/).waitFor();
  const dates = await timeline
    .locator("time")
    .evaluateAll((nodes) => nodes.map((node) => Date.parse(node.dateTime)));
  assert.ok(
    dates.length >= 9 &&
      dates.every((stamp, i) => Number.isFinite(stamp) && (!i || stamp <= dates[i - 1])),
  );
  await page
    .getByRole("group", { name: "События заказа" })
    .getByRole("button", { name: "Ремонт", exact: true })
    .click();
  assert.equal(await timeline.getByText(/Доплата/).count(), 0);
  await timeline.getByText(/Запчасть ·/).waitFor();
  await timeline.getByText(/Работа ·/).click();
  await page.waitForURL(/tab=work/);
  assert.deepEqual(errors, []);
  console.log("Браузерный сценарий прошёл от приёмки до выдачи с одним платежом при повторе.");

  async function confirmStatus(status) {
    const [response] = await Promise.all([
      responseFor(orderPath + "/transition/", "POST", 200),
      page.getByRole("button", { name: "Выполнить", exact: true }).click(),
    ]);
    assert.equal((await response.json()).status, status);
    await page.locator(".route-" + status + ' [aria-current="step"]').waitFor();
  }

  async function acceptDevice() {
    await page.goto(origin + "/orders/intake");
    await chooseOption("Поиск по имени или телефону", fixture.client, fixture.client);
    await chooseOption("Оборудование", fixture.device);
    await page.getByLabel("Неисправность со слов клиента").fill("Нет питания");
    await page.getByLabel("Предварительная оценка").fill("150,00");
    assert.equal(await page.getByText("Выберите клиента", { exact: true }).count(), 0);
    // Сервер сохранил заказ, но браузер потерял оба ответа. Повтор с клавиатуры.
    const keys = [];
    let firstId;
    const routePath = `**${api}/orders/`;
    await page.route(routePath, async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      keys.push(route.request().headers()["idempotency-key"]);
      if (keys.length > 2) return route.continue();
      if (keys.length === 1) {
        const saved = await route.fetch();
        assert.equal(saved.status(), 201);
        firstId = (await saved.json()).items[0].id;
      }
      await route.fulfill({ status: 503, body: "temporary gateway interruption" });
    });
    const accept = page.getByRole("button", { name: "Принять", exact: true });
    await accept.click();
    await page.getByText(/Не удалось принять оборудование/).waitFor();
    assert.equal(
      await page.getByLabel("Неисправность со слов клиента").inputValue(),
      "Нет питания",
    );
    const accepted = responseFor("/orders/", "POST", 201);
    await accept.press("Enter");
    const response = await accepted;
    assert.ok(keys[0]);
    assert.deepEqual(keys, [keys[0], keys[0], keys[0]]);
    assert.equal((await response.json()).items[0].id, firstId);
    await page.unroute(routePath);
    assert.equal(response.status(), 201, await response.text());
    assert.equal(response.request().postDataJSON().estimate, "150.00");
    const order = (await response.json()).items[0];
    await page.waitForURL(origin + `/orders/${order.id}`);
    await page.getByText(/Не удалось принять оборудование/).waitFor({ state: "hidden" });
    assert.equal(order.technician, order.receptionist);
    return order;
  }

  async function chooseOption(placeholder, label, query) {
    const combo = page.locator(".ant-select").filter({ hasText: placeholder }).locator("input");
    await combo.click();
    if (query) await combo.fill(query);
    await page.locator(".ant-select-item-option-content").filter({ hasText: label }).click();
  }

  async function post(path, data, expected) {
    const response = await page.request.post(origin + api + path, { data, headers });
    assert.equal(response.status(), expected, await response.text());
    return response.json();
  }

  async function expectPdf(button, type, id) {
    await page.getByRole("button", { name: "Печать", exact: true }).click();
    const [response] = await Promise.all([
      responseFor(`/documents/${type}/${id}.pdf`, "GET"),
      page.getByRole("button").filter({ hasText: button }).click(),
    ]);
    assert.equal(response.status(), 200);
    assert.equal((await response.body()).subarray(0, 5).toString(), "%PDF-");
  }

  async function payAfterGatewayError(id) {
    const path = `/orders/${id}/payments/`;
    const keys = [];
    await page.goto(origin + `/orders/${id}`);
    await page.route(`**${api}${path}`, async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      keys.push(route.request().headers()["idempotency-key"]);
      if (keys.length > 1) return route.continue();
      const completed = await route.fetch();
      assert.equal(completed.status(), 201);
      await route.fulfill({ status: 503, body: "temporary gateway interruption" });
    });

    await page.getByRole("button", { name: "Принять оплату", exact: true }).click();
    const modal = page.getByRole("dialog", { name: "Принять оплату" });
    const amount = modal.getByLabel("Сумма", { exact: true });
    await amount.fill("151,00");
    await modal.getByRole("button", { name: "Принять", exact: true }).click();
    await modal.getByText(/К оплате не больше/).waitFor();
    assert.equal(keys.length, 0);
    await amount.fill("150,00");
    const paid = responseFor(path, "POST", 201);
    await modal.getByRole("button", { name: "Принять", exact: true }).click();
    await paid;
    assert.equal(keys.length, 2);
    assert.ok(keys[0]);
    assert.equal(keys[0], keys[1]);
    await page.unroute(`**${api}${path}`);

    const response = await page.request.get(origin + api + path, { headers });
    assert.equal(response.status(), 200);
    return response.json();
  }

  async function issueOrder(order) {
    await page.goto(origin + "/orders/issue");
    const row = page.getByRole("row").filter({ hasText: order.number });
    await row.getByRole("checkbox").check();
    const keys = [];
    await page.route("**/api/v1/orders/bulk-transition/", async (route) => {
      keys.push(route.request().headers()["idempotency-key"]);
      if (keys.length === 1) {
        const result = await route.fetch();
        assert.equal(result.status(), 200);
        return route.fulfill({ status: 503, body: "lost response" });
      }
      return route.continue();
    });
    const issued = responseFor("/orders/bulk-transition/", "POST", 200);
    await page.getByRole("button", { name: "Выдать (1)", exact: true }).click();
    const response = await issued;
    assert.ok(keys[0]);
    assert.deepEqual(keys, [keys[0], keys[0]]);
    assert.equal(response.status(), 200);
    const confirmed = response.request().postDataJSON().expected[order.id];
    assert.equal(confirmed.status, "ready");
    assert.equal(confirmed.debt, "0.00");
    assert.deepEqual((await response.json()).succeeded, [order.id]);
  }
} finally {
  await browser.close();
}
