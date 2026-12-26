import { Table } from "@/components/AdaptiveTable";
import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
  Typography,
} from "antd";
import Decimal from "decimal.js";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/useAuth";
import { getApiErrorDetail } from "@/api/errors";
import {
  useOrderRequirements,
  useRequirementMutation,
  type QuickConsume,
  type Requirement,
  type RequirementWrite,
  type Reservation,
  type ReservationAction,
  type ReservationOperation,
} from "@/api/hooks/useOrderRequirements";
import { usePartLots } from "@/api/hooks/useStock";
import type { RepairOrder } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { useScanField } from "@/components/ScannerListener/useScanField";
import { RepairKitsDialog } from "@/pages/parts/RepairKitsDialog";
import { StorageLocationSelect } from "@/pages/stock/StorageLocationSelect";
import { notification } from "@/shared/feedback";
import { LOT_CONDITION_OPTIONS } from "@/shared/labels";
import { RequestForm } from "../procurement/RequestForms";
import {
  canOperateWarehouse,
  PERM_VIEW_COST,
  PERM_VIEW_PURCHASE,
  PERM_ADD_PURCHASE,
} from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

import { hasActivePartsWorkflow } from "./orderPartsWorkflow";
const OPERATION_LABELS: Record<ReservationOperation, string> = {
  issue: "Выдать в ремонт",
  use: "Списать в заказ",
  release: "Снять резерв",
  return: "Вернуть на склад",
  scrap: "Списать брак",
  quarantine: "В карантин",
};

function positive(quantity: string) {
  return new Decimal(quantity).greaterThan(0);
}

function decimalInput(value: string) {
  return value.trim().replace(",", ".");
}

function quantityRule(max?: string) {
  return {
    async validator(_: unknown, value: string | undefined) {
      if (!value) return;
      if (!/^\d+(?:\.\d{1,3})?$/.test(value) || !positive(value)) {
        throw new Error("Введите положительное количество, до трёх знаков после запятой");
      }
      if (max && new Decimal(value).greaterThan(max)) {
        throw new Error(`Укажите не больше ${formatQuantity(max)}`);
      }
    },
  };
}

