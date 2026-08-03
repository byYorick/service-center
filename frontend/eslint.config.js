import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";
import eslintConfigPrettier from "eslint-config-prettier";

export default tseslint.config(
  { ignores: ["dist", "src/api/generated/**"] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended, eslintConfigPrettier],
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      "react-refresh/only-export-components": ["warn", { allowConstantExport: true }],
      "@typescript-eslint/no-explicit-any": "error",
      "no-restricted-imports": [
        "error",
        {
          paths: [
            {
              name: "axios",
              message: "Импортируйте API только через src/api (AR-23).",
            },
          ],
        },
      ],
      "no-restricted-syntax": [
        "error",
        {
          selector:
            "CallExpression[callee.name='Number'][arguments.0.type='Identifier'][arguments.0.name=/amount|price|cost|sum|total|money|balance|debt|deposit|pay/i]",
          message: "Не приводите денежные значения к Number(); используйте decimal.js (CS-28).",
        },
        {
          selector: "Property[key.name='queryKey'] > ArrayExpression > Literal",
          message: "Ключи кеша стройте через фабрику keys (CS-26).",
        },
      ],
    },
  },
  {
    // Axios client is the only allowed direct import (AR-23).
    files: ["src/api/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-imports": "off",
    },
  },
);
