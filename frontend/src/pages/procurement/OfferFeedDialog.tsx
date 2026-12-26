import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Form, Modal, Space, Upload } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useOfferFeedPreview, type OfferFeedCandidate } from "@/api/hooks/useIntegrationPreview";
import { EntitySelect } from "@/components/EntitySelect";

export function OfferFeedDialog({
  close,
  review,
}: {
  close: () => void;
  review: (row: OfferFeedCandidate) => void;
}) {
  const preview = useOfferFeedPreview();
  const [file, setFile] = useState<File>();
  return (
    <Modal title="Предложения из API поставщика" open width={760} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle">
        <Form<{ supplier: number }>
          layout="vertical"
          onValuesChange={() => preview.reset()}
          onFinish={({ supplier }) => file && preview.mutate({ supplier, file })}
        >
          <Form.Item name="supplier" label="Поставщик" rules={[{ required: true }]}>
            <EntitySelect entity="supplier" />
          </Form.Item>
          <Space wrap>
            <Upload
              disabled={preview.isPending}
              maxCount={1}
              accept=".json"
              beforeUpload={(next) => {
                preview.reset();
                setFile(next);
                return false;
              }}
              onRemove={() => {
                preview.reset();
                setFile(undefined);
              }}
            >
              <Button>Выбрать JSON</Button>
            </Upload>
            <Button type="primary" htmlType="submit" disabled={!file} loading={preview.isPending}>
              Проверить выгрузку
            </Button>
          </Space>
        </Form>
        {preview.error && <Alert type="error" message={getApiErrorDetail(preview.error)} />}
        {preview.data && (
          <Table
            rowKey="row"
            dataSource={preview.data}
            size="small"
            columns={[
              { title: "Строка", dataIndex: "row" },
              {
                title: "Предложение",
                render: (_, row) =>
                  row.offer
                    ? `${row.offer.vendor_sku} · ${row.offer.part_article} · ${row.offer.unit_price} ${row.offer.currency}`
                    : row.error,
              },
              { title: "Источник", render: (_, row) => row.offer?.source },
              {
                title: "",
                render: (_, row) =>
                  row.offer && (
                    <Button onClick={() => row.offer && review(row.offer)}>
                      Открыть для сверки
                    </Button>
                  ),
              },
            ]}
          />
        )}
      </Space>
    </Modal>
  );
}
