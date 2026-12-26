import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Input, Modal, Space, Upload } from "antd";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useMarkingRecognition } from "@/api/hooks/useIntegrationPreview";

export function MarkingRecognitionDialog({
  close,
  search,
  action = "Найти в номенклатуре",
}: {
  close: () => void;
  action?: string;
  search: (term: string) => void;
}) {
  const recognition = useMarkingRecognition();
  const [text, setText] = useState("");
  const [image, setImage] = useState("");
  useEffect(
    () => () => {
      if (image) URL.revokeObjectURL(image);
    },
    [image],
  );
  const lines = Array.from(
    new Set(
      (recognition.data?.text ?? "")
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  );
  return (
    <Modal title="Распознать маркировку" open width={660} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Upload
          accept=".jpg,.jpeg,.png"
          showUploadList={false}
          beforeUpload={(file) => {
            setImage(URL.createObjectURL(file));
            setText("");
            recognition.mutate(file, {
              onSuccess: ({ text: raw }) => setText(raw.trim().split(/\r?\n/)[0].slice(0, 80)),
            });
            return false;
          }}
        >
          <Button loading={recognition.isPending}>Выбрать фото маркировки</Button>
        </Upload>
        {image && (
          <img
            src={image}
            alt="Фото маркировки"
            style={{ width: "100%", maxHeight: 180, objectFit: "contain", background: "#f4f7fb" }}
          />
        )}
        {lines.length > 1 && (
          <Space wrap>
            {lines.slice(0, 12).map((line) => (
              <Button size="small" key={line} onClick={() => setText(line.slice(0, 80))}>
                {line.slice(0, 80)}
              </Button>
            ))}
          </Space>
        )}
        {recognition.error && <Alert type="error" message={getApiErrorDetail(recognition.error)} />}
        <Input
          value={text}
          onChange={(event) => setText(event.target.value)}
          aria-label="Маркировка для поиска"
          placeholder="Проверьте или введите маркировку"
          maxLength={80}
        />
        <Button
          onClick={() => search(text.trim())}
          disabled={!text.trim() || recognition.isPending}
        >
          {action}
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
                {
                  title: "Кандидат",
                  render: (_, row) => (
                    <Button type="link" onClick={() => setText(row.token)}>
                      {row.sku} · {row.name}
                    </Button>
                  ),
                },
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

export function ReadMarking({
  read,
  write,
}: {
  read: () => string[] | undefined;
  write: (values: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [full, setFull] = useState(false);
  return (
    <>
      <Button
        size="small"
        onClick={() => {
          setFull(false);
          setOpen(true);
        }}
      >
        Считать маркировку с фото
      </Button>
      {full && <Alert type="warning" message="Можно сохранить до 30 маркировок." />}
      {open && (
        <MarkingRecognitionDialog
          action="Добавить маркировку"
          close={() => setOpen(false)}
          search={(term) => {
            const values = read() ?? [];
            if (!values.some((v) => v.toLowerCase() === term.toLowerCase())) {
              if (values.length >= 30) setFull(true);
              else write([...values, term]);
            }
            setOpen(false);
          }}
        />
      )}
    </>
  );
}
