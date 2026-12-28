import { Table } from "@/components/AdaptiveTable";
import { Charges } from "./Charges";
import { routeId } from "@/shared/routeId";
import { DocumentLayout } from "@/components/DocumentLayout";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useDeletePurchase,
  usePostPurchase,
  usePurchase,
  useUpdatePurchase,
  useVoidPurchase,
} from "@/api/hooks/usePurchases";
import type { LotCondition, Purchase, PurchaseItem, PurchaseItemWrite } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { LOT_CONDITION_LABELS, PURCHASE_STATUS_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import {
  PERM_ADD_PURCHASE,
  PERM_CHANGE_PURCHASE,
  PERM_DELETE_PURCHASE,
  PERM_VIEW_COST,
  PERM_VOID_DOCUMENT,
} from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import {
  type HeaderFormValues,
  purchasePayload,
  purchaseEstimate,
  packLabel,
} from "./purchaseForms";
import { PurchaseHeaderFields } from "./PurchaseHeaderFields";
import { useInvoiceCheck } from "./useInvoiceCheck";
import { PurchaseDraftLines } from "./PurchaseDraftFields";
import { PurchaseLabels } from "./PurchaseLabels";
import { PurchaseLeaveGuard } from "./PurchaseLeaveGuard";
import { PurchasePlacementPanel } from "./PurchasePlacementPanel";
import { NewPurchasePage } from "./NewPurchasePage";
import "./PurchasePlacement.css";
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

function ExistingPurchasePage({ purchaseId }: { purchaseId: number }) {
  const navigate = useNavigate();
  const { state } = useLocation();
  const listUrl =
    "/purchases" +
    (typeof state?.filters === "string" && state.filters.startsWith("?") ? state.filters : "");
  const leaving = useRef(false);
  const [changed, setChanged] = useState(false);
  const [labels, setLabels] = useState(false);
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

  const purchase = purchaseQuery.data;
  const isDraft = purchase?.status === "draft";
  const linkedRequest = purchase?.items.find((item) => item.request_id != null)?.request_id;
  const canEditDraft = isDraft && canChange && linkedRequest == null;
  const canPlace = isDraft && canChange;
  const isPosted = purchase?.status === "posted";

  const [pendingLine, setPendingLine] = useState(false);
  const [headerForm] = Form.useForm<HeaderFormValues>();
  const supplierId = Form.useWatch("supplier", headerForm);
  const invoice = useInvoiceCheck(headerForm, canEditDraft ? supplierId : undefined, purchaseId);
  const [draftItems, setDraftItems] = useState<PurchaseItemWrite[]>([]);
  const [voidOpen, setVoidOpen] = useState(false);
  const [voidReason, setVoidReason] = useState("");

  const dirty = canPlace && (pendingLine || changed);
  const busy =
    updatePurchase.isPending ||
    postPurchase.isPending ||
    deletePurchase.isPending ||
    voidPurchase.isPending;
  const fees = purchase?.charges;
  const mustReview =
    !!fees && (fees.errors.length > 0 || !!(dirty && (+fees.discount || +fees.freight)));
  const amount = canViewCost ? (dirty ? purchaseEstimate(draftItems) : purchase?.total) : null;
  const count = canEditDraft ? draftItems.length : purchase?.items.length;
  useEffect(() => {
    if (!purchase || !canPlace || dirty) {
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
        pack_size: item.pack_size,
        condition: item.condition,
        quantity: item.quantity,
        unit_cost: item.unit_cost ?? "0",
        sale_price: item.sale_price,
        reserved_for_order: item.reserved_for_order,
        placements: (item.placements ?? []).map((row) => ({
          location: row.location,
          quantity: row.quantity,
        })),
      })),
    );
  }, [purchase, canPlace, headerForm, dirty]);

  const saveDraft = async () => {
    if (pendingLine) {
      notification.warning({ message: "Сначала добавьте позицию или завершите её редактирование" });
      return false;
    }
    if (!canPlace) return false;
    if (draftItems.length === 0) {
      notification.error({ message: "В документе должна быть хотя бы одна позиция" });
      return false;
    }
    const header = canEditDraft
      ? await headerForm.validateFields().catch(() => null)
      : {
          supplier: purchase?.supplier ?? 0,
          date: purchase?.date,
          document_number: purchase?.document_number,
          comment: purchase?.comment,
        };
    if (!header || !header.supplier) return false;
    try {
      await updatePurchase.mutateAsync(purchasePayload(header, draftItems));
      setChanged(false);
      notification.success({ message: "Черновик сохранён" });
      return true;
    } catch (error) {
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось сохранить"),
        });
      }
      return false;
    }
  };

  const onPost = async () => {
    if (busy || (canPlace && dirty && !(await saveDraft()))) return;
    try {
      await postPurchase.mutateAsync(purchaseId);
      notification.success({ message: "Закупка проведена" });
      setLabels(true);
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось провести"),
      });
    }
  };

  const onVoid = async () => {
    if (!voidReason.trim() || busy) return;
    try {
      await voidPurchase.mutateAsync({
        id: purchaseId,
        reason: voidReason.trim(),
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
      leaving.current = true;
      navigate(listUrl, { replace: true });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось удалить"),
      });
    }
  };

  const itemColumns: ColumnsType<PurchaseItem> = [
    {
      title: "Артикул",
      key: "article",
      render: (_, row) => row.part_article,
    },
    {
      title: "Наименование",
      key: "name",
      render: (_, row) => row.part_name,
    },
    {
      title: "Состояние",
      dataIndex: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      render: (v: string, row) => (
        <>
          {formatQuantity(v).replace(".", ",")} {row.part_unit}
          {row.pack_size && (
            <span className="purchase-pack-note">{packLabel(v, row.pack_size, row.part_unit)}</span>
          )}
        </>
      ),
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
        if (row.reserved_for_order_number) {
          return (
            <Link to={"/orders/" + row.reserved_for_order + "?tab=work"}>
              {row.reserved_for_order_number}
            </Link>
          );
        }
        if (row.reserved_for_order != null) {
          return `#${row.reserved_for_order}`;
        }
        return "—";
      },
    },
    {
      title: "Размещение",
      key: "placements",
      render: (_, row) =>
        row.placements?.length
          ? row.placements
              .map((item) => `${item.location_code}: ${formatQuantity(item.quantity)}`)
              .join(", ")
          : "Без размещения",
    },
    {
      title: "Партия",
      key: "lot",
      render: (_, row) =>
        row.lot != null ? <Link to={`/stock/lots/${row.lot}`}>{row.lot}</Link> : "—",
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
    <Spin spinning={purchaseQuery.isLoading || busy}>
      <PurchaseLeaveGuard dirty={dirty} leaving={leaving} />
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
          <Link to={listUrl}>← К списку</Link>
        </Space>

        {purchase ? (
          <DocumentLayout
            summary={
              <>
                {canEditDraft ? (
                  <Card size="small" title={dirty ? "Есть изменения" : "Черновик"}>
                    <div>Позиций в документе · {count}</div>
                    {amount != null && (
                      <div>
                        К оплате · <strong>{formatMoney(amount)}</strong>
                      </div>
                    )}
                    <Typography.Text type="secondary">
                      До проведения остатки и касса не меняются.
                    </Typography.Text>
                  </Card>
                ) : (
                  <TotalsPanel purchase={purchase} canViewCost={canViewCost} />
                )}
              </>
            }
          >
            {canEditDraft ? (
              <Form form={headerForm} layout="vertical" onValuesChange={() => setChanged(true)}>
                <PurchaseHeaderFields
                  invoice={invoice}
                  hasLines={draftItems.length > 0 || pendingLine}
                  original={purchase}
                />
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
                {purchase.void_reason && (
                  <Descriptions.Item label="Причина отмены" span={2}>
                    {purchase.void_reason}
                  </Descriptions.Item>
                )}
                <Descriptions.Item label="Комментарий" span={2}>
                  {purchase.comment || "—"}
                </Descriptions.Item>
              </Descriptions>
            )}
          </DocumentLayout>
        ) : null}

        <Space wrap>
          {linkedRequest != null && (
            <Link to={"/procurement?tab=requests&request=" + linkedRequest}>
              Заявка №{linkedRequest}
            </Link>
          )}
          {canPlace ? (
            <Button
              disabled={busy || invoice.checking || pendingLine || !draftItems.length}
              loading={updatePurchase.isPending}
              onClick={() => void saveDraft()}
            >
              Сохранить
            </Button>
          ) : null}
          {isDraft && canChange ? (
            <Popconfirm
              title="Провести закупку?"
              description={
                <div style={{ maxWidth: "min(320px,70vw)" }}>
                  На склад поступят позиции закупки ({count}).{" "}
                  {amount === "0.00"
                    ? "Кассовой операции не будет."
                    : amount
                      ? "Из кассы будет списано " + formatMoney(amount) + "."
                      : "При ненулевой сумме будет расход по кассе."}
                  {dirty && " Сначала будут сохранены изменения."} После проведения документ можно
                  только отменить.
                </div>
              }
              onConfirm={() => void onPost()}
              okText="Провести"
              cancelText="Отмена"
            >
              <Button
                type="primary"
                loading={postPurchase.isPending || updatePurchase.isPending}
                disabled={
                  mustReview ||
                  busy ||
                  (canPlace && (!draftItems.length || invoice.checking || pendingLine))
                }
              >
                Провести
              </Button>
            </Popconfirm>
          ) : null}
          {isDraft && canDelete ? (
            <Popconfirm
              title="Удалить черновик?"
              description={
                "Черновик №" +
                purchaseId +
                " и его строки будут удалены без возможности восстановления. Склад и касса не изменятся."
              }
              onConfirm={() => void onDelete()}
              okText="Удалить"
              cancelText="Отмена"
              okButtonProps={{ danger: true }}
            >
              <Button danger disabled={busy} loading={deletePurchase.isPending}>
                Удалить
              </Button>
            </Popconfirm>
          ) : null}
          {isPosted && canVoid ? (
            <Button danger onClick={() => setVoidOpen(true)}>
              Отменить проведение
            </Button>
          ) : null}
          {isPosted ? <Button onClick={() => setLabels(true)}>Печать этикеток</Button> : null}
        </Space>

        {fees &&
          (!dirty ? (
            <Charges
              data={fees}
              busy={busy}
              save={isDraft && canChange ? updatePurchase.mutateAsync : undefined}
            />
          ) : mustReview ? (
            <p>Сохраните позиции и проверьте распределение перед проведением.</p>
          ) : null)}
        {canEditDraft ? (
          <PurchaseDraftLines
            supplierId={supplierId}
            onPending={setPendingLine}
            items={draftItems}
            pending={pendingLine}
            setItems={(value) => {
              setChanged(true);
              setDraftItems(value);
            }}
            initialUnits={Object.fromEntries(
              (purchase?.items ?? []).map((item) => [item.part, item.part_unit]),
            )}
            showCost={canViewCost}
            initialOrders={Object.fromEntries(
              (purchase?.items ?? []).flatMap((row) =>
                row.reserved_for_order && row.reserved_for_order_number
                  ? [[row.reserved_for_order, row.reserved_for_order_number]]
                  : [],
              ),
            )}
            initialLabels={Object.fromEntries(
              (purchase?.items ?? []).map((item) => [
                item.part,
                [item.part_article, item.part_name].filter(Boolean).join(" — "),
              ]),
            )}
          />
        ) : null}
        {canPlace ? (
          <PurchasePlacementPanel
            items={draftItems}
            labels={Object.fromEntries(
              (purchase?.items ?? []).map((item) => [
                item.part,
                [item.part_article, item.part_name].filter(Boolean).join(" — "),
              ]),
            )}
            units={Object.fromEntries(
              (purchase?.items ?? []).map((item) => [item.part, item.part_unit]),
            )}
            disabled={busy}
            onChange={(next) => {
              setChanged(true);
              setDraftItems(next);
            }}
          />
        ) : null}
        {!canEditDraft ? (
          <Table
            rowKey="id"
            size="middle"
            pagination={false}
            loading={purchaseQuery.isFetching}
            columns={itemColumns}
            dataSource={purchase?.items ?? []}
            locale={{ emptyText: "Нет позиций" }}
          />
        ) : null}

        {labels && purchase && isPosted && (
          <PurchaseLabels
            purchase={purchase}

            close={() => setLabels(false)}
          />
        )}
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
          cancelText="Назад"
          okButtonProps={{ danger: true, disabled: !voidReason.trim() }}
          destroyOnHidden
        >
          <Typography.Paragraph>
            Приход на склад будет отменён.{" "}
            {purchase?.cash_transaction_id
              ? "По кассе будет создана обратная операция."
              : "Кассовой операции не будет."}{" "}
            Если партия уже частично израсходована — отмена будет отклонена.
          </Typography.Paragraph>
          <Input.TextArea
            rows={3}
            aria-label="Причина отмены"
            maxLength={500}
            showCount
            placeholder="Укажите причину отмены"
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

  const purchaseId = routeId(id);
  if (!purchaseId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор закупки" />;
  }

  return <ExistingPurchasePage key={purchaseId} purchaseId={purchaseId} />;
}
