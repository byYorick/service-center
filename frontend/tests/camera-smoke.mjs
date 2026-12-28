import assert from "node:assert/strict";
import { chromium } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_EXECUTABLE,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
});
try {
  const context = await browser.newContext({ permissions: ["camera"] });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(origin + "/login");
  await page.getByLabel("Логин", { exact: true }).fill("browser_ci");
  await page.getByLabel("Пароль", { exact: true }).fill("browser-ci-test-password");
  await page.getByRole("button", { name: "Войти", exact: true }).click();
  await page.waitForURL(origin + "/");
  await page.goto(origin + "/settings/cameras");
  await page.getByRole("heading", { name: "Камеры", exact: true }).waitFor();
  await page.getByRole("button", { name: "Найти камеры", exact: true }).click();
  await page.getByRole("button", { name: "Проверить камеры", exact: true }).click();
  await page.getByRole("cell", { name: "Веб-камера", exact: true }).waitFor();
  for (const name of ["Защищённое соединение", "Разрешение"]) {
    const row = page
      .getByRole("row")
      .filter({ has: page.getByRole("cell", { name, exact: true }) });
    await row.getByText("Пройдено", { exact: true }).waitFor();
  }
  assert.deepEqual(errors, []);
  console.log("Страница камер открылась, список и проверка выполнены.");
} finally {
  await browser.close();
}
