import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
page.setDefaultTimeout(15000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const button = (name) => page.getByRole("button", { name, exact: true });
const base = origin + "/api/v1";
const response = (path, method = "POST") =>
  page.waitForResponse((r) => r.url() === base + path && r.request().method() === method && r.ok());

try {
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([response("/auth/login/"), button("Войти").click()]);
  await page.waitForURL(origin + "/");
  const headers = { Authorization: "Bearer " + (await login.json()).access };
  const get = async (path) => (await page.request.get(base + path, { headers })).json();
  const post = async (path, data) => {
    const result = await page.request.post(base + path, { headers, data });
    assert.equal(result.status(), 201, await result.text());
    return result.json();
  };
  const warehouse = (await get("/warehouses/")).results.find((row) => row.kind === "service_main");
  const article = "TEST-SERVICE-" + randomUUID().slice(0, 8);
  const part = await post("/parts/", { article, name: "Проверка подмены" });
  const opening = () =>
    post("/stock/openings/", {
      part: part.id,
      warehouse: warehouse.id,
      quantity: "2",
      unit_cost: "10.00",
      sale_price: "50.00",
    });
  const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
  const field = (label) => page.getByLabel(label, { exact: true });
  const option = (value) =>
    page
      .locator(
        ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
      )
      .filter({ hasText: value })
      .first();
  const confirm = () => page.locator(".ant-popconfirm .ant-btn-primary").click();
  const dialog = (name) => page.getByRole("dialog", { name, exact: true });
  const donor = await opening();
  const draft = await post("/teardowns/", { source_lot: donor.lot_id });
  const teardown = "/teardowns/" + draft.id + "/";
  assert.equal(draft.source_cost, "20.00");
  const item = await post(teardown + "items/", {
    part: fixture.part,
    quantity: "1",
    estimated_value: "5.00",
  });
  await page.goto(origin + teardown.slice(0, -1));
  await field("Комментарий").fill("Сохранить при правке строк");
  const qty = field("Количество · " + item.part_article);
  const estimate = field("Оценка · " + item.part_article);
  await qty.fill("2,5");
  await qty.press("Tab");
  await estimate.fill("15,50");
  await estimate.press("Tab");
  await button("Провести").click();
  const [posted] = await Promise.all([response(teardown + "post/"), confirm()]);
  const result = await posted.json();
  assert.equal(result.comment, "Сохранить при правке строк");
  assert.equal(result.items[0].quantity, "2.500");
  assert.equal(result.items[0].estimated_value, "15.50");
  assert.equal(result.items[0].allocated_cost, "20.00");
  await button("Позже").click();
  await button("Отменить проведение").click();
  await page.getByPlaceholder("Причина отмены").fill("Ошибка выбора донора");
  await Promise.all([
    response(teardown + "void/"),
    dialog("Отмена проведения").getByRole("button", { name: "Отменить проведение" }).click(),
  ]);
  assert.equal((await get("/lots/" + donor.lot_id + "/")).balance, "2.000");

  await page.goto(origin + "/loaners");
  await page.getByRole("button", { name: /Поставить в фонд/ }).click();
  const create = dialog("Постановка в подменный фонд");
  await create.getByLabel("Номенклатура").fill(article);
  await option(article).click();
  await create.getByLabel("Инвентарный номер").fill(article);
  const serial = "SN-" + article;
  await create.getByLabel("Серийный номер").fill(serial);
  await create.getByLabel("Источник", { exact: true }).press("ArrowDown");
  await option("Собственные остатки").click();
  await create.getByLabel("Партия-источник").press("ArrowDown");
  await option(donor.lot_barcode).click();
  await create.getByLabel("Цена при обмене").fill("200,50");
  const [added] = await Promise.all([response("/loaner-items/"), button("Поставить").click()]);
  const loaner = await added.json();
  assert.equal(loaner.exchange_price, "200.50");
  await page.goto(origin + "/loaners/" + loaner.id);
  const [opened] = await Promise.all([
    response("/loaner-repairs/"),
    button("Создать ремонт").click(),
  ]);
  const repair = "/loaner-repairs/" + (await opened.json()).id + "/";
  await button("Добавить работу").click();
  const work = dialog("Добавить работу");
  await work.getByLabel("Вид работ").click();
  await option(/./).click();
  await work.getByLabel("Количество").fill("1,5");
  await work.getByLabel(/Стоимость вложения/).fill("10,50");
  await Promise.all([
    response(repair + "works/"),
    work.getByRole("button", { name: "Добавить", exact: true }).click(),
  ]);
  await button("Провести").click();
  const [done] = await Promise.all([response(repair + "post/"), confirm()]);
  assert.equal((await done.json()).cost_total, "15.75");
  await button("Отменить проведение").click();
  await Promise.all([response(repair + "void/"), confirm()]);
  await page.getByText("Отменён", { exact: true }).waitFor();
  assert.equal((await get("/loaner-items/" + loaner.id + "/")).invested_cost, "0.00");

  const order = await post("/orders/", { client: fixture.client_id, device: fixture.device_id });
  const path = "/orders/" + order.id + "/";
  await post(path + "works/", { work_type: fixture.work, price: "100.00", quantity: "1" });
  await post(path + "payments/", {
    amount: "40.50",
    kind: "advance",
    method: "card",
    comment: "Аванс за ремонт",
  });
  await page.goto(origin + path.slice(0, -1) + "?tab=payment");
  await page.getByText("Аванс за ремонт", { exact: true }).waitFor();
  await button("Возврат").click();
  const refund = dialog("Возврат клиенту");
  await refund.getByLabel("Сумма").fill("40,51");
  await button("Вернуть").click();
  await refund.getByText(/К возврату не больше/).waitFor();
  await refund.getByLabel("Сумма").fill("10,25");
  await refund.getByLabel("Причина").fill("Уточнение аванса");
  const [returned] = await Promise.all([response(path + "refund/"), button("Вернуть").click()]);
  assert.equal((await returned.json()).debt, "69.75");
  await page.getByText("Уточнение аванса", { exact: true }).waitFor();
  await page.goto(origin + path.slice(0, -1) + "?tab=loaners");
  await button("Выдать подмену").click();
  const issue = dialog("Выдача подмены");
  await issue.getByLabel("Единица фонда").fill(serial);
  await option(article).click();
  const deposit = issue.getByLabel("Залог", { exact: true });
  assert.equal(await deposit.inputValue(), "");
  await issue.getByRole("button", { name: "Выдать", exact: true }).click();
  await issue.getByText("Введите залог с точностью до копеек или 0").waitFor();
  await deposit.fill("20,50");
  const [issued] = await Promise.all([
    response(path + "loaners/"),
    issue.getByRole("button", { name: "Выдать", exact: true }).click(),
  ]);
  const record = await issued.json();
  assert.equal(record.deposit_amount, "20.50");
  await button("Позже").click();
  await button("Возврат").click();
  await Promise.all([
    response("/loaner-issues/" + record.id + "/return/"),
    button("Принять возврат").click(),
  ]);
  await button("Позже").click();
  assert.equal((await get("/loaner-items/" + loaner.id + "/")).state, "in_fund");
  assert.equal((await get(path)).debt, "69.75");

  await page.goto(origin + "/cash?date_from=2025-01-03&date_to=2025-01-04");
  await page.getByRole("link", { name: "Отчёт за смену", exact: true }).click();
  assert.equal(await field("С").inputValue(), "2025-01-03");
  assert.equal(await field("По").inputValue(), "2025-01-04");
  await field("По").fill("2025-01-01");
  await button("Показать").click();
  await page.getByText("Конец периода раньше начала").waitFor();
  await button("Сегодня").click();
  await page.waitForURL(
    (url) =>
      url.searchParams.get("date_from") === url.searchParams.get("date_to") &&
      url.searchParams.has("date_from"),
  );
  const today = new URL(page.url()).searchParams.get("date_from");
  await page.waitForFunction((day) => document.querySelector("#date_from")?.value === day, today);
  await field("С").fill("2025-01-03");
  await button("Сегодня").click();
  await page.waitForFunction((day) => document.querySelector("#date_from")?.value === day, today);
  await page.getByText("Залоги и прочее", { exact: true }).waitFor();
  assert.equal(await field("С").inputValue(), await field("По").inputValue());
  assert.deepEqual(errors, []);
  console.log("Проверены разборка, возврат донора, ремонт подмены и возврат части аванса.");
} finally {
  await browser.close();
}
