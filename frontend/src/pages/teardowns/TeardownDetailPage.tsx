import { Table } from "@/components/AdaptiveTable";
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
  Switch,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import Decimal from "decimal.js";
import dayjs from "dayjs";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useOpenDocument } from "@/api/hooks/useDocuments";
import {
  useAddTeardownItem,
  useDeleteTeardown,
  useDeleteTeardownItem,
  usePostTeardown,
  useTeardown,
  useTeardownAllocationPreview,
  useUpdateTeardown,
  useUpdateTeardownItem,
  useVoidTeardown,
  type Teardown,
  type TeardownAllocationPreviewLine,
  type TeardownItem,
  type TeardownStatus,
} from "@/api/hooks/useTeardowns";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintDocumentButton, offerDocumentPrint } from "@/components/PrintDocumentButton";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney } from "@/shared/money";
import { PERM_VIEW_COST, PERM_VOID_DOCUMENT } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { NewTeardownPage } from "./NewTeardownPage";
const PERM_CHANGE_TEARDOWN = "trade.change_teardown";
const PERM_DELETE_TEARDOWN = "trade.delete_teardown";

const TEARDOWN_STATUS_LABELS: Record<TeardownStatus, string> = {
  draft: "Черновик",
  posted: "Проведена",
  voided: "Отменена",
};

type HeaderFormValues = {
  date?: string;
  comment?: string;
};

type AddLineValues = {
  part: number;
  quantity: string;
  estimated_value: string;
  is_scrap?: boolean;
};

function statusColor(status: TeardownStatus): string {
  switch (status) {
    case "posted":
      return "success";
    case "voided":
      return "default";
    default:
      return "processing";
  }
}

function isZeroMoney(value: string | null | undefined): boolean {
  try {
    return new Decimal(value || "0").isZero();
  } catch {
    return false;
  }
}

function TotalsPanel({
  teardown,
  canViewCost,
  previewSourceCost,
}: {
  teardown: Teardown;
  canViewCost: boolean;
  previewSourceCost?: string | null;
}) {
  const sourceCost =
    canViewCost && teardown.status === "draft" && previewSourceCost != null
      ? previewSourceCost
      : teardown.source_cost;

  return (
    <Card title="Итоги" size="small">
      <Descriptions column={1} size="small">
        <Descriptions.Item label="Позиций">{teardown.items.length}</Descriptions.Item>
        {canViewCost ? (
          <Descriptions.Item label="Себестоимость донора">
            <Typography.Text strong>
              {sourceCost != null ? formatMoney(sourceCost) : "—"}
            </Typography.Text>
          </Descriptions.Item>
        ) : (
          <Descriptions.Item label="Себестоимость донора">
            <Typography.Text type="secondary">скрыта</Typography.Text>
          </Descriptions.Item>
        )}
        <Descriptions.Item label="Неликвида">
          {
            teardown.items.filter((item) => item.is_scrap || isZeroMoney(item.estimated_value))
              .length
          }
        </Descriptions.Item>
      </Descriptions>
      <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
        Нулевая оценка означает неликвид. Для остальных деталей проверьте распределение перед
        проведением.
      </Typography.Paragraph>
    </Card>
  );
}

