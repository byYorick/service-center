import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1440, height: 950 }, locale: "ru-RU" });
page.setDefaultTimeout(18000);
const errors = [];
page.on("pageerror", (error) => errors.push(error.message));
const button = (name, root = page) => root.getByRole("button", { name, exact: true });
const field = (name, root = page) => root.getByLabel(name, { exact: true });
const dialog = (name) => page.getByRole("dialog", { name, exact: true });
const response = (path, method = "POST") =>
  page.waitForResponse(
    (r) => new URL(r.url()).pathname === "/api/v1/" + path && r.request().method() === method,
  );
const suffix = randomUUID().slice(0, 6);
async function shot(name) {
  if (!process.env.SHOTS) return;
  await page.locator(".ant-notification-notice").first().waitFor({ state: "hidden" });
  await page.waitForTimeout(500);
  await page.screenshot({ path: process.env.SHOTS + "/" + name + ".png" });
}
async function chooseParameter(term) {
  await page
    .locator(".ant-select-dropdown:visible .ant-select-item-option-content")
    .filter({ hasText: term })
    .first()
    .click();
}
try {
  await page.goto(origin + "/login");
  await field("Логин").fill("browser_ci");
  await field("Пароль").fill("browser-ci-test-password");
  const [login] = await Promise.all([response("auth/login/"), button("Войти").click()]);
  const headers = { Authorization: "Bearer " + (await login.json()).access };
  await page.waitForURL(origin + "/");
  const api = origin + "/api/v1/";
  async function create(path, data) {
    const result = await page.request.post(api + path, { data, headers });
    assert.equal(result.status(), 201, await result.text());
    return result.json();
  }
  const code = "sc_adc_" + suffix;
  const param = "Входное напряжение " + suffix;
  await create("part-parameter-definitions/", { name: param, code, kind: "range", unit: "V" });
  await page.goto(origin + "/parts");
  await button("Категория").click();
  const form = dialog("Новая категория");
  const parent = "Преобразователи " + suffix;
  await field("Наименование", form).fill(parent);
  await field("Поля шаблона", form).focus();
  await field("Поля шаблона", form).fill(code);
  await chooseParameter(code);
  await field("Наименование", form).click();
  await form.getByText("1. " + param + " V", { exact: true }).waitFor();
  const [saved] = await Promise.all([
    response("part-categories/"),
    button("Создать", form).click(),
  ]);
  const category = await saved.json();
  assert.deepEqual(category.template, [code]);
  await form.waitFor({ state: "hidden" });
  // Дерево перемонтируется при выборе созданной категории и при поиске.
  await page.waitForURL((u) => u.searchParams.get("category") === String(category.id));
  await field("Найти категорию").fill(parent);
  await page.locator(".ant-tree-node-selected").filter({ hasText: parent }).waitFor();
  await button("Действия категории · " + parent).click();
  await page.getByText("Добавить подкатегорию", { exact: true }).click();
  const child = "Понижающие " + suffix;
  await field("Наименование", form).fill(child);
  await form.getByText("Унаследовано от родителей").waitFor();
  await shot("template");
  const [childResponse] = await Promise.all([
    response("part-categories/"),
    button("Создать", form).click(),
  ]);
  const sub = await childResponse.json();
  assert.equal(sub.parent_id, category.id);
  await page.waitForURL((u) => u.searchParams.get("category") === String(sub.id));
  await page.locator(".ant-tree-node-selected").filter({ hasText: child }).waitFor();
  await page.getByRole("button", { name: /Добавить позицию/ }).click();
  const card = dialog("Новая позиция");
  await field(param, card).fill("2,5");
  await field(param + " до", card).fill("12");
  await field("Номер производителя", card).fill("LM2596-" + suffix);
  await button("Источник · " + param, card).click();
  await field("Источник").fill("Паспорт производителя");
  await field("Условия измерения").fill("25 °C");
  await button("Применить").click();
  const [created] = await Promise.all([response("parts/"), button("Создать", card).click()]);
  assert.equal(created.status(), 201, await created.text());
  const item = await created.json();
  const detail = await page.request
    .get(api + "parts/" + item.id + "/component/", { headers })
    .then((r) => r.json());
  assert.equal(detail.parameters[0].number, "2.5");
  assert.equal(detail.parameters[0].conditions, "25 °C");
  await button(item.name).click();
  const drawer = dialog(item.name);
  await drawer.getByText(/Паспорт производителя/).waitFor();
  await shot("card");
  const file = {
    name: "manual.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7\n% test\n%%EOF\n"),
  };
  const upload = drawer.locator('input[type="file"]');
  for (const version of [1, 2]) {
    const pending = response("parts/" + item.id + "/attachments/");
    await upload.setInputFiles(file);
    if (version === 2) await button("Добавить версию").click();
    assert.equal((await (await pending).json()).version, version);
    await drawer.getByText("№ " + version, { exact: true }).waitFor();
  }
  await button("История версий").click();
  await drawer.getByText("№ 1", { exact: true }).waitFor();
  await shot("files");
  await page.goto(origin + "/parts");
  await button("Комплекты ремонта").click();
  await button("Новый комплект").click();
  const kit = dialog("Новый комплект ремонта");
  const kitCode = "kit-" + suffix;
  await field("Код", kit).fill(kitCode);
  await field("Название", kit).fill("Ремонт питания");
  // Дождаться открытия вложенного окна и результатов именно этого поиска.
  const part = field("Запчасть", kit);
  await part.click();
  const [search] = await Promise.all([
    page.waitForResponse((response) => {
      const url = new URL(response.url());
      return url.pathname === "/api/v1/parts/" && url.searchParams.get("search") === item.article;
    }),
    part.fill(item.article),
  ]);
  assert.equal(search.status(), 200, await search.text());
  const label = item.article + " — " + item.name;
  await page.locator(".ant-select-dropdown:visible").getByText(label, { exact: true }).click();
  await kit.getByTitle(label, { exact: true }).waitFor();
  const [first] = await Promise.all([
    response("repair-kits/"),
    button("Опубликовать", kit).click(),
  ]);
  assert.equal(first.status(), 201, await first.text());
  const original = await first.json();
  assert.equal(original.version, 1);
  assert.deepEqual(
    original.items.map((row) => row.part),
    [item.id],
  );
  assert.equal(original.items[0].quantity, "1.000");
  await button("Создать версию").click();
  await field("Количество").fill("3");
  const [second] = await Promise.all([response("repair-kits/"), button("Опубликовать").click()]);
  assert.equal(second.status(), 201, await second.text());
  const published = await second.json();
  assert.equal(published.code, original.code);
  assert.notEqual(published.id, original.id);
  assert.deepEqual(
    published.items.map((row) => row.part),
    [item.id],
  );
  assert.equal(published.version, 2);
  assert.equal(published.items[0].quantity, "3.000");
  await dialog("Комплекты ремонта")
    .locator("tbody tr.ant-table-row")
    .filter({ hasText: item.article })
    .filter({ hasText: "3 шт" })
    .waitFor();
  await shot("kit");
  assert.deepEqual(errors, []);
  console.log(
    "Проверены шаблон, наследование, диапазон с источником, история файлов и версии комплекта.",
  );
} catch (error) {
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + "/error.png" });
  throw error;
} finally {
  await browser.close();
}
