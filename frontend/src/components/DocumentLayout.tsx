import { Col, Row } from "antd";
import type { ReactNode } from "react";

export function DocumentLayout({ children, summary }: { children: ReactNode; summary: ReactNode }) {
  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} lg={16}>
        {children}
      </Col>
      <Col xs={24} lg={8}>
        {summary}
      </Col>
    </Row>
  );
}
