import {
  Button,
  Dropdown,
  Popover,
  Collapse,
  Grid,
  Form,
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
import {
  useCreatePartCategory,
  useDeactivatePartCategory,
  usePartCategories,
  useUpdatePartCategory,
} from "@/api/hooks/usePartCategories";
import { useCreatePart, useDeactivatePart, useParts, useUpdatePart } from "@/api/hooks/useParts";
import type { Part, PartCategory, PartCategoryWrite, PartWrite } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { useAuth } from "@/auth/useAuth";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney } from "@/shared/money";
import {
  PERM_ADD_PART,
  PERM_ADD_PART_CATEGORY,
  PERM_CHANGE_PART,
  PERM_CHANGE_PART_CATEGORY,
  PERM_DELETE_PART,
  PERM_DELETE_PART_CATEGORY,
} from "@/shared/permissions";

import { MarkingRecognitionDialog } from "./MarkingRecognitionDialog";
import { RepairKitsDialog } from "./RepairKitsDialog";
import { ComponentFilter, ComponentRegistries } from "./ComponentCatalogControls";
import { CATALOG_FILTER_KEYS } from "./componentFilters";
import { ComponentDetails } from "./ComponentDetails";
import { ComponentImport } from "./ComponentImport";

const FILTER_KEYS = ["category", "is_active", ...CATALOG_FILTER_KEYS];

function buildCategoryTree(categories: PartCategory[]): DataNode[] {
  const byParent = new Map<number | null, PartCategory[]>();
  for (const category of categories) {
    const list = byParent.get(category.parent_id) ?? [];
    list.push(category);
    byParent.set(category.parent_id, list);
  }

  const walk = (parentId: number | null): DataNode[] =>
    (byParent.get(parentId) ?? []).map((category) => ({
      key: String(category.id),
      title: category.is_active ? category.name : `${category.name} (неактивна)`,
      children: walk(category.id),
    }));

  return walk(null);
}

function PartFormFields({
  categoryOptions,
}: {
  categoryOptions: { value: number; label: string }[];
}) {
  return (
    <>
      <Form.Item name="article" label="Артикул" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="name" label="Наименование" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="category_id" label="Категория">
        <Select allowClear options={categoryOptions} placeholder="Без категории" />
      </Form.Item>
      <Form.Item name="unit" label="Ед. изм.">
        <Input />
      </Form.Item>
      <Form.Item name="sale_price" label="Цена продажи">
        <Input placeholder="0.00" />
      </Form.Item>
      <Form.Item name="min_stock" label="Мин. остаток">
        <Input placeholder="0" />
      </Form.Item>
      <Form.Item name="is_active" label="Активна" valuePropName="checked">
        <Switch />
      </Form.Item>
    </>
  );
}

