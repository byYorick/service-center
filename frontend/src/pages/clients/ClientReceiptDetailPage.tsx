import { Table } from "@/components/AdaptiveTable";
import { routeId } from "@/shared/routeId";
import { Alert, Descriptions, Space, Spin, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useClientReceipt } from "@/api/hooks/useClientReceipts";
import type { ClientReceiptItem, LotCondition } from "@/api/types";
import { CLIENT_RECEIPT_STATUS_LABELS, LOT_CONDITION_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

export function ClientReceiptDetailPage() {
  const { id, receiptId } = useParams();
  const clientId = routeId(id);
  const validReceipt = clientId ? routeId(receiptId) : undefined;
  const receiptQuery = useClientReceipt(validReceipt);

  if (!validReceipt) {
    return <Alert type="error" showIcon message="Некорректный идентификатор прихода" />;
  }

  if (receiptQuery.isLoading) {
    return <Spin />;
  }

  if (receiptQuery.isError || !receiptQuery.data) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(receiptQuery.error, "Не удалось загрузить приход")}
      />
    );
  }

  const receipt = receiptQuery.data;
  if (receipt.client !== clientId)
    return <Alert type="error" showIcon message="Приход относится к другому клиенту" />;

  const columns: ColumnsType<ClientReceiptItem> = [
    { title: "Артикул", dataIndex: "part_article", key: "part_article" },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Цена клиента",
      dataIndex: "client_unit_price",
      key: "client_unit_price",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Состояние",
      dataIndex: "condition",
      key: "condition",
      render: (v: ClientReceiptItem["condition"]) => LOT_CONDITION_LABELS[v as LotCondition] ?? v,
    },
    {
      title: "Партия",
      dataIndex: "lot",
      key: "lot",
      render: (v: number | null) => (v != null ? <Link to={`/stock/lots/${v}`}>{v}</Link> : "—"),
    },
    { title: "Заметка", dataIndex: "note", key: "note", ellipsis: true },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space>
        <Link to={`/clients/${clientId}?tab=stock`}>← К складу клиента</Link>
      </Space>
      <Space align="center" wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Приход давальческих #{receipt.id}
        </Typography.Title>
        <Tag color={receipt.status === "posted" ? "success" : "processing"}>
          {CLIENT_RECEIPT_STATUS_LABELS[receipt.status] ?? receipt.status}
        </Tag>
      </Space>

      <Descriptions bordered size="small" column={{ xs: 1, sm: 2 }}>
        <Descriptions.Item label="Клиент">
          <Link to={`/clients/${receipt.client}`}>{receipt.client_name}</Link>
        </Descriptions.Item>
        <Descriptions.Item label="Склад">{receipt.warehouse_name}</Descriptions.Item>
        <Descriptions.Item label="Документ клиента">
          {receipt.document_number || "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Дата">
          {dayjs(receipt.date).format("DD.MM.YYYY")}
        </Descriptions.Item>
        <Descriptions.Item label="Проведён">
          {receipt.posted_at ? dayjs(receipt.posted_at).format("DD.MM.YYYY HH:mm") : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Комментарий">{receipt.comment || "—"}</Descriptions.Item>
      </Descriptions>

      <Table<ClientReceiptItem>
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={receipt.items}
        pagination={false}
        locale={{ emptyText: "Нет позиций" }}
      />
    </Space>
  );
}
