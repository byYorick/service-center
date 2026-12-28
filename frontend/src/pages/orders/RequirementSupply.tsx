import { Space, Tag, Typography } from "antd";
import { Link } from "react-router-dom";

import type { Requirement } from "@/api/hooks/useOrderRequirements";
import { formatQuantity } from "@/shared/quantity";

import { reservationTotal, supplyStatus, supplyTone } from "./requirementSupply";

function positive(quantity: string) {
  return formatQuantity(quantity) !== "0";
}

export function RequirementSupply({
  need,
  showRequests,
}: {
  need: Requirement;
  showRequests: boolean;
}) {
  const reserved = reservationTotal(need, "reserved");
  const issued = reservationTotal(need, "issued");
  const used = reservationTotal(need, "used");
  const details = [
    positive(need.outstanding) ? `Не обеспечено ${formatQuantity(need.outstanding)}` : "",
    reserved.greaterThan(0) ? `В резерве ${formatQuantity(reserved.toFixed())}` : "",
    issued.greaterThan(0) ? `Выдано ${formatQuantity(issued.toFixed())}` : "",
    used.greaterThan(0) ? `Списано ${formatQuantity(used.toFixed())}` : "",
  ].filter(Boolean);
  return (
    <Space direction="vertical" size={0}>
      <Tag color={supplyTone(need)}>{supplyStatus(need)}</Tag>
      <Typography.Text>Требуется {formatQuantity(need.quantity)}</Typography.Text>
      {details.length > 0 && (
        <Typography.Text type="secondary">{details.join(" · ")}</Typography.Text>
      )}
      {positive(need.outstanding) && (
        <Typography.Text type="secondary">
          Свободно на основном складе {formatQuantity(need.free_stock)}
          {positive(need.expected) ? ` · ожидается ${formatQuantity(need.expected)}` : ""}
        </Typography.Text>
      )}
      {showRequests &&
        need.requests.map((request) => (
          <Link key={request.id} to={"/procurement?tab=requests&request=" + request.id}>
            Заявка №{request.id} · {request.status}
          </Link>
        ))}
    </Space>
  );
}
