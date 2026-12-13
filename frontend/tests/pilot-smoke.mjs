import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import Decimal from "decimal.js";
import { request } from "playwright";

const origin = new URL(process.env.BROWSER_BASE_URL ?? "http://localhost").origin;
assert.ok(["localhost", "127.0.0.1"].includes(new URL(origin).hostname));
assert.equal(process.env.POSTGRES_DB, "sc_browser_ci");
const fixture = JSON.parse(await readFile(process.env.BROWSER_FIXTURE, "utf-8"));
const phase = process.argv[2];
assert.ok(["import", "repairs"].includes(phase));
const client = await request.newContext({
  baseURL: origin,
  extraHTTPHeaders: { Origin: origin, "X-Requested-With": "XMLHttpRequest" },
});
const suffix = randomUUID().slice(0, 8);
let headers;

try {
  const login = await client.post("/api/v1/auth/login/", {
    data: { username: "browser_ci", password: "browser-ci-test-password" },
  });
  assert.equal(login.status(), 200, await login.text());
  headers = { Authorization: `Bearer ${(await login.json()).access}` };
  if (phase === "import") await rehearseImport();
  else await rehearseRepairs();
} finally {
  await client.dispose();
}

async function call(method, path, status, options = {}) {
  const response = await client.fetch(`/api/v1${path}`, { method, headers, ...options });
  assert.equal(response.status(), status, `${method} ${path}: ${await response.text()}`);
  return response.json();
}

async function upload(csv, mode, token, status = 200) {
  return call("POST", "/part-imports/", status, {
    multipart: {
      file: { name: "catalog.csv", mimeType: "text/csv", buffer: Buffer.from(csv) },
      config: JSON.stringify({ mode, update_fields: [], token }),
    },
  });
}

async function rehearseImport() {
  const sku = `SC-PILOT-${suffix}`;
  const invalidSku = `${sku}-ERROR`;
  const csv = `sku,name\n${sku},Компонент пилота\n${sku}-SECOND,Вторая позиция пилота\n`;
  const invalidCsv = `${csv}${invalidSku},\n`;
  const findPart = (identifier) => call("GET", `/parts/?identifier=${identifier}`, 200);
  const invalid = await upload(invalidCsv, "preview");
  assert.equal(invalid.errors.length, 1);
  assert.equal(invalid.errors[0].sku, invalidSku);
  assert.equal(invalid.token, undefined);
  const preview = await upload(csv, "preview");
  assert.deepEqual(preview.errors, []);
  assert.equal(preview.created, 2);
  assert.ok(preview.token);
  assert.equal((await findPart(sku)).count, 0);
  await upload(invalidCsv, "apply", preview.token, 409);
  assert.equal((await findPart(sku)).count, 0);
  assert.equal((await upload(csv, "apply", preview.token)).created, 2);
  const repeat = await upload(csv, "preview");
  assert.equal(repeat.created, 0);
  assert.equal(repeat.unchanged, 2);
  assert.equal((await upload(csv, "apply", repeat.token)).unchanged, 2);
  assert.equal((await findPart(sku)).count, 1);
  assert.equal((await findPart(invalidSku)).count, 0);
  console.log("Импорт двух позиций прошёл после исправления ошибки. Повторный импорт без дублей.");
}

async function rehearseRepairs() {
  const count = 10;
  const get = (path) => call("GET", path, 200);
  const post = (path, data, status = 201, key = randomUUID()) =>
    call("POST", path, status, { data, headers: { ...headers, "Idempotency-Key": key } });
  const opening = await get("/reports/cash-shift/");
  const warehouse = (await get("/warehouses/")).results.find(({ kind }) => kind === "service_main");
  const sku = `SC-PILOT-STOCK-${suffix}`;
  const part = await post("/parts/", { article: sku, name: "Запчасть пилота" });
  const { lot_id: lot } = await post("/stock/openings/", {
    part: part.id,
    warehouse: warehouse.id,
    quantity: "12",
    unit_cost: "20.00",
  });
  assert.equal((await get(`/lots/${lot}/`)).balance, "12.000");
  const { id: template, items } = (await get("/quality/templates/")).results.find(
    ({ code }) => code === "basic",
  );
  const numbers = new Set();

  for (let index = 1; index <= count; index += 1) {
    const device = await post(`/clients/${fixture.client_id}/devices/`, {
      kind: "Контрольный стенд",
      serial_number: `SC-PILOT-${suffix}-${index}`,
    });
    const order = await post("/orders/", { client: fixture.client_id, device: device.id });
    numbers.add(order.number);
    const path = `/orders/${order.id}`;
    await post(`${path}/transition/`, { to_status: "in_repair" }, 200);
    await post(`${path}/works/`, { work_type: fixture.work, quantity: "1" });
    const used = await post(`${path}/parts/`, { lot, quantity: "1", price: "50.00" });
    assert.equal(used.unit_cost, "20.00");
    await post(`${path}/transition/`, { to_status: "quality_check" }, 200);
    const protocol = await post(`${path}/quality/`, {
      template,
      results: items.map(({ code }) => ({ item_code: code, status: "pass" })),
    });
    assert.equal(protocol.outcome, "pass");
    await post(`${path}/transition/`, { to_status: "ready" }, 200);
    const payment = { amount: "150.00", kind: "final", method: "cash" };
    const key = randomUUID();
    const paid = await post(`${path}/payments/`, payment, 201, key);
    assert.equal((await post(`${path}/payments/`, payment, 201, key)).id, paid.id);
    await post(`${path}/transition/`, { to_status: "issued" }, 200);
    const closed = await get(`${path}/`);
    assert.equal(closed.number, order.number);
    assert.equal(closed.barcode, order.barcode);
    assert.equal(closed.status, "issued");
    assert.equal(closed.total, "150.00");
    assert.equal(closed.paid, "150.00");
    assert.equal(closed.debt, "0.00");
    assert.equal((await get(`${path}/payments/`)).count, 1);
  }
  assert.equal(numbers.size, count);
  assert.equal((await get(`/lots/${lot}/`)).balance, "2.000");
  const closing = await get("/reports/cash-shift/");
  assert.equal(new Decimal(closing.balance).minus(opening.balance).toFixed(2), "1500.00");
  console.log("Выданы 10 синтетических ремонтов. Списаны 10 деталей, касса выросла на 1500 руб.");
}
