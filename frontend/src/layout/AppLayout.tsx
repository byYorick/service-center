import { ThemeSwitch } from "@/components/ThemeSwitch";
import {
  Breadcrumb,
  Button,
  Grid,
  Dropdown,
  Flex,
  Layout,
  Menu,
  Spin,
  Typography,
  theme,
} from "antd";
import type { MenuProps } from "antd";
import {
  AppstoreOutlined,
  MenuOutlined,
  BarChartOutlined,
  DatabaseOutlined,
  FileTextOutlined,
  HomeOutlined,
  LogoutOutlined,
  PrinterOutlined,
  ScissorOutlined,
  RetweetOutlined,
  SettingOutlined,
  ShoppingCartOutlined,
  ShoppingOutlined,
  ShopOutlined,
  TeamOutlined,
  ToolOutlined,
  UserOutlined,
  UsergroupAddOutlined,
  WalletOutlined,
} from "@ant-design/icons";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Suspense, useState, useMemo, type ReactNode } from "react";
import { useAuth } from "@/auth/useAuth";
import { ScannerListener } from "@/components/ScannerListener";
import {
  canViewLoanerFund,
  PERM_ADD_REPAIR_ORDER,
  PERM_VIEW_COST,
  PERM_VIEW_DEVICE,
  PERM_VIEW_PURCHASE,
  PERM_VIEW_REPAIR_ORDER,
  PERM_VIEW_SALE,
  PERM_VIEW_USERS,
  ROLE_LABELS,
} from "@/shared/permissions";

import { MobileNavigation } from "./MobileNavigation";
import { GlobalSearch } from "./GlobalSearch";

const { Header, Sider, Content } = Layout;

type MenuLeaf = {
  key: string;
  label: string;
  icon: ReactNode;
  path: string;
  permission?: string;
  /** Если задано — пункт виден только при true. */
  visible?: boolean;
};

export type MenuGroup = {
  key: string;
  label: string;
  items: MenuLeaf[];
};

function buildMenuGroups(
  canSeeLoaners: boolean,
  isAdmin: boolean,
  canViewProcurement: boolean,
): MenuGroup[] {
  return [
    {
      key: "grp-home",
      label: "",
      items: [{ key: "home", label: "Главная", icon: <HomeOutlined />, path: "/" }],
    },
    {
      key: "grp-repair",
      label: "Ремонт",
      items: [
        {
          key: "clients",
          label: "Клиенты",
          icon: <UsergroupAddOutlined />,
          path: "/clients",
        },
        {
          key: "orders",
          label: "Заказы",
          icon: <FileTextOutlined />,
          path: "/orders",
        },
        {
          key: "equipment",
          label: "Оборудование",
          icon: <AppstoreOutlined />,
          path: "/equipment",
          permission: PERM_VIEW_DEVICE,
        },
        {
          key: "knowledge",
          label: "База знаний",
          icon: <FileTextOutlined />,
          path: "/knowledge",
          permission: PERM_VIEW_REPAIR_ORDER,
        },
        {
          key: "loaners",
          label: "Подменный фонд",
          icon: <RetweetOutlined />,
          path: "/loaners",
          visible: canSeeLoaners,
        },
      ],
    },
    {
      key: "grp-stock",
      label: "Склад",
      items: [
        {
          key: "parts",
          label: "Номенклатура",
          icon: <AppstoreOutlined />,
          path: "/parts",
        },
        {
          key: "stock",
          label: "Остатки",
          icon: <DatabaseOutlined />,
          path: "/stock",
        },
        {
          key: "work-types",
          label: "Виды работ",
          icon: <ToolOutlined />,
          path: "/work-types",
        },
      ],
    },
    {
      key: "grp-trade",
      label: "Торговля",
      items: [
        {
          key: "procurement",
          label: "Снабжение",
          icon: <ShoppingCartOutlined />,
          path: "/procurement",
          visible: canViewProcurement,
        },
        {
          key: "purchases",
          label: "Закупки",
          icon: <ShoppingCartOutlined />,
          path: "/purchases",
          permission: PERM_VIEW_PURCHASE,
        },
        {
          key: "suppliers",
          label: "Поставщики",
          icon: <ShoppingOutlined />,
          path: "/suppliers",
        },
        {
          key: "sales",
          label: "Продажи",
          icon: <ShopOutlined />,
          path: "/sales",
          permission: PERM_VIEW_SALE,
        },
        {
          key: "teardowns",
          label: "Разборки",
          icon: <ScissorOutlined />,
          path: "/teardowns",
          permission: "trade.view_teardown",
        },
      ],
    },
    {
      key: "grp-finance",
      label: "Финансы",
      items: [
        {
          key: "cash",
          label: "Касса",
          icon: <WalletOutlined />,
          path: "/cash",
        },
        {
          key: "reports",
          label: "Отчёты",
          icon: <BarChartOutlined />,
          path: "/reports",
        },
      ],
    },
    {
      key: "grp-system",
      label: "Система",
      items: [
        {
          key: "print-jobs",
          label: "Журнал печати",
          icon: <PrinterOutlined />,
          path: "/print-jobs",
        },
        {
          key: "print-settings",
          label: "Настройки печати",
          icon: <PrinterOutlined />,
          path: "/settings/printing",
          visible: isAdmin,
        },
        {
          key: "company-settings",
          label: "Организация",
          icon: <SettingOutlined />,
          path: "/settings/company",
        },
        {
          key: "camera-settings",
          label: "Камеры",
          icon: <SettingOutlined />,
          path: "/settings/cameras",
        },
        {
          key: "users",
          label: "Сотрудники",
          icon: <TeamOutlined />,
          path: "/users",
          permission: PERM_VIEW_USERS,
        },
      ],
    },
  ];
}

