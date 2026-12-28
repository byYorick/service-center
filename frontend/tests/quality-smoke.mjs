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

  const repair = await post("/orders/", { client: fixture.client_id, device: fixture.device_id });
  const order = `/orders/${repair.id}`;
  await page.goto(origin + order);
  const stage = (name) => page.getByRole("button", { name: "Этап " + name, exact: true });
  await stage("Приёмка").waitFor();
  await page.getByRole("button", { name: "Изменить", exact: true }).click();
  await page.getByLabel("Диагноз", { exact: true }).fill("Повторная диагностика");
  await page.getByRole("button", { name: "Все этапы", exact: true }).click();
  await page
    .getByRole("dialog", { name: "Маршрут заказа" })
    .getByRole("button", { name: /Составление сметы/ })
    .click();
  await page.getByLabel("Сумма сметы, ₽").fill("450,50");
  const savePatch = (name) =>
    Promise.all([
      page.waitForResponse(
        (r) => r.request().method() === "PATCH" && new URL(r.url()).pathname === root + order + "/",
      ),
      page.getByRole("button", { name, exact: true }).click(),
    ]).then(([r]) => r.json());
  assert.equal((await savePatch("Сохранить смету")).estimate, "450.50");
  await page.getByText(/Без оценки → 450,50/).waitFor();
  await stage("Приёмка").click();
  const updated = await savePatch("Сохранить реквизиты");
  assert.equal(updated.diagnosis, "Повторная диагностика");
  assert.equal(updated.estimate, "450.50");
  await stage("Ремонт").click();
  const jump = page.getByRole("dialog", { name: "Изменить статус заказа?" });
  await jump.waitFor();
  await jump.getByRole("button", { name: "Отмена", exact: true }).click();
  await jump.waitFor({ state: "hidden" });
  assert.equal(await stage("Приёмка").getAttribute("aria-current"), "step");
  await page.reload();
  await stage("Ремонт").click();
  const [moved] = await Promise.all([
    waitPost(order + "/transition/"),
    page.getByRole("button", { name: "Выполнить", exact: true }).click(),
  ]);
  assert.equal(moved.request().postDataJSON().expected.status, "accepted");
  assert.equal((await moved.json()).status, "in_repair");
  await page.locator('.route-in_repair [aria-current="step"]').waitFor();
  await changeStatus("На контроль качества", "quality_check");
  await page.setViewportSize({ width: 390, height: 850 });
  await page.reload();
  await stage("Испытания").click();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.setViewportSize({ width: 1280, height: 850 });
  const failed = await fillProtocol(false);
  assert.equal(failed.outcome, "fail");
  await page.getByText("В ремонте", { exact: true }).waitFor();
  await page.getByRole("heading", { name: "Ремонт", exact: true }).waitFor();
  await page
    .getByRole("main")
    .getByText(`Протокол №${failed.id}. Возврат в ремонт. Сбой под нагрузкой`, { exact: true })
    .waitFor();
  assert.equal(await page.getByRole("button", { name: "Готов к выдаче", exact: true }).count(), 0);
  await changeStatus("На контроль качества", "quality_check");
  await page.reload();
  await page.getByRole("tab", { name: "Испытания" }).click();
  const passed = await fillProtocol(true);
  assert.equal(passed.outcome, "pass");
  await page.getByRole("button", { name: "Готов к выдаче", exact: true }).waitFor();
  await page.getByText(`Протокол №${failed.id}`, { exact: true }).waitFor();
  await page.getByText(`Протокол №${passed.id}`, { exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Заключение PDF" }).count(), 2);
  const pdf = await page.request.get(
    origin + root + `/documents/technical_conclusion/${passed.id}.pdf`,
    { headers },
  );
  assert.equal(pdf.status(), 200);
  assert.equal((await pdf.body()).subarray(0, 4).toString(), "%PDF");
  await changeStatus("Готов к выдаче", "ready");
  await page.locator('.route-quality_check [data-done="true"]').waitFor();
  await page.getByRole("button", { name: "Выдать", exact: true }).click();
  const issue = page.getByRole("dialog", { name: "Выдать оборудование?" });
  await issue.getByText(repair.device_label, { exact: false }).first().waitFor();
  const [closed] = await Promise.all([
    waitPost(order + "/transition/"),
    issue.getByRole("button", { name: "Подтвердить выдачу" }).click(),
  ]);
  assert.equal((await closed.json()).status, "issued");
  await page.getByRole("heading", { name: "Оборудование выдано" }).waitFor();
  await page.reload();
  await page.getByRole("button", { name: "Ещё", exact: true }).click();
  await page.getByRole("menuitem", { name: "Испытания", exact: true }).click();
  await page.getByRole("button", { name: "Опубликовать случай ремонта" }).click();
  const publish = page.getByRole("dialog", { name: "Опубликовать случай ремонта" });
  const symptom = `Периодически пропадает индикация ${randomUUID().slice(0, 8)}`;
  await publish.getByLabel("Симптом", { exact: true }).fill(symptom);
  await publish.getByLabel("Подтверждённая причина", { exact: true }).fill("Нарушение контакта");
  await publish.getByLabel("Решение", { exact: true }).fill("Восстановлен контакт");
  await publish.getByLabel("Результат", { exact: true }).fill("Индикация стабильна");
  await publish.getByRole("checkbox", { name: /Проверено/ }).check();
  const [publication] = await Promise.all([
    waitPost(order + "/repair-case/"),
    publish.getByRole("button", { name: "Опубликовать", exact: true }).click(),
  ]);
  assert.equal(publication.status(), 201, await publication.text());
  assert.equal((await publication.json()).source_order, undefined);
  await publish.waitFor({ state: "hidden" });
  await page.getByRole("link", { name: "База знаний", exact: true }).click();
  await page.getByText(symptom, { exact: true }).waitFor();
  await page.getByRole("tab", { name: "Техническая библиотека" }).click();
  await page.getByRole("button", { name: "Загрузить документы" }).click();
  const libraryDialog = page.getByRole("dialog", { name: "Импорт документации" });
  const docName = "MUST-" + randomUUID();
  await libraryDialog.locator('input[type="file"]').setInputFiles({
    name: docName + ".txt",
    mimeType: "text/plain",
    buffer: Buffer.from(docName),
  });
  await libraryDialog.getByRole("checkbox").check();
  const [uploaded] = await Promise.all([
    waitPost("/library/import/"),
    libraryDialog.getByRole("button", { name: "Импортировать" }).click(),
  ]);
  assert.equal(uploaded.status(), 200, await uploaded.text());
  await libraryDialog.waitFor({ state: "hidden" });
  await page.getByPlaceholder("Модель, компонент или код ошибки").fill(docName);
  await page.getByText(docName, { exact: true }).waitFor();
  await page.goto(origin + "/orders");
  const search = page.getByLabel("Поиск заказов");
  await search.fill(repair.number);
  await search.press("Enter");
  await page.getByText(repair.number, { exact: true }).first().waitFor();
  await page.getByText("Доска", { exact: true }).click();
  const board = page.locator("#orders-board");
  await board.getByText(repair.number, { exact: true }).click();
  await page.waitForURL(origin + order);
  await page.getByRole("button", { name: "Гарантийный возврат", exact: true }).click();
  const warranty = page.getByRole("dialog", { name: "Гарантийный возврат" });
  await warranty.getByText(/Гарантия до/).waitFor();
  await warranty.getByLabel("Неисправность по гарантии").fill("Повторный отказ");
  const [returned] = await Promise.all([
    waitPost(order + "/open-warranty-return/"),
    warranty.getByRole("button", { name: "Открыть гарантию" }).click(),
  ]);
  assert.equal(returned.status(), 201, await returned.text());
  const child = await returned.json();
  assert.equal(child.warranty_of, repair.id);
  await page.waitForURL(origin + "/orders/" + child.id);
  await page.getByRole("link", { name: repair.number, exact: true }).waitFor();
  assert.equal(
    (await (await page.request.get(origin + root + order + "/", { headers })).json()).status,
    "issued",
  );
  assert.deepEqual(errors, []);
  console.log(
    "Chromium подтвердил возврат после неудачи, допуск по успешному протоколу, PDF и публикацию случая.",
  );

  async function fillProtocol(success) {
    await page.getByRole("button", { name: "Новый протокол" }).click();
    const template = page.getByLabel("Шаблон испытаний");
    if (await template.count()) {
      await template.click();
      await page
        .locator(
          ".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-content",
        )
        .getByText(/Базовая проверка ремонта/)
        .click();
    }
    const visual = page.locator(".ant-card").filter({ hasText: "Осмотр после ремонта" });
    await visual
      .getByRole("button", { name: success ? "Пройдено" : "Не пройдено", exact: true })
      .click();
    if (!success) await visual.getByLabel("Причина возврата в ремонт").waitFor();
    if (success) {
      await page
        .locator(".ant-card")
        .filter({ hasText: "Функциональная проверка" })
        .getByRole("button", { name: "Пройдено", exact: true })
        .click();
    } else {
      await page.getByRole("button", { name: "Зафиксировать испытания", exact: true }).click();
      await page.getByText("Укажите причину возврата в ремонт", { exact: true }).waitFor();
      await page
        .getByLabel("Причина возврата в ремонт", { exact: true })
        .fill("Сбой под нагрузкой");
    }
    const [saved] = await Promise.all([
      waitPost(order + "/quality/"),
      page.getByRole("button", { name: "Зафиксировать испытания", exact: true }).click(),
    ]);
    assert.equal(saved.status(), 201, await saved.text());
    assert.ok(saved.request().headers()["idempotency-key"]);
    await page.getByRole("button", { name: "Зафиксировать испытания", exact: true }).waitFor({
      state: "hidden",
    });
    return saved.json();
  }

  async function changeStatus(action, status) {
    await page.getByRole("button", { name: action, exact: true }).click();
    const [changed] = await Promise.all([
      waitPost(order + "/transition/"),
      page.getByRole("button", { name: "Выполнить", exact: true }).click(),
    ]);
    assert.equal((await changed.json()).status, status);
    await page.locator(".route-" + status + ' [aria-current="step"]').waitFor();
  }

  async function post(path, data, status = 201) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), status, await response.text());
    return response.json();
  }
} finally {
  await browser.close();
}
