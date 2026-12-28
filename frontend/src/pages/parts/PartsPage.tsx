import {
  Button,
  Dropdown,
  Popover,
  Collapse,
  Grid,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Tag,
  Tree,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { MenuProps } from "antd";
import type { DataNode } from "antd/es/tree";
import { PlusOutlined, MoreOutlined } from "@ant-design/icons";
import { useMemo, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { usePartCategories, useUpdatePartCategory } from "@/api/hooks/usePartCategories";
import { useDeactivatePart, useParts } from "@/api/hooks/useParts";
import type { Part, PartCategory } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { useAuth } from "@/auth/useAuth";
import { CategoryEditor } from "./CategoryEditor";
import { categoryPath, lineage } from "./categoryPath";
import { formatMoney } from "@/shared/money";
import {
  PERM_ADD_PART,
  PERM_ADD_PART_CATEGORY,
  PERM_CHANGE_PART,
  PERM_CHANGE_PART_CATEGORY,
  PERM_DELETE_PART,
} from "@/shared/permissions";

import { MarkingRecognitionDialog } from "./MarkingRecognitionDialog";
import { RepairKitsDialog } from "./RepairKitsDialog";
import { ComponentFilter, ComponentRegistries } from "./ComponentCatalogControls";
import { CATALOG_FILTER_KEYS } from "./componentFilters";
import { ComponentDetails } from "./ComponentDetails";
import { FreeStock, PartLocations } from "./CatalogStock";
import "./PartsPage.css";
import { ComponentImport } from "./ComponentImport";

const FILTER_KEYS = ["category", "is_active", "stock_status", ...CATALOG_FILTER_KEYS];

function buildCategoryTree(categories: PartCategory[]): DataNode[] {
  const visible = new Set(categories.map((c) => c.id));
  const byParent = new Map<number | null, PartCategory[]>();
  for (const category of categories) {
    const parent =
      category.parent_id && visible.has(category.parent_id) ? category.parent_id : null;
    const list = byParent.get(parent) ?? [];
    list.push(category);
    byParent.set(parent, list);
  }

  const walk = (parentId: number | null): DataNode[] =>
    (byParent.get(parentId) ?? []).map((category) => ({
      key: String(category.id),
      title: category.is_active ? category.name : `${category.name} (неактивна)`,
      children: walk(category.id),
    }));

  return walk(null);
}

import { CreatePartDialog, EditPartDialog } from "./PartForm";

export function PartsPage() {
  const screens = Grid.useBreakpoint();
  const desktop = screens.xl;
  const { hasPermission, role } = useAuth();
  const [showHidden, setShowHidden] = useState(false);
  const [treeSearch, setTreeSearch] = useState("");
  const [parent, setParent] = useState<number>();
  const [showRecognition, setShowRecognition] = useState(false);
  const [showKits, setShowKits] = useState(false);
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter, patchParams } =
    useDataTableParams({
      filterKeys: FILTER_KEYS,
    });

  const categoriesQuery = usePartCategories({
    page_size: 200,
    include_inactive: showHidden || undefined,
  });
  const showStock = hasPermission("warehouse.view_stocklot");
  const partsQuery = useParts({ ...apiParams, with_stock: showStock || undefined });
  const stockFilter =
    params.filters.available_only === "true" ? "available" : params.filters.stock_status || "all";

  const deactivatePart = useDeactivatePart();

  const updateCategory = useUpdatePartCategory();

  const [component, setComponent] = useState<Part | null>(null);
  const [catalogModal, setCatalogModal] = useState<"registry" | "import" | "filter">();
  const hasCatalogFilter = CATALOG_FILTER_KEYS.some(
    (filter) => filter !== "available_only" && params.filters[filter],
  );
  const canEditComponents = hasPermission(PERM_CHANGE_PART);

  const [partCreateOpen, setPartCreateOpen] = useState(false);
  const [editPart, setEditPart] = useState<Part | null>(null);
  const [categoryModal, setCategoryModal] = useState<"create" | PartCategory | null>(null);

  const categories = useMemo(
    () => categoriesQuery.data?.results ?? [],
    [categoriesQuery.data?.results],
  );
  const treeData = useMemo(() => {
    const q = treeSearch.trim().toLowerCase();
    if (!q) return buildCategoryTree(categories);
    const visible = new Set(
      categories
        .filter((c) => c.name.toLowerCase().includes(q))
        .flatMap((c) => lineage(categories, c.id)),
    );
    return buildCategoryTree(categories.filter((c) => visible.has(c)));
  }, [categories, treeSearch]);
  const categoryOptions = categories
    .filter((c) => c.is_active)
    .map((c) => ({ value: c.id, label: categoryPath(categories, c.id) }));
  const selectedCategory = params.filters.category;

  const categoryMenu = (category: PartCategory): MenuProps["items"] => {
    const items: MenuProps["items"] = [];
    if (category.is_active && hasPermission(PERM_ADD_PART_CATEGORY)) {
      items.push({
        key: "child",
        label: "Добавить подкатегорию",
        onClick: () => {
          setParent(category.id);
          setCategoryModal("create");
        },
      });
    }
    if (hasPermission(PERM_CHANGE_PART_CATEGORY)) {
      items.push({
        key: "edit",
        label: "Изменить и настроить шаблон",
        onClick: () => setCategoryModal(category),
        disabled: !category.is_active,
      });
      const active = category.is_active;
      items.push({
        key: "toggle",
        label: active ? "Деактивировать" : "Восстановить",
        danger: active,
        onClick: () => {
          Modal.confirm({
            title: (active ? "Деактивировать" : "Восстановить") + " «" + category.name + "»?",
            content: active
              ? "Категория будет скрыта. Позиции и подкатегории сохранятся."
              : "Категория снова станет доступна для выбора.",
            okText: active ? "Деактивировать" : "Восстановить",
            cancelText: "Отмена",
            onOk: async () => {
              try {
                await updateCategory.mutateAsync({ id: category.id, is_active: !active });
                if (active && String(category.id) === selectedCategory) setFilter("category", null);
                notification.success({
                  message: active ? "Категория деактивирована" : "Категория восстановлена",
                });
              } catch (e) {
                notification.error({ message: getApiErrorDetail(e) });
              }
            },
          });
        },
      });
    }
    return items;
  };

  const tools = [
    { label: "Распознать маркировку", onClick: () => setShowRecognition(true) },
    { label: "Комплекты ремонта", onClick: () => setShowKits(true) },
    {
      label: "Справочники",
      onClick: () => setCatalogModal("registry"),
      hidden: !canEditComponents,
    },
    {
      label: "Импорт Excel/CSV",
      onClick: () => setCatalogModal("import"),
      hidden: !canEditComponents || !hasPermission(PERM_ADD_PART),
    },
    {
      label: "Категория",
      hidden: !hasPermission(PERM_ADD_PART_CATEGORY),
      onClick: () => {
        setParent(categories.find((c) => String(c.id) === selectedCategory && c.is_active)?.id);
        setCategoryModal("create");
      },
    },
  ]
    .filter((tool) => !tool.hidden)
    .map((tool) => ({ ...tool, key: tool.label }));

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space wrap style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Номенклатура
        </Typography.Title>
        <Space wrap>
          {screens.xl ? (
            tools.map((tool) => (
              <Button key={tool.key} onClick={tool.onClick}>
                {tool.label}
              </Button>
            ))
          ) : (
            <Dropdown trigger={["click"]} menu={{ items: tools }}>
              <Button>Ещё</Button>
            </Dropdown>
          )}
          <RoleGate permission={PERM_ADD_PART}>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                setPartCreateOpen(true);
              }}
            >
              Добавить позицию
            </Button>
          </RoleGate>
        </Space>
      </Space>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: desktop
            ? "clamp(196px, 100vw - 1030px, 240px) minmax(0,1fr)"
            : "minmax(0,1fr)",
          gap: 16,
        }}
      >
        <Collapse
          key={desktop ? "wide" : "small"}
          defaultActiveKey={desktop ? ["categories"] : []}
          items={[
            {
              key: "categories",
              label: "Категории",
              children: (
                <Space direction="vertical" style={{ width: "100%" }}>
                  <Input
                    placeholder="Найти категорию"
                    aria-label="Найти категорию"
                    allowClear
                    value={treeSearch}
                    onChange={(e) => setTreeSearch(e.target.value)}
                  />
                  {role === "admin" && (
                    <Space>
                      <Switch
                        aria-label="Показать неактивные"
                        size="small"
                        checked={showHidden}
                        onChange={(value) => {
                          setShowHidden(value);
                          if (
                            !value &&
                            categories.some(
                              (c) => !c.is_active && String(c.id) === selectedCategory,
                            )
                          )
                            setFilter("category", null);
                        }}
                      />
                      Неактивные
                    </Space>
                  )}
                  {categoriesQuery.isError ? (
                    <Typography.Text type="danger">
                      {getApiErrorDetail(categoriesQuery.error, "Не удалось загрузить категории")}
                    </Typography.Text>
                  ) : (
                    <Tree
                      blockNode
                      className="parts-category-tree"
                      treeData={[{ key: "all", title: "Все категории", children: treeData }]}
                      selectedKeys={selectedCategory ? [selectedCategory] : ["all"]}
                      key={JSON.stringify([treeSearch, selectedCategory, categories.length])}
                      defaultExpandAll={!!treeSearch}
                      defaultExpandedKeys={[
                        "all",
                        ...lineage(categories, Number(selectedCategory)).map((c) => String(c.id)),
                        ...categories
                          .filter((c) => c.name === "Радиокомпоненты")
                          .map((c) => String(c.id)),
                      ]}
                      onSelect={(keys) => {
                        const key = keys[0];
                        if (!key || key === "all") {
                          setFilter("category", null);
                          return;
                        }
                        setFilter("category", String(key));
                      }}
                      titleRender={(node) => {
                        if (node.key === "all") {
                          return <>{node.title}</>;
                        }
                        const category = categories.find((c) => String(c.id) === String(node.key));
                        if (!category) {
                          return <>{node.title}</>;
                        }
                        const items = categoryMenu(category);
                        if (!items?.length) {
                          return <span title={node.title as string}>{node.title as string}</span>;
                        }
                        return (
                          <div className="category-node">
                            <Dropdown trigger={["contextMenu"]} menu={{ items }}>
                              <span title={node.title as string}>{node.title as string}</span>
                            </Dropdown>
                            <Dropdown trigger={["click"]} menu={{ items }}>
                              <Button
                                size="small"
                                type="text"
                                icon={<MoreOutlined />}
                                onClick={(e) => e.stopPropagation()}
                                aria-label={"Действия категории · " + category.name}
                              />
                            </Dropdown>
                          </div>
                        );
                      }}
                    />
                  )}
                </Space>
              ),
            },
          ]}
        />

        <Space direction="vertical" style={{ flex: 1, minWidth: 0, width: "100%" }}>
          <DataTable<Part>
            size="middle"
            rowKey="id"
            loading={partsQuery.isLoading}
            error={partsQuery.error}
            dataSource={partsQuery.data?.results}
            total={partsQuery.data?.count}
            page={params.page}
            pageSize={params.pageSize}
            ordering={params.ordering}
            onPageChange={setPage}
            onOrderingChange={setOrdering}
            emptyText="Позиции не найдены"
            emptyDescription="Выберите категорию или добавьте номенклатуру"
            toolbar={
              <div className="parts-filter-bar">
                <Input.Search
                  allowClear
                  placeholder="Название, артикул или маркировка"
                  key={params.search}
                  aria-label="Поиск по каталогу"
                  defaultValue={params.search}
                  onSearch={setSearch}
                />
                {showStock && (
                  <Select
                    aria-label="Наличие в каталоге"
                    value={stockFilter}
                    options={[
                      { value: "all", label: "Все позиции" },
                      { value: "available", label: "Есть свободные" },
                      { value: "empty", label: "Нет свободных" },
                      { value: "below_min", label: "Ниже минимума" },
                    ]}
                    onChange={(value) =>
                      patchParams({
                        page: 1,
                        filters: {
                          available_only: value === "available" ? "true" : null,
                          stock_status: value === "empty" || value === "below_min" ? value : null,
                        },
                      })
                    }
                  />
                )}
                <Button
                  type={hasCatalogFilter ? "primary" : "default"}
                  onClick={() => setCatalogModal("filter")}
                >
                  Фильтры компонентов
                </Button>
                {(params.search || Object.keys(params.filters).length > 0 || params.ordering) && (
                  <Button
                    onClick={() =>
                      patchParams({
                        search: null,
                        ordering: null,
                        page: 1,
                        filters: Object.fromEntries(FILTER_KEYS.map((k) => [k, null])),
                      })
                    }
                  >
                    Сбросить
                  </Button>
                )}
              </div>
            }
            columns={[
              {
                title: "Артикул",
                dataIndex: "article",
                responsive: ["md"],
                width: 100,
                sorter: true,
                render: (text: string) => (
                  <div style={{ maxWidth: 150, overflowWrap: "anywhere" }}>{text}</div>
                ),
              },
              {
                title: "Наименование",
                dataIndex: "name",
                sorter: true,
                render: (name: string, record) => (
                  <div style={{ overflowWrap: "anywhere" }}>
                    {!screens.md && (
                      <div>
                        <Typography.Text type="secondary">{record.article}</Typography.Text>
                      </div>
                    )}
                    <Button
                      type="link"
                      style={{
                        padding: 0,
                        height: "auto",
                        whiteSpace: "normal",
                        textAlign: "left",
                        maxWidth: "100%",
                      }}
                      onClick={() => setComponent(record)}
                    >
                      {name}
                    </Button>
                    <div className="catalog-meta">
                      {record.package && <span className="catalog-package">{record.package}</span>}
                      {!record.is_active && <Tag>Неактивна</Tag>}
                      {[record.manufacturer_name, record.mpn, record.category_name]
                        .filter(Boolean)
                        .join(" · ")}
                      {record.specs?.length ? " · " + record.specs.join(" · ") : ""}
                    </div>
                    {!screens.md && (
                      <div>
                        {showStock && (
                          <div className="catalog-mobile-stock">
                            <FreeStock part={record} compact />
                            <PartLocations part={record} />
                          </div>
                        )}
                        {formatMoney(record.sale_price)} / {record.unit}
                      </div>
                    )}
                  </div>
                ),
              },
              {
                title: "Свободно",
                dataIndex: "available",
                responsive: ["md"],
                width: 110,
                sorter: true,
                hidden: !showStock,
                render: (_, record) => <FreeStock part={record} />,
              },
              {
                title: "Ячейки",
                key: "locations",
                responsive: ["md"],
                width: 132,
                hidden: !showStock,
                render: (_, record) => <PartLocations part={record} />,
              },
              {
                title: "Цена продажи",
                dataIndex: "sale_price",
                responsive: ["md"],
                width: 140,
                sorter: true,
                render: (price: string, record) => (
                  <>
                    {formatMoney(price)}{" "}
                    <Typography.Text type="secondary">/ {record.unit}</Typography.Text>
                  </>
                ),
              },
              {
                title: "",
                key: "actions",
                fixed: screens.md ? "right" : undefined,
                width: 48,
                render: (_, record) =>
                  hasPermission(PERM_CHANGE_PART) ||
                  (record.is_active && hasPermission(PERM_DELETE_PART)) ? (
                    <Popover
                      trigger="click"
                      placement="bottomRight"
                      content={
                        <Space direction="vertical">
                          <RoleGate permission={PERM_CHANGE_PART}>
                            <Button
                              type="link"
                              onClick={() => {
                                setEditPart(record);
                              }}
                            >
                              Изменить
                            </Button>
                          </RoleGate>
                          {record.is_active ? (
                            <RoleGate permission={PERM_DELETE_PART}>
                              <Button
                                type="link"
                                danger
                                onClick={async () => {
                                  try {
                                    await deactivatePart.mutateAsync(record.id);
                                    notification.success({ message: "Позиция деактивирована" });
                                  } catch (error) {
                                    notification.error({
                                      message: getApiErrorDetail(
                                        error,
                                        "Не удалось деактивировать",
                                      ),
                                    });
                                  }
                                }}
                              >
                                Деактивировать
                              </Button>
                            </RoleGate>
                          ) : null}
                        </Space>
                      }
                    >
                      <Button
                        type="text"
                        aria-label={`Действия — ${record.article}`}
                        icon={<MoreOutlined />}
                      />
                    </Popover>
                  ) : null,
              },
            ]}
          />
        </Space>
      </div>

      {showRecognition && (
        <MarkingRecognitionDialog
          close={() => setShowRecognition(false)}
          search={(term) => {
            setFilter("identifier", term);
            setShowRecognition(false);
          }}
        />
      )}
      {showKits && <RepairKitsDialog close={() => setShowKits(false)} />}
      {component && (
        <ComponentDetails
          key={component.id}
          part={component}
          editable={canEditComponents}
          onClose={() => setComponent(null)}
        />
      )}
      {catalogModal === "registry" && (
        <ComponentRegistries
          categories={categoryOptions}
          defaultCategory={categoryOptions.find((o) => String(o.value) === selectedCategory)?.value}
          onClose={() => setCatalogModal(undefined)}
        />
      )}
      {catalogModal === "import" && <ComponentImport onClose={() => setCatalogModal(undefined)} />}
      {catalogModal === "filter" && (
        <ComponentFilter
          values={params.filters}
          onClose={() => setCatalogModal(undefined)}
          onChange={(filters) => {
            patchParams({
              filters: { ...filters, ...(filters.available_only ? { stock_status: null } : {}) },
              page: 1,
            });
            setCatalogModal(undefined);
          }}
        />
      )}
      {partCreateOpen && (
        <CreatePartDialog
          key={selectedCategory}
          categoryId={
            selectedCategory &&
            !categories.some((c) => String(c.id) === selectedCategory && !c.is_active)
              ? Number(selectedCategory)
              : null
          }
          onClose={() => setPartCreateOpen(false)}
        />
      )}
      {editPart && <EditPartDialog part={editPart} onClose={() => setEditPart(null)} />}
      {categoryModal && (
        <CategoryEditor
          categories={categories}
          category={categoryModal === "create" ? undefined : categoryModal}
          parent={parent}
          close={() => setCategoryModal(null)}
          saved={(id) => {
            setCategoryModal(null);
            setTreeSearch("");
            setFilter("category", String(id));
          }}
        />
      )}
    </Space>
  );
}
