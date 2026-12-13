import {
  Alert,
  Button,
  Card,
  Descriptions,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import Decimal from "decimal.js";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  documentTypeForLoanerResolution,
  offerDocumentPrint,
  useOpenDocument,
} from "@/api/hooks/useDocuments";
import {
  useExchangeLoanerIssue,
  useIssueOrderLoaner,
  useLoanerItem,
  useLoanerItems,
  useLostLoanerIssue,
  useOrderLoaners,
  useReturnLoanerIssue,
} from "@/api/hooks/useLoaners";
import type {
  DepositAction,
  LoanerItemList,
  LotCondition,
  OrderLoanerIssue,
  PaymentMethod,
  RepairOrder,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { applyApiFieldErrors } from "@/shared/form";
import {
  DEPOSIT_ACTION_OPTIONS,
  LOANER_RESOLUTION_LABELS,
  LOT_CONDITION_OPTIONS,
  PAYMENT_METHOD_OPTIONS,
} from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { canIssueLoaner } from "@/shared/permissions";

type IssueFormValues = {
  item_id: number;
  deposit_amount: string;
  due_date: string;
  method: PaymentMethod;
};

type ReturnFormValues = {
  condition_on_return: LotCondition;
  deposit_action: DepositAction;
  needs_repair: boolean;
  comment?: string;
};

type LostFormValues = {
  comment: string;
};

type Props = {
  order: RepairOrder;
};

function moneyOrZero(value: string | null | undefined): Decimal {
  try {
    return new Decimal(value || "0");
  } catch {
    return new Decimal("0");
  }
}

function ExchangePreview({
  order,
  issue,
  exchangePrice,
}: {
  order: RepairOrder;
  issue: OrderLoanerIssue;
  exchangePrice: string;
}) {
  const price = moneyOrZero(exchangePrice);
  const deposit = moneyOrZero(issue.deposit_amount);
  // Предварительная подсказка до POST — итоги после подтверждения с сервера (CS-28).
  const previewTotal = moneyOrZero(order.total).plus(price);
  const alreadyApplied = moneyOrZero(order.deposit_applied);
  const debtBeforeDeposit = previewTotal.minus(moneyOrZero(order.paid)).minus(alreadyApplied);
  const applied = Decimal.min(deposit, price, Decimal.max(debtBeforeDeposit, 0));
  const refunded = deposit.minus(applied);
  const previewDepositApplied = alreadyApplied.plus(applied);
  const previewDebt = debtBeforeDeposit.minus(applied);

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Alert
        type="warning"
        showIcon
        message="Обмен необратим (BR-25)"
        description="После подтверждения исход изменить нельзя. Проверьте последствия ниже."
      />
      <Descriptions column={1} size="small" bordered>
        <Descriptions.Item label="Цена обмена">{formatMoney(price.toFixed(2))}</Descriptions.Item>
        <Descriptions.Item label="Зачёт залога">
          {formatMoney(applied.toFixed(2))}
        </Descriptions.Item>
        <Descriptions.Item label="Возврат залога">
          {formatMoney(refunded.toFixed(2))}
        </Descriptions.Item>
        <Descriptions.Item label="Доплата по позиции обмена">
          {formatMoney(price.minus(applied).toFixed(2))}
        </Descriptions.Item>
        <Descriptions.Item label="Итого заказа (сейчас)">
          {formatMoney(order.total)}
        </Descriptions.Item>
        <Descriptions.Item label="Итого после обмена ≈">
          {formatMoney(previewTotal.toFixed(2))}
        </Descriptions.Item>
        <Descriptions.Item label="Зачтено залогом после ≈">
          {formatMoney(previewDepositApplied.toFixed(2))}
        </Descriptions.Item>
        <Descriptions.Item label="Долг после ≈">
          <Typography.Text type={previewDebt.greaterThan(0) ? "danger" : undefined}>
            {formatMoney(previewDebt.toFixed(2))}
          </Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Typography.Paragraph style={{ marginBottom: 0 }}>Что произойдёт:</Typography.Paragraph>
      <ul style={{ margin: 0, paddingLeft: 20 }}>
        <li>В заказ добавится строка на цену обмена</li>
        <li>Подменная единица перейдёт в статус «Продана / обменена»</li>
        <li>
          Неисправная деталь клиента приходуется в обменный фонд (себестоимость 0, состояние Б/У)
        </li>
        <li>Тип закрытия заказа станет «Обмен»</li>
      </ul>
    </Space>
  );
}

