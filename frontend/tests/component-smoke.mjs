import assert from "node:assert/strict";
import { createHash, randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE });
const root = "/api/v1";
const suffix = randomUUID().slice(0, 8);
const code = `cap_ci_${suffix}`;
const sku = `SC-COMP-CI-${suffix}`;
const pdf = Buffer.from("%PDF-1.7\n% component smoke\n%%EOF\n");

try {
  const page = await browser.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));

  const wait = (path, method = "GET") =>
    page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === root + path && response.request().method() === method,
    );

  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  const [login] = await Promise.all([
    wait("/auth/login/", "POST"),
    page.getByRole("button", { name: "Войти" }).click(),
  ]);
  assert.equal(login.status(), 200);
  const { access } = await login.json();
  const headers = { Authorization: `Bearer ${access}` };
  await page.waitForURL(origin + "/");

  const registry = await page.request.post(origin + root + "/part-parameter-definitions/", {
    headers,
    data: { code, name: "Ёмкость CI", kind: "number", unit: "µF" },
  });
  assert.equal(registry.status(), 201, await registry.text());
  await page.goto(origin + "/parts");
  await page.getByRole("button", { name: "Импорт Excel/CSV" }).click();
  const dialog = page.getByRole("dialog", { name: "Импорт каталога" });
  const file = {
    name: "components.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      `sku,name,manufacturer,mpn,markings,param.${code}\n${sku},Компонент CI,Производитель CI,MPN-CI,MARK-CI,1000 nF\n`,
    ),
  };
  const [inspected] = await Promise.all([
    wait("/part-imports/", "POST"),
    dialog.locator("input[type=file]").setInputFiles(file),
  ]);
  assert.equal(inspected.status(), 200, await inspected.text());
  const [preview] = await Promise.all([
    wait("/part-imports/", "POST"),
    dialog.getByRole("button", { name: "Проверить без записи" }).click(),
  ]);
  const report = await preview.json();
  assert.equal(report.created, 1);
  assert.deepEqual(report.errors, []);
  assert.equal(
    (
      await page.request
        .get(origin + root + `/parts/?identifier=${sku}`, { headers })
        .then((r) => r.json())
    ).count,
    0,
  );

  const [apply] = await Promise.all([
    wait("/part-imports/", "POST"),
    dialog.getByRole("button", { name: "Применить импорт" }).click(),
  ]);
  assert.equal((await apply.json()).created, 1);
  await dialog.getByText("Импорт применён", { exact: true }).waitFor();
  await dialog.getByRole("button", { name: "Закрыть", exact: true }).click();
  await page.getByRole("button", { name: "Фильтры компонентов" }).click();
  const filter = page.getByRole("dialog", { name: "Фильтры компонентов" });
  await filter.getByLabel("Технический параметр", { exact: true }).fill(code);
  await page
    .locator(".ant-select-item-option-content")
    .getByText(`Ёмкость CI · µF · ${code}`, { exact: true })
    .click();
  await filter.getByLabel("От", { exact: true }).fill("900");
  await filter.getByLabel("До", { exact: true }).fill("1100");
  await filter.getByLabel("Единица", { exact: true }).press("ArrowDown");
  await page.locator(".ant-select-item-option-content").getByText("nF", { exact: true }).click();
  const [filtered] = await Promise.all([
    wait("/parts/"),
    filter.getByRole("button", { name: "Применить", exact: true }).click(),
  ]);
  const parts = await filtered.json();
  assert.equal(parts.count, 1);
  const partId = parts.results[0].id;
  await page.getByRole("button", { name: "Компонент CI", exact: true }).click();
  const component = page.getByRole("dialog", { name: "Компонент CI" });
  await component.getByText("1 µF", { exact: true }).waitFor();
  await component.getByText("MARK-CI", { exact: true }).waitFor();
  const attachment = `/parts/${partId}/attachments/`;
  const [uploaded] = await Promise.all([
    wait(attachment, "POST"),
    component
      .locator("input[type=file]")
      .setInputFiles({ name: "smoke-datasheet.pdf", mimeType: "application/pdf", buffer: pdf }),
  ]);
  assert.equal(uploaded.status(), 201, await uploaded.text());
  const attachmentInfo = await uploaded.json();
  assert.equal(attachmentInfo.sha256, createHash("sha256").update(pdf).digest("hex"));
  const downloadPath = attachment + `${attachmentInfo.id}/download/`;
  const [download, fileResponse] = await Promise.all([
    page.waitForEvent("download"),
    wait(downloadPath),
    component.getByRole("button", { name: "Скачать", exact: true }).click(),
  ]);
  assert.equal(fileResponse.status(), 200);
  assert.deepEqual(await fileResponse.body(), pdf);
  assert.equal(download.suggestedFilename(), "smoke-datasheet.pdf");
  const anonymous = await browser.newContext();
  assert.equal((await anonymous.request.get(origin + root + downloadPath)).status(), 401);
  await anonymous.close();
  assert.deepEqual(errors, []);
  console.log(
    "Каталог импортирован через интерфейс. Фильтр с пересчётом единиц и приватное скачивание прошли.",
  );
} finally {
  await browser.close();
}
