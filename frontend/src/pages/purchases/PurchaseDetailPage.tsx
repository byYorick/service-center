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
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification, modal } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useCreatePurchase,
  useDeletePurchase,
  usePostPurchase,
  usePrintPurchaseLabels,
  usePurchase,
  useUpdatePurchase,
  useVoidPurchase,
} from "@/api/hooks/usePurchases";
import type { LotCondition, Purchase, PurchaseItem, PurchaseItemWrite } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import {
  LOT_CONDITION_LABELS,
  LOT_CONDITION_OPTIONS,
  PURCHASE_STATUS_LABELS,
} from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import {
  PERM_ADD_PURCHASE,
  PERM_CHANGE_PURCHASE,
  PERM_DELETE_PURCHASE,
  PERM_VIEW_COST,
  PERM_VOID_DOCUMENT,
} from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

type HeaderFormValues = {
  supplier: number;
  date?: string;
  document_number?: string;
  comment?: string;
};

type AddLineValues = {
  part: number;
  condition: LotCondition;
  quantity: string;
  unit_cost: string;
  sale_price?: string | null;
  reserved_for_order?: number | null;
};

function statusColor(status: Purchase["status"]): string {
  switch (status) {
    case "posted":
      return "success";
    case "voided":
      return "default";
    default:
      return "processing";
  }
}

function TotalsPanel({ purchase, canViewCost }: { purchase: Purchase; canViewCost: boolean }) {
  // Итоги только с сервера — не пересчитываем в браузере.
  return (
    <Card title="Итоги" size="small">
      <Descriptions column={1} size="small">
        <Descriptions.Item label="Позиций">{purchase.items.length}</Descriptions.Item>
        {canViewCost ? (
          <Descriptions.Item label="Сумма">
            <Typography.Text strong>
              {purchase.total != null ? formatMoney(purchase.total) : "—"}
            </Typography.Text>
          </Descriptions.Item>
        ) : (
          <Descriptions.Item label="Сумма">
            <Typography.Text type="secondary">скрыта</Typography.Text>
          </Descriptions.Item>
        )}
        {purchase.cash_transaction_id != null ? (
          <Descriptions.Item label="Касса">
            <Link to={`/cash?id=${purchase.cash_transaction_id}`}>
              #{purchase.cash_transaction_id}
            </Link>
          </Descriptions.Item>
        ) : null}
      </Descriptions>
    </Card>
  );
}

