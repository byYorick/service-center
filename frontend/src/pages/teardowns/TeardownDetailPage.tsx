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
  Switch,
  Table,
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
import { offerDocumentPrint, useOpenDocument } from "@/api/hooks/useDocuments";
import { useLoanerItems } from "@/api/hooks/useLoaners";
import { useLots } from "@/api/hooks/useLots";
import {
  useAddTeardownItem,
  useCreateTeardown,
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
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney } from "@/shared/money";
import { PERM_VIEW_COST, PERM_VOID_DOCUMENT } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

const PERM_ADD_TEARDOWN = "trade.add_teardown";
const PERM_CHANGE_TEARDOWN = "trade.change_teardown";
const PERM_DELETE_TEARDOWN = "trade.delete_teardown";

const TEARDOWN_STATUS_LABELS: Record<TeardownStatus, string> = {
  draft: "Черновик",
  posted: "Проведена",
  voided: "Отменена",
};

type SourceKind = "lot" | "loaner";

type CreateFormValues = {
  source_kind: SourceKind;
  source_lot?: number;
  source_loaner_item?: number;
  date?: string;
  comment?: string;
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
        Распределение себестоимости — с сервера (allocation-preview), без пересчёта в браузере.
      </Typography.Paragraph>
    </Card>
  );
}

