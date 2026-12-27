import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_EXECUTABLE,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
});
const root = "/api/v1";

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const postResponse = (path) =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === root + path && response.request().method() === "POST",
    );
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([
    postResponse("/auth/login/"),
    page.getByRole("button", { name: "Войти", exact: true }).click(),
  ]);
  assert.equal(login.status(), 200);
  const { access } = await login.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const repair = await post("/orders/", {
    client: fixture.client_id,
    device: fixture.device_id,
    defect_declared: "Сценарий диагностики",
    estimate: "350.00",
  });
  const order = `/orders/${repair.id}/`;
  await post(order + "transition/", { to_status: "diagnostics" }, 200);
  await post(order + "transition/", { to_status: "approval" }, 200);
  await page.goto(origin + `/orders/${repair.id}`);
  await page.getByRole("tab", { name: "Диагностика", exact: true }).click();
  await page.getByRole("button", { name: "Добавить запись", exact: true }).click();
  const editor = page.getByRole("dialog", { name: "Запись диагностики" });
  await editor.getByLabel("Наблюдение или вывод").fill("Первая проверка завершилась неудачно");
  await editor.getByLabel("Блок платы").fill("Вспомогательное питание");
  await editor.getByLabel("Результат", { exact: true }).press("ArrowDown");
  await page
    .locator(".ant-select-item-option-content")
    .getByText("Неуспешно", { exact: true })
    .click();
  await editor.getByRole("button", { name: "Добавить измерение" }).click();
  await editor.getByLabel("Величина", { exact: true }).fill("Тестовое значение");
  await editor.getByLabel("Измерено", { exact: true }).fill("0,125");
  await editor.getByLabel("Единица", { exact: true }).fill("В");
  const [created] = await Promise.all([
    postResponse(order + "diagnostics/"),
    editor.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(created.status(), 201, await created.text());
  const first = await created.json();
  assert.equal(first.measurements[0].actual, "0.125000");
  assert.ok(created.request().headers()["idempotency-key"]);
  await page.getByRole("button", { name: "Исправить", exact: true }).click();
  const edit = page.getByRole("dialog", { name: "Исправить запись" });
  await edit.getByLabel("Наблюдение или вывод").fill("Уточнены условия проверки");
  await edit.getByLabel("Причина изменения").fill("Повтор с тем же результатом");
  const [updated] = await Promise.all([
    postResponse(order + `diagnostics/${first.entry_id}/versions/`),
    edit.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(updated.status(), 201, await updated.text());
  await page.getByRole("button", { name: "Версии", exact: true }).click();
  const versions = page.getByRole("dialog", { name: "Версии записи" });
  await versions.getByText("Первая проверка завершилась неудачно", { exact: true }).waitFor();
  await versions.getByText("Уточнены условия проверки", { exact: true }).waitFor();
  await versions.locator(".ant-modal-close").click();
  await versions.waitFor({ state: "hidden" });

  await page.getByRole("tab", { name: "Фото и документы", exact: true }).click();
  await page.getByRole("button", { name: "Прикрепить файл" }).click();
  const upload = page.getByRole("dialog", { name: "Прикрепить файл" });
  await upload.getByLabel("Файл", { exact: true }).setInputFiles({
    name: "intake-photo.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAYAAAAGCAIAAABvrngfAAAAEklEQVR4nGP8z4AOmDBEqCoEAHOtAQvMuQmAAAAAAElFTkSuQmCC",
      "base64",
    ),
  });
  const [photo] = await Promise.all([
    postResponse(order + "attachments/"),
    upload.getByRole("button", { name: "Загрузить", exact: true }).click(),
  ]);
  assert.equal(photo.status(), 201, await photo.text());
  const { id } = await photo.json();
  const denied = await page.request.get(origin + root + order + `attachments/${id}/download/`);
  assert.equal(denied.status(), 401);
  await page.getByRole("button", { name: "Просмотр", exact: true }).click();
  await page.getByRole("img", { name: "intake-photo.png" }).waitFor();
  const preview = page.getByRole("dialog", { name: "intake-photo.png" });
  await preview.locator(".ant-modal-close").click();
  await preview.waitFor({ state: "hidden" });

  await page.getByRole("button", { name: "Снять фото", exact: true }).click();
  const capture = page.getByRole("dialog", { name: "Снять фото" });
  await page.waitForFunction(
    () => document.querySelector(".ant-modal video")?.readyState >= 2,
    null,
    { timeout: 15000 },
  );
  await capture.getByRole("button", { name: "Снять", exact: true }).click();
  const selection = capture.locator("cropper-selection");
  await selection.waitFor();
  await capture.locator("cropper-image").evaluate((image) => image.$ready().then(() => true));
  await selection.evaluate((area) => area.$change(20, 20, 80, 60));
  await capture.getByRole("button", { name: "Карандаш" }).click();
  const region = capture.locator("canvas");
  await region.waitFor();
  await page.waitForFunction(
    () => {
      const canvas = document.querySelector(".ant-modal canvas");
      return canvas && canvas.width !== 300 && canvas.height > 0;
    },
    null,
    { timeout: 15000 },
  );
  const [width, height] = await region.evaluate((canvas) => [canvas.width, canvas.height]);
  assert.ok(width < 200 && Math.abs(width / height - 4 / 3) < 0.05);
  await capture.getByRole("button", { name: "Переснять" }).click();
  await page.waitForFunction(
    () => document.querySelector(".ant-modal video")?.readyState >= 2,
    null,
    { timeout: 15000 },
  );
  await capture.locator(".ant-modal-close").click();
  await capture.waitFor({ state: "hidden" });

  await page.getByRole("button", { name: "Этап Согласование", exact: true }).click();
  await page.getByRole("button", { name: "Запросить согласование", exact: true }).click();
  const request = page.getByRole("dialog", { name: "Запрошено" });
  await request.getByRole("radio", { name: /Телефон/ }).check();
  await request.getByLabel("Комментарий").fill("Позвонили клиенту");
  const [quote] = await Promise.all([
    postResponse(order + "approvals/"),
    request.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(quote.status(), 201, await quote.text());
  await request.waitFor({ state: "hidden" });
  await page
    .getByRole("button", { name: "Начать ремонт", exact: true })
    .waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Записать согласие", exact: true }).click();
  const approval = page.getByRole("dialog", { name: "Согласовано" });
  await approval.getByRole("radio", { name: /Телефон/ }).check();
  await approval.getByLabel("Комментарий").fill("Клиент подтвердил смету");
  const [accepted] = await Promise.all([
    postResponse(order + "approvals/"),
    approval.getByRole("button", { name: "Сохранить", exact: true }).click(),
  ]);
  assert.equal(accepted.status(), 201, await accepted.text());
  assert.equal((await accepted.json()).amount, "350.00");
  await page.getByRole("button", { name: "Начать ремонт", exact: true }).waitFor();
  await page.getByRole("button", { name: "Другие действия" }).click();
  await page.getByRole("menuitem", { name: "Отказ клиента" }).click();
  const decline = page.getByRole("dialog", { name: "Изменить статус заказа?" });
  const confirm = decline.getByRole("button", { name: "Выполнить" });
  assert.ok(await confirm.isDisabled());
  await decline.getByLabel("Комментарий к переходу").fill("Клиент решил забрать аппарат");
  assert.ok(await confirm.isEnabled());
  await decline.getByRole("button", { name: "Отмена" }).click();
  await decline.waitFor({ state: "hidden" });
  assert.equal(
    (await (await page.request.get(origin + root + order, { headers })).json()).status,
    "approval",
  );

  // Возврат прежней суммы не восстанавливает старое согласие клиента.
  for (const estimate of ["360.00", "350.00"]) {
    const changed = await page.request.patch(origin + root + order, {
      headers,
      data: { estimate },
    });
    assert.equal(changed.status(), 200, await changed.text());
  }
  await page.reload();
  await page.getByText(/Смета менялась/).waitFor();
  await page.getByRole("button", { name: "Все этапы", exact: true }).click();
  const route = page.getByRole("dialog", { name: "Маршрут заказа" });
  await route
    .getByRole("button", { name: /Доп. согласования/ })
    .getByText("Смета изменилась")
    .waitFor();
  assert.ok(await route.getByRole("button", { name: /^Ремонт / }).isDisabled());

  await page.goto(origin + "/work-types");
  await page.getByRole("button", { name: /Добавить/ }).click();
  const work = page.getByRole("dialog", { name: "Новый вид работ" });
  await work.getByLabel("Наименование").fill("Проверка цепи питания " + repair.number);
  await work.getByLabel("Цена").fill("105,50");
  const [savedWork] = await Promise.all([
    postResponse("/work-types/"),
    work.getByRole("button", { name: "Создать" }).click(),
  ]);
  assert.equal(savedWork.status(), 201, await savedWork.text());
  assert.equal((await savedWork.json()).price, "105.50");
  assert.ok(savedWork.request().headers()["idempotency-key"]);
  assert.deepEqual(errors, []);
  console.log(
    "Chromium подтвердил диагностику с измерением и версиями, приватное фото и согласование сметы.",
  );

  async function post(path, data, status = 201) {
    const response = await page.request.post(origin + root + path, { headers, data });
    assert.equal(response.status(), status, await response.text());
    return response.json();
  }
} finally {
  await browser.close();
}
