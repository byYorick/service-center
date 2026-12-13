import { useState } from "react";
import { Button, Card, Col, Row, Space, Tag, Typography } from "antd";
import { Link } from "react-router-dom";
import { useAuth } from "@/auth/useAuth";
import {
  REPORT_GROUP_LABELS,
  REPORT_METAS,
  reportPath,
  type ReportGroup,
  VIEW_COST_PERM,
} from "./reportMeta";

import { ElectronicsReportDialog } from "./ElectronicsReportDialog";

const GROUP_ORDER: ReportGroup[] = ["operational", "financial", "warehouse", "client"];

/**
 * Каталог отчётов. Пункты с себестоимостью скрыты без view_cost (BR-39).
 */
export function ReportsPage() {
  const { hasPermission } = useAuth();
  const [electronics, setElectronics] = useState(false);
  const canViewCost = hasPermission(VIEW_COST_PERM);

  const visible = REPORT_METAS.filter((meta) => !meta.requiresViewCost || canViewCost);

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          Отчёты
        </Typography.Title>
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Выберите отчёт, укажите период и при необходимости выгрузите Excel. Суммы и маржа только с
          сервера.
        </Typography.Paragraph>
      </div>

      {canViewCost && (
        <Button onClick={() => setElectronics(true)}>Аналитика ремонтов и склада</Button>
      )}
      {electronics && canViewCost && (
        <ElectronicsReportDialog close={() => setElectronics(false)} />
      )}
      {GROUP_ORDER.map((group) => {
        const items = visible.filter((meta) => meta.group === group);
        if (items.length === 0) {
          return null;
        }
        return (
          <div key={group}>
            <Typography.Title level={5}>{REPORT_GROUP_LABELS[group]}</Typography.Title>
            <Row gutter={[16, 16]}>
              {items.map((meta) => (
                <Col key={meta.name} xs={24} sm={12} lg={8}>
                  <Link to={reportPath(meta.name)} style={{ display: "block", height: "100%" }}>
                    <Card hoverable size="small" style={{ height: "100%" }}>
                      <Space direction="vertical" size={4} style={{ width: "100%" }}>
                        <Space wrap>
                          <Typography.Text strong>{meta.title}</Typography.Text>
                          {meta.requiresViewCost ? <Tag color="gold">себестоимость</Tag> : null}
                          {meta.requiresClient ? <Tag>клиент</Tag> : null}
                        </Space>
                        <Typography.Text type="secondary" style={{ fontSize: 13 }}>
                          {meta.description}
                        </Typography.Text>
                      </Space>
                    </Card>
                  </Link>
                </Col>
              ))}
            </Row>
          </div>
        );
      })}

      {!canViewCost ? (
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Отчёты с себестоимостью и маржой скрыты: нет права {VIEW_COST_PERM} (BR-39).
        </Typography.Paragraph>
      ) : null}
    </Space>
  );
}
