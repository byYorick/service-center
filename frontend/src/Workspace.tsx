import { ThemeMode, initialMode, applyMode, rememberMode } from "@/shared/themeMode";
import "./workspace.css";
import { useLayoutEffect, useState } from "react";
import { theme, ConfigProvider, App as AntApp } from "antd";
import ruRU from "antd/locale/ru_RU";
import App from "./App";
import { FeedbackBridge } from "@/shared/feedback";

export function Workspace() {
  const [dark, setDark] = useState(initialMode);
  useLayoutEffect(() => applyMode(dark), [dark]);
  function toggle() {
    setDark(!dark);
    rememberMode(!dark);
  }
  return (
    <ThemeMode.Provider value={{ dark, toggle }}>
      <ConfigProvider
        locale={ruRU}
        theme={{
          algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
          token: {
            colorPrimary: dark ? "#49d9bf" : "#09796a",
            colorLink: dark ? "#62dcca" : "#096e68",
            colorBgLayout: dark ? "#10171e" : "#f3f6f8",
            colorBgContainer: dark ? "#19232d" : "#ffffff",
            colorBgElevated: dark ? "#202d39" : "#ffffff",
            colorText: dark ? "#edf3f7" : "#192c3c",
            colorTextPlaceholder: dark ? "#92a4b5" : "#6b7b88",
            colorTextDescription: dark ? "#a5b8c8" : "#53697a",
            colorTextSecondary: dark ? "#acbbc9" : "#5c7080",
            colorBorderSecondary: dark ? "#30404e" : "#e0e7eb",
            fontSize: 14,
            fontSizeHeading3: 20,
            fontSizeHeading4: 16,
            borderRadius: 7,
            fontFamily: 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif',
          },
          components: {
            Button: { primaryColor: dark ? "#082620" : "#ffffff" },
            Layout: { headerHeight: 52, siderBg: "#142331" },
            Menu: {
              itemHeight: 34,
              itemMarginBlock: 2,
              darkItemBg: "#142331",
              darkItemColor: "#bdcad5",
              darkItemSelectedBg: "#20463f",
              darkItemSelectedColor: "#81edd5",
              darkGroupTitleColor: "#899dad",
            },
            Card: { bodyPadding: 16, bodyPaddingSM: 12, headerHeightSM: 38 },
            Table: { cellPaddingBlock: 10, cellPaddingBlockMD: 8, cellPaddingInlineMD: 10 },
            Form: { itemMarginBottom: 14 },
          },
        }}
      >
        <AntApp>
          <FeedbackBridge />
          <App />
        </AntApp>
      </ConfigProvider>
    </ThemeMode.Provider>
  );
}