function NewPurchasePage() {
  const navigate = useNavigate();
  const createPurchase = useCreatePurchase();
  const [headerForm] = Form.useForm<HeaderFormValues>();
  const [addForm] = Form.useForm<AddLineValues>();
  const [items, setItems] = useState<PurchaseItemWrite[]>([]);
  const [partLabels, setPartLabels] = useState<Record<number, string>>({});

  const onCreate = async () => {
    try {
      const header = await headerForm.validateFields();
      if (items.length === 0) {
        notification.error({ message: "Добавьте хотя бы одну позицию" });
        return;
      }
      const created = await createPurchase.mutateAsync({
        supplier: header.supplier,
        date: header.date || undefined,
        document_number: header.document_number || "",
        comment: header.comment || "",
        items,
      });
      notification.success({ message: "Черновик создан" });
      navigate(`/purchases/${created.id}`, { replace: true });
    } catch (error) {
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось создать закупку"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Новая закупка
        </Typography.Title>
        <Link to="/purchases">← К списку</Link>
      </Space>

      <Form
        form={headerForm}
        layout="vertical"
        initialValues={{ date: dayjs().format("YYYY-MM-DD") }}
      >
        <Row gutter={16}>
          <Col xs={24} md={8}>
            <Form.Item
              name="supplier"
              label="Поставщик"
              rules={[{ required: true, message: "Укажите поставщика" }]}
            >
              <EntitySelect entity="supplier" />
            </Form.Item>
          </Col>
          <Col xs={24} md={8}>
            <Form.Item name="date" label="Дата">
              <Input type="date" />
            </Form.Item>
          </Col>
          <Col xs={24} md={8}>
            <Form.Item name="document_number" label="Номер документа поставщика">
              <Input />
            </Form.Item>
          </Col>
          <Col span={24}>
            <Form.Item name="comment" label="Комментарий">
              <Input.TextArea rows={2} />
            </Form.Item>
          </Col>
        </Row>
      </Form>

      <Table
        rowKey={(_, index) => String(index)}
        size="middle"
        pagination={false}
        dataSource={items}
        locale={{ emptyText: "Добавьте позиции ниже" }}
        columns={[
          {
            title: "Номенклатура",
            key: "part",
            render: (_, row) => partLabels[row.part] ?? `#${row.part}`,
          },
          {
            title: "Состояние",
            dataIndex: "condition",
            render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
          },
          {
            title: "Кол-во",
            dataIndex: "quantity",
            render: (v: string) => formatQuantity(v),
          },
          { title: "Себестоимость", dataIndex: "unit_cost" },
          {
            title: "Цена продажи",
            dataIndex: "sale_price",
            render: (v: string | null | undefined) => v ?? "—",
          },
          {
            title: "Заказ",
            dataIndex: "reserved_for_order",
            render: (v: number | null | undefined) => (v != null ? `#${v}` : "—"),
          },
          {
            title: "",
            key: "remove",
            width: 80,
            render: (_, __, index) => (
              <Button
                type="link"
                danger
                size="small"
                onClick={() => setItems((prev) => prev.filter((_, i) => i !== index))}
              >
                Удалить
              </Button>
            ),
          },
        ]}
      />

      <Form
        form={addForm}
        layout="inline"
        initialValues={{ condition: "new", quantity: "1", unit_cost: "0" }}
        onFinish={(values) => {
          setItems((prev) => [
            ...prev,
            {
              part: values.part,
              condition: values.condition,
              quantity: values.quantity,
              unit_cost: values.unit_cost,
              sale_price: values.sale_price || null,
              reserved_for_order: values.reserved_for_order ?? null,
            },
          ]);
          addForm.resetFields(["part", "sale_price", "reserved_for_order"]);
          addForm.setFieldsValue({ condition: "new", quantity: "1", unit_cost: "0" });
        }}
      >
        <Form.Item
          name="part"
          rules={[{ required: true, message: "Номенклатура" }]}
          style={{ minWidth: 260 }}
        >
          <EntitySelect
            entity="part"
            onChange={(id) => {
              if (id == null) {
                return;
              }
              // Подпись берём из текущего значения Select через DOM недоступно —
              // оставляем id; после сохранения сервер вернёт article/name.
              setPartLabels((prev) => ({ ...prev, [id]: prev[id] ?? `Позиция #${id}` }));
            }}
          />
        </Form.Item>
        <Form.Item name="condition" rules={[{ required: true }]}>
          <Select options={LOT_CONDITION_OPTIONS} style={{ width: 160 }} />
        </Form.Item>
        <Form.Item name="quantity" rules={[{ required: true, message: "Кол-во" }]}>
          <Input placeholder="Кол-во" style={{ width: 100 }} />
        </Form.Item>
        <Form.Item name="unit_cost" rules={[{ required: true, message: "Себестоимость" }]}>
          <Input placeholder="Себест." style={{ width: 120 }} />
        </Form.Item>
        <Form.Item name="sale_price">
          <Input placeholder="Цена продажи" style={{ width: 120 }} />
        </Form.Item>
        <Form.Item name="reserved_for_order" style={{ width: 240 }}>
          <EntitySelect
            entity="order"
            placeholder="Заказ-наряд"
            params={{ status_group: "open" }}
          />
        </Form.Item>
        <Form.Item>
          <Button type="dashed" htmlType="submit">
            Добавить
          </Button>
        </Form.Item>
      </Form>

      <Space>
        <RoleGate permission={PERM_ADD_PURCHASE}>
          <Button type="primary" loading={createPurchase.isPending} onClick={() => void onCreate()}>
            Создать черновик
          </Button>
        </RoleGate>
      </Space>
    </Space>
  );
}

function ExistingPurchasePage({ purchaseId }: { purchaseId: number }) {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canChange = hasPermission(PERM_CHANGE_PURCHASE);
  const canDelete = hasPermission(PERM_DELETE_PURCHASE);
  const canVoid = hasPermission(PERM_VOID_DOCUMENT);

  const purchaseQuery = usePurchase(purchaseId);
  const updatePurchase = useUpdatePurchase(purchaseId);
  const deletePurchase = useDeletePurchase();
  const postPurchase = usePostPurchase();
  const voidPurchase = useVoidPurchase();
  const printLabels = usePrintPurchaseLabels();

  const purchase = purchaseQuery.data;
  const isDraft = purchase?.status === "draft";
  const linkedRequest = purchase?.items.find((item) => item.request_id != null)?.request_id;
  const canEditDraft = isDraft && canChange && linkedRequest == null;
  const isPosted = purchase?.status === "posted";

  const [headerForm] = Form.useForm<HeaderFormValues>();
  const [addForm] = Form.useForm<AddLineValues>();
  const [draftItems, setDraftItems] = useState<PurchaseItemWrite[]>([]);
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState("");

  useEffect(() => {
    if (!purchase) {
      return;
    }
    headerForm.setFieldsValue({
      supplier: purchase.supplier,
      date: purchase.date,
      document_number: purchase.document_number,
      comment: purchase.comment,
    });
    setDraftItems(
      purchase.items.map((item) => ({
        part: item.part,
        condition: item.condition,
        quantity: item.quantity,
        unit_cost: item.unit_cost ?? "0",
        sale_price: item.sale_price,
        reserved_for_order: item.reserved_for_order,
      })),
    );
  }, [purchase, headerForm]);

  const offerPrintLabels = () => {
    modal.confirm({
      title: "Напечатать этикетки всех партий?",
      content: "Будут напечатаны этикетки для каждой позиции проведённой закупки.",
      okText: "Печать",
      cancelText: "Отмена",
      onOk: async () => {
        try {
          const data = await printLabels.mutateAsync(purchaseId);
          const results = Array.isArray(data) ? data : data.results;
          const failed = results.filter((job) => job.status === "failed");
          if (failed.length === 0) {
            notification.success({
              message: `Напечатано этикеток: ${results.length}`,
            });
          } else if (failed.length === results.length) {
            notification.warning({
              message: "Печать не удалась",
              description: failed[0]?.error || "Принтер недоступен. Повторите из журнала печати.",
            });
          } else {
            notification.warning({
              message: `Частичный успех: ${results.length - failed.length} из ${results.length}`,
              description: "Неудачные задания можно повторить в журнале печати.",
            });
          }
        } catch (error) {
          notification.error({
            message: getApiErrorDetail(error, "Не удалось напечатать этикетки"),
          });
        }
      },
    });
  };

  const saveDraft = async () => {
    const header = await headerForm.validateFields();
    if (draftItems.length === 0) {
      notification.error({ message: "В документе должна быть хотя бы одна позиция" });
      return;
    }
    try {
      await updatePurchase.mutateAsync({
        supplier: header.supplier,
        date: header.date || undefined,
        document_number: header.document_number || "",
        comment: header.comment || "",
        items: draftItems,
      });
      notification.success({ message: "Черновик сохранён" });
    } catch (error) {
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось сохранить"),
        });
      }
      throw error;
    }
  };

  const onPost = async () => {
    try {
      if (canEditDraft) {
        await saveDraft();
      }
      await postPurchase.mutateAsync(purchaseId);
      notification.success({ message: "Закупка проведена" });
      offerPrintLabels();
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось провести"),
      });
    }
  };

  const onVoid = async () => {
    try {
      await voidPurchase.mutateAsync({
        id: purchaseId,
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
      await deletePurchase.mutateAsync(purchaseId);
      notification.success({ message: "Черновик удалён" });
      navigate("/purchases", { replace: true });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось удалить"),
      });
    }
  };

  const itemColumns: ColumnsType<PurchaseItem | PurchaseItemWrite> = [
    {
      title: "Артикул",
      key: "article",
      render: (_, row) => ("part_article" in row ? row.part_article : `№${row.part}`),
    },
    {
      title: "Наименование",
      key: "name",
      render: (_, row) => ("part_name" in row ? row.part_name : ""),
    },
    {
      title: "Состояние",
      dataIndex: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Себестоимость",
            dataIndex: "unit_cost",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<PurchaseItem>[number],
          {
            title: "Сумма",
            dataIndex: "line_total",
            render: (v: string | null | undefined) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<PurchaseItem>[number],
        ]
      : []),
    {
      title: "Цена продажи",
      dataIndex: "sale_price",
      render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
    },
    {
      title: "Заказ-наряд",
      key: "order",
      render: (_, row) => {
        if ("reserved_for_order_number" in row && row.reserved_for_order_number) {
          return row.reserved_for_order_number;
        }
        if (row.reserved_for_order != null) {
          return `#${row.reserved_for_order}`;
        }
        return "—";
      },
    },
    {
      title: "Партия",
      key: "lot",
      render: (_, row) =>
        "lot" in row && row.lot != null ? (
          <Link to={`/stock/lots/${row.lot}`}>{row.lot}</Link>
        ) : (
          "—"
        ),
    },
  ];

  if (purchaseQuery.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(purchaseQuery.error, "Не удалось загрузить закупку")}
      />
    );
  }

  return (
    <Spin spinning={purchaseQuery.isLoading}>
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
          <Space wrap>
            <Typography.Title level={3} style={{ margin: 0 }}>
              Закупка #{purchaseId}
            </Typography.Title>
            {purchase ? (
              <Tag color={statusColor(purchase.status)}>
                {PURCHASE_STATUS_LABELS[purchase.status]}
              </Tag>
            ) : null}
          </Space>
          <Link to="/purchases">← К списку</Link>
        </Space>

        {purchase ? (
          <Row gutter={16}>
            <Col xs={24} lg={16}>
              {canEditDraft ? (
                <Form form={headerForm} layout="vertical">
                  <Row gutter={16}>
                    <Col xs={24} md={12}>
                      <Form.Item
                        name="supplier"
                        label="Поставщик"
                        rules={[{ required: true, message: "Укажите поставщика" }]}
                      >
                        <EntitySelect entity="supplier" />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={12}>
                      <Form.Item name="date" label="Дата">
                        <Input type="date" />
                      </Form.Item>
                    </Col>
                    <Col xs={24} md={12}>
                      <Form.Item name="document_number" label="Номер документа поставщика">
                        <Input />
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
                  <Descriptions.Item label="Поставщик">{purchase.supplier_name}</Descriptions.Item>
                  <Descriptions.Item label="Дата">
                    {dayjs(purchase.date).format("DD.MM.YYYY")}
                  </Descriptions.Item>
                  <Descriptions.Item label="Документ поставщика">
                    {purchase.document_number || "—"}
                  </Descriptions.Item>
                  <Descriptions.Item label="Автор">{purchase.created_by_name}</Descriptions.Item>
                  {purchase.posted_at ? (
                    <Descriptions.Item label="Проведена">
                      {dayjs(purchase.posted_at).format("DD.MM.YYYY HH:mm")}
                    </Descriptions.Item>
                  ) : null}
                  {purchase.voided_at ? (
                    <Descriptions.Item label="Отменена">
                      {dayjs(purchase.voided_at).format("DD.MM.YYYY HH:mm")}
                    </Descriptions.Item>
                  ) : null}
                  <Descriptions.Item label="Комментарий" span={2}>
                    {purchase.comment || "—"}
                  </Descriptions.Item>
                </Descriptions>
              )}
            </Col>
            <Col xs={24} lg={8}>
              <TotalsPanel purchase={purchase} canViewCost={canViewCost} />
            </Col>
          </Row>
        ) : null}

        <Space wrap>
          {linkedRequest != null && (
            <Link to="/procurement?tab=requests">Заявка №{linkedRequest}</Link>
          )}
          {canEditDraft ? (
            <Button loading={updatePurchase.isPending} onClick={() => void saveDraft()}>
              Сохранить
            </Button>
          ) : null}
          {isDraft && canChange ? (
            <Popconfirm
              title="Провести закупку?"
              description="Будут созданы партии и движения прихода, расход по кассе. Документ станет неизменяемым."
              onConfirm={() => void onPost()}
              okText="Провести"
              cancelText="Отмена"
            >
              <Button type="primary" loading={postPurchase.isPending || updatePurchase.isPending}>
                Провести
              </Button>
            </Popconfirm>
          ) : null}
          {isDraft && canDelete ? (
            <Popconfirm
              title="Удалить черновик?"
              description="Проведённые документы удалить нельзя — только отменить проведение."
              onConfirm={() => void onDelete()}
              okText="Удалить"
              cancelText="Отмена"
              okButtonProps={{ danger: true }}
            >
              <Button danger loading={deletePurchase.isPending}>
                Удалить
              </Button>
            </Popconfirm>
          ) : null}
          {isPosted && canVoid ? (
            <Button danger onClick={() => setVoidOpen(true)}>
              Отменить проведение
            </Button>
          ) : null}
          {isPosted ? (
            <Button loading={printLabels.isPending} onClick={() => offerPrintLabels()}>
              Печать этикеток
            </Button>
          ) : null}
        </Space>

        <Table
          rowKey={(row, index) =>
            "id" in row && typeof row.id === "number" ? row.id : `draft-${index}`
          }
          size="middle"
          pagination={false}
          loading={purchaseQuery.isFetching}
          columns={
            canEditDraft
              ? [
                  ...itemColumns.filter((c) => c.key !== "lot"),
                  {
                    title: "",
                    key: "remove",
                    width: 80,
                    render: (_: unknown, __: unknown, index: number) => (
                      <Button
                        type="link"
                        danger
                        size="small"
                        onClick={() => setDraftItems((prev) => prev.filter((_, i) => i !== index))}
                      >
                        Удалить
                      </Button>
                    ),
                  },
                ]
              : itemColumns
          }
          dataSource={canEditDraft ? draftItems : (purchase?.items ?? [])}
          locale={{ emptyText: "Нет позиций" }}
        />

        {canEditDraft ? (
          <Form
            form={addForm}
            layout="inline"
            initialValues={{ condition: "new", quantity: "1", unit_cost: "0" }}
            onFinish={(values) => {
              setDraftItems((prev) => [
                ...prev,
                {
                  part: values.part,
                  condition: values.condition,
                  quantity: values.quantity,
                  unit_cost: values.unit_cost,
                  sale_price: values.sale_price || null,
                  reserved_for_order: values.reserved_for_order ?? null,
                },
              ]);
              addForm.resetFields(["part", "sale_price", "reserved_for_order"]);
              addForm.setFieldsValue({ condition: "new", quantity: "1", unit_cost: "0" });
            }}
          >
            <Form.Item
              name="part"
              rules={[{ required: true, message: "Номенклатура" }]}
              style={{ minWidth: 260 }}
            >
              <EntitySelect entity="part" />
            </Form.Item>
            <Form.Item name="condition" rules={[{ required: true }]}>
              <Select options={LOT_CONDITION_OPTIONS} style={{ width: 160 }} />
            </Form.Item>
            <Form.Item name="quantity" rules={[{ required: true, message: "Кол-во" }]}>
              <Input placeholder="Кол-во" style={{ width: 100 }} />
            </Form.Item>
            <Form.Item name="unit_cost" rules={[{ required: true, message: "Себестоимость" }]}>
              <Input placeholder="Себест." style={{ width: 120 }} />
            </Form.Item>
            <Form.Item name="sale_price">
              <Input placeholder="Цена продажи" style={{ width: 120 }} />
            </Form.Item>
            <Form.Item name="reserved_for_order" style={{ width: 240 }}>
              <EntitySelect
                entity="order"
                placeholder="Заказ-наряд"
                params={{ status_group: "open" }}
              />
            </Form.Item>
            <Form.Item>
              <Button type="dashed" htmlType="submit">
                Добавить
              </Button>
            </Form.Item>
          </Form>
        ) : null}

        <Modal
          title="Отменить проведение"
          open={voidOpen}
          onCancel={() => {
            setVoidOpen(false);
            setVoidReason("");
          }}
          onOk={() => void onVoid()}
          confirmLoading={voidPurchase.isPending}
          okText="Отменить проведение"
          okButtonProps={{ danger: true }}
          destroyOnHidden
        >
          <Typography.Paragraph>
            Будут созданы обратные складские движения и обратная кассовая операция. Если партия уже
            частично израсходована — отмена будет отклонена.
          </Typography.Paragraph>
          <Input.TextArea
            rows={3}
            placeholder="Причина (необязательно)"
            value={voidReason}
            onChange={(e) => setVoidReason(e.target.value)}
          />
        </Modal>
      </Space>
    </Spin>
  );
}

export function PurchaseDetailPage() {
  const { id } = useParams();
  const { pathname } = useLocation();
  // Маршрут /purchases/new без :id — иначе useParams().id === undefined.
  const isNew = id === "new" || /\/purchases\/new\/?$/.test(pathname);

  if (isNew) {
    return (
      <RoleGate
        permission={PERM_ADD_PURCHASE}
        fallback={<Alert type="error" showIcon message="Недостаточно прав для создания закупки" />}
      >
        <NewPurchasePage />
      </RoleGate>
    );
  }

  const purchaseId = id ? Number.parseInt(id, 10) : undefined;
  if (!purchaseId || !Number.isFinite(purchaseId)) {
    return <Alert type="error" showIcon message="Некорректный идентификатор закупки" />;
  }

  return <ExistingPurchasePage purchaseId={purchaseId} />;
}
