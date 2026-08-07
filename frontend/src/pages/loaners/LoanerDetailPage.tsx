import {
  Alert,
  Button,
  Descriptions,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tag,
  Typography,
  notification,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { documentTypeForLoanerResolution } from "@/api/hooks/useDocuments";
import {
  useLoanerItem,
  useReturnLoanerFromRepair,
  useSendLoanerToRepair,
  useWriteOffLoanerItem,
} from "@/api/hooks/useLoaners";
import type {
  LoanerIssueHistory,
  LoanerItemState,
  LoanerOrigin,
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

export function LoanerDetailPage() {
  const { id } = useParams();
  const itemId = id ? Number.parseInt(id, 10) : undefined;
  const validId = Number.isFinite(itemId) ? itemId : undefined;

  const { role, permissions, hasPermission } = useAuth();
  const canManage = canManageLoanerFund(role, permissions);
  const canViewCost = hasPermission(PERM_VIEW_COST);

  const itemQuery = useLoanerItem(validId);
  const sendToRepair = useSendLoanerToRepair();
  const returnFromRepair = useReturnLoanerFromRepair();
  const writeOff = useWriteOffLoanerItem();

  const [repairOpen, setRepairOpen] = useState(false);
  const [writeOffOpen, setWriteOffOpen] = useState(false);
  const [repairForm] = Form.useForm<{ invested_cost: string }>();
  const [writeOffForm] = Form.useForm<{ reason: string }>();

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
                  <Popconfirm
                    title="Отправить на восстановление?"
                    onConfirm={async () => {
                      try {
                        await sendToRepair.mutateAsync(item.id);
                        notification.success({ message: "Единица на восстановлении" });
                      } catch (error) {
                        notification.error({
                          message: getApiErrorDetail(error, "Не удалось отправить"),
                        });
                      }
                    }}
                  >
                    <Button loading={sendToRepair.isPending}>На восстановление</Button>
                  </Popconfirm>
                ) : null}
                {state === "repairing" ? (
                  <Button
                    type="primary"
                    onClick={() => {
                      repairForm.setFieldsValue({ invested_cost: "0.00" });
                      setRepairOpen(true);
                    }}
                  >
                    Вернуть из восстановления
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
        title="Возврат из восстановления"
        open={repairOpen}
        onCancel={() => {
          setRepairOpen(false);
          repairForm.resetFields();
        }}
        onOk={() => repairForm.submit()}
        confirmLoading={returnFromRepair.isPending}
        destroyOnClose
        okText="Вернуть в фонд"
        cancelText="Отмена"
      >
        <Form
          form={repairForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await returnFromRepair.mutateAsync({
                id: validId,
                invested_cost: values.invested_cost,
              });
              notification.success({ message: "Единица возвращена в фонд" });
              setRepairOpen(false);
              repairForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(repairForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось вернуть"),
              });
            }
          }}
        >
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message="Сумма добавится к накопленным вложениям invested_cost (BR-27)."
          />
          <Form.Item
            name="invested_cost"
            label="Сумма вложений"
            rules={[{ required: true, message: "Укажите сумму ≥ 0" }]}
          >
            <Input />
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
        destroyOnClose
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
            rules={[{ required: true, message: "Укажите причину" }]}
          >
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
