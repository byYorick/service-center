import { useContext } from "react";
import { Button } from "antd";
import { MoonOutlined, SunOutlined } from "@ant-design/icons";
import { ThemeMode } from "@/shared/themeMode";

export function ThemeSwitch() {
  const { dark, toggle } = useContext(ThemeMode);
  const title = dark ? "Светлая тема" : "Тёмная тема";
  return (
    <Button
      type="text"
      title={title}
      aria-label={title}
      onClick={toggle}
      icon={dark ? <SunOutlined /> : <MoonOutlined />}
    />
  );
}
