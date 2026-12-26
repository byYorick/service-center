import { createContext } from "react";

export const ThemeMode = createContext({ dark: false, toggle: () => {} });

const preference = "service-center.theme";

export function initialMode() {
  try {
    const saved = localStorage.getItem(preference);
    if (saved) return saved === "dark";
  } catch {
    // В приватном режиме настройки могут быть недоступны.
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

export function applyMode(dark: boolean) {
  document.documentElement.dataset.mode = dark ? "dark" : "light";
}

export function rememberMode(dark: boolean) {
  try {
    localStorage.setItem(preference, dark ? "dark" : "light");
  } catch {
    // Переключение работает и без сохранения между сеансами.
  }
}
