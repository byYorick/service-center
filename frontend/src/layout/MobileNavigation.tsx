import { Drawer } from "antd";
import {
  DatabaseOutlined,
  FileTextOutlined,
  HomeOutlined,
  MoreOutlined,
  PlusOutlined,
  ExportOutlined,
} from "@ant-design/icons";
import { useEffect, useRef, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import type { MenuGroup } from "./AppLayout";

type Props = {
  groups: MenuGroup[];
  canIntake: boolean;
  open: boolean;
  setOpen: (value: boolean) => void;
};

type Destination = { label: string; path: string; icon: ReactNode };

export function MobileNavigation({ groups, canIntake, open, setOpen }: Props) {
  const { pathname, search, state } = useLocation();
  const previous = useRef(pathname);
  useEffect(() => {
    // Переход может быть отменён защитой формы. Прокручиваем только после смены страницы.
    if (previous.current !== pathname && typeof state?.top !== "number") window.scrollTo(0, 0);
    previous.current = pathname;
    setOpen(false);
  }, [pathname, state, setOpen]);

  const intake = { label: "Приёмка", path: "/orders/intake", icon: <PlusOutlined /> };
  const destinations: Destination[] = [
    { label: "Главная", path: "/", icon: <HomeOutlined /> },
    { label: "Заказы", path: "/orders", icon: <FileTextOutlined /> },
    ...(canIntake ? [intake] : []),
    { label: "Склад", path: "/stock", icon: <DatabaseOutlined /> },
  ];
  const quickLinks = destinations.filter((item) => item.path !== "/stock");
  if (canIntake)
    quickLinks.push({ path: "/orders/issue", label: "Выдача", icon: <ExportOutlined /> });
  const active =
    pathname === intake.path
      ? intake.path
      : destinations.find(({ path }) => pathname === path || pathname.startsWith(path + "/"))?.path;

  function target(path: string) {
    if (path === pathname) return pathname + search;
    if (
      path === "/orders" &&
      /^\/orders\/\d+$/.test(pathname) &&
      typeof state?.from === "string" &&
      /^\/orders(?:\?|$)/.test(state.from)
    )
      return state.from;
    return path;
  }

  return (
    <>
      <nav className="mobile-nav" aria-label="Основная навигация">
        {destinations.map(({ label, path, icon }) => (
          <Link
            key={path}
            to={target(path)}
            state={target(path) === state?.from ? { top: state.top } : undefined}
            aria-label={label}
            aria-current={active === path ? "page" : undefined}
            onClick={(event) => {
              if (
                path === pathname &&
                !event.ctrlKey &&
                !event.metaKey &&
                !event.shiftKey &&
                !event.altKey
              ) {
                event.preventDefault();
                window.scrollTo(0, 0);
              }
            }}
          >
            <span aria-hidden="true">{icon}</span>
            {label}
          </Link>
        ))}
        <button
          type="button"
          aria-expanded={open}
          aria-haspopup="dialog"
          aria-current={!active ? "page" : undefined}
          onClick={() => setOpen(true)}
        >
          <span aria-hidden="true">
            <MoreOutlined />
          </span>
          Ещё
        </button>
      </nav>
      <Drawer
        title="Все разделы"
        placement="bottom"
        height="min(80dvh, 640px)"
        open={open}
        onClose={() => setOpen(false)}
        destroyOnHidden
        styles={{ body: { padding: 14 } }}
      >
        <nav className="mobile-sections" aria-label="Разделы сервиса">
          {groups.map((group) => {
            const links: Destination[] =
              group.key === "grp-home"
                ? quickLinks
                : group.items.filter((item) => item.key !== "orders");
            return (
              <section key={group.key}>
                {group.label && <h3>{group.label}</h3>}
                <div>
                  {links.map(({ path, label, icon }) => (
                    <Link
                      key={path}
                      to={target(path)}
                      state={target(path) === state?.from ? { top: state.top } : undefined}
                      aria-label={label}
                      aria-current={pathname === path ? "page" : undefined}
                      onClick={(event) => {
                        setOpen(false);
                        if (path === pathname) event.preventDefault();
                      }}
                    >
                      <span aria-hidden="true">{icon}</span>
                      {label}
                    </Link>
                  ))}
                </div>
              </section>
            );
          })}
        </nav>
      </Drawer>
    </>
  );
}