function NewTeardownPage() {
  const navigate = useNavigate();
  const createTeardown = useCreateTeardown();
  const [form] = Form.useForm<CreateFormValues>();
  const sourceKind = Form.useWatch("source_kind", form) as SourceKind | undefined;

  const [lotSearch, setLotSearch] = useState("");
  const lotsQuery = useLots(
    { search: lotSearch || undefined, page_size: 30 },
    sourceKind === "lot",
  );
  const loanersQuery = useLoanerItems({ page_size: 100 });

  const loanerOptions = useMemo(() => {
    return (loanersQuery.data?.results ?? [])
      .filter((item) => item.state === "in_fund" || item.state === "repairing")
      .map((item) => ({
        value: item.id,
        label: `${item.inventory_no} — ${item.part_article} ${item.part_name}`.trim(),
      }));
  }, [loanersQuery.data]);

  const onCreate = async () => {
    try {
      const values = await form.validateFields();
      const payload =
        values.source_kind === "lot"
          ? {
              source_lot: values.source_lot,
              source_loaner_item: null,
              date: values.date || undefined,
              comment: values.comment || "",
            }
          : {
              source_lot: null,
              source_loaner_item: values.source_loaner_item,
              date: values.date || undefined,
              comment: values.comment || "",
            };
      const created = await createTeardown.mutateAsync(payload);
      notification.success({ message: "Черновик разборки создан" });
      navigate(`/teardowns/${created.id}`, { replace: true });
    } catch (error) {
      if (!applyApiFieldErrors(form, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось создать разборку"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Новая разборка
        </Typography.Title>
        <Link to="/teardowns">← К списку</Link>
      </Space>

      <Form
        form={form}
        layout="vertical"
        style={{ maxWidth: 640 }}
        initialValues={{
          source_kind: "lot",
          date: dayjs().format("YYYY-MM-DD"),
        }}
      >
        <Form.Item name="source_kind" label="Тип донора" rules={[{ required: true }]}>
          <Radio.Group
            options={[
              { value: "lot", label: "Партия на складе" },
              { value: "loaner", label: "Подменная единица" },
            ]}
            onChange={() => {
              form.setFieldsValue({
                source_lot: undefined,
                source_loaner_item: undefined,
              });
            }}
          />
        </Form.Item>

        {sourceKind === "lot" ? (
          <Form.Item
            name="source_lot"
            label="Партия-донор"
            rules={[{ required: true, message: "Выберите партию" }]}
          >
            <Select
              showSearch
              filterOption={false}
              placeholder="Поиск по штрихкоду или номенклатуре"
              loading={lotsQuery.isFetching}
              onSearch={setLotSearch}
              options={(lotsQuery.data?.results ?? []).map((lot) => ({
                value: lot.id,
                label:
                  `${lot.barcode || `#${lot.id}`} — ${lot.part_article ?? ""} ${lot.part_name ?? ""} · ост. ${formatQuantity(lot.balance)}`.trim(),
              }))}
            />
          </Form.Item>
        ) : (
          <Form.Item
            name="source_loaner_item"
            label="Подменная единица"
            rules={[{ required: true, message: "Выберите единицу" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="В фонде или на восстановлении"
              loading={loanersQuery.isFetching}
              options={loanerOptions}
            />
          </Form.Item>
        )}

        <Form.Item name="date" label="Дата">
          <Input type="date" />
        </Form.Item>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>
      </Form>

      <RoleGate permission={PERM_ADD_TEARDOWN}>
        <Button type="primary" loading={createTeardown.isPending} onClick={() => void onCreate()}>
          Создать черновик
        </Button>
      </RoleGate>
    </Space>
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
  const [editValues, setEditValues] = useState<
    Record<number, { quantity: string; estimated_value: string }>
  >({});

  useEffect(() => {
    if (!teardown) {
      return;
    }
    headerForm.setFieldsValue({
      date: teardown.date,
      comment: teardown.comment,
    });
    const next: Record<number, { quantity: string; estimated_value: string }> = {};
    for (const item of teardown.items) {
      next[item.id] = {
        quantity: item.quantity,
        estimated_value: item.estimated_value,
      };
    }
    setEditValues(next);
  }, [teardown, headerForm]);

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

  const persistItem = async (
    itemId: number,
    patch: { quantity?: string; estimated_value?: string },
  ) => {
    try {
      await updateItem.mutateAsync({ itemId, ...patch });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось обновить позицию"),
      });
    }
  };

  const onAddItem = async (values: AddLineValues) => {
    const estimated = values.is_scrap ? "0.00" : values.estimated_value;
    try {
      await addItem.mutateAsync({
        part: values.part,
        quantity: values.quantity,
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
            value={editValues[row.id]?.quantity ?? row.quantity}
            onChange={(e) =>
              setEditValues((prev) => ({
                ...prev,
                [row.id]: {
                  quantity: e.target.value,
                  estimated_value: prev[row.id]?.estimated_value ?? row.estimated_value,
                },
              }))
            }
            onBlur={() => {
              const next = editValues[row.id]?.quantity ?? row.quantity;
              if (next !== row.quantity) {
                void persistItem(row.id, { quantity: next });
              }
            }}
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
            value={editValues[row.id]?.estimated_value ?? row.estimated_value}
            onChange={(e) =>
              setEditValues((prev) => ({
                ...prev,
                [row.id]: {
                  quantity: prev[row.id]?.quantity ?? row.quantity,
                  estimated_value: e.target.value,
                },
              }))
            }
            onBlur={() => {
              const next = editValues[row.id]?.estimated_value ?? row.estimated_value;
              if (next !== row.estimated_value) {
                void persistItem(row.id, { estimated_value: next });
              }
            }}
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
                const value = checked ? "0.00" : "0.01";
                setEditValues((prev) => ({
                  ...prev,
                  [row.id]: {
                    quantity: prev[row.id]?.quantity ?? row.quantity,
                    estimated_value: value,
                  },
                }));
                void persistItem(row.id, { estimated_value: value });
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
          <Row gutter={16}>
            <Col xs={24} lg={16}>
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
            </Col>
            <Col xs={24} lg={8}>
              <TotalsPanel
                teardown={teardown}
                canViewCost={canViewCost}
                previewSourceCost={previewQuery.data?.source_cost}
              />
            </Col>
          </Row>
        ) : null}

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
            <Button loading={updateTeardown.isPending} onClick={() => void saveHeader()}>
              Сохранить
            </Button>
          ) : null}
          {isDraft && canChange ? (
            <Popconfirm
              title="Провести разборку?"
              description="Донор будет списан, партии Б/У созданы с распределённой себестоимостью."
              okText="Провести"
              cancelText="Отмена"
              onConfirm={() => void onPost()}
            >
              <Button type="primary" loading={postTeardown.isPending}>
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
              <Input placeholder="Кол-во" style={{ width: 100 }} />
            </Form.Item>
            <Form.Item
              name="estimated_value"
              rules={[{ required: true, message: "Оценка" }]}
              style={{ display: scrapWatch ? "none" : undefined }}
            >
              <Input placeholder="Оценка" style={{ width: 120 }} disabled={Boolean(scrapWatch)} />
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
  const teardownId = Number.parseInt(id, 10);
  if (!Number.isFinite(teardownId)) {
    return <Alert type="error" showIcon message="Некорректный идентификатор разборки" />;
  }
  return <ExistingTeardownPage teardownId={teardownId} />;
}
