import { Alert, Button, Form, Input, Modal, Select, Space, Switch, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import { PlusOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useLots } from "@/api/hooks/useLots";
import { formatQuantity } from "@/shared/quantity";
import { useCreateLoanerItem, useLoanerItems } from "@/api/hooks/useLoaners";
import type { LoanerItemList, LoanerItemState, LoanerOrigin, LotCondition } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { applyApiFieldErrors } from "@/shared/form";
import {
  LOANER_ITEM_STATE_LABELS,
  LOANER_ITEM_STATE_OPTIONS,
  LOANER_ORIGIN_LABELS,
  LOANER_ORIGIN_OPTIONS,
  LOT_CONDITION_LABELS,
  LOT_CONDITION_OPTIONS,
} from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { canManageLoanerFund, PERM_VIEW_COST } from "@/shared/permissions";

const FILTER_KEYS = ["state", "overdue", "part"];

type CreateFormValues = {
  part_id: number;
  inventory_no: string;
  serial_number?: string;
  condition: LotCondition;
  exchange_price: string;
  acquired_cost?: string;
  origin: LoanerOrigin;
  origin_order_id?: number;
  source_lot_id?: number;
  source_warehouse_id?: number;
};

function stateColor(state: LoanerItemState): string | undefined {
  switch (state) {
    case "at_client":
      return "processing";
    case "repairing":
      return "warning";
    case "written_off":
      return "default";
    case "sold":
      return "purple";
    default:
      return "success";
  }
}

export function LoanersPage() {
  const { role, permissions, hasPermission } = useAuth();
  const canManage = canManageLoanerFund(role, permissions);
  const canViewCost = hasPermission(PERM_VIEW_COST);

  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useLoanerItems(apiParams);
  const createItem = useCreateLoanerItem();

  const [createOpen, setCreateOpen] = useState(false);
  const [createForm] = Form.useForm<CreateFormValues>();
  const origin = Form.useWatch("origin", createForm) as LoanerOrigin | undefined;

  const part = Form.useWatch("part_id", createForm);
  const [lotSearch, setLotSearch] = useState("");
  const lots = useLots(
    { part, owner: "service", available_only: true, search: lotSearch || undefined, page_size: 50 },
    createOpen && origin === "own_stock" && !!part,
  );

  const columns: ColumnsType<LoanerItemList> = [
    {
      title: "Инв. №",
      dataIndex: "inventory_no",
      key: "inventory_no",
      sorter: true,
      render: (v: string, row) => <Link to={`/loaners/${row.id}`}>{v}</Link>,
    },
    {
      title: "Штрихкод",
      dataIndex: "barcode",
      key: "barcode",
      render: (v: string) => v || "—",
    },
    {
      title: "Номенклатура",
      key: "part",
      render: (_: unknown, row) => `${row.part_article} ${row.part_name}`.trim(),
    },
    {
      title: "Состояние",
      dataIndex: "condition",
      key: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Статус",
      dataIndex: "state",
      key: "state",
      sorter: true,
      render: (v: LoanerItemState) => (
        <Tag color={stateColor(v)}>{LOANER_ITEM_STATE_LABELS[v] ?? v}</Tag>
      ),
    },
    {
      title: "Цена обмена",
      dataIndex: "exchange_price",
      key: "exchange_price",
      render: (v: string) => formatMoney(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Себест.",
            dataIndex: "acquired_cost",
            key: "acquired_cost",
            render: (v: string | null | undefined) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<LoanerItemList>[number],
          {
            title: "Вложения",
            dataIndex: "invested_cost",
            key: "invested_cost",
            render: (v: string | null | undefined) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<LoanerItemList>[number],
        ]
      : []),
    {
      title: "Держатель",
      key: "holder",
      render: (_: unknown, row) => {
        if (!row.current_holder) {
          return "—";
        }
        const h = row.current_holder;
        return (
          <Space direction="vertical" size={0}>
            <Link to={`/orders/${h.order_id}`}>{h.order_number}</Link>
            <Typography.Text type="secondary">{h.client_name}</Typography.Text>
          </Space>
        );
      },
    },
    {
      title: "Срок",
      key: "due",
      sorter: true,
      render: (_: unknown, row) => {
        const due = row.current_holder?.due_date;
        if (!due) {
          return "—";
        }
        return dayjs(due).format("DD.MM.YYYY");
      },
    },
    {
      title: "Просрочка",
      dataIndex: "overdue",
      key: "overdue",
      render: (v: boolean) => (v ? <Tag color="error">Просрочена</Tag> : null),
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Подменный фонд
        </Typography.Title>
        <Space wrap>
          <Link to="/reports/loaners-on-hand">На руках</Link>
          {canManage ? (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                createForm.setFieldsValue({
                  condition: "used",
                  origin: "purchase",
                  exchange_price: "0.00",
                  acquired_cost: "0.00",
                });
                setCreateOpen(true);
              }}
            >
              Поставить в фонд
            </Button>
          ) : null}
        </Space>
      </Space>

      <DataTable<LoanerItemList>
        columns={columns}
        dataSource={listQuery.data?.results}
        rowKey="id"
        loading={listQuery.isFetching}
        error={listQuery.error}
        total={listQuery.data?.count ?? 0}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Фонд пуст"
        emptyDescription="Поставьте первую единицу или измените фильтры"
        rowClassName={(row) => (row.overdue ? "loaner-row-overdue" : "")}
        toolbar={
          <Space wrap>
            <Input.Search
              allowClear
              placeholder="Инв. №, штрихкод, артикул…"
              style={{ width: 280 }}
              defaultValue={params.search}
              onSearch={setSearch}
            />
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 200 }}
              options={LOANER_ITEM_STATE_OPTIONS}
              value={params.filters.state || undefined}
              onChange={(v) => setFilter("state", v ?? null)}
            />
            <Space>
              <Typography.Text type="secondary">Только просроченные</Typography.Text>
              <Switch
                checked={params.filters.overdue === "true"}
                onChange={(checked) => setFilter("overdue", checked ? "true" : null)}
              />
            </Space>
            <EntitySelect
              entity="part"
              placeholder="Номенклатура"
              value={params.filters.part ? Number(params.filters.part) : null}
              onChange={(v) => setFilter("part", v != null ? String(v) : null)}
            />
          </Space>
        }
      />

      <Modal
        title="Постановка в подменный фонд"
        open={createOpen}
        onCancel={() => {
          setCreateOpen(false);
          createForm.resetFields();
        }}
        onOk={() => createForm.submit()}
        confirmLoading={createItem.isPending}
        destroyOnHidden
        okText="Поставить"
        cancelText="Отмена"
        width={560}
      >
        <Form<CreateFormValues>
          form={createForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              const created = await createItem.mutateAsync({
                part_id: values.part_id,
                inventory_no: values.inventory_no,
                serial_number: values.serial_number ?? "",
                condition: values.condition,
                exchange_price: values.exchange_price.trim().replace(",", "."),
                acquired_cost:
                  values.origin === "own_stock"
                    ? undefined
                    : values.acquired_cost?.trim().replace(",", ".") || undefined,
                origin: values.origin,
                origin_order_id: values.origin_order_id || undefined,
                source_lot_id: values.origin === "own_stock" ? values.source_lot_id : undefined,
                source_warehouse_id: values.source_warehouse_id || undefined,
              });
              notification.success({ message: `Единица ${created.inventory_no} поставлена` });
              setCreateOpen(false);
              createForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(createForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось поставить единицу"),
              });
            }
          }}
        >
          <Form.Item
            name="part_id"
            label="Номенклатура"
            rules={[{ required: true, message: "Укажите номенклатуру" }]}
          >
            <EntitySelect
              entity="part"
              onChange={() => {
                createForm.setFieldValue("source_lot_id", undefined);
                setLotSearch("");
              }}
            />
          </Form.Item>
          <Form.Item
            name="inventory_no"
            label="Инвентарный номер"
            rules={[{ required: true, message: "Укажите инвентарный номер" }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="serial_number" label="Серийный номер">
            <Input />
          </Form.Item>
          <Form.Item name="condition" label="Состояние" rules={[{ required: true }]}>
            <Select options={LOT_CONDITION_OPTIONS} />
          </Form.Item>
          <Form.Item
            name="origin"
            label="Источник"
            rules={[{ required: true, message: "Укажите источник" }]}
          >
            <Select
              options={LOANER_ORIGIN_OPTIONS}
              onChange={() => {
                createForm.setFieldsValue({ source_lot_id: undefined, acquired_cost: "0.00" });
              }}
            />
          </Form.Item>
          {origin === "own_stock" ? (
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 16 }}
              message="Из собственных остатков: укажите партию — себестоимость возьмётся с неё, остаток спишется."
            />
          ) : null}
          {origin === "own_stock" ? (
            <Form.Item
              name="source_lot_id"
              label="Партия-источник"
              rules={[{ required: true, message: "Укажите партию" }]}
            >
              <Select
                disabled={!part}
                showSearch
                filterOption={false}
                loading={lots.isFetching}
                onSearch={setLotSearch}
                placeholder={part ? "Штрихкод партии" : "Сначала выберите деталь"}
                options={lots.data?.results
                  .filter((lot) => lot.source !== "client" && lot.part === part)
                  .map((lot) => ({
                    value: lot.id,
                    label: `${lot.barcode || "#" + lot.id} · ${lot.part_article} · остаток ${formatQuantity(lot.balance)}`,
                  }))}
              />
            </Form.Item>
          ) : (
            <Form.Item
              name="acquired_cost"
              label="Стоимость поступления"
              rules={[{ required: true, message: "Укажите стоимость" }]}
            >
              <Input inputMode="decimal" />
            </Form.Item>
          )}
          <Form.Item
            name="exchange_price"
            label="Цена при обмене"
            rules={[{ required: true, message: "Укажите цену обмена" }]}
          >
            <Input inputMode="decimal" />
          </Form.Item>
          <Form.Item name="origin_order_id" label="Заказ-источник (необязательно)">
            <Input type="number" placeholder="ID заказа" />
          </Form.Item>
          {origin ? (
            <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
              Источник: {LOANER_ORIGIN_LABELS[origin]}
            </Typography.Paragraph>
          ) : null}
        </Form>
      </Modal>
    </Space>
  );
}