export function PartsPage() {
  const desktop = Grid.useBreakpoint().xl;
  const { hasPermission } = useAuth();
  const [showRecognition, setShowRecognition] = useState(false);
  const [showKits, setShowKits] = useState(false);
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter, patchParams } =
    useDataTableParams({
      filterKeys: FILTER_KEYS,
    });

  const categoriesQuery = usePartCategories({ page_size: 200 });
  const partsQuery = useParts(apiParams);

  const createPart = useCreatePart();
  const updatePart = useUpdatePart();
  const deactivatePart = useDeactivatePart();
  const createCategory = useCreatePartCategory();
  const updateCategory = useUpdatePartCategory();
  const deactivateCategory = useDeactivatePartCategory();

  const [component, setComponent] = useState<Part | null>(null);
  const [catalogModal, setCatalogModal] = useState<"registry" | "import" | "filter">();
  const hasCatalogFilter = CATALOG_FILTER_KEYS.some((filter) => params.filters[filter]);
  const canEditComponents = hasPermission(PERM_CHANGE_PART);

  const [partCreateOpen, setPartCreateOpen] = useState(false);
  const [editPart, setEditPart] = useState<Part | null>(null);
  const [categoryModal, setCategoryModal] = useState<"create" | PartCategory | null>(null);
  const [partCreateForm] = Form.useForm<PartWrite>();
  const [partEditForm] = Form.useForm<PartWrite>();
  const [categoryForm] = Form.useForm<PartCategoryWrite>();

  const categories = useMemo(
    () => categoriesQuery.data?.results ?? [],
    [categoriesQuery.data?.results],
  );
  const treeData = useMemo(() => buildCategoryTree(categories), [categories]);
  const categoryOptions = categories.map((c) => ({ value: c.id, label: c.name }));
  const selectedCategory = params.filters.category;

  const categoryMenu = (category: PartCategory): MenuProps["items"] => {
    const items: MenuProps["items"] = [];
    if (hasPermission(PERM_CHANGE_PART_CATEGORY)) {
      items.push({
        key: "edit",
        label: "Изменить",
        onClick: () => {
          categoryForm.setFieldsValue({
            name: category.name,
            parent_id: category.parent_id,
            is_active: category.is_active,
          });
          setCategoryModal(category);
        },
      });
    }
    if (category.is_active && hasPermission(PERM_DELETE_PART_CATEGORY)) {
      items.push({
        key: "deactivate",
        label: "Деактивировать",
        danger: true,
        onClick: async () => {
          try {
            await deactivateCategory.mutateAsync(category.id);
            notification.success({ message: "Категория деактивирована" });
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось деактивировать"),
            });
          }
        },
      });
    }
    return items;
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space wrap style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Номенклатура
        </Typography.Title>
        <Space wrap>
          <Button onClick={() => setShowRecognition(true)}>Распознать маркировку</Button>
          {showRecognition && (
            <MarkingRecognitionDialog
              close={() => setShowRecognition(false)}
              search={(term) => {
                setFilter("identifier", term);
                setShowRecognition(false);
              }}
            />
          )}
          <Button onClick={() => setShowKits(true)}>Комплекты ремонта</Button>
          {showKits && <RepairKitsDialog close={() => setShowKits(false)} />}
          {canEditComponents && (
            <Button onClick={() => setCatalogModal("registry")}>Справочники</Button>
          )}
          {canEditComponents && hasPermission(PERM_ADD_PART) && (
            <Button onClick={() => setCatalogModal("import")}>Импорт Excel/CSV</Button>
          )}
          <RoleGate permission={PERM_ADD_PART_CATEGORY}>
            <Button
              onClick={() => {
                categoryForm.setFieldsValue({
                  name: "",
                  parent_id: selectedCategory ? Number(selectedCategory) : null,
                  is_active: true,
                });
                setCategoryModal("create");
              }}
            >
              Категория
            </Button>
          </RoleGate>
          <RoleGate permission={PERM_ADD_PART}>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                partCreateForm.setFieldsValue({
                  article: "",
                  name: "",
                  category_id: selectedCategory ? Number(selectedCategory) : null,
                  unit: "шт",
                  sale_price: "0.00",
                  min_stock: "0",
                  is_active: true,
                });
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
          gridTemplateColumns: desktop ? "240px minmax(0,1fr)" : "minmax(0,1fr)",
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
                  {categoriesQuery.isError ? (
                    <Typography.Text type="danger">
                      {getApiErrorDetail(categoriesQuery.error, "Не удалось загрузить категории")}
                    </Typography.Text>
                  ) : (
                    <Tree
                      treeData={[{ key: "all", title: "Все категории", children: treeData }]}
                      selectedKeys={selectedCategory ? [selectedCategory] : ["all"]}
                      defaultExpandAll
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
                          return <span>{node.title as string}</span>;
                        }
                        return (
                          <Dropdown trigger={["contextMenu"]} menu={{ items }}>
                            <span>{node.title as string}</span>
                          </Dropdown>
                        );
                      }}
                    />
                  )}
                  <Typography.Text type="secondary">
                    Правый клик по категории открывает действия
                  </Typography.Text>
                </Space>
              ),
            },
          ]}
        />

        <Space direction="vertical" style={{ flex: 1, minWidth: 0, width: "100%" }}>
          <DataTable<Part>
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
              <Space wrap style={{ marginBottom: 16 }}>
                <Input.Search
                  allowClear
                  placeholder="Артикул, SKU, MPN или маркировка"
                  aria-label="Поиск по каталогу"
                  defaultValue={params.search}
                  onSearch={setSearch}
                  style={{ width: desktop ? 300 : 246 }}
                />
                <Button
                  type={hasCatalogFilter ? "primary" : "default"}
                  onClick={() => setCatalogModal("filter")}
                >
                  Фильтры компонентов
                </Button>
              </Space>
            }
            columns={[
              { title: "Артикул", dataIndex: "article", sorter: true },
              {
                title: "Наименование",
                dataIndex: "name",
                sorter: true,
                render: (name: string, record) => (
                  <Button
                    type="link"
                    style={{ paddingInline: 0 }}
                    onClick={() => setComponent(record)}
                  >
                    {name}
                  </Button>
                ),
              },
              { title: "MPN", dataIndex: "mpn" },
              { title: "Производитель", responsive: ["lg"], dataIndex: "manufacturer_name" },
              { title: "Категория", responsive: ["lg"], dataIndex: "category_name" },
              { title: "Ед.", responsive: ["md"], dataIndex: "unit" },
              {
                title: "Цена",
                dataIndex: "sale_price",
                sorter: true,
                render: (price: string) => formatMoney(price),
              },
              {
                title: "Статус",
                dataIndex: "is_active",
                render: (active: boolean) =>
                  active ? <Tag color="success">Активна</Tag> : <Tag>Неактивна</Tag>,
              },
              {
                title: "",
                key: "actions",
                fixed: "right",
                width: 56,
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
                                partEditForm.setFieldsValue({
                                  article: record.article,
                                  name: record.name,
                                  category_id: record.category_id,
                                  unit: record.unit,
                                  sale_price: record.sale_price,
                                  min_stock: record.min_stock,
                                  is_active: record.is_active,
                                });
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
          onClose={() => setCatalogModal(undefined)}
        />
      )}
      {catalogModal === "import" && <ComponentImport onClose={() => setCatalogModal(undefined)} />}
      {catalogModal === "filter" && (
        <ComponentFilter
          values={params.filters}
          onClose={() => setCatalogModal(undefined)}
          onChange={(filters) => {
            patchParams({ filters, page: 1 });
            setCatalogModal(undefined);
          }}
        />
      )}
      <Modal
        title="Новая позиция"
        open={partCreateOpen}
        onCancel={() => setPartCreateOpen(false)}
        onOk={() => partCreateForm.submit()}
        confirmLoading={createPart.isPending}
        destroyOnHidden
        okText="Создать"
        cancelText="Отмена"
      >
        <Form
          form={partCreateForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await createPart.mutateAsync(values);
              notification.success({ message: "Позиция создана" });
              setPartCreateOpen(false);
              partCreateForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(partCreateForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось создать"),
              });
            }
          }}
        >
          <PartFormFields categoryOptions={categoryOptions} />
        </Form>
      </Modal>

      <Modal
        title={editPart ? `Позиция «${editPart.article}»` : "Позиция"}
        open={Boolean(editPart)}
        onCancel={() => setEditPart(null)}
        onOk={() => partEditForm.submit()}
        confirmLoading={updatePart.isPending}
        destroyOnHidden
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form
          form={partEditForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!editPart) {
              return;
            }
            try {
              await updatePart.mutateAsync({ id: editPart.id, ...values });
              notification.success({ message: "Позиция обновлена" });
              setEditPart(null);
            } catch (error) {
              applyApiFieldErrors(partEditForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <PartFormFields categoryOptions={categoryOptions} />
        </Form>
      </Modal>

      <Modal
        title={categoryModal === "create" ? "Новая категория" : "Категория"}
        open={Boolean(categoryModal)}
        onCancel={() => setCategoryModal(null)}
        onOk={() => categoryForm.submit()}
        confirmLoading={createCategory.isPending || updateCategory.isPending}
        destroyOnHidden
        okText={categoryModal === "create" ? "Создать" : "Сохранить"}
        cancelText="Отмена"
      >
        <Form
          form={categoryForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              if (categoryModal === "create") {
                await createCategory.mutateAsync(values);
                notification.success({ message: "Категория создана" });
              } else if (categoryModal) {
                await updateCategory.mutateAsync({ id: categoryModal.id, ...values });
                notification.success({ message: "Категория обновлена" });
              }
              setCategoryModal(null);
              categoryForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(categoryForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить категорию"),
              });
            }
          }}
        >
          <Form.Item name="name" label="Наименование" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="parent_id" label="Родитель">
            <Select
              allowClear
              options={categoryOptions.filter(
                (o) => categoryModal === "create" || o.value !== categoryModal?.id,
              )}
              placeholder="Корень"
            />
          </Form.Item>
          <Form.Item name="is_active" label="Активна" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