function ReservationActionForm({
  operation,
  reservation,
  onSave,
  onClose,
  saving,
}: {
  operation: ReservationOperation;
  reservation: Reservation;
  onSave: (data: ReservationAction) => Promise<void>;
  onClose: () => void;
  saving: boolean;
}) {
  const [form] = Form.useForm<ReservationAction>();
  const max = ["issue", "release"].includes(operation) ? reservation.reserved : reservation.issued;
  return (
    <Modal
      open
      title={OPERATION_LABELS[operation]}
      onCancel={() => {
        if (!saving) onClose();
      }}
      onOk={() => form.submit()}
      okText={OPERATION_LABELS[operation]}
      cancelText="Отмена"
      confirmLoading={saving}
    >
      <Form form={form} layout="vertical" initialValues={{ quantity: max }} onFinish={onSave}>
        <Form.Item
          name="quantity"
          normalize={decimalInput}
          label="Количество"
          extra={`Доступно для операции ${formatQuantity(max)}`}
          rules={[{ required: true }, quantityRule(max)]}
        >
          <Input inputMode="decimal" />
        </Form.Item>
        {operation === "use" && (
          <Form.Item name="price" normalize={decimalInput} label="Цена за единицу">
            <Input inputMode="decimal" placeholder="Цена партии" />
          </Form.Item>
        )}
        {(operation === "scrap" || operation === "quarantine") && (
          <Form.Item
            name="reason"
            label="Причина брака"
            rules={[{ required: true, whitespace: true }]}
          >
            <Input.TextArea rows={2} maxLength={1000} />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

function ReserveForm({
  client,
  requirement,
  quick,
  onSave,
  onClose,
  saving,
}: {
  requirement: Requirement;
  client: number;
  quick: boolean;
  onSave: (data: QuickConsume) => Promise<void>;
  onClose: () => void;
  saving: boolean;
}) {
  const [form] = Form.useForm<QuickConsume>();
  const warehouse = Form.useWatch("warehouse", form);
  const condition = Form.useWatch("condition", form);
  const location = Form.useWatch("location", form);
  const [consignment, setConsignment] = useState(false);
  const lots = usePartLots(
    requirement.part,
    {
      warehouse,
      location,
      condition,
      owner: consignment ? client : "service",
      available_only: true,
      only_positive: true,
      page_size: 100,
    },
    true,
  );
  const [failedScan, setFailedScan] = useState(false);
  const scanLot = useScanField("lot", ({ id }) => {
    const lot = lots.data?.results.find((row) => row.id === id);
    setFailedScan(!lot || lots.isFetching || lots.isError);
    if (!lot || lots.isFetching || lots.isError) {
      form.setFieldValue("lot", undefined);
      form.setFields([{ name: "lot", errors: ["Проверьте партию перед подтверждением"] }]);
      notification.warning({ message: "Партия не подходит для выбранного среза" });
      return;
    }
    form.setFieldValue("lot", lot.id);
  });
  return (
    <Modal
      open
      title={quick ? "Списать сразу" : "Зарезервировать"}
      onCancel={() => {
        if (!saving) onClose();
      }}
      onOk={() => form.submit()}
      okText={quick ? "Списать сразу" : "Зарезервировать"}
      cancelText="Отмена"
      confirmLoading={saving}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          quantity: positive(requirement.free_stock)
            ? Decimal.min(requirement.outstanding, requirement.free_stock).toFixed()
            : requirement.outstanding,
        }}
        onFinish={onSave}
      >
        <Typography.Paragraph>
          {requirement.part_article} · {requirement.part_name}
        </Typography.Paragraph>
        <Form.Item label="Владелец партии">
          <Select
            aria-label="Владелец партии"
            value={consignment ? "client" : "service"}
            options={[
              { value: "service", label: "Сервис" },
              { value: "client", label: "Клиент этого заказа" },
            ]}
            onChange={(value) => {
              setConsignment(value === "client");
              form.setFieldsValue({ warehouse: undefined, location: undefined, lot: undefined });
            }}
          />
        </Form.Item>
        <Form.Item name="warehouse" label="Склад">
          <EntitySelect
            entity="warehouse"
            placeholder="Основной или склад партии"
            onChange={() => form.setFieldsValue({ location: undefined, lot: undefined })}
          />
        </Form.Item>
        <Form.Item name="location" label="Адрес источника">
          <StorageLocationSelect
            warehouse={warehouse}
            allowedKinds={["cell", "unplaced"]}
            placeholder="Все допущенные ячейки"
            onChange={() => form.setFieldValue("lot", undefined)}
          />
        </Form.Item>
        <Form.Item name="condition" label="Состояние">
          <Select
            allowClear
            placeholder="Любое"
            options={LOT_CONDITION_OPTIONS}
            onChange={() => form.setFieldValue("lot", undefined)}
          />
        </Form.Item>
        <div ref={scanLot} data-scan-target="lookup" data-scan-kind="lot">
          <Form.Item
            name="lot"
            label="Партия"
            rules={[{ required: failedScan || consignment, message: "Выберите доступную партию" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              allowClear
              placeholder={consignment ? "Выберите партию клиента" : "Автоматически по FIFO"}
              loading={lots.isFetching}
              options={lots.data?.results.map((lot) => ({
                value: lot.id,
                label: `${lot.barcode} · ${formatQuantity(lot.balance)}`,
              }))}
            />
          </Form.Item>
        </div>
        <Form.Item
          name="quantity"
          normalize={decimalInput}
          label="Количество"
          rules={[{ required: true }, quantityRule(requirement.outstanding)]}
        >
          <Input inputMode="decimal" />
        </Form.Item>
        {quick && (
          <Form.Item name="price" normalize={decimalInput} label="Цена за единицу">
            <Input inputMode="decimal" placeholder="Цена партии" />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

function CreateRequirementForm({
  onSave,
  onClose,
  saving,
}: {
  onSave: (data: RequirementWrite) => Promise<void>;
  onClose: () => void;
  saving: boolean;
}) {
  const [form] = Form.useForm<RequirementWrite>();
  return (
    <Modal
      open
      title="Новая потребность в запчасти"
      onCancel={() => {
        if (!saving) onClose();
      }}
      onOk={() => form.submit()}
      okText="Добавить потребность"
      cancelText="Отмена"
      confirmLoading={saving}
    >
      <Form form={form} layout="vertical" initialValues={{ quantity: "1" }} onFinish={onSave}>
        <Form.Item name="part" label="Номенклатура" rules={[{ required: true }]}>
          <EntitySelect entity="part" />
        </Form.Item>
        <Form.Item
          name="quantity"
          normalize={decimalInput}
          label="Количество"
          rules={[{ required: true }, quantityRule()]}
        >
          <Input inputMode="decimal" />
        </Form.Item>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function reservationState(row: Reservation): string {
  const quantities = [
    [row.reserved, "В резерве"],
    [row.issued, "Выдано"],
    [row.used, "Списано"],
    [row.returned, "Возвращено"],
    [row.scrapped, "Брак"],
    [row.released, "Резерв снят"],
  ];
  return quantities
    .filter(([quantity]) => positive(quantity))
    .map(([quantity, label]) => `${label} ${formatQuantity(quantity)}`)
    .join(" · ");
}

export function OrderRequirementsPanel({ order }: { order: RepairOrder }) {
  const { hasPermission, permissions, role } = useAuth();
  const query = useOrderRequirements(order.id);
  const mutation = useRequirementMutation(order.id);
  const [showKits, setShowKits] = useState(false);
  const [creating, setCreating] = useState(false);
  const [reserving, setReserving] = useState<{ requirement: Requirement; quick: boolean }>();
  const [acting, setActing] = useState<{
    requirement: Requirement;
    reservation: Reservation;
    operation: ReservationOperation;
  }>();
  const active = hasActivePartsWorkflow(order);
  const saving = useRef(false);
  const [purchase, setPurchase] = useState<Requirement>();
  const supply = hasPermission(PERM_VIEW_COST) && hasPermission(PERM_VIEW_PURCHASE);
  const canEdit = active && hasPermission("orders.add_orderpart");
  const canReserve =
    canEdit && (role === "technician" || role === "storekeeper" || role === "admin");
  const canDepot = active && canOperateWarehouse(role, permissions);

  async function save(request: Parameters<typeof mutation.mutateAsync>[0], onSaved: () => void) {
    if (saving.current) return;
    try {
      saving.current = true;
      await mutation.mutateAsync(request);
      onSaved();
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось изменить потребность"),
        description: "Остатки запрошены заново. Сверьте партию и количество.",
      });
      await query.refetch();
    } finally {
      saving.current = false;
    }
  }

  function renderReservations(need: Requirement) {
    return (
      <Space direction="vertical" size="small">
        {need.reservations.map((row) => {
          const actions: ReservationOperation[] = [];
          if (!need.cancelled_at && positive(row.reserved)) {
            if (canDepot) actions.push("issue");
            if (canReserve) actions.push("release");
          }
          if (!need.cancelled_at && positive(row.issued)) {
            if (canEdit) actions.push("use");
            if (canDepot) actions.push("return", "scrap", "quarantine");
          }
          return (
            <Space direction="vertical" size={0} key={row.id}>
              <Space wrap>
                <Link to={`/stock/lots/${row.lot}`}>{row.lot_barcode}</Link>
                <Link to={`/stock/locations/${row.location}`}>
                  {row.warehouse_name} / {row.location_code}
                </Link>
                {positive(row.issued) && row.repair_location && (
                  <Link to={`/stock/locations/${row.repair_location}`}>Зона ремонта</Link>
                )}
              </Space>
              <Typography.Text>{reservationState(row)}</Typography.Text>
              <Space wrap>
                {actions.map((operation) => (
                  <Button
                    key={operation}
                    size="small"
                    danger={operation === "scrap"}
                    onClick={() => setActing({ requirement: need, reservation: row, operation })}
                  >
                    {OPERATION_LABELS[operation]}
                  </Button>
                ))}
              </Space>
            </Space>
          );
        })}
      </Space>
    );
  }

  return (
    <Card
      title="Потребности и резервы"
      size="small"
      extra={
        canEdit && (
          <Space wrap>
            <Button type="link" onClick={() => setCreating(true)}>
              Добавить потребность
            </Button>
            <Button type="link" onClick={() => setShowKits(true)}>
              Выбрать комплект
            </Button>
          </Space>
        )
      }
    >
      {purchase && (
        <RequestForm
          seed={{
            parts: [
              { value: purchase.part, label: purchase.part_article + " · " + purchase.part_name },
            ],
            items: [
              {
                part: purchase.part,
                requirement: purchase.id,
                quantity: purchase.shortage,
                expected_shortage: purchase.shortage,
              },
            ],
          }}
          onClose={() => {
            setPurchase(undefined);
            void query.refetch();
          }}
          onCreated={() => {
            setPurchase(undefined);
            void query.refetch();
          }}
        />
      )}
      {showKits && <RepairKitsDialog close={() => setShowKits(false)} order={order} />}
      {query.isError && (
        <Alert
          type="error"
          message={getApiErrorDetail(query.error, "Не удалось загрузить потребности")}
        />
      )}
      {query.isSuccess && query.data.length === 0 ? (
        <span className="repair-empty">Потребностей в запчастях пока нет</span>
      ) : (
        <Table<Requirement>
          rowKey="id"
          size="small"
          loading={query.isLoading}
          dataSource={query.data}
          pagination={false}
          locale={{ emptyText: "Потребностей нет" }}
          columns={[
            {
              title: "Номенклатура",
              render: (_, need) => (
                <Space direction="vertical" size={0}>
                  <Typography.Text>
                    {need.part_article} · {need.part_name}
                  </Typography.Text>
                  {need.comment && (
                    <Typography.Text type="secondary">{need.comment}</Typography.Text>
                  )}
                  {need.cancelled_at && <Tag>Отменена</Tag>}
                </Space>
              ),
            },
            {
              title: "Обеспечение",
              render: (_, need) => (
                <div>
                  Требуется {formatQuantity(need.quantity)} · не обеспечено{" "}
                  {formatQuantity(need.outstanding)}
                  <div>
                    {(["reserved", "issued", "used"] as const)
                      .map(
                        (field, index) =>
                          ["В резерве всего", "Выдано всего", "Списано всего"][index] +
                          " " +
                          formatQuantity(
                            need.reservations
                              .reduce((sum, r) => sum.plus(r[field]), new Decimal(0))
                              .toFixed(),
                          ),
                      )
                      .join(" · ")}
                  </div>
                  <div>
                    Свободно на основном складе {formatQuantity(need.free_stock)} · ожидается{" "}
                    {formatQuantity(need.expected)}
                  </div>
                  {positive(need.shortage) && (
                    <strong>Не хватает {formatQuantity(need.shortage)}</strong>
                  )}
                  {supply &&
                    need.requests.map((req, i) => (
                      <div key={i}>
                        <Link to={"/procurement?tab=requests&request=" + req.id}>
                          Заявка №{req.id} · {req.status}
                        </Link>
                      </div>
                    ))}
                  {active &&
                    supply &&
                    hasPermission(PERM_ADD_PURCHASE) &&
                    positive(need.shortage) &&
                    !need.requests.some((r) => r.draft) && (
                      <Button size="small" onClick={() => setPurchase(need)}>
                        Заявка под заказ
                      </Button>
                    )}
                </div>
              ),
            },
            {
              title: "Распределение",
              render: (_, need) => (need.reservations.length ? renderReservations(need) : "—"),
            },
            {
              title: "",
              render: (_, need) =>
                !need.cancelled_at && (
                  <Space wrap>
                    {canReserve && positive(need.outstanding) && (
                      <>
                        <Button
                          size="small"
                          onClick={() => setReserving({ requirement: need, quick: false })}
                        >
                          Резерв
                        </Button>
                        <Button
                          size="small"
                          onClick={() => setReserving({ requirement: need, quick: true })}
                        >
                          Списать сразу
                        </Button>
                      </>
                    )}
                    {canEdit && !need.reservations.some((row) => positive(row.issued)) && (
                      <Popconfirm
                        title="Отменить потребность и освободить остаток резерва?"
                        okText="Подтвердить"
                        cancelText="Назад"
                        onConfirm={() =>
                          save({ action: "cancel", requirement: need.id }, () => undefined)
                        }
                      >
                        <Button size="small" type="link">
                          Отменить потребность
                        </Button>
                      </Popconfirm>
                    )}
                  </Space>
                ),
            },
          ]}
        />
      )}
      {creating && (
        <CreateRequirementForm
          onClose={() => setCreating(false)}
          saving={mutation.isPending}
          onSave={(payload) => save({ action: "create", payload }, () => setCreating(false))}
        />
      )}
      {reserving && (
        <ReserveForm
          client={order.client}
          {...reserving}
          onClose={() => setReserving(undefined)}
          saving={mutation.isPending}
          onSave={(payload) =>
            save(
              {
                action: reserving.quick ? "reserve-and-use" : "reserve",
                requirement: reserving.requirement.id,
                payload: { ...payload, price: payload.price || undefined },
              },
              () => setReserving(undefined),
            )
          }
        />
      )}
      {acting && (
        <ReservationActionForm
          {...acting}
          onClose={() => setActing(undefined)}
          saving={mutation.isPending}
          onSave={(payload) =>
            save(
              {
                action: "reservation",
                requirement: acting.requirement.id,
                reservation: acting.reservation.id,
                operation: acting.operation,
                payload: { ...payload, price: payload.price || undefined },
              },
              () => setActing(undefined),
            )
          }
        />
      )}
    </Card>
  );
}
