import { Alert, Button, Input, Modal, Space, Table, Upload } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useMarkingRecognition } from "@/api/hooks/useIntegrationPreview";

export function MarkingRecognitionDialog({
  close,
  search,
}: {
  close: () => void;
  search: (term: string) => void;
}) {
  const recognition = useMarkingRecognition();
  const [text, setText] = useState("");
  return (
    <Modal title="Распознать маркировку" open width={660} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle">
        <Upload
          accept=".jpg,.jpeg,.png"
          showUploadList={false}
          beforeUpload={(file) => {
            recognition.mutate(file, { onSuccess: ({ text: raw }) => setText(raw) });
            return false;
          }}
        >
          <Button loading={recognition.isPending}>Выбрать фото маркировки</Button>
        </Upload>
        {recognition.error && <Alert type="error" message={getApiErrorDetail(recognition.error)} />}
        <Input
          value={text}
          onChange={(event) => setText(event.target.value)}
          aria-label="Маркировка для поиска"
          placeholder="Проверьте или введите маркировку"
          maxLength={4000}
        />
        <Button onClick={() => search(text.trim())} disabled={!text.trim()}>
          Найти в номенклатуре
        </Button>
        {recognition.data && (
          <>
            <Alert
              type="info"
              message={`Источник: ${recognition.data.source}. Сверьте результат с маркировкой.`}
            />
            <Table
              size="small"
              rowKey={(row) => `${row.part}:${row.token}`}
              dataSource={recognition.data.candidates}
              locale={{ emptyText: "Совпадений в каталоге нет" }}
              columns={[
                { title: "Распознано", dataIndex: "token" },
                { title: "Кандидат", render: (_, row) => `${row.sku} · ${row.name}` },
                {
                  title: "",
                  render: (_, row) => (
                    <Link to={`/knowledge?part=${row.part}`} onClick={close}>
                      Случаи ремонта
                    </Link>
                  ),
                },
              ]}
            />
          </>
        )}
      </Space>
    </Modal>
  );
}