export function OrderLoanersPanel({ order }: Props) {
  const { role, permissions } = useAuth();
  const canIssue = canIssueLoaner(role, permissions);

  const loanersQuery = useOrderLoaners(order.id);
  const issueLoaner = useIssueOrderLoaner(order.id);
  const returnIssue = useReturnLoanerIssue(order.id);
  const exchangeIssue = useExchangeLoanerIssue(order.id);
  const lostIssue = useLostLoanerIssue(order.id);
  const openDocument = useOpenDocument();

  const [issueOpen, setIssueOpen] = useState(false);
  const [returnIssueRow, setReturnIssueRow] = useState<OrderLoanerIssue | null>(null);
  const [exchangeIssueRow, setExchangeIssueRow] = useState<OrderLoanerIssue | null>(null);
  const fundItemsQuery = useLoanerItems(
    {
      state: "in_fund",
      page_size: 100,
      ordering: "inventory_no",
    },
    issueOpen || Boolean(exchangeIssueRow),
  );
  const [lostIssueRow, setLostIssueRow] = useState<OrderLoanerIssue | null>(null);
  const [itemSearch, setItemSearch] = useState("");

  const [issueForm] = Form.useForm<IssueFormValues>();
  const [returnForm] = Form.useForm<ReturnFormValues>();
  const [lostForm] = Form.useForm<LostFormValues>();
  const [exchangeComment, setExchangeComment] = useState("");

  const selectedExchangeItemId = exchangeIssueRow?.item_id;
  const exchangeItemQuery = useLoanerItem(selectedExchangeItemId);

  const readonly = Boolean(order.is_readonly);
  const issues = loanersQuery.data ?? [];
  const pending = issues.filter((row) => row.resolution === "pending");

  const fundOptions = useMemo(() => {
    const rows = fundItemsQuery.data?.results ?? [];
    const q = itemSearch.trim().toLowerCase();
    return rows
      .filter((row) => {
        if (!q) {
          return true;
        }
        return (
          row.inventory_no.toLowerCase().includes(q) ||
          row.barcode.toLowerCase().includes(q) ||
          row.part_article.toLowerCase().includes(q) ||
          row.part_name.toLowerCase().includes(q)
        );
      })
      .map((row: LoanerItemList) => ({
        value: row.id,
        label: `${row.inventory_no} · ${row.part_article} ${row.part_name} · обмен ${formatMoney(row.exchange_price)}`,
      }));
  }, [fundItemsQuery.data?.results, itemSearch]);

  const columns: ColumnsType<OrderLoanerIssue> = [
    {
      title: "Инв. №",
      dataIndex: "inventory_no",
      key: "inventory_no",
      render: (v: string, row) => <Link to={`/loaners/${row.item_id}`}>{v}</Link>,
    },
    {
      title: "Штрихкод",
      dataIndex: "barcode",
      key: "barcode",
      render: (v: string) => v || "—",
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
      render: (v: string, row) => {
        const overdue = row.resolution === "pending" && dayjs(v).isBefore(dayjs(), "day");
        return (
          <Typography.Text type={overdue ? "danger" : undefined}>
            {dayjs(v).format("DD.MM.YYYY")}
            {overdue ? " · просрочена" : ""}
          </Typography.Text>
        );
      },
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
      render: (v: OrderLoanerIssue["resolution"]) => (
        <Tag color={v === "pending" ? "processing" : undefined}>
          {LOANER_RESOLUTION_LABELS[v] ?? v}
        </Tag>
      ),
    },
    {
      title: "",
      key: "actions",
      render: (_: unknown, row) => {
        const docType = documentTypeForLoanerResolution(row.resolution);
        const printBtn = docType ? (
          <PrintDocumentButton
            documentType={docType}
            objectId={row.id}
            size="small"
            type="link"
            label="PDF"
          />
        ) : null;
        if (readonly || row.resolution !== "pending" || !canIssue) {
          return printBtn;
        }
        return (
          <Space size="small" wrap>
            {printBtn}
            <Button
              type="link"
              size="small"
              onClick={() => {
                returnForm.setFieldsValue({
                  condition_on_return: "used",
                  deposit_action: "refund",
                  needs_repair: false,
                  comment: undefined,
                });
                setReturnIssueRow(row);
              }}
            >
              Возврат
            </Button>
            <Button
              type="link"
              size="small"
              onClick={() => {
                setExchangeComment("");
                setExchangeIssueRow(row);
              }}
            >
              Обмен
            </Button>
            <Button
              type="link"
              danger
              size="small"
              onClick={() => {
                lostForm.resetFields();
                setLostIssueRow(row);
              }}
            >
              Утрата
            </Button>
          </Space>
        );
      },
    },
  ];

  return (
    <>
      <Card
        id="order-loaners"
        title="Подмена"
        size="small"
        extra={
          canIssue ? (
            <Button
              type="primary"
              size="small"
              disabled={readonly}
              onClick={() => {
                issueForm.setFieldsValue({
                  deposit_amount: "0.00",
                  due_date: dayjs().add(7, "day").format("YYYY-MM-DD"),
                  method: "cash",
                  item_id: undefined,
                });
                setItemSearch("");
                setIssueOpen(true);
              }}
            >
              Выдать подмену
            </Button>
          ) : null
        }
      >
        {pending.length > 0 ? (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            message={`Открытых выдач: ${pending.length}`}
            description="Заказ нельзя перевести в «Выдан», пока подмена не разрешена (BR-16)."
          />
        ) : null}

        <Table<OrderLoanerIssue>
          scroll={{ x: "max-content" }}
          size="small"
          rowKey="id"
          loading={loanersQuery.isFetching}
          columns={columns}
          dataSource={issues}
          pagination={false}
          locale={{ emptyText: "Подмены по заказу нет" }}
        />
      </Card>

      <Modal
        title="Выдача подмены"
        open={issueOpen}
        onCancel={() => {
          setIssueOpen(false);
          issueForm.resetFields();
        }}
        onOk={() => issueForm.submit()}
        confirmLoading={issueLoaner.isPending}
        destroyOnHidden
        okText="Выдать"
        cancelText="Отмена"
        width={560}
      >
        <Form<IssueFormValues>
          form={issueForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              const issued = await issueLoaner.mutateAsync({
                item_id: values.item_id,
                deposit_amount: values.deposit_amount,
                due_date: values.due_date,
                method: values.method,
              });
              notification.success({ message: "Подмена выдана" });
              setIssueOpen(false);
              issueForm.resetFields();
              offerDocumentPrint((args) => openDocument.mutateAsync(args), {
                type: "loaner_issue_act",
                id: issued.id,
              });
            } catch (error) {
              applyApiFieldErrors(issueForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось выдать подмену"),
              });
            }
          }}
        >
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message="Залог указывается всегда; ноль допустим только явно (BR-22)."
          />
          <Form.Item
            name="item_id"
            label="Единица фонда"
            rules={[{ required: true, message: "Выберите единицу" }]}
          >
            <Select
              showSearch
              filterOption={false}
              placeholder="Инв. № или штрихкод"
              options={fundOptions}
              loading={fundItemsQuery.isFetching}
              onSearch={setItemSearch}
              notFoundContent="Нет единиц в фонде"
            />
          </Form.Item>
          <Form.Item
            name="deposit_amount"
            label="Залог"
            rules={[{ required: true, message: "Укажите залог (можно 0.00)" }]}
          >
            <Input />
          </Form.Item>
          <Form.Item
            name="due_date"
            label="Срок возврата"
            rules={[{ required: true, message: "Укажите срок" }]}
          >
            <Input type="date" />
          </Form.Item>
          <Form.Item name="method" label="Способ приёма залога" rules={[{ required: true }]}>
            <Select options={PAYMENT_METHOD_OPTIONS} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Приём возврата подмены"
        open={Boolean(returnIssueRow)}
        onCancel={() => {
          setReturnIssueRow(null);
          returnForm.resetFields();
        }}
        onOk={() => returnForm.submit()}
        confirmLoading={returnIssue.isPending}
        destroyOnHidden
        okText="Принять возврат"
        cancelText="Отмена"
      >
        {returnIssueRow ? (
          <Form<ReturnFormValues>
            form={returnForm}
            layout="vertical"
            onFinish={async (values) => {
              try {
                await returnIssue.mutateAsync({
                  id: returnIssueRow.id,
                  condition_on_return: values.condition_on_return,
                  deposit_action: values.deposit_action,
                  needs_repair: values.needs_repair,
                  comment: values.comment ?? "",
                });
                notification.success({ message: "Возврат оформлен" });
                const issueId = returnIssueRow.id;
                setReturnIssueRow(null);
                returnForm.resetFields();
                offerDocumentPrint((args) => openDocument.mutateAsync(args), {
                  type: "loaner_return_act",
                  id: issueId,
                });
              } catch (error) {
                applyApiFieldErrors(returnForm, error);
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось оформить возврат"),
                });
              }
            }}
          >
            <Descriptions size="small" column={1} style={{ marginBottom: 12 }}>
              <Descriptions.Item label="Единица">{returnIssueRow.inventory_no}</Descriptions.Item>
              <Descriptions.Item label="Залог">
                {formatMoney(returnIssueRow.deposit_amount)}
              </Descriptions.Item>
            </Descriptions>
            <Form.Item
              name="condition_on_return"
              label="Состояние при возврате"
              rules={[{ required: true }]}
            >
              <Select options={LOT_CONDITION_OPTIONS} />
            </Form.Item>
            <Form.Item
              name="deposit_action"
              label="Залог"
              rules={[{ required: true, message: "Выберите действие с залогом" }]}
            >
              <Select options={DEPOSIT_ACTION_OPTIONS} />
            </Form.Item>
            <Form.Item name="needs_repair" label="Требует восстановления" valuePropName="checked">
              <Switch checkedChildren="Да" unCheckedChildren="Нет" />
            </Form.Item>
            <Form.Item name="comment" label="Комментарий">
              <Input.TextArea rows={2} />
            </Form.Item>
            {!isPositiveMoney(returnIssueRow.deposit_amount) ? (
              <Typography.Text type="secondary">Залог был нулевым.</Typography.Text>
            ) : null}
          </Form>
        ) : null}
      </Modal>

      <Modal
        title="Оформить обмен"
        open={Boolean(exchangeIssueRow)}
        onCancel={() => {
          setExchangeIssueRow(null);
          setExchangeComment("");
        }}
        onOk={async () => {
          if (!exchangeIssueRow) {
            return;
          }
          try {
            await exchangeIssue.mutateAsync({
              id: exchangeIssueRow.id,
              comment: exchangeComment ?? "",
            });
            notification.success({ message: "Обмен оформлен" });
            const issueId = exchangeIssueRow.id;
            setExchangeIssueRow(null);
            setExchangeComment("");
            offerDocumentPrint((args) => openDocument.mutateAsync(args), {
              type: "exchange_act",
              id: issueId,
            });
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось оформить обмен"),
            });
          }
        }}
        confirmLoading={exchangeIssue.isPending}
        destroyOnHidden
        okText="Подтвердить обмен"
        okButtonProps={{ danger: true, disabled: !exchangeItemQuery.data }}
        cancelText="Отмена"
        width={640}
      >
        {exchangeIssueRow ? (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            {exchangeItemQuery.data ? (
              <ExchangePreview
                order={order}
                issue={exchangeIssueRow}
                exchangePrice={exchangeItemQuery.data.exchange_price}
              />
            ) : exchangeItemQuery.isError ? (
              <Alert type="error" showIcon message="Не удалось загрузить цену обмена" />
            ) : (
              <Typography.Text type="secondary">Загрузка цены обмена…</Typography.Text>
            )}
            <Input.TextArea
              rows={2}
              placeholder="Комментарий (необязательно)"
              value={exchangeComment}
              onChange={(e) => setExchangeComment(e.target.value)}
            />
          </Space>
        ) : null}
      </Modal>

      <Modal
        title="Утрата подмены"
        open={Boolean(lostIssueRow)}
        onCancel={() => {
          setLostIssueRow(null);
          lostForm.resetFields();
        }}
        onOk={() => lostForm.submit()}
        confirmLoading={lostIssue.isPending}
        destroyOnHidden
        okText="Зафиксировать утрату"
        okButtonProps={{ danger: true }}
        cancelText="Отмена"
      >
        {lostIssueRow ? (
          <Form<LostFormValues>
            form={lostForm}
            layout="vertical"
            onFinish={async (values) => {
              try {
                await lostIssue.mutateAsync({
                  id: lostIssueRow.id,
                  comment: values.comment,
                });
                notification.success({ message: "Утрата зафиксирована, залог удержан" });
                setLostIssueRow(null);
                lostForm.resetFields();
              } catch (error) {
                applyApiFieldErrors(lostForm, error);
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось зафиксировать утрату"),
                });
              }
            }}
          >
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 16 }}
              message="Залог удерживается, единица списывается (BR-26)."
            />
            <Descriptions size="small" column={1} style={{ marginBottom: 12 }}>
              <Descriptions.Item label="Единица">{lostIssueRow.inventory_no}</Descriptions.Item>
              <Descriptions.Item label="Залог к удержанию">
                {formatMoney(lostIssueRow.deposit_amount)}
              </Descriptions.Item>
            </Descriptions>
            <Form.Item
              name="comment"
              label="Причина"
              rules={[{ required: true, message: "Укажите причину утраты" }]}
            >
              <Input.TextArea rows={3} />
            </Form.Item>
          </Form>
        ) : null}
      </Modal>
    </>
  );
}