function ExistingTeardownPage({ teardownId }: { teardownId: number }) {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canChange = hasPermission(PERM_CHANGE_TEARDOWN);
  const canDelete = hasPermission(PERM_DELETE_TEARDOWN);
  const canVoid = hasPermission(PERM_VOID_DOCUMENT);

  const teardownQuery = useTeardown(teardownId);
  const updateTeardown = useUpdateTeardown(teardownId);
  const deleteTeardown = useDeleteTeardown();
  const addItem = useAddTeardownItem(teardownId);
  const updateItem = useUpdateTeardownItem(teardownId);
  const deleteItem = useDeleteTeardownItem(teardownId);
  const postTeardown = usePostTeardown();
  const voidTeardown = useVoidTeardown();
  const openDocument = useOpenDocument();

  const teardown = teardownQuery.data;
  const isDraft = teardown?.status === "draft";
  const isPosted = teardown?.status === "posted";

  const previewEnabled = Boolean(isDraft && teardown && teardown.items.length > 0);
  const previewQuery = useTeardownAllocationPreview(teardownId, previewEnabled);

  const [headerForm] = Form.useForm<HeaderFormValues>();
  const [addForm] = Form.useForm<AddLineValues>();
  const scrapWatch = Form.useWatch("is_scrap", addForm) as boolean | undefined;
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState("");
  type Edits = Partial<Pick<TeardownItem, "quantity" | "estimated_value">>;
  const [editValues, setEditValues] = useState<Record<number, Edits>>({});
  const unsaved = teardown?.items.some((row) => Object.keys(editValues[row.id] ?? {}).length > 0);
  const blockPost =
    unsaved ||
    updateItem.isPending ||
    addItem.isPending ||
    deleteItem.isPending ||
    updateTeardown.isPending ||
    !teardown?.items.length ||
    previewQuery.isFetching ||
    previewQuery.isError;
  useEffect(() => {
    headerForm.setFieldsValue({ date: teardown?.date, comment: teardown?.comment });
  }, [teardown?.date, teardown?.comment, headerForm]);

  function editField(id: number, field: keyof Edits, raw: string) {
    setEditValues((previous) => ({ ...previous, [id]: { ...previous[id], [field]: raw } }));
  }

  const previewByItem = useMemo(() => {
    const map = new Map<number, TeardownAllocationPreviewLine>();
    for (const line of previewQuery.data?.lines ?? []) {
      map.set(line.item_id, line);
    }
    return map;
  }, [previewQuery.data]);

  const saveHeader = async () => {
    const values = await headerForm.validateFields();
    try {
      await updateTeardown.mutateAsync({
        date: values.date || undefined,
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

  const persistItem = async (itemId: number, field: keyof Edits, raw: string | undefined) => {
    if (raw === undefined) return;
    const value = raw.trim().replace(",", ".");
    try {
      await updateItem.mutateAsync({ itemId, [field]: value });
      setEditValues((previous) => {
        if (previous[itemId]?.[field] !== raw) return previous;
        const row = { ...previous[itemId] };
        delete row[field];
        return { ...previous, [itemId]: row };
      });
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось обновить позицию") });
    }
  };

  const onAddItem = async (values: AddLineValues) => {
    const estimated = values.is_scrap ? "0.00" : values.estimated_value.trim().replace(",", ".");
    try {
      await addItem.mutateAsync({
        part: values.part,
        quantity: values.quantity.trim().replace(",", "."),
        estimated_value: estimated,
      });
      addForm.resetFields();
      addForm.setFieldsValue({ quantity: "1", estimated_value: "0.00", is_scrap: false });
      notification.success({ message: "Позиция добавлена" });
    } catch (error) {
      if (!applyApiFieldErrors(addForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось добавить позицию"),
        });
      }
    }
  };

  const onPost = async () => {
    if (blockPost || postTeardown.isPending) return;
    try {
      if (isDraft && canChange) {
        await saveHeader();
      }
      await postTeardown.mutateAsync(teardownId);
      notification.success({ message: "Разборка проведена" });
      offerDocumentPrint((args) => openDocument.mutateAsync(args), {
        type: "teardown_act",
        id: teardownId,
      });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось провести"),
      });
    }
  };

  const onVoid = async () => {
    if (!voidReason.trim()) {
      notification.error({ message: "Укажите причину отмены" });
      return;
    }
    try {
      await voidTeardown.mutateAsync({ id: teardownId, reason: voidReason.trim() });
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
      await deleteTeardown.mutateAsync(teardownId);
      notification.success({ message: "Черновик удалён" });
      navigate("/teardowns", { replace: true });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось удалить"),
      });
    }
  };

  const sourceDescription = teardown ? (
    teardown.source_lot != null ? (
      <Space>
        <span>
          Партия <Link to={`/stock/lots/${teardown.source_lot}`}>#{teardown.source_lot}</Link>
          {teardown.source_lot_part_article || teardown.source_lot_part_name
            ? ` — ${[teardown.source_lot_part_article, teardown.source_lot_part_name]
                .filter(Boolean)
                .join(" ")}`
            : ""}
        </span>
      </Space>
    ) : teardown.source_loaner_item != null ? (
      <span>
        Подмена{" "}
        <Link to={`/loaners/${teardown.source_loaner_item}`}>
          {teardown.source_loaner_inventory_no || `#${teardown.source_loaner_item}`}
        </Link>
      </span>
    ) : (
      "—"
    )
  ) : (
    "—"
  );

  const itemColumns: ColumnsType<TeardownItem> = [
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
      title: "Кол-во",
      key: "quantity",
      width: 120,
      render: (_, row) =>
        isDraft && canChange ? (
          <Input
            inputMode="decimal"
            aria-label={`Количество · ${row.part_article}`}
            value={editValues[row.id]?.quantity ?? row.quantity}
            onChange={(e) => editField(row.id, "quantity", e.target.value)}
            onBlur={() => void persistItem(row.id, "quantity", editValues[row.id]?.quantity)}
          />
        ) : (
          formatQuantity(row.quantity)
        ),
    },
    {
      title: "Оценка",
      key: "estimated_value",
      width: 140,
      render: (_, row) =>
        isDraft && canChange ? (
          <Input
            inputMode="decimal"
            aria-label={`Оценка · ${row.part_article}`}
            value={editValues[row.id]?.estimated_value ?? row.estimated_value}
            onChange={(e) => editField(row.id, "estimated_value", e.target.value)}
            onBlur={() =>
              void persistItem(row.id, "estimated_value", editValues[row.id]?.estimated_value)
            }
          />
        ) : (
          formatMoney(row.estimated_value)
        ),
    },
    {
      title: "Неликвид",
      key: "is_scrap",
      width: 110,
      render: (_, row) => {
        const preview = previewByItem.get(row.id);
        const scrap = preview?.is_scrap ?? row.is_scrap ?? isZeroMoney(row.estimated_value);
        if (isDraft && canChange) {
          return (
            <Switch
              checked={scrap}
              checkedChildren="Да"
              unCheckedChildren="Нет"
              onChange={(checked) => {
                if (!checked) {
                  notification.info({ message: "Введите ненулевую оценку в строке детали" });
                  return;
                }
                editField(row.id, "estimated_value", "0.00");
                void persistItem(row.id, "estimated_value", "0.00");
              }}
            />
          );
        }
        return scrap ? <Tag color="orange">Неликвид</Tag> : "—";
      },
    },
    ...(canViewCost
      ? [
          {
            title: "Распределено",
            key: "allocated_cost",
            render: (_: unknown, row: TeardownItem) => {
              const preview = previewByItem.get(row.id);
              const value = isDraft && preview ? preview.allocated_cost : row.allocated_cost;
              return value != null ? formatMoney(value) : "—";
            },
          } satisfies ColumnsType<TeardownItem>[number],
          {
            title: "Себест. ед.",
            key: "unit_cost",
            render: (_: unknown, row: TeardownItem) => {
              const preview = previewByItem.get(row.id);
              if (isDraft && preview) {
                return formatMoney(preview.unit_cost);
              }
              return row.lot_unit_cost != null ? formatMoney(row.lot_unit_cost) : "—";
            },
          } satisfies ColumnsType<TeardownItem>[number],
        ]
      : []),
    {
      title: "Партия",
      key: "lot",
      render: (_, row) =>
        row.lot != null ? <Link to={`/stock/lots/${row.lot}`}>{row.lot}</Link> : "—",
    },
    ...(isDraft && canChange
      ? [
          {
            title: "",
            key: "remove",
            width: 80,
            render: (_: unknown, row: TeardownItem) => (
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
          } satisfies ColumnsType<TeardownItem>[number],
        ]
      : []),
  ];

  if (teardownQuery.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(teardownQuery.error, "Не удалось загрузить разборку")}
      />
    );
  }

  return (
    <Spin spinning={teardownQuery.isLoading}>
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
          <Space wrap>
            <Typography.Title level={3} style={{ margin: 0 }}>
              Разборка #{teardownId}
            </Typography.Title>
            {teardown ? (
              <Tag color={statusColor(teardown.status)}>
                {TEARDOWN_STATUS_LABELS[teardown.status]}
              </Tag>
            ) : null}
          </Space>
          <Link to="/teardowns">← К списку</Link>
        </Space>

        {teardown ? (
          <DocumentLayout
            summary={
              <>
                <TotalsPanel
                  teardown={teardown}
                  canViewCost={canViewCost}
                  previewSourceCost={previewQuery.data?.source_cost}
                />
              </>
            }
          >
            {isDraft && canChange ? (
              <Form form={headerForm} layout="vertical">
                <Row gutter={16}>
                  <Col xs={24} md={12}>
                    <Form.Item label="Донор">
                      <Typography.Text>{sourceDescription}</Typography.Text>
                    </Form.Item>
                  </Col>
                  <Col xs={24} md={12}>
                    <Form.Item name="date" label="Дата">
                      <Input type="date" />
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
                <Descriptions.Item label="Донор">{sourceDescription}</Descriptions.Item>
                <Descriptions.Item label="Дата">
                  {dayjs(teardown.date).format("DD.MM.YYYY")}
                </Descriptions.Item>
                <Descriptions.Item label="Автор">{teardown.created_by_name}</Descriptions.Item>
                {teardown.posted_at ? (
                  <Descriptions.Item label="Проведена">
                    {dayjs(teardown.posted_at).format("DD.MM.YYYY HH:mm")}
                  </Descriptions.Item>
                ) : null}
                {teardown.voided_at ? (
                  <Descriptions.Item label="Отменена">
                    {dayjs(teardown.voided_at).format("DD.MM.YYYY HH:mm")}
                  </Descriptions.Item>
                ) : null}
                <Descriptions.Item label="Комментарий" span={2}>
                  {teardown.comment || "—"}
                </Descriptions.Item>
              </Descriptions>
            )}
          </DocumentLayout>
        ) : null}

        {unsaved && !updateItem.isPending && (
          <Alert
            type="warning"
            message="Есть несохранённые изменения. Проверьте количество и оценку, затем выйдите из поля для сохранения."
          />
        )}
        {previewQuery.isError && previewEnabled ? (
          <Alert
            type="warning"
            showIcon
            message={getApiErrorDetail(
              previewQuery.error,
              "Не удалось рассчитать распределение (нужна хотя бы одна ненулевая оценка)",
            )}
          />
        ) : null}

        <Space wrap>
          {isDraft && canChange ? (
            <Button
              loading={updateTeardown.isPending}
              onClick={() => void saveHeader().catch(() => undefined)}
            >
              Сохранить
            </Button>
          ) : null}
          {isDraft && canChange ? (
            <Popconfirm
              disabled={blockPost}
              title="Провести разборку?"
              description={
                teardown?.source_lot
                  ? "Весь остаток партии на основном складе будет списан. Проверьте распределение стоимости."
                  : "Единица подменного фонда будет списана. Проверьте распределение стоимости."
              }
              okText="Провести"
              cancelText="Отмена"
              onConfirm={() => void onPost()}
            >
              <Button type="primary" disabled={blockPost} loading={postTeardown.isPending}>
                Провести
              </Button>
            </Popconfirm>
          ) : null}
          {isDraft && canDelete ? (
            <Popconfirm
              title="Удалить черновик?"
              okText="Удалить"
              cancelText="Отмена"
              onConfirm={() => void onDelete()}
            >
              <Button danger loading={deleteTeardown.isPending}>
                Удалить
              </Button>
            </Popconfirm>
          ) : null}
          {isPosted && canVoid ? (
            <Button onClick={() => setVoidOpen(true)}>Отменить проведение</Button>
          ) : null}
          {isPosted ? (
            <PrintDocumentButton
              documentType="teardown_act"
              objectId={teardownId}
              label="Акт разборки"
            />
          ) : null}
        </Space>

        <div>
          <Typography.Title level={5}>Снятые детали</Typography.Title>
          <Table<TeardownItem>
            size="middle"
            rowKey="id"
            pagination={false}
            loading={teardownQuery.isFetching || (previewEnabled && previewQuery.isFetching)}
            columns={itemColumns}
            dataSource={teardown?.items ?? []}
            locale={{ emptyText: "Добавьте снятые детали" }}
            rowClassName={(row) =>
              row.is_scrap || isZeroMoney(row.estimated_value) ? "ant-table-row-selected" : ""
            }
          />
        </div>

        {isDraft && canChange ? (
          <Form
            form={addForm}
            layout="inline"
            initialValues={{ quantity: "1", estimated_value: "0.00", is_scrap: false }}
            onFinish={(values) => void onAddItem(values)}
          >
            <Form.Item
              name="part"
              rules={[{ required: true, message: "Номенклатура" }]}
              style={{ minWidth: 260 }}
            >
              <EntitySelect entity="part" placeholder="Номенклатура" />
            </Form.Item>
            <Form.Item name="quantity" rules={[{ required: true, message: "Кол-во" }]}>
              <Input inputMode="decimal" placeholder="Кол-во" style={{ width: 100 }} />
            </Form.Item>
            <Form.Item
              name="estimated_value"
              rules={[{ required: true, message: "Оценка" }]}
              style={{ display: scrapWatch ? "none" : undefined }}
            >
              <Input
                inputMode="decimal"
                placeholder="Оценка"
                style={{ width: 120 }}
                disabled={Boolean(scrapWatch)}
              />
            </Form.Item>
            <Form.Item name="is_scrap" valuePropName="checked" label="Неликвид">
              <Switch
                onChange={(checked) => {
                  if (checked) {
                    addForm.setFieldsValue({ estimated_value: "0.00" });
                  }
                }}
              />
            </Form.Item>
            <Form.Item>
              <Button type="dashed" htmlType="submit" loading={addItem.isPending}>
                Добавить
              </Button>
            </Form.Item>
          </Form>
        ) : null}
      </Space>

      <Modal
        title="Отмена проведения"
        open={voidOpen}
        onCancel={() => setVoidOpen(false)}
        onOk={() => void onVoid()}
        confirmLoading={voidTeardown.isPending}
        okText="Отменить проведение"
        cancelText="Закрыть"
      >
        <Form.Item label="Причина" required style={{ marginBottom: 0 }}>
          <Input.TextArea
            rows={3}
            value={voidReason}
            onChange={(e) => setVoidReason(e.target.value)}
            placeholder="Причина отмены"
          />
        </Form.Item>
      </Modal>
    </Spin>
  );
}

export function TeardownDetailPage() {
  const { id } = useParams();
  if (!id || id === "new") {
    return <NewTeardownPage />;
  }
  const teardownId = routeId(id);
  if (!teardownId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор разборки" />;
  }
  return <ExistingTeardownPage key={teardownId} teardownId={teardownId} />;
}