function isLeafVisible(item: MenuLeaf, hasPermission: (permission: string) => boolean): boolean {
  if (item.visible === false) {
    return false;
  }
  if (item.permission && !hasPermission(item.permission)) {
    return false;
  }
  return true;
}

function breadcrumbsFor(pathname: string): { title: string }[] {
  if (pathname.startsWith("/clients/")) {
    return [{ title: "Главная" }, { title: "Клиенты" }, { title: "Карточка" }];
  }
  if (pathname.startsWith("/clients")) {
    return [{ title: "Главная" }, { title: "Клиенты" }];
  }
  if (pathname.startsWith("/parts")) {
    return [{ title: "Главная" }, { title: "Номенклатура" }];
  }
  if (pathname.startsWith("/stock/lots/")) {
    return [{ title: "Главная" }, { title: "Остатки" }, { title: "Партия" }];
  }
  if (pathname.startsWith("/stock/openings")) {
    return [{ title: "Главная" }, { title: "Склад" }, { title: "Ввод остатков" }];
  }
  if (pathname.startsWith("/stock/transfers")) {
    return [{ title: "Главная" }, { title: "Остатки" }, { title: "Перемещение" }];
  }
  if (pathname.startsWith("/stock/write-offs")) {
    return [{ title: "Главная" }, { title: "Остатки" }, { title: "Списание" }];
  }
  if (pathname.startsWith("/stock/inventories/")) {
    return [
      { title: "Главная" },
      { title: "Остатки" },
      { title: "Инвентаризации" },
      { title: "Документ" },
    ];
  }
  if (pathname.startsWith("/stock/inventories")) {
    return [{ title: "Главная" }, { title: "Остатки" }, { title: "Инвентаризации" }];
  }
  if (pathname.startsWith("/stock")) {
    return [{ title: "Главная" }, { title: "Остатки" }];
  }
  if (pathname.startsWith("/work-types")) {
    return [{ title: "Главная" }, { title: "Виды работ" }];
  }
  if (pathname.startsWith("/purchases/") && pathname !== "/purchases/new") {
    return [{ title: "Главная" }, { title: "Закупки" }, { title: "Документ" }];
  }
  if (pathname === "/purchases/new") {
    return [{ title: "Главная" }, { title: "Закупки" }, { title: "Новая" }];
  }

  if (pathname === "/orders/intake" || pathname === "/orders/new") {
    return [{ title: "Главная" }, { title: "Заказы" }, { title: "Приёмка" }];
  }
  if (pathname === "/orders/issue") {
    return [{ title: "Главная" }, { title: "Заказы" }, { title: "Окно выдачи" }];
  }
  if (pathname.startsWith("/orders/")) {
    return [{ title: "Главная" }, { title: "Заказы" }, { title: "Карточка" }];
  }
  if (pathname.startsWith("/orders")) {
    return [{ title: "Главная" }, { title: "Заказы" }];
  }
  if (pathname.startsWith("/knowledge")) {
    return [{ title: "Главная" }, { title: "База знаний" }];
  }
  if (pathname.startsWith("/equipment")) {
    return [{ title: "Главная" }, { title: "Оборудование" }];
  }
  if (pathname.startsWith("/procurement")) {
    return [{ title: "Главная" }, { title: "Снабжение" }];
  }
  if (pathname.startsWith("/purchases")) {
    return [{ title: "Главная" }, { title: "Закупки" }];
  }
  if (pathname.startsWith("/suppliers")) {
    return [{ title: "Главная" }, { title: "Поставщики" }];
  }
  if (pathname.startsWith("/settings/company")) {
    return [{ title: "Главная" }, { title: "Организация" }];
  }
  if (pathname.startsWith("/settings/cameras")) {
    return [{ title: "Главная" }, { title: "Камеры" }];
  }
  if (pathname.startsWith("/users")) {
    return [{ title: "Главная" }, { title: "Сотрудники" }];
  }
  if (pathname.startsWith("/reports/cash-shift")) {
    return [{ title: "Главная" }, { title: "Касса" }, { title: "Отчёт за смену" }];
  }
  if (pathname.startsWith("/reports/loaners-on-hand")) {
    return [{ title: "Главная" }, { title: "Подменный фонд" }, { title: "На руках" }];
  }
  if (pathname.startsWith("/loaners/")) {
    return [{ title: "Главная" }, { title: "Подменный фонд" }, { title: "Единица" }];
  }
  if (pathname.startsWith("/loaners")) {
    return [{ title: "Главная" }, { title: "Подменный фонд" }];
  }
  if (pathname.startsWith("/cash")) {
    return [{ title: "Главная" }, { title: "Касса" }];
  }
  if (pathname.startsWith("/sales/") && pathname !== "/sales/new") {
    return [{ title: "Главная" }, { title: "Продажи" }, { title: "Документ" }];
  }
  if (pathname === "/sales/new") {
    return [{ title: "Главная" }, { title: "Продажи" }, { title: "Новая" }];
  }
  if (pathname.startsWith("/sales")) {
    return [{ title: "Главная" }, { title: "Продажи" }];
  }
  if (pathname.startsWith("/teardowns/") && pathname !== "/teardowns/new") {
    return [{ title: "Главная" }, { title: "Разборки" }, { title: "Документ" }];
  }
  if (pathname === "/teardowns/new") {
    return [{ title: "Главная" }, { title: "Разборки" }, { title: "Новая" }];
  }
  if (pathname.startsWith("/teardowns")) {
    return [{ title: "Главная" }, { title: "Разборки" }];
  }
  if (pathname.startsWith("/print-jobs")) {
    return [{ title: "Главная" }, { title: "Журнал печати" }];
  }
  if (pathname.startsWith("/settings/printing")) {
    return [{ title: "Главная" }, { title: "Настройки печати" }];
  }
  if (pathname === "/reports") {
    return [{ title: "Главная" }, { title: "Отчёты" }];
  }
  if (
    pathname.startsWith("/reports/") &&
    !pathname.startsWith("/reports/cash-shift") &&
    !pathname.startsWith("/reports/loaners-on-hand")
  ) {
    return [{ title: "Главная" }, { title: "Отчёты" }, { title: "Отчёт" }];
  }
  return [{ title: "Главная" }];
}

