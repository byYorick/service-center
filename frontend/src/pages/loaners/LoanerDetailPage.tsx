import { Table } from "@/components/AdaptiveTable";
import { routeId } from "@/shared/routeId";
import {
  Alert,
  Button,
  Descriptions,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { documentTypeForLoanerResolution } from "@/api/hooks/useDocuments";
import {
  useAddLoanerRepairPart,
  useAddLoanerRepairWork,
  useCreateLoanerRepair,
  useDeleteLoanerRepair,
  useDeleteLoanerRepairPart,
  useDeleteLoanerRepairWork,
  useLoanerItem,
  useLoanerRepair,
  useLoanerRepairs,
  usePostLoanerRepair,
  useWriteOffLoanerItem,
} from "@/api/hooks/useLoaners";
import { useLots } from "@/api/hooks/useLots";
import { useWorkTypes } from "@/api/hooks/useWorkTypes";
import type {
  LoanerIssueHistory,
  LoanerItemState,
  LoanerOrigin,
  LoanerRepairPart,
  LoanerRepairWork,
  LoanerResolution,
  LotCondition,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { applyApiFieldErrors } from "@/shared/form";
import {
  LOANER_ITEM_STATE_LABELS,
  LOANER_ORIGIN_LABELS,
  LOANER_RESOLUTION_LABELS,
  LOT_CONDITION_LABELS,
} from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { canManageLoanerFund, PERM_VIEW_COST } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

export function LoanerDetailPage() {
  const { id } = useParams();
  const validId = routeId(id);

  const { role, permissions, hasPermission } = useAuth();
  const canManage = canManageLoanerFund(role, permissions);
  const canViewCost = hasPermission(PERM_VIEW_COST);

  const itemQuery = useLoanerItem(validId);
  const draftsQuery = useLoanerRepairs(
    { item: validId, status: "draft", page_size: 5 },
    Boolean(validId),
  );
  const openDraftId = draftsQuery.data?.results[0]?.id;
  const repairQuery = useLoanerRepair(openDraftId);
  const repair = repairQuery.data;

  const createRepair = useCreateLoanerRepair();
  const deleteRepair = useDeleteLoanerRepair();
  const postRepair = usePostLoanerRepair();
  const voidRepair = usePostLoanerRepair("void");
  const [historyPage, setHistoryPage] = useState(1);
  const history = useLoanerRepairs(
    { item: validId, page: historyPage, page_size: 10 },
    Boolean(validId) && canManage,
  );
  const addPart = useAddLoanerRepairPart(openDraftId ?? 0);
  const deletePart = useDeleteLoanerRepairPart(openDraftId ?? 0);
  const addWork = useAddLoanerRepairWork(openDraftId ?? 0);
  const deleteWork = useDeleteLoanerRepairWork(openDraftId ?? 0);
  const writeOff = useWriteOffLoanerItem();

  const lotsQuery = useLots({ page_size: 100, ordering: "-id" }, Boolean(openDraftId));
  const workTypesQuery = useWorkTypes({ is_active: true, page_size: 200 });

  const [writeOffOpen, setWriteOffOpen] = useState(false);
  const [partOpen, setPartOpen] = useState(false);
  const [workOpen, setWorkOpen] = useState(false);
  const [writeOffForm] = Form.useForm<{ reason: string }>();
  const [partForm] = Form.useForm<{ lot: number; quantity: string }>();
  const [workForm] = Form.useForm<{ work_type: number; quantity: string; price?: string }>();

  const lotOptions = useMemo(
    () =>
      (lotsQuery.data?.results ?? [])
        .filter((lot) => lot.source !== "client")
        .map((lot) => ({
          value: lot.id,
          label: `${lot.part_article} · партия #${lot.id}${
            canViewCost && lot.unit_cost != null ? ` · ${formatMoney(lot.unit_cost)}` : ""
          }`,
        })),
    [lotsQuery.data?.results, canViewCost],
  );

  const workTypeOptions = useMemo(
    () =>
      (workTypesQuery.data?.results ?? []).map((wt) => ({
        value: wt.id,
        label: `${wt.name} (${formatMoney(wt.price)})`,
      })),
    [workTypesQuery.data?.results],
  );

  if (!validId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор единицы" />;
  }

  if (itemQuery.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(itemQuery.error, "Не удалось загрузить единицу")}
      />
    );
  }

  const item = itemQuery.data;
  const state = item?.state as LoanerItemState | undefined;

  const historyColumns: ColumnsType<LoanerIssueHistory> = [
    {
      title: "Заказ",
      dataIndex: "order_number",
      key: "order_number",
      render: (v: string, row) => <Link to={`/orders/${row.order_id}`}>{v}</Link>,
    },
    {
      title: "Выдана",
      dataIndex: "issued_at",
      key: "issued_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Срок",
      dataIndex: "due_date",
      key: "due_date",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    {
      title: "Залог",
      dataIndex: "deposit_amount",
      key: "deposit_amount",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Исход",
      dataIndex: "resolution",
      key: "resolution",
      render: (v: LoanerResolution) => LOANER_RESOLUTION_LABELS[v] ?? v,
    },
    {
      title: "Разрешена",
      dataIndex: "resolved_at",
      key: "resolved_at",
      render: (v: string | null) => (v ? dayjs(v).format("DD.MM.YYYY HH:mm") : "—"),
    },
    {
      title: "Сост. возврата",
      dataIndex: "condition_on_return",
      key: "condition_on_return",
      render: (v: string) => (v ? (LOT_CONDITION_LABELS[v as LotCondition] ?? v) : "—"),
    },
    {
      title: "Комментарий",
      dataIndex: "comment",
      key: "comment",
      ellipsis: true,
    },
    {
      title: "",
      key: "pdf",
      width: 80,
      render: (_: unknown, row) => {
        const docType = documentTypeForLoanerResolution(row.resolution);
        if (!docType) {
          return null;
        }
        return (
          <PrintDocumentButton
            documentType={docType}
            objectId={row.id}
            size="small"
            type="link"
            label="PDF"
          />
        );
      },
    },
  ];

  const partColumns: ColumnsType<LoanerRepairPart> = [
    { title: "Артикул", dataIndex: "part_article", key: "part_article" },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Себестоимость",
      dataIndex: "unit_cost",
      key: "unit_cost",
      render: (v: string | null) => (canViewCost && v != null ? formatMoney(v) : "—"),
    },
    {
      title: "",
      key: "actions",
      width: 90,
      render: (_: unknown, row) =>
        canManage && repair?.status === "draft" ? (
          <Popconfirm
            title="Удалить позицию?"
            onConfirm={async () => {
              try {
                await deletePart.mutateAsync(row.id);
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось удалить"),
                });
              }
            }}
          >
            <Button type="link" danger size="small">
              Удалить
            </Button>
          </Popconfirm>
        ) : null,
    },
  ];

  const workColumns: ColumnsType<LoanerRepairWork> = [
    { title: "Работа", dataIndex: "work_type_name", key: "work_type_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Вложение",
      dataIndex: "price",
      key: "price",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "",
      key: "actions",
      width: 90,
      render: (_: unknown, row) =>
        canManage && repair?.status === "draft" ? (
          <Popconfirm
            title="Удалить работу?"
            onConfirm={async () => {
              try {
                await deleteWork.mutateAsync(row.id);
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось удалить"),
                });
              }
            }}
          >
            <Button type="link" danger size="small">
              Удалить
            </Button>
          </Popconfirm>
        ) : null,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Space direction="vertical" size={4}>
          <Link to="/loaners">← К фонду</Link>
          <Space align="center" wrap>
            <Typography.Title level={3} style={{ margin: 0 }}>
              {item?.inventory_no ?? (itemQuery.isLoading ? "…" : `#${validId}`)}
            </Typography.Title>
            {state ? <Tag>{LOANER_ITEM_STATE_LABELS[state]}</Tag> : null}
            {item?.overdue ? <Tag color="error">Просрочена</Tag> : null}
          </Space>
          <Typography.Text type="secondary">Штрихкод: {item?.barcode || "—"}</Typography.Text>
        </Space>
        {item ? (
          <Space wrap>
            <PrintLabelButton template="loaner_item" objectId={item.id} />
            {canManage ? (
              <>
                {state === "in_fund" ? (
                  <Button
                    type="primary"
                    loading={createRepair.isPending}
                    onClick={async () => {
                      try {
                        await createRepair.mutateAsync({ item: item.id });
                        notification.success({ message: "Черновик ремонта создан" });
                      } catch (error) {
                        notification.error({
                          message: getApiErrorDetail(error, "Не удалось создать ремонт"),
                        });
                      }
                    }}
                  >
                    Создать ремонт
                  </Button>
                ) : null}
                {state === "in_fund" || state === "repairing" ? (
                  <Button danger onClick={() => setWriteOffOpen(true)}>
                    Списать
                  </Button>
                ) : null}
              </>
            ) : null}
          </Space>
        ) : null}
      </Space>

      <Descriptions bordered size="small" column={{ xs: 1, sm: 2 }}>
        <Descriptions.Item label="Номенклатура">
          {item ? `${item.part_article} ${item.part_name}`.trim() : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Серийный номер">{item?.serial_number || "—"}</Descriptions.Item>
        <Descriptions.Item label="Состояние">
          {item ? (LOT_CONDITION_LABELS[item.condition] ?? item.condition) : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Источник">
          {item ? (LOANER_ORIGIN_LABELS[item.origin as LoanerOrigin] ?? item.origin) : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Цена обмена">
          {item ? formatMoney(item.exchange_price) : "—"}
        </Descriptions.Item>
        {canViewCost ? (
          <Descriptions.Item label="Стоимость поступления">
            {item?.acquired_cost != null ? formatMoney(item.acquired_cost) : "—"}
          </Descriptions.Item>
        ) : null}
        {canViewCost ? (
          <Descriptions.Item label="Вложения (BR-27)">
            {item?.invested_cost != null ? formatMoney(item.invested_cost) : "—"}
          </Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Заказ-источник">
          {item?.origin_order_id != null ? (
            <Link to={`/orders/${item.origin_order_id}`}>#{item.origin_order_id}</Link>
          ) : (
            "—"
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Держатель" span={2}>
          {item?.current_holder ? (
            <Space direction="vertical" size={0}>
              <span>
                Заказ{" "}
                <Link to={`/orders/${item.current_holder.order_id}`}>
                  {item.current_holder.order_number}
                </Link>
                {" · "}
                <Link to={`/clients/${item.current_holder.client_id}`}>
                  {item.current_holder.client_name}
                </Link>
              </span>
              <Typography.Text type={item.overdue ? "danger" : "secondary"}>
                Срок: {dayjs(item.current_holder.due_date).format("DD.MM.YYYY")}
                {item.overdue ? " · просрочена" : ""}
              </Typography.Text>
            </Space>
          ) : (
            "—"
          )}
        </Descriptions.Item>
      </Descriptions>

      {canManage && (
        <>
          <Typography.Title level={4}>История ремонтов</Typography.Title>
          {history.error && <Alert type="error" message={getApiErrorDetail(history.error)} />}
          <Table
            size="small"
            rowKey="id"
            dataSource={history.data?.results}
            loading={history.isFetching}
            locale={{ emptyText: "Ремонтов пока нет" }}
            pagination={{
              current: historyPage,
              total: history.data?.count,
              pageSize: 10,
              hideOnSinglePage: true,
              showSizeChanger: false,
              onChange: setHistoryPage,
            }}
            columns={[
              {
                title: "Ремонт",
                render: (_, row) =>
                  `№${row.id} · ${dayjs(row.created_at).format("DD.MM.YYYY HH:mm")}`,
              },
              {
                title: "Статус",
                render: (_, row) =>
                  ({ draft: "Черновик", posted: "Проведён", voided: "Отменён" })[row.status],
              },
              {
                title: "Вложения",
                render: (_, row) =>
                  canViewCost && row.cost_total != null ? formatMoney(row.cost_total) : "—",
              },
              {
                title: "",
                render: (_, row) =>
                  row.status === "posted" &&
                  state === "in_fund" && (
                    <Popconfirm
                      title={`Отменить проведение ремонта №${row.id}?`}
                      description="Детали вернутся на склад, вложения уменьшатся на сумму ремонта."
                      okText="Отменить проведение"
                      cancelText="Назад"
                      onConfirm={async () => {
                        try {
                          await voidRepair.mutateAsync(row.id);
                          notification.success({ message: "Проведение ремонта отменено" });
                        } catch (error) {
                          notification.error({
                            message: getApiErrorDetail(error, "Не удалось отменить проведение"),
                          });
                        }
                      }}
                    >
                      <Button danger type="link" disabled={voidRepair.isPending}>
                        Отменить проведение
                      </Button>
                    </Popconfirm>
                  ),
              },
            ]}
          />
        </>
      )}
      {state === "repairing" || openDraftId ? (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
            <Typography.Title level={5} style={{ margin: 0 }}>
              Ремонт подмены
              {openDraftId ? ` #${openDraftId}` : ""}
            </Typography.Title>
            {canManage && repair?.status === "draft" ? (
              <Space wrap>
                <Button onClick={() => setPartOpen(true)}>Добавить запчасть</Button>
                <Button onClick={() => setWorkOpen(true)}>Добавить работу</Button>
                <Popconfirm
                  title="Провести ремонт? Партии будут списаны, вложения накоплены."
                  onConfirm={async () => {
                    try {
                      await postRepair.mutateAsync(repair.id);
                      notification.success({ message: "Ремонт проведён" });
                    } catch (error) {
                      notification.error({
                        message: getApiErrorDetail(error, "Не удалось провести"),
                      });
                    }
                  }}
                >
                  <Button type="primary" loading={postRepair.isPending}>
                    Провести
                  </Button>
                </Popconfirm>
                <Popconfirm
                  title="Удалить черновик? Единица вернётся в фонд."
                  onConfirm={async () => {
                    try {
                      await deleteRepair.mutateAsync(repair.id);
                      notification.success({ message: "Черновик удалён" });
                    } catch (error) {
                      notification.error({
                        message: getApiErrorDetail(error, "Не удалось удалить"),
                      });
                    }
                  }}
                >
                  <Button danger loading={deleteRepair.isPending}>
                    Удалить черновик
                  </Button>
                </Popconfirm>
              </Space>
            ) : null}
          </Space>

          {!openDraftId && state === "repairing" ? (
            <Alert
              type="info"
              showIcon
              message="Единица на восстановлении, но открытого черновика нет."
            />
          ) : null}

          {repair ? (
            <>
              {canViewCost ? (
                <Typography.Text type="secondary">
                  Запчасти: {formatMoney(repair.parts_cost ?? "0")} · Работы:{" "}
                  {formatMoney(repair.works_cost ?? "0")} · Итого:{" "}
                  {formatMoney(repair.cost_total ?? "0")}
                </Typography.Text>
              ) : null}
              <Table<LoanerRepairPart>
                size="small"
                rowKey="id"
                loading={repairQuery.isFetching}
                columns={partColumns}
                dataSource={repair.parts}
                pagination={false}
                locale={{ emptyText: "Запчастей нет" }}
              />
              <Table<LoanerRepairWork>
                size="small"
                rowKey="id"
                loading={repairQuery.isFetching}
                columns={workColumns}
                dataSource={repair.works}
                pagination={false}
                locale={{ emptyText: "Работ нет" }}
              />
            </>
          ) : null}
        </Space>
      ) : null}

      <Typography.Title level={5} style={{ margin: 0 }}>
        История выдач
      </Typography.Title>
      <Table<LoanerIssueHistory>
        size="small"
        rowKey="id"
        loading={itemQuery.isFetching}
        columns={historyColumns}
        dataSource={item?.issues}
        pagination={false}
        locale={{ emptyText: "Выдач ещё не было" }}
      />

      <Modal
        title="Добавить запчасть"
        open={partOpen}
        onCancel={() => {
          setPartOpen(false);
          partForm.resetFields();
        }}
        onOk={() => partForm.submit()}
        confirmLoading={addPart.isPending}
        destroyOnHidden
        okText="Добавить"
        cancelText="Отмена"
      >
        <Form
          form={partForm}
          layout="vertical"
          initialValues={{ quantity: "1" }}
          onFinish={async (values) => {
            try {
              await addPart.mutateAsync({
                lot: values.lot,
                quantity: values.quantity.trim().replace(",", "."),
              });
              notification.success({ message: "Позиция добавлена" });
              setPartOpen(false);
              partForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(partForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось добавить"),
              });
            }
          }}
        >
          <Form.Item
            name="lot"
            label="Партия"
            rules={[{ required: true, message: "Выберите партию" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              options={lotOptions}
              loading={lotsQuery.isFetching}
              placeholder="Партия собственности сервиса"
            />
          </Form.Item>
          <Form.Item
            name="quantity"
            label="Количество"
            rules={[{ required: true, message: "Укажите количество" }]}
          >
            <Input />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Добавить работу"
        open={workOpen}
        onCancel={() => {
          setWorkOpen(false);
          workForm.resetFields();
        }}
        onOk={() => workForm.submit()}
        confirmLoading={addWork.isPending}
        destroyOnHidden
        okText="Добавить"
        cancelText="Отмена"
      >
        <Form
          form={workForm}
          layout="vertical"
          initialValues={{ quantity: "1" }}
          onFinish={async (values) => {
            try {
              await addWork.mutateAsync({
                work_type: values.work_type,
                quantity: values.quantity.trim().replace(",", "."),
                price: values.price?.trim().replace(",", ".") || undefined,
              });
              notification.success({ message: "Работа добавлена" });
              setWorkOpen(false);
              workForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(workForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось добавить"),
              });
            }
          }}
        >
          <Form.Item
            name="work_type"
            label="Вид работ"
            rules={[{ required: true, message: "Выберите работу" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              options={workTypeOptions}
              loading={workTypesQuery.isFetching}
            />
          </Form.Item>
          <Form.Item name="quantity" label="Количество" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="price" label="Стоимость вложения (пусто = цена вида работ)">
            <Input inputMode="decimal" placeholder="По прайсу" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Списание единицы фонда"
        open={writeOffOpen}
        onCancel={() => {
          setWriteOffOpen(false);
          writeOffForm.resetFields();
        }}
        onOk={() => writeOffForm.submit()}
        confirmLoading={writeOff.isPending}
        destroyOnHidden
        okText="Списать"
        okButtonProps={{ danger: true }}
        cancelText="Отмена"
      >
        <Form
          form={writeOffForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await writeOff.mutateAsync({ id: validId, reason: values.reason });
              notification.success({ message: "Единица списана" });
              setWriteOffOpen(false);
              writeOffForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(writeOffForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось списать"),
              });
            }
          }}
        >
          <Form.Item
            name="reason"
            label="Причина"
            rules={[{ required: true, whitespace: true, message: "Укажите причину" }]}
          >
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
