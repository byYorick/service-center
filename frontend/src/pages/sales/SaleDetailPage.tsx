import { routeId } from "@/shared/routeId";
import { DocumentLayout } from "@/components/DocumentLayout";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  Modal,
  Popconfirm,
  Row,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail, isApiConflict } from "@/api/errors";
import { offerDocumentPrint, useOpenDocument } from "@/api/hooks/useDocuments";
import {
  useCreateSale,
  useCreateSaleReturn,
  useDeleteSale,
  useDeleteSaleItem,
  usePostSale,
  useSale,
  useUpdateSale,
  useVoidSale,
} from "@/api/hooks/useSales";
import type { LotCondition, PaymentMethod, SaleItem, SaleStatus } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import {
  LOT_CONDITION_LABELS,
  PAYMENT_KIND_LABELS,
  PAYMENT_METHOD_LABELS,
  SALE_STATUS_LABELS,
} from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import {
  PERM_ADD_SALE,
  PERM_ADD_SALE_RETURN,
  PERM_CHANGE_SALE,
  PERM_DELETE_SALE,
  PERM_VIEW_COST,
  PERM_VOID_DOCUMENT,
} from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { isPositiveQuantity, remainingReturnQty, normalizeDecimal } from "./saleQuantity";
import { SaleItemPicker } from "./SaleItemPicker";
import { SaleTotals } from "./SaleTotals";
import { SaleReturnModal } from "./SaleReturnModal";
type HeaderFormValues = {
  client?: number | null;
  date?: string;
  discount?: string;
  comment?: string;
};

function statusColor(status: SaleStatus): string {
  switch (status) {
    case "posted":
      return "success";
    case "voided":
      return "default";
    default:
      return "processing";
  }
}