export function AppLayout() {
  const { me, hasPermission, logout, role, permissions } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const {
    token: { colorBgContainer, borderRadiusLG },
  } = theme.useToken();

  const canViewProcurement = hasPermission(PERM_VIEW_PURCHASE) && hasPermission(PERM_VIEW_COST);
  const canSeeLoaners = canViewLoanerFund(role, permissions);
  const isAdmin = role === "admin";
  const menuGroups = useMemo(
    () =>
      buildMenuGroups(canSeeLoaners, isAdmin, canViewProcurement)
        .map((group) => ({
          ...group,
          items: group.items.filter((item) => isLeafVisible(item, hasPermission)),
        }))
        .filter((group) => group.items.length),
    [canSeeLoaners, isAdmin, canViewProcurement, hasPermission],
  );

  const menuLeaves = useMemo(() => menuGroups.flatMap((group) => group.items), [menuGroups]);

  const items = useMemo((): MenuProps["items"] => {
    const result: NonNullable<MenuProps["items"]> = [];

    for (const group of menuGroups) {
      const children = group.items.map((item) => ({
        key: item.key,
        icon: item.icon,
        label: <Link to={item.path}>{item.label}</Link>,
      }));
      if (!group.label) {
        result.push(...children);
        continue;
      }
      result.push({
        key: group.key,
        type: "group",
        label: group.label,
        children,
      });
    }
    return result;
  }, [menuGroups]);

  const selectedKey = useMemo(() => {
    const matches = menuLeaves.filter((item) =>
      item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path),
    );
    matches.sort((a, b) => b.path.length - a.path.length);
    return matches[0]?.key ?? "home";
  }, [location.pathname, menuLeaves]);

  const [menuOpen, setMenuOpen] = useState(false);
  const mobile = !Grid.useBreakpoint().lg;
  const displayName = me?.full_name || me?.username || "Сотрудник";
  const roleLabel = me?.role ? (ROLE_LABELS[me.role] ?? me.role) : "";

  return (
    <Layout className={mobile ? "mobile-layout" : undefined} style={{ minHeight: "100vh" }}>
      <ScannerListener />
      {!mobile && (
        <Sider width={208} className="work-nav">
          <Link className="work-brand" to="/">
            <ToolOutlined />
            Сервисный центр
          </Link>
          <Menu theme="dark" mode="inline" selectedKeys={[selectedKey]} items={items} />
        </Sider>
      )}
      <Layout style={{ minWidth: 0 }}>
        <Header
          className="work-header"
          style={{ background: colorBgContainer, paddingInline: mobile ? 12 : 24 }}
        >
          {mobile ? (
            <Flex align="center" justify="space-between" style={{ height: "100%" }}>
              <Button aria-label="Меню" icon={<MenuOutlined />} onClick={() => setMenuOpen(true)} />
              <GlobalSearch />
              <ThemeSwitch />
              <Dropdown
                trigger={["click"]}
                menu={{
                  items: [
                    { key: "name", label: displayName + " · " + roleLabel, disabled: true },
                    {
                      key: "logout",
                      label: "Выйти",
                      icon: <LogoutOutlined />,
                      onClick: async () => {
                        await logout();
                        navigate("/login", { replace: true });
                      },
                    },
                  ],
                }}
              >
                <Button aria-label="Профиль" icon={<UserOutlined />} />
              </Dropdown>
            </Flex>
          ) : (
            <Flex align="center" justify="space-between" style={{ height: "100%" }}>
              <Breadcrumb items={breadcrumbsFor(location.pathname)} />
              <Flex align="center" gap="middle">
                <GlobalSearch />
                <ThemeSwitch />
                <Flex align="center" gap="small">
                  <UserOutlined />
                  <Typography.Text>
                    {displayName}
                    {roleLabel ? ` · ${roleLabel}` : ""}
                  </Typography.Text>
                </Flex>
                <Button
                  icon={<LogoutOutlined />}
                  onClick={async () => {
                    await logout();
                    navigate("/login", { replace: true });
                  }}
                >
                  Выйти
                </Button>
              </Flex>
            </Flex>
          )}
        </Header>
        <Content style={{ margin: mobile ? 10 : 18 }}>
          <div
            style={{
              padding:
                location.pathname === "/" || location.pathname.startsWith("/orders")
                  ? 0
                  : mobile
                    ? 12
                    : 16,
              minHeight: 360,
              background:
                location.pathname === "/" || location.pathname.startsWith("/orders")
                  ? "transparent"
                  : colorBgContainer,
              borderRadius: borderRadiusLG,
            }}
          >
            <Suspense fallback={<Spin aria-label="Загрузка страницы" />}>
              <Outlet />
            </Suspense>
          </div>
        </Content>
        {mobile && (
          <MobileNavigation
            groups={menuGroups}
            canIntake={hasPermission(PERM_ADD_REPAIR_ORDER)}
            open={menuOpen}
            setOpen={setMenuOpen}
          />
        )}
      </Layout>
    </Layout>
  );
}
