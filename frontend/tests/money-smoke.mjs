import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = await readFile(new URL("../src/shared/money.ts", import.meta.url), "utf-8");
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, esModuleInterop: true },
});
const exports = {};
runInNewContext(outputText, { exports, require: createRequire(import.meta.url) });
const { formatMoney, isPositiveMoney } = exports;

assert.equal(formatMoney("9999999999.99"), "9\u00a0999\u00a0999\u00a0999,99\u00a0₽");
assert.equal(formatMoney("1.005"), "1,01\u00a0₽");
assert.equal(formatMoney("-1.005"), "-1,01\u00a0₽");
assert.equal(formatMoney("0"), "0,00\u00a0₽");
assert.equal(formatMoney("недопустимо"), "недопустимо");
assert.equal(isPositiveMoney("0.01"), true);
for (const value of ["0.00", "-0.01", "", null, undefined, "недопустимо"]) {
  assert.equal(isPositiveMoney(value), false);
}
console.log("Проверены форматирование и знак сумм с точностью до копейки.");