function ExistingSalePage({ saleId }: { saleId: number }) {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canChange = hasPermission(PERM_CHANGE_SALE);
  const canDelete = hasPermission(PERM_DELETE_SALE);
  const canVoid = hasPermission(PERM_VOID_DOCUMENT);
  const canReturn = hasPermission(PERM_ADD_SALE_RETURN);

  const saleQuery = useSale(saleId);
  const updateSale = useUpdateSale(saleId);
  const deleteSale = useDeleteSale();
  const deleteItem = useDeleteSaleItem(saleId);
  const postSale = usePostSale();
  const voidSale = useVoidSale();
  const createReturn = useCreateSaleReturn(saleId);
  const openDocument = useOpenDocument();

  const sale = saleQuery.data;
  const isDraft = sale?.status === "draft";
  const isPosted = sale?.status === "posted";

  const [headerForm] = Form.useForm<HeaderFormValues>();
  const [dirty, setDirty] = useState(false);
  const original = useRef<HeaderFormValues>({});
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("cash");
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState("");
  const [returnOpen, setReturnOpen] = useState(false);
  useEffect(() => {
    if (!sale || dirty || !isDraft) return;
    original.current = {
      client: sale.client,
      date: sale.date,
      discount: sale.discount,
      comment: sale.comment,
    };
    headerForm.setFieldsValue(original.current);
  }, [sale, headerForm, dirty, isDraft]);

  const saveHeader = async () => {
    if (!sale) return;
    const values = await headerForm.validateFields().catch(() => null);
    if (!values) return;
    const before = original.current;
    try {
      if (
        sale.client !== before.client ||
        sale.date !== before.date ||
        sale.discount !== before.discount ||
        sale.comment !== before.comment
      ) {
        notification.warning({
          message: "Реквизиты изменил другой сотрудник. Обновите форму и проверьте изменения.",
        });
        return;
      }
      await updateSale.mutateAsync({
        expected_updated_at: sale.updated_at,
        client: values.client ?? null,
        date: values.date || undefined,
        discount: normalizeDecimal(values.discount ?? "") || "0.00",
        comment: values.comment || "",
      });
      setDirty(false);
      notification.success({ message: "Сохранено" });
    } catch (error) {
      if (isApiConflict(error)) await saleQuery.refetch();
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({ message: getApiErrorDetail(error, "Не удалось сохранить") });
      }
    }
  };

  const onPost = async () => {
    if (!sale || dirty) return;
    try {
      await postSale.mutateAsync({
        id: saleId,
        method: paymentMethod,
        expected_updated_at: sale.updated_at,
      });
      notification.success({ message: "Продажа проведена" });
      offerDocumentPrint((args) => openDocument.mutateAsync(args), {
        type: "sale_receipt",
        id: saleId,
      });
    } catch (error) {
      if (isApiConflict(error)) await saleQuery.refetch();
      notification.error({ message: getApiErrorDetail(error, "Не удалось провести продажу") });
    }
  };

  const onVoid = async () => {
    try {
      await voidSale.mutateAsync({
        id: saleId,
        reason: voidReason.trim() || undefined,
      });
      notification.success({ message: "Проведение отменено" });
      setVoidOpen(false);
      setVoidReason("");
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось отменить проведение"),
      });
    }
  };

  const onDelete = async () => {
    try {
      await deleteSale.mutateAsync(saleId);
      notification.success({ message: "Черновик удалён" });
      navigate("/sales", { replace: true });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось удалить"),
      });
    }
  };

  const itemColumns: ColumnsType<SaleItem> = [
    {
      title: "Артикул",
      dataIndex: "part_article",
      key: "part_article",
    },
    {
      title: "Наименование",
      dataIndex: "part_name",
      key: "part_name",
      ellipsis: true,
    },
    {
      title: "Штрихкод",
      dataIndex: "lot_barcode",
      key: "lot_barcode",
      render: (v: string, row) => <Link to={`/stock/lots/${row.lot}`}>{v}</Link>,
    },
    {
      title: "Состояние",
      dataIndex: "condition",
      key: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Цена",
      dataIndex: "price",
      key: "price",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Сумма",
      dataIndex: "line_total",
      key: "line_total",
      render: (v: string) => formatMoney(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Себест.",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<SaleItem>[number],
          {
            title: "Маржа",
            dataIndex: "line_margin",
            key: "line_margin",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<SaleItem>[number],
        ]
      : []),
    ...(isDraft && canChange
      ? [
          {
            title: "",
            key: "remove",
            width: 80,
            render: (_: unknown, row: SaleItem) => (
              <Button
                type="link"
                danger
                size="small"
                loading={deleteItem.isPending}
                onClick={() => {
                  void (async () => {
                    try {
                      await deleteItem.mutateAsync(row.id);
                    } catch (error) {
                      notification.error({
                        message: getApiErrorDetail(error, "Не удалось удалить позицию"),
                      });
                    }
                  })();
                }}
              >
                Удалить
              </Button>
            ),
          } satisfies ColumnsType<SaleItem>[number],
        ]
      : []),
  ];

  if (saleQuery.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(saleQuery.error, "Не удалось загрузить продажу")}
      />
    );
  }

  return (
    <Spin spinning={saleQuery.isLoading}>
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
          <Space wrap>
            <Typography.Title level={3} style={{ margin: 0 }}>
              Продажа {sale?.number ?? `#${saleId}`}
            </Typography.Title>
            {sale ? (
              <Tag color={statusColor(sale.status)}>{SALE_STATUS_LABELS[sale.status]}</Tag>
            ) : null}
          </Space>
          <Link to="/sales">← К списку</Link>
        </Space>

        {sale ? (
          <DocumentLayout
            summary={
              <>
                <SaleTotals
                  sale={sale}
                  canViewCost={canViewCost}
                  paymentMethod={paymentMethod}
                  onPaymentMethodChange={setPaymentMethod}
                  showPayment={Boolean(isDraft && canChange)}
                />
              </>
            }
          >
            {isDraft && canChange ? (
              <Form
                form={headerForm}
                layout="vertical"
                onValuesChange={() => setDirty(true)}
                disabled={updateSale.isPending || postSale.isPending}
              >
                <Row gutter={16}>
                  <Col xs={24} md={12}>
                    <Form.Item name="client" label="Клиент (необязательно)">
                      <EntitySelect entity="client" allowClear />
                    </Form.Item>
                  </Col>
                  <Col xs={24} md={6}>
                    <Form.Item name="date" label="Дата">
                      <Input type="date" />
                    </Form.Item>
                  </Col>
                  <Col xs={24} md={6}>
                    <Form.Item
                      name="discount"
                      label="Скидка"
                      rules={[
                        {
                          pattern: /^\d{1,10}([.,]\d{1,2})?$/,
                          message: "Укажите скидку с точностью до копеек",
                        },
                      ]}
                    >
                      <Input inputMode="decimal" placeholder="0,00" />
                    </Form.Item>
                  </Col>
                  <Col span={24}>
                    <Form.Item name="comment" label="Комментарий">
                      <Input.TextArea rows={2} />
                    </Form.Item>
                  </Col>
                </Row>
              </Form>
            ) : (
              <Descriptions bordered size="small" column={{ xs: 1, md: 2 }}>
                <Descriptions.Item label="Клиент">
                  {sale.client_name || "Розница"}
                </Descriptions.Item>
                <Descriptions.Item label="Дата">
                  {dayjs(sale.date).format("DD.MM.YYYY")}
                </Descriptions.Item>
                <Descriptions.Item label="Скидка">{formatMoney(sale.discount)}</Descriptions.Item>
                <Descriptions.Item label="Сотрудник">{sale.created_by_name}</Descriptions.Item>
                {sale.posted_at ? (
                  <Descriptions.Item label="Проведена">
                    {dayjs(sale.posted_at).format("DD.MM.YYYY HH:mm")}
                  </Descriptions.Item>
                ) : null}
                {sale.voided_at ? (
                  <Descriptions.Item label="Отменена">
                    {dayjs(sale.voided_at).format("DD.MM.YYYY HH:mm")}
                  </Descriptions.Item>
                ) : null}
                <Descriptions.Item label="Комментарий" span={2}>
                  {sale.comment || "—"}
                </Descriptions.Item>
              </Descriptions>
            )}
          </DocumentLayout>
        ) : null}

        <Space wrap>
          {isDraft && canChange ? (
            <Space wrap>
              <Button
                disabled={!dirty}
                loading={updateSale.isPending}
                onClick={() => void saveHeader()}
              >
                Сохранить
              </Button>
              {dirty && (
                <>
                  <Button onClick={() => setDirty(false)}>Сбросить изменения</Button>
                  <Typography.Text type="secondary">
                    Сохраните реквизиты, чтобы проверить итог перед оплатой.
                  </Typography.Text>
                </>
              )}
            </Space>
          ) : null}
          {isDraft && canChange ? (
            <Popconfirm
              key={sale.updated_at + paymentMethod}
              title="Провести продажу?"
              description={`Списать партии и принять ${formatMoney(sale.total)}. Способ оплаты — ${PAYMENT_METHOD_LABELS[paymentMethod]}.`}
              onConfirm={() => void onPost()}
              okText="Провести"
              cancelText="Отмена"
            >
              <Button
                type="primary"
                loading={postSale.isPending || updateSale.isPending}
                disabled={
                  dirty || sale.items.length === 0 || deleteItem.isPending || saleQuery.isFetching
                }
              >
                Провести
              </Button>
            </Popconfirm>
          ) : null}
          {isDraft && canDelete ? (
            <Popconfirm
              title="Удалить черновик?"
              onConfirm={() => void onDelete()}
              okText="Удалить"
              cancelText="Отмена"
              okButtonProps={{ danger: true }}
            >
              <Button danger loading={deleteSale.isPending}>
                Удалить
              </Button>
            </Popconfirm>
          ) : null}
          {isPosted && canVoid && !sale.returns.length ? (
            <Button danger onClick={() => setVoidOpen(true)}>
              Отменить проведение
            </Button>
          ) : null}
          {isPosted &&
          canReturn &&
          sale.items.some((item) => isPositiveQuantity(remainingReturnQty(item, sale.returns))) ? (
            <Button onClick={() => setReturnOpen(true)}>Возврат</Button>
          ) : null}
          {isPosted ? (
            <PrintDocumentButton
              documentType="sale_receipt"
              objectId={saleId}
              label="Товарный чек"
            />
          ) : null}
        </Space>

        {sale && isDraft && canChange ? <SaleItemPicker sale={sale} /> : null}

        <Table
          scroll={{ x: "max-content" }}
          rowKey="id"
          size="middle"
          pagination={false}
          loading={saleQuery.isFetching}
          columns={itemColumns}
          dataSource={sale?.items ?? []}
          locale={{ emptyText: "Нет позиций — отсканируйте штрихкод или добавьте номенклатуру" }}
        />

        {sale && sale.payments.length > 0 ? (
          <Card size="small" title="Оплаты">
            <Table
              scroll={{ x: "max-content" }}
              rowKey="id"
              size="small"
              pagination={false}
              dataSource={sale.payments}
              columns={[
                {
                  title: "Когда",
                  dataIndex: "created_at",
                  render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
                },
                {
                  title: "Вид",
                  dataIndex: "kind",
                  render: (v: keyof typeof PAYMENT_KIND_LABELS) => PAYMENT_KIND_LABELS[v] ?? v,
                },
                {
                  title: "Способ",
                  dataIndex: "method",
                  render: (v: PaymentMethod) => PAYMENT_METHOD_LABELS[v] ?? v,
                },
                {
                  title: "Сумма",
                  dataIndex: "amount",
                  render: (v: string) => formatMoney(v),
                },
                { title: "Касса", dataIndex: "cash_transaction_id" },
              ]}
            />
          </Card>
        ) : null}

        {sale && sale.returns.length > 0 ? (
          <Card size="small" title="Возвраты">
            <Table
              scroll={{ x: "max-content" }}
              rowKey="id"
              size="small"
              pagination={false}
              dataSource={sale.returns}
              columns={[
                {
                  title: "Дата",
                  dataIndex: "date",
                  render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
                },
                {
                  title: "Позиций",
                  key: "items",
                  render: (_, row) => row.items.length,
                },
                {
                  title: "Комментарий",
                  dataIndex: "comment",
                  render: (v: string | undefined) => v || "—",
                },
                {
                  title: "",
                  key: "pdf",
                  width: 120,
                  render: (_, row) => (
                    <PrintDocumentButton
                      documentType="sale_return_waybill"
                      objectId={row.id}
                      size="small"
                      type="link"
                      label="Накладная"
                    />
                  ),
                },
              ]}
            />
          </Card>
        ) : null}

        <Modal
          title="Отменить проведение"
          open={voidOpen}
          onCancel={() => {
            setVoidOpen(false);
            setVoidReason("");
          }}
          onOk={() => void onVoid()}
          confirmLoading={voidSale.isPending}
          okText="Отменить проведение"
          okButtonProps={{ danger: true }}
          destroyOnHidden
        >
          <Typography.Paragraph>
            Будут созданы обратные складские движения и обратная кассовая операция. При наличии
            возвратов отмена будет отклонена.
          </Typography.Paragraph>
          <Input.TextArea
            rows={3}
            placeholder="Причина (необязательно)"
            value={voidReason}
            onChange={(e) => setVoidReason(e.target.value)}
          />
        </Modal>

        {sale && returnOpen ? (
          <SaleReturnModal
            open={returnOpen}
            sale={sale}
            loading={createReturn.isPending}
            onCancel={() => setReturnOpen(false)}
            onSubmit={async (payload) => {
              try {
                const created = await createReturn.mutateAsync(payload);
                notification.success({ message: "Возврат оформлен" });
                setReturnOpen(false);
                offerDocumentPrint((args) => openDocument.mutateAsync(args), {
                  type: "sale_return_waybill",
                  id: created.id,
                });
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось оформить возврат"),
                });
              }
            }}
          />
        ) : null}
      </Space>
    </Spin>
  );
}

