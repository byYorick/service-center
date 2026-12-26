import { routeId } from "@/shared/routeId";
import { Alert, Descriptions, Space, Table, Tag, Typography } from "antd";
import type { ReactNode } from "react";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useLotLocations } from "@/api/hooks/useStorageLocations";
import { useLot } from "@/api/hooks/useLots";
import type {
  LotCondition,
  LotSource,
  MovementKind,
  StockLotDetail,
  StockMovement,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { LOT_CONDITION_LABELS, LOT_SOURCE_LABELS, MOVEMENT_KIND_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { PERM_VIEW_COST } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

function TeardownDonorPath({ lot }: { lot: StockLotDetail }) {
  const parts: ReactNode[] = [];

  if (lot.teardown != null) {
    parts.push(
      <Link key="teardown" to={`/teardowns/${lot.teardown}`}>
        Разборка #{lot.teardown}
      </Link>,
    );
  }
  if (lot.teardown_source_lot != null) {
    parts.push(
      <span key="lot">
        донор-партия{" "}
        <Link to={`/stock/lots/${lot.teardown_source_lot}`}>#{lot.teardown_source_lot}</Link>
      </span>,
    );
  }
  if (lot.teardown_source_loaner_item != null) {
    parts.push(
      <span key="loaner">
        донор-подмена{" "}
        <Link to={`/loaners/${lot.teardown_source_loaner_item}`}>
          #{lot.teardown_source_loaner_item}
        </Link>
      </span>,
    );
  }

  if (parts.length === 0) {
    return <Typography.Text type="secondary">{lot.source_ref || "—"}</Typography.Text>;
  }

  return <Space split="·">{parts}</Space>;
}

export function LotDetailPage() {
  const { id } = useParams();
  const lotId = routeId(id);
  const lotQuery = useLot(lotId);
  const locations = useLotLocations(lotId);
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);

  if (!lotId) return <Alert type="error" showIcon message="Некорректный идентификатор партии" />;
  if (lotQuery.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(lotQuery.error, "Не удалось загрузить партию")}
      />
    );
  }

  const lot = lotQuery.data;

  const movementColumns: ColumnsType<StockMovement> = [
    {
      title: "Дата",
      dataIndex: "created_at",
      key: "created_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Вид",
      dataIndex: "kind",
      key: "kind",
      render: (v: MovementKind) => MOVEMENT_KIND_LABELS[v] ?? v,
    },
    {
      title: "Склад",
      dataIndex: "warehouse_name",
      key: "warehouse_name",
    },
    {
      title: "Адрес",
      dataIndex: "location_code",
      render: (code: string, row) => <Link to={`/stock/locations/${row.location}`}>{code}</Link>,
    },
    {
      title: "Владелец",
      dataIndex: "owner",
      key: "owner",
      render: (v: number | null) => (v == null ? "Сервис" : `#${v}`),
    },
    {
      title: "Количество",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Документ",
      dataIndex: "document_ref",
      key: "document_ref",
      render: (v: string) => v || "—",
    },
    {
      title: "Комментарий",
      dataIndex: "comment",
      key: "comment",
      ellipsis: true,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Партия {lot?.barcode || (lotId ? `#${lotId}` : "")}
        </Typography.Title>
        <Space wrap>
          {lot ? <PrintLabelButton template="lot" objectId={lot.id} /> : null}
          <Link to="/stock">← К остаткам</Link>
        </Space>
      </Space>

      <Descriptions
        bordered
        size="small"
        column={{ xs: 1, sm: 2 }}
        style={{ overflowWrap: "anywhere" }}
      >
        <Descriptions.Item label="Номенклатура">
          {lot
            ? `${lot.part_article ?? ""} ${lot.part_name ?? ""}`.trim() || `ID ${lot.part}`
            : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Состояние">
          {lot ? (
            <Tag>{LOT_CONDITION_LABELS[lot.condition as LotCondition] ?? lot.condition}</Tag>
          ) : (
            "—"
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Источник">
          {lot ? (LOT_SOURCE_LABELS[lot.source as LotSource] ?? lot.source) : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Продажа">
          {lot == null ? (
            "—"
          ) : lot.is_sellable === false || lot.source === "client" ? (
            <Tag color="orange">Давальческая · не для продажи</Tag>
          ) : (
            <Tag color="success">Можно продавать</Tag>
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Документ-основание">{lot?.source_ref || "—"}</Descriptions.Item>
        {lot?.source === "teardown" ? (
          <Descriptions.Item label="Путь до донора" span={2}>
            <TeardownDonorPath lot={lot} />
          </Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Поступление">
          {lot ? dayjs(lot.received_at).format("DD.MM.YYYY HH:mm") : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Остаток">
          {lot ? formatQuantity(lot.balance) : "—"}
        </Descriptions.Item>
        {canViewCost ? (
          <Descriptions.Item label="Себестоимость">
            {lot?.unit_cost != null ? formatMoney(lot.unit_cost) : "—"}
          </Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Цена партии">
          {lot?.sale_price != null ? formatMoney(lot.sale_price) : "из номенклатуры"}
        </Descriptions.Item>
        <Descriptions.Item label="Комментарий" span={2}>
          {lot?.note || "—"}
        </Descriptions.Item>
      </Descriptions>
      <section aria-label="Остатки по адресам">
        <Typography.Title level={4}>Остатки по адресам</Typography.Title>
        <Table
          scroll={{ x: 640 }}
          size="small"
          rowKey={(row) => `${row.location_id}:${row.owner_id ?? ""}`}
          dataSource={locations.data}
          loading={locations.isFetching}
          pagination={false}
          locale={{ emptyText: "Нет остатков по адресам" }}
          columns={[
            { title: "Склад", dataIndex: "warehouse_name" },
            {
              title: "Адрес",
              render: (_, row) => (
                <Link to={`/stock/locations/${row.location_id}`}>{row.location_code}</Link>
              ),
            },
            { title: "Владелец", render: (_, row) => row.owner_name ?? "Сервис" },
            { title: "Количество", render: (_, row) => formatQuantity(row.quantity) },
            { title: "Свободно", render: (_, row) => formatQuantity(row.available_quantity) },
            {
              title: "Допуск",
              render: (_, row) =>
                row.location_kind === "quarantine" ? (
                  <Tag color="warning">Карантин</Tag>
                ) : row.location_kind === "repair" ? (
                  "Выдано в ремонт"
                ) : (
                  "Допущено"
                ),
            },
          ]}
        />
      </section>

      <div>
        <Typography.Title level={5}>Текущее размещение</Typography.Title>
        <Table
          scroll={{ x: 640 }}
          size="small"
          rowKey={(row) => `${row.warehouse_id}-${row.owner_id ?? "service"}`}
          loading={lotQuery.isLoading}
          dataSource={lot?.placements ?? []}
          pagination={false}
          columns={[
            { title: "Склад", dataIndex: "warehouse_name", key: "warehouse_name" },
            {
              title: "Владелец",
              dataIndex: "owner_name",
              key: "owner_name",
              render: (v: string | null) => v ?? "Сервис",
            },
            {
              title: "Количество",
              dataIndex: "quantity",
              key: "quantity",
              render: (v: string) => formatQuantity(v),
            },
          ]}
          locale={{ emptyText: "Нет размещений с остатком" }}
        />
      </div>

      <div>
        <Typography.Title level={5}>История движений</Typography.Title>
        <Table<StockMovement>
          scroll={{ x: 950 }}
          size="small"
          rowKey="id"
          loading={lotQuery.isLoading}
          columns={movementColumns}
          dataSource={(lot?.movements ?? []) as StockMovement[]}
          pagination={false}
          locale={{ emptyText: "Движений пока нет" }}
        />
      </div>
    </Space>
  );
}
