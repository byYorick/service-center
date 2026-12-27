import { Table } from "@/components/AdaptiveTable";
import { Alert, Space, Typography } from "antd";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useLotLocations } from "@/api/hooks/useStorageLocations";
import { usePartLots } from "@/api/hooks/useStock";
import { useState } from "react";
import Decimal from "decimal.js";
import { formatQuantity } from "@/shared/quantity";

function AvailableAddresses({ lot }: { lot: number }) {
  const addresses = useLotLocations(lot);
  if (addresses.error) return <Alert type="error" message={getApiErrorDetail(addresses.error)} />;
  return (
    <Space direction="vertical">
      {addresses.data
        ?.filter((row) => row.owner_id === null && new Decimal(row.available_quantity).gt(0))
        .map((row) => (
          <Link key={row.location_id} to={`/stock/locations/${row.location_id}`}>
            {row.warehouse_name} / {row.location_code} · {formatQuantity(row.available_quantity)}
          </Link>
        ))}
    </Space>
  );
}

export function ComponentStock({ part }: { part: number }) {
  const [page, setPage] = useState(1);
  const lots = usePartLots(part, {
    owner: "service",
    available_only: true,
    only_positive: true,
    page,
  });
  return (
    <>
      <Space wrap>
        <Typography.Text strong>Свободные партии</Typography.Text>
        <Link to={`/stock?part=${part}&owner=service`}>Складской остаток</Link>
      </Space>
      {lots.error && <Alert type="error" message={getApiErrorDetail(lots.error)} />}
      <Table
        rowKey="id"
        size="small"
        loading={lots.isFetching}
        dataSource={lots.data?.results}
        locale={{ emptyText: "Свободных собственных партий нет" }}
        pagination={{
          current: page,
          total: lots.data?.count,
          pageSize: 25,
          hideOnSinglePage: true,
          onChange: setPage,
        }}
        expandable={{ expandedRowRender: (row) => <AvailableAddresses lot={row.id} /> }}
        columns={[
          {
            title: "Партия",
            render: (_, row) => <Link to={`/stock/lots/${row.id}`}>{row.barcode}</Link>,
          },
          { title: "Свободно", render: (_, row) => formatQuantity(row.balance) },
        ]}
      />
    </>
  );
}