export function SaleDetailPage() {
  const { id } = useParams();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const createSale = useCreateSale();
  const [creating, setCreating] = useState(false);
  const isNew = id === "new" || /\/sales\/new\/?$/.test(pathname);

  if (isNew) {
    return (
      <RoleGate
        permission={PERM_ADD_SALE}
        fallback={<Alert type="error" showIcon message="Недостаточно прав для создания продажи" />}
      >
        <Space direction="vertical" size="large">
          <Typography.Title level={3} style={{ margin: 0 }}>
            Новая продажа
          </Typography.Title>
          <Typography.Paragraph type="secondary">
            Создаётся черновик и открывается экран прилавка.
          </Typography.Paragraph>
          <Button
            type="primary"
            loading={creating || createSale.isPending}
            onClick={() => {
              void (async () => {
                setCreating(true);
                try {
                  const sale = await createSale.mutateAsync({});
                  navigate(`/sales/${sale.id}`, { replace: true });
                } catch (error) {
                  notification.error({
                    message: getApiErrorDetail(error, "Не удалось создать продажу"),
                  });
                  setCreating(false);
                }
              })();
            }}
          >
            Открыть прилавок
          </Button>
          <Link to="/sales">← К списку</Link>
        </Space>
      </RoleGate>
    );
  }

  const saleId = routeId(id);
  if (!saleId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор продажи" />;
  }

  return <ExistingSalePage key={saleId} saleId={saleId} />;
}
