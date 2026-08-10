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
  Radio,
  Row,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { InputRef } from "antd/es/input";
import type { ColumnsType } from "antd/es/table";
import Decimal from "decimal.js";
import dayjs from "dayjs";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { offerDocumentPrint, useOpenDocument } from "@/api/hooks/useDocuments";
import { useLots } from "@/api/hooks/useLots";
import {
  useAddSaleItem,
  useCreateSale,
  useCreateSaleReturn,
  useDeleteSale,
  useDeleteSaleItem,
  usePostSale,
  useSale,
  useUpdateSale,
  useVoidSale,
} from "@/api/hooks/useSales";
import { useWarehouses } from "@/api/hooks/useWarehouses";
import type {
  LotCondition,
  PaymentMethod,
  Sale,
  SaleItem,
  SaleReturnBrief,
  SaleStatus,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { LotPicker, type LotAllocation } from "@/components/LotPicker";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import {
  LOT_CONDITION_LABELS,
  PAYMENT_KIND_LABELS,
  PAYMENT_METHOD_LABELS,
  PAYMENT_METHOD_OPTIONS,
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

type HeaderFormValues = {
  client?: number | null;
  date?: string;
  discount?: string;
  comment?: string;
};

type AddFormValues = {
  part?: number;
  quantity: string;
  price?: string;
};

type ReturnQtyMap = Record<number, string>;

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

function isPositiveQuantity(value: string): boolean {
  try {
    return new Decimal(value || "0").greaterThan(0);
  } catch {
    return false;
  }
}

function remainingReturnQty(item: SaleItem, returns: SaleReturnBrief[]): string {
  let returned = new Decimal(0);
  for (const saleReturn of returns) {
    for (const row of saleReturn.items) {
      if (row.sale_item === item.id) {
        try {
          returned = returned.plus(row.quantity);
        } catch {
          // ignore
        }
      }
    }
  }
  try {
    return new Decimal(item.quantity).minus(returned).toFixed();
  } catch {
    return item.quantity;
  }
}

function TotalsPanel({
  sale,
  canViewCost,
  paymentMethod,
  onPaymentMethodChange,
  showPayment,
}: {
  sale: Sale;
  canViewCost: boolean;
  paymentMethod: PaymentMethod;
  onPaymentMethodChange: (method: PaymentMethod) => void;
  showPayment: boolean;
}) {
  return (
    <Card title="Итоги" size="small">
      <Descriptions column={1} size="small">
        <Descriptions.Item label="Позиций">{sale.items.length}</Descriptions.Item>
        {sale.items_total != null ? (
          <Descriptions.Item label="Сумма позиций">
            {formatMoney(sale.items_total)}
          </Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Скидка">{formatMoney(sale.discount)}</Descriptions.Item>
        <Descriptions.Item label="К оплате">
          <Typography.Text strong style={{ fontSize: 18 }}>
            {formatMoney(sale.total)}
          </Typography.Text>
        </Descriptions.Item>
        {canViewCost ? (
          <>
            <Descriptions.Item label="Себестоимость">
              {sale.cost_total != null ? formatMoney(sale.cost_total) : "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Маржа">
              {sale.margin != null ? formatMoney(sale.margin) : "—"}
            </Descriptions.Item>
          </>
        ) : null}
        {sale.paid != null ? (
          <Descriptions.Item label="Оплачено">{formatMoney(sale.paid)}</Descriptions.Item>
        ) : null}
        {sale.refunded != null ? (
          <Descriptions.Item label="Возвращено">{formatMoney(sale.refunded)}</Descriptions.Item>
        ) : null}
      </Descriptions>
      {showPayment ? (
        <Form.Item label="Способ оплаты" style={{ marginTop: 12, marginBottom: 0 }}>
          <Select
            value={paymentMethod}
            options={PAYMENT_METHOD_OPTIONS}
            onChange={onPaymentMethodChange}
            style={{ width: "100%" }}
          />
        </Form.Item>
      ) : null}
    </Card>
  );
}

function SaleReturnModal({
  open,
  sale,
  loading,
  onCancel,
  onSubmit,
}: {
  open: boolean;
  sale: Sale;
  loading: boolean;
  onCancel: () => void;
  onSubmit: (payload: {
    items: { sale_item: number; quantity: string }[];
    method: PaymentMethod;
    comment?: string;
  }) => Promise<void>;
}) {
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [comment, setComment] = useState("");
  const [qtyMap, setQtyMap] = useState<ReturnQtyMap>({});

  useEffect(() => {
    if (!open) {
      return;
    }
    const next: ReturnQtyMap = {};
    for (const item of sale.items) {
      const remaining = remainingReturnQty(item, sale.returns);
      if (isPositiveQuantity(remaining)) {
        next[item.id] = remaining;
      }
    }
    setQtyMap(next);
    setMethod("cash");
    setComment("");
  }, [open, sale]);

  const rows = sale.items
    .map((item) => {
      const remaining = remainingReturnQty(item, sale.returns);
      return { item, remaining };
    })
    .filter((row) => isPositiveQuantity(row.remaining));

  return (
    <Modal
      title="Возврат от покупателя"
      open={open}
      onCancel={onCancel}
      onOk={() => {
        const items = Object.entries(qtyMap)
          .filter(([, qty]) => isPositiveQuantity(qty))
          .map(([saleItemId, quantity]) => ({
            sale_item: Number(saleItemId),
            quantity,
          }));
        if (items.length === 0) {
          notification.error({ message: "Укажите количество хотя бы по одной позиции" });
          return;
        }
        void onSubmit({
          items,
          method,
          comment: comment.trim() || undefined,
        });
      }}
      confirmLoading={loading}
      okText="Оформить возврат"
      destroyOnHidden
      width={720}
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Деньги вернутся из кассы, партии — с исходной себестоимостью (BR-36).
        </Typography.Paragraph>
        <Table
          size="small"
          rowKey={(row) => row.item.id}
          pagination={false}
          dataSource={rows}
          locale={{ emptyText: "Нечего возвращать" }}
          columns={[
            {
              title: "Позиция",
              key: "name",
              render: (_, row) =>
                `${row.item.part_article} · ${row.item.part_name} · ${row.item.lot_barcode}`,
            },
            {
              title: "Доступно",
              key: "remaining",
              width: 100,
              render: (_, row) => formatQuantity(row.remaining),
            },
            {
              title: "Вернуть",
              key: "qty",
              width: 120,
              render: (_, row) => (
                <Input
                  value={qtyMap[row.item.id] ?? ""}
                  onChange={(e) =>
                    setQtyMap((prev) => ({ ...prev, [row.item.id]: e.target.value }))
                  }
                />
              ),
            },
          ]}
        />
        <Form.Item label="Способ возврата" style={{ marginBottom: 0 }}>
          <Select value={method} options={PAYMENT_METHOD_OPTIONS} onChange={setMethod} />
        </Form.Item>
        <Input.TextArea
          rows={2}
          placeholder="Комментарий (необязательно)"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </Space>
    </Modal>
  );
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
  const addItem = useAddSaleItem(saleId);
  const deleteItem = useDeleteSaleItem(saleId);
  const postSale = usePostSale();
  const voidSale = useVoidSale();
  const createReturn = useCreateSaleReturn(saleId);
  const openDocument = useOpenDocument();

  const warehousesQuery = useWarehouses({
    kind: "service_main",
    is_active: true,
    page_size: 1,
  });
  const serviceWarehouseId = warehousesQuery.data?.results[0]?.id ?? null;

  const sale = saleQuery.data;
  const isDraft = sale?.status === "draft";
  const isPosted = sale?.status === "posted";

  const [headerForm] = Form.useForm<HeaderFormValues>();
  const [addForm] = Form.useForm<AddFormValues>();
  const scanRef = useRef<InputRef>(null);
  const [scanCode, setScanCode] = useState("");
  const [pickMode, setPickMode] = useState<"fifo" | "manual">("fifo");
  const [allocations, setAllocations] = useState<LotAllocation[]>([]);
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("cash");
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState("");
  const [returnOpen, setReturnOpen] = useState(false);
  const [lotLookupEnabled, setLotLookupEnabled] = useState(false);
  const [lotLookupSearch, setLotLookupSearch] = useState("");

  const lotLookup = useLots(
    lotLookupEnabled ? { search: lotLookupSearch, page_size: 10 } : undefined,
    lotLookupEnabled,
  );

  const partId = Form.useWatch("part", addForm) as number | undefined;
  const quantity = Form.useWatch("quantity", addForm) as string | undefined;

  useEffect(() => {
    if (!sale) {
      return;
    }
    headerForm.setFieldsValue({
      client: sale.client,
      date: sale.date,
      discount: sale.discount,
      comment: sale.comment,
    });
  }, [sale, headerForm]);

  useEffect(() => {
    if (isDraft && canChange) {
      scanRef.current?.focus();
    }
  }, [isDraft, canChange, saleId]);

  useEffect(() => {
    if (!lotLookupEnabled || lotLookup.isFetching) {
      return;
    }
    const results = lotLookup.data?.results ?? [];
    const exact =
      results.find((lot) => lot.barcode === lotLookupSearch) ??
      (results.length === 1 ? results[0] : undefined);
    setLotLookupEnabled(false);
    if (!exact) {
      notification.error({ message: `Партия со штрихкодом «${lotLookupSearch}» не найдена` });
      return;
    }
    void (async () => {
      try {
        await addItem.mutateAsync({ lot: exact.id, quantity: "1" });
        notification.success({ message: `Добавлено: ${exact.barcode}` });
        setScanCode("");
        scanRef.current?.focus();
      } catch (error) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось добавить позицию"),
        });
      }
    })();
  }, [lotLookupEnabled, lotLookup.isFetching, lotLookup.data, lotLookupSearch, addItem]);

  const saveHeader = async () => {
    const values = await headerForm.validateFields();
    try {
      await updateSale.mutateAsync({
        client: values.client ?? null,
        date: values.date || undefined,
        discount: values.discount || "0.00",
        comment: values.comment || "",
      });
      notification.success({ message: "Сохранено" });
    } catch (error) {
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось сохранить"),
        });
      }
      throw error;
    }
  };

  const onScanSubmit = () => {
    const code = scanCode.trim();
    if (!code) {
      return;
    }
    setLotLookupSearch(code);
    setLotLookupEnabled(true);
  };

  const onAddLines = async () => {
    const values = await addForm.validateFields();
    if (!isPositiveQuantity(values.quantity)) {
      notification.error({ message: "Укажите количество больше нуля" });
      return;
    }
    try {
      if (pickMode === "fifo") {
        if (!values.part) {
          notification.error({ message: "Выберите номенклатуру" });
          return;
        }
        await addItem.mutateAsync({
          part: values.part,
          quantity: values.quantity,
          price: values.price || undefined,
        });
      } else {
        if (allocations.length === 0) {
          notification.error({ message: "Выберите партии вручную" });
          return;
        }
        for (const row of allocations) {
          await addItem.mutateAsync({
            lot: row.lot_id,
            quantity: row.quantity,
            price: values.price || undefined,
          });
        }
      }
      notification.success({ message: "Позиция добавлена" });
      addForm.setFieldsValue({ part: undefined, quantity: "1", price: undefined });
      setAllocations([]);
      scanRef.current?.focus();
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось добавить позицию"),
      });
    }
  };

  const onPost = async () => {
    try {
      if (isDraft && canChange) {
        await saveHeader();
      }
      await postSale.mutateAsync({ id: saleId, method: paymentMethod });
      notification.success({ message: "Продажа проведена" });
      offerDocumentPrint((args) => openDocument.mutateAsync(args), {
        type: "sale_receipt",
        id: saleId,
      });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось провести продажу"),
      });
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
          <Row gutter={16}>
            <Col xs={24} lg={16}>
              {isDraft && canChange ? (
                <Form form={headerForm} layout="vertical">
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
                      <Form.Item name="discount" label="Скидка">
                        <Input placeholder="0.00" />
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
            </Col>
            <Col xs={24} lg={8}>
              <TotalsPanel
                sale={sale}
                canViewCost={canViewCost}
                paymentMethod={paymentMethod}
                onPaymentMethodChange={setPaymentMethod}
                showPayment={Boolean(isDraft && canChange)}
              />
            </Col>
          </Row>
        ) : null}

        <Space wrap>
          {isDraft && canChange ? (
            <Button loading={updateSale.isPending} onClick={() => void saveHeader()}>
              Сохранить
            </Button>
          ) : null}
          {isDraft && canChange ? (
            <Popconfirm
              title="Провести продажу?"
              description="Списание партий, оплата и касса sale_revenue. Документ станет неизменяемым."
              onConfirm={() => void onPost()}
              okText="Провести"
              cancelText="Отмена"
            >
              <Button
                type="primary"
                loading={postSale.isPending || updateSale.isPending}
                disabled={!sale || sale.items.length === 0}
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
          {isPosted && canVoid ? (
            <Button danger onClick={() => setVoidOpen(true)}>
              Отменить проведение
            </Button>
          ) : null}
          {isPosted && canReturn ? (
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

        {isDraft && canChange ? (
          <Card size="small" title="Подбор позиции">
            <Space direction="vertical" size="middle" style={{ width: "100%" }}>
              <Input
                ref={scanRef}
                data-scan-target
                allowClear
                size="large"
                placeholder="Сканер / штрихкод партии — Enter добавляет сразу"
                value={scanCode}
                onChange={(e) => setScanCode(e.target.value)}
                onPressEnter={() => onScanSubmit()}
                disabled={addItem.isPending || lotLookup.isFetching}
              />
              <Radio.Group
                value={pickMode}
                onChange={(e) => {
                  setPickMode(e.target.value as "fifo" | "manual");
                  setAllocations([]);
                }}
                optionType="button"
                buttonStyle="solid"
                options={[
                  { value: "fifo", label: "FIFO (номенклатура)" },
                  { value: "manual", label: "Партия вручную" },
                ]}
              />
              <Form
                form={addForm}
                layout="inline"
                initialValues={{ quantity: "1" }}
                style={{ rowGap: 12 }}
              >
                <Form.Item
                  name="part"
                  rules={
                    pickMode === "fifo" ? [{ required: true, message: "Номенклатура" }] : undefined
                  }
                  style={{ minWidth: 280 }}
                >
                  <EntitySelect entity="part" placeholder="Номенклатура" />
                </Form.Item>
                <Form.Item name="quantity" rules={[{ required: true, message: "Кол-во" }]}>
                  <Input placeholder="Кол-во" style={{ width: 100 }} />
                </Form.Item>
                <Form.Item name="price">
                  <Input placeholder="Цена (пусто — из партии)" style={{ width: 160 }} />
                </Form.Item>
                <Form.Item>
                  <Button
                    type="dashed"
                    loading={addItem.isPending}
                    onClick={() => void onAddLines()}
                  >
                    Добавить
                  </Button>
                </Form.Item>
              </Form>
              {pickMode === "manual" ? (
                <LotPicker
                  partId={partId ?? null}
                  warehouseId={serviceWarehouseId}
                  quantity={quantity ?? "1"}
                  ownerId={null}
                  defaultMode="manual"
                  onChange={setAllocations}
                />
              ) : partId && serviceWarehouseId ? (
                <LotPicker
                  partId={partId}
                  warehouseId={serviceWarehouseId}
                  quantity={quantity ?? "1"}
                  ownerId={null}
                  defaultMode="fifo"
                  onChange={setAllocations}
                />
              ) : (
                <Typography.Text type="secondary">
                  Выберите номенклатуру — сервер подберёт партии по FIFO
                </Typography.Text>
              )}
            </Space>
          </Card>
        ) : null}

        <Table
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

        {sale ? (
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

  const saleId = id ? Number.parseInt(id, 10) : undefined;
  if (!saleId || !Number.isFinite(saleId)) {
    return <Alert type="error" showIcon message="Некорректный идентификатор продажи" />;
  }

  return <ExistingSalePage saleId={saleId} />;
}
