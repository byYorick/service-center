import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const suffix = randomUUID().slice(0, 8);
const phone = "900" + String(parseInt(suffix, 16) % 10000000).padStart(7, "0");
const root = "/api/v1";
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const button = (name, scope = page) => scope.getByRole("button", { name, exact: true });
  const field = (name, scope = page) => scope.getByLabel(name, { exact: true });
  const dialog = (name) => page.getByRole("dialog", { name, exact: true });
  async function save(path, element, method = "POST") {
    const [response] = await Promise.all([
      page.waitForResponse(
        (r) => new URL(r.url()).pathname === root + path && r.request().method() === method,
      ),
      element.click(),
    ]);
    assert.ok(response.ok(), await response.text());
    return response.json();
  }
  await page.goto(origin + "/login");
  await field("Логин").fill("browser_ci");
  await field("Пароль").fill("browser-ci-test-password");
  const login = await save("/auth/login/", button("Войти"));
  await page.waitForURL(origin + "/");
  const headers = { Authorization: "Bearer " + login.access };
  async function post(path, data) {
    const res = await page.request.post(origin + root + path, { data, headers });
    assert.equal(res.status(), 201, await res.text());
    return res.json();
  }
  await page.goto(origin + "/orders/intake");
  await button("Новый клиент").click();
  const person = dialog("Новый клиент");
  await field("ФИО", person).fill("Приёмка " + suffix);
  await field("Телефон", person).fill("8" + phone);
  const client = await save("/clients/", button("Создать", person));
  assert.equal(client.phone, "+7" + phone);
  await person.waitFor({ state: "hidden" });
  const path = "/clients/" + client.id;
  async function device(serial, index) {
    await button("Новое оборудование").nth(index).click();
    const form = dialog("Новое оборудование");
    await field("Тип", form).fill("ИБП");
    await field("Серийный номер", form).fill(serial);
    const item = await save(path + "/devices/", button("Создать", form));
    await form.waitFor({ state: "hidden" });
    return item;
  }
  const first = await device("SN-A-" + suffix, 0);
  await field("Неисправность со слов клиента").fill("Нет питания");
  await page.getByRole("button", { name: /Ещё аппарат/ }).click();
  const second = await device("SN-B-" + suffix, 1);
  await field("Неисправность со слов клиента").nth(1).fill("Шум");
  await field("Оценка за каждый аппарат").fill("150,50");
  await field("Свои условия для аппарата 2").check();
  await field("Оценка аппарата").fill("275,25");
  const snapshot = () => page.evaluate(() => sessionStorage.getItem("intake-draft"));
  const resume = async () => {
    await page.reload();
    await button("Продолжить").click();
    await field("Оценка аппарата").waitFor();
  };
  const printLabels = field("Печатать этикетку для каждого аппарата");
  await printLabels.check();
  await resume();
  assert.equal(await field("Неисправность со слов клиента").nth(1).inputValue(), "Шум");
  assert.ok(await printLabels.isChecked());
  const labels = page.waitForResponse(
    (r) => new URL(r.url()).pathname === root + "/labels/print-batch/",
  );
  const result = await save("/orders/", button("Принять (2)"));
  const batch = await labels;
  assert.equal(batch.status(), 201, await batch.text());
  assert.deepEqual(
    batch.request().postDataJSON().items,
    result.items.map(({ id }) => ({ template: "order", object_id: id, copies: 1 })),
  );
  assert.equal((await batch.json()).count, 2);
  assert.equal(new Set(result.items.map((item) => item.barcode)).size, 2);
  for (const item of result.items) {
    await page.getByText("Код " + item.barcode, { exact: true }).waitFor();
  }
  assert.deepEqual(
    result.items.map((o) => o.device),
    [first.id, second.id],
  );
  const order = result.items[0];
  for (const item of result.items) {
    const pdf = await page.request.get(
      origin + root + "/documents/acceptance_receipt/" + item.id + ".pdf",
      { headers },
    );
    assert.equal(pdf.status(), 200);
    assert.equal((await pdf.body()).subarray(0, 4).toString(), "%PDF");
    const png = await page.request.get(
      origin + root + "/labels/preview/?template=order&object_id=" + item.id,
      { headers },
    );
    assert.equal(png.status(), 200);
    assert.equal((await png.body()).subarray(1, 4).toString(), "PNG");
  }
  assert.equal(order.estimate, "150.50");
  assert.equal(result.items[1].estimate, "275.25");
  assert.ok(order.technician);
  assert.equal(result.items[1].technician, order.technician);
  await page.getByText("Принято аппаратов · 2").waitFor();
  assert.equal(await page.getByRole("button", { name: /Квитанция/ }).count(), 2);
  assert.equal(await page.getByRole("button", { name: /Акт приёмки/ }).count(), 2);
  assert.equal(await snapshot(), null);
  await page.goto(origin + "/orders");
  const searchCode = field("Поиск заказов");
  await searchCode.pressSequentially(order.barcode);
  assert.equal(await searchCode.inputValue(), order.barcode);
  const [found] = await Promise.all([
    page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.pathname === root + "/orders/" && url.searchParams.get("search") === order.barcode;
    }),
    searchCode.press("Enter"),
  ]);
  assert.deepEqual(
    (await found.json()).results.map((row) => row.id),
    [order.id],
  );
  await page.getByRole("link", { name: order.number, exact: true }).click();
  await button("Изменить").first().click();
  await field("Неисправность со слов клиента").fill("Не включается");
  const corrected = await save("/orders/" + order.id + "/", button("Сохранить реквизиты"), "PATCH");
  assert.equal(corrected.defect_declared, "Не включается");
  await page.goto(origin + path + "?tab=devices");
  await page
    .getByRole("row")
    .filter({ hasText: first.serial_number })
    .getByText("Повторная приёмка")
    .click();
  await page
    .locator("main .ant-select-selection-item")
    .filter({ hasText: first.serial_number })
    .waitFor();
  await button("Новый клиент").click();
  await field("Телефон", person).fill("+7 " + phone);
  await button("Выбрать клиента", person).click();
  await button("Новое оборудование").click();
  await field("Серийный номер", dialog("Новое оборудование")).fill(first.serial_number);
  await button("Выбрать аппарат").click();
  await field("Неисправность со слов клиента").fill("Повторная проверка");
  await button("К заказам").click();
  await button("Остаться").click();
  assert.equal(await field("Неисправность со слов клиента").inputValue(), "Повторная проверка");
  await button("К заказам").click();
  await button("Уйти без сохранения").click();
  await page.waitForURL(origin + "/orders");
  const warehouse = await post(path + "/warehouses/", {
    name: "Объект " + suffix,
    code: "C-" + suffix,
  });
  const part = await post("/parts/", { article: "INT-" + suffix, name: "Кабель " + suffix });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(origin + path + "/receipts/new");
  async function choose(label, text) {
    const input = field(label);
    await input.click();
    await input.fill(text);
    await page.locator(".ant-select-item-option:visible").filter({ hasText: text }).first().click();
  }
  await choose("Склад клиента", warehouse.name);
  await choose("Номенклатура", part.article);
  await field("Количество").fill("2,5");
  await field("Цена клиента").fill("10,50");
  const receipt = await save("/client-receipts/", button("Провести приход"));
  assert.equal(receipt.items[0].quantity, "2.500");
  await page.getByText("← К складу клиента").click();
  await page.getByText("В ремонт", { exact: true }).first().click();
  await choose("Заказ клиента", order.number);
  await field("Количество").fill("1,5");
  const transfer = await save(path + "/stock/take-for-repair/", button("Забрать"));
  assert.equal(transfer.movements.length, 2);
  await button("Возврат").first().click();
  await choose("Склад клиента", warehouse.name);
  await field("Количество").fill("0,5");
  const returned = await save(path + "/stock/return/", button("Вернуть"));
  assert.equal(returned.movements.length, 2);
  await page.getByText("Сверка остатков", { exact: true }).click();
  await page.getByText("Итоги за период").waitFor();
  await field("Склад").click();
  await page
    .locator(".ant-select-item-option:visible")
    .filter({ hasText: warehouse.name })
    .first()
    .click();
  await button("Применить").click();
  const draft = await save("/inventories/", button("Создать акт сверки"));
  assert.equal(draft.items.length, 1);
  assert.equal(draft.items[0].owner, client.id);
  assert.equal(draft.items[0].expected_quantity, "1.500");
  // Одинаковая модель, выбор по серийному номеру, отдельные условия и потеря ответа.
  await page.setViewportSize({ width: 1366, height: 900 });
  const returning = await post("/clients/", {
    kind: "person",
    name: "Иван Петров " + suffix,
    phone: "8" + "901" + phone.slice(3),
  });
  const devices = [];
  for (const serial of ["UPS-A", "UPS-B"]) {
    devices.push(
      await post(`/clients/${returning.id}/devices/`, {
        kind: "ИБП",
        model: "Smart 500",
        serial_number: serial,
      }),
    );
  }
  async function countOrders() {
    const response = await page.request.get(origin + root + "/orders/?client=" + returning.id, {
      headers,
    });
    assert.ok(response.ok());
    return (await response.json()).count;
  }
  await page.goto(origin + "/orders/intake");
  await page.locator("#client").fill(returning.phone);
  await page.locator(".ant-select-item-option:visible").filter({ hasText: returning.name }).click();
  const quick = page.getByRole("group", { name: "Оборудование клиента" });
  const pick = (serial) => quick.getByRole("button", { name: new RegExp(serial) }).press("Enter");
  await pick("UPS-A");
  await page.locator("#items_0_defect_declared:focus").waitFor();
  await pick("UPS-B");
  await page.locator("#items_1_defect_declared:focus").waitFor();
  await button("Удалить аппарат 1").click();
  await page
    .locator(".intake-device .ant-select-selection-item")
    .filter({ hasText: "UPS-B" })
    .waitFor();
  await pick("UPS-A");
  async function setDate(input, date) {
    await input.click();
    await input.fill(date);
    await input.press("Enter");
    await input.blur();
    assert.equal(await input.inputValue(), date);
  }
  await setDate(field("Обещанный срок"), "11.05.2030 12:00");
  await field("Оценка за каждый аппарат").fill("150,50");
  await field("Свои условия для аппарата 2").check();
  const customDate = field("Обещанный срок").first();
  assert.equal(await customDate.inputValue(), "11.05.2030 12:00");
  await customDate.hover();
  await page.locator(".terms-fields .ant-picker-clear").click();
  assert.equal(await customDate.inputValue(), "");
  await resume();
  assert.equal(await customDate.inputValue(), "");
  assert.equal(await field("Обещанный срок").last().inputValue(), "11.05.2030 12:00");
  await setDate(customDate, "12.05.2030 12:00");
  await field("Оценка аппарата").fill("275,25");
  await field("Мастер").first().press("ArrowDown");
  await page
    .locator(".ant-select-item-option:visible:not(.ant-select-item-option-selected)")
    .first()
    .click();
  await field("Оценка аппарата").press("Enter");
  assert.equal(await countOrders(), 0);
  const raw = await snapshot();
  assert.ok(
    !raw.includes(returning.phone) && !raw.includes(returning.name) && !raw.includes(login.access),
  );
  const saved = JSON.parse(raw);
  assert.deepEqual(
    saved.form.items.map((row) => row.device),
    [devices[1].id, devices[0].id],
  );
  assert.equal(saved.form.estimate, "150,50");
  assert.equal(saved.form.items[1].terms.estimate, "275,25");
  assert.match(saved.form.items[1].terms.promised_at, /Z$/);
  await resume();
  assert.equal(await countOrders(), 0);
  assert.equal(await field("Оценка аппарата").inputValue(), "275,25");
  assert.equal(await customDate.inputValue(), "12.05.2030 12:00");
  for (const mode of ["light", "dark"]) {
    await page.setViewportSize({ width: 1366, height: 900 });
    if (mode === "dark") await button("Тёмная тема").click();
    assert.equal(await page.locator("html").getAttribute("data-mode"), mode);
    for (const width of [1366, 1024, 992, 768, 390, 360, 320]) {
      await page.setViewportSize({ width, height: width === 320 ? 640 : 844 });
      await page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
          ),
      );
      const overflow = await page.evaluate(() =>
        [
          document.documentElement,
          ...document.querySelectorAll(
            ".intake-layout, .intake-main, .intake-choices, .intake-choices button, .repair-box, .ant-space-compact, .intake-device, .terms-fields",
          ),
        ]
          .filter((node) => node.clientWidth && node.scrollWidth > node.clientWidth + 1)
          .map((node) => [node.className, node.clientWidth, node.scrollWidth]),
      );
      assert.deepEqual(overflow, [], mode + " " + width + " " + JSON.stringify(overflow));
      if (process.env.INTAKE_SCREENSHOTS && [1366, 390].includes(width)) {
        await page.evaluate(() => {
          document.activeElement.blur();
          window.scrollTo(0, 0);
        });
        await page.screenshot({
          path: process.env.INTAKE_SCREENSHOTS + "/intake-" + width + "-" + mode + ".png",
          fullPage: true,
          animations: "disabled",
        });
      }
    }
  }
  await page.setViewportSize({ width: 1366, height: 900 });
  const keys = [];
  const orderRoute = "**/api/v1/orders/";
  // Между выбором и приёмкой второй аппарат оказался у другого клиента.
  await page.route(
    orderRoute,
    async (route) => {
      const payload = route.request().postDataJSON();
      payload.items[1].device = first.id;
      await route.continue({ postData: JSON.stringify(payload) });
    },
    { times: 1 },
  );
  const [rejected] = await Promise.all([
    page.waitForResponse(
      (r) => new URL(r.url()).pathname === root + "/orders/" && r.request().method() === "POST",
    ),
    button("Принять (2)").click(),
  ]);
  assert.equal(rejected.status(), 400);
  assert.equal((await rejected.json()).code, "device_client_mismatch");
  assert.equal(await countOrders(), 0);
  assert.equal(await field("Оценка аппарата").inputValue(), "275,25");
  assert.equal(await page.getByText("Сверить заказы клиента").count(), 0);
  await page.route(orderRoute, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    keys.push(route.request().headers()["idempotency-key"]);
    const response = await route.fetch();
    assert.equal(response.status(), 201, await response.text());
    const { items } = await response.json();
    assert.deepEqual(
      items.map((row) => row.device),
      [devices[1].id, devices[0].id],
    );
    assert.deepEqual(
      items.map((row) => row.estimate),
      ["150.50", "275.25"],
    );
    assert.notEqual(items[0].technician, items[1].technician);
    assert.ok(items[1].technician);
    assert.equal(Date.parse(items[1].promised_at) - Date.parse(items[0].promised_at), 86400000);
    await route.fulfill({ status: 503, body: "lost" });
  });
  await button("Принять (2)").dblclick();
  await page.getByText("Результат приёмки неизвестен").waitFor();
  assert.equal(keys.length, 2);
  assert.ok(keys[0] && keys[0] === keys[1]);
  await page.unroute(orderRoute);
  await page.reload();
  await page.getByText("Сверить заказы клиента").waitFor();
  assert.equal(await countOrders(), 2);
  await button("Продолжить").click();
  await field("Оценка аппарата").waitFor();
  await page.getByText("Сверить заказы клиента").waitFor();
  assert.equal(await countOrders(), 2);
  await button("Сверил, завершить попытку").click();
  assert.equal(await snapshot(), null);
  await page.reload();
  await button("Новый клиент").waitFor();
  assert.equal(await page.getByText("Сверить заказы клиента").count(), 0);
  // Отклонённые снимки не должны попадать в форму другого сотрудника.
  const inject = (data) =>
    page.evaluate((value) => sessionStorage.setItem("intake-draft", value), data);
  const intake = origin + "/orders/intake";
  // При восстановлении первая страница не определяет принадлежность всех аппаратов.
  await inject(raw);
  await page.goto(intake);
  const deviceRoute = "**/api/v1/clients/" + returning.id + "/devices/?**";
  await page.route(deviceRoute, async (route) => {
    const secondPage = new URL(route.request().url()).searchParams.get("page") === "2";
    await route.fulfill({
      json: {
        count: 2,
        next: secondPage ? null : "?page=2",
        previous: null,
        results: [devices[secondPage ? 1 : 0]],
      },
    });
  });
  await button("Продолжить").click();
  await page
    .locator(".intake-device .ant-select-selection-item")
    .filter({ hasText: "UPS-B" })
    .waitFor();
  assert.equal(await page.getByText(/недоступное оборудование/).count(), 0);
  await page.unroute(deviceRoute);
  await page.reload();
  await page.route(deviceRoute, (route) =>
    route.fulfill({ json: { count: 1, next: null, previous: null, results: [devices[0]] } }),
  );
  await page.route("**/api/v1/orders/technicians/", (route) => route.fulfill({ json: [] }));
  await button("Продолжить").click();
  await page.getByText(/Недоступный мастер снят/).waitFor();
  await page.getByText(/Выберите заново недоступное оборудование/).waitFor();
  await page.waitForFunction(
    () => JSON.parse(sessionStorage.getItem("intake-draft")).form.items[0].device === null,
  );
  const correctedDraft = JSON.parse(await snapshot()).form;
  assert.equal(correctedDraft.technician, null);
  assert.equal(correctedDraft.items[1].terms.technician, null);
  assert.equal(correctedDraft.items[1].terms.estimate, "275,25");
  await page.unroute(deviceRoute);
  await page.unroute("**/api/v1/orders/technicians/");
  await page.reload();
  await button("Продолжить").waitFor();
  await page.route(
    "**/api/v1/auth/me/",
    async (route) => {
      const response = await route.fetch();
      await route.fulfill({ json: { ...(await response.json()), permissions: [] } });
    },
    { times: 1 },
  );
  await button("Продолжить").click();
  await page.getByText(/Права изменились/).waitFor();
  assert.equal(await snapshot(), null);
  for (const invalid of [
    "{",
    JSON.stringify({ ...saved, user: saved.user + 999 }),
    JSON.stringify({ ...saved, time: Date.now() - 86400000 }),
    JSON.stringify({ ...saved, version: 99 }),
    JSON.stringify({ ...saved, form: { ...saved.form, promised_at: "bad" } }),
  ]) {
    await inject(invalid);
    await page.goto(intake);
    await button("Новый клиент").waitFor();
    assert.equal(await snapshot(), null);
    assert.equal(await button("Продолжить").count(), 0);
  }
  await inject(raw);
  await page.goto(intake + "?client=" + client.id + "&device=" + first.id);
  await page.getByText(/вместо данных из ссылки/).waitFor();
  await button("Удалить черновик").click();
  await page
    .locator(".intake-device .ant-select-selection-item")
    .filter({ hasText: first.serial_number })
    .waitFor();
  assert.equal(await snapshot(), null);
  await field("Неисправность со слов клиента").fill("Оставить в этой вкладке");
  await button("Новое оборудование").click();
  await field("Серийный номер", dialog("Новое оборудование")).fill("НЕ СОХРАНЯТЬ");
  assert.ok(!(await snapshot()).includes("НЕ СОХРАНЯТЬ"));
  await button("Отмена", dialog("Новое оборудование")).click();
  await button("К заказам").click();
  await button("Уйти с черновиком").click();
  await page.waitForURL(origin + "/orders");
  await page.goto(intake);
  await button("Продолжить").click();
  assert.equal(
    await field("Неисправность со слов клиента").inputValue(),
    "Оставить в этой вкладке",
  );
  await button("Удалить черновик").click();
  await button("Удалить", page.getByRole("dialog")).click();
  await page.waitForFunction(() => !sessionStorage.getItem("intake-draft"));
  await page.reload();
  await button("Новый клиент").waitFor();
  assert.equal(await button("Продолжить").count(), 0);
  for (const failure of ["quota", "blocked"]) {
    await page.reload();
    await button("Новый клиент").waitFor();
    await page.evaluate((kind) => {
      if (kind === "quota")
        Storage.prototype.setItem = () => {
          throw new DOMException("QuotaExceededError");
        };
      else
        Object.defineProperty(window, "sessionStorage", {
          get() {
            throw new DOMException("SecurityError");
          },
        });
    }, failure);
    await field("Неисправность со слов клиента").fill("Сохранить вручную");
    await page.getByText(/Черновик не сохранён/).waitFor();
    await button("К заказам").click();
    assert.equal(await button("Уйти с черновиком").count(), 0);
    await button("Остаться").click();
    assert.equal(await field("Неисправность со слов клиента").inputValue(), "Сохранить вручную");
  }
  await page.reload();
  await field("Неисправность со слов клиента").fill("Проверка выхода");
  await page.getByText(/Черновик в этой вкладке/).waitFor();
  await page.getByRole("button", { name: /Выйти/ }).click();
  await page.waitForURL(/\/login/);
  assert.equal(await snapshot(), null);
  assert.deepEqual(errors, []);
  console.log(
    "Проверены групповая и повторная приёмка, совпадения, исправление, выход, приход, передача, возврат и сверка.",
  );
} finally {
  await browser.close();
}
