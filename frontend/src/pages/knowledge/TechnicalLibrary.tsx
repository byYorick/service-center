import {
  Alert,
  Button,
  Card,
  Checkbox,
  Input,
  Modal,
  Pagination,
  Select,
  Space,
  Tag,
  Typography,
} from "antd";
import { useEffect, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  libraryBlob,
  useImportLibrary,
  useLibrary,
  type DocumentRow,
} from "@/api/hooks/useLibrary";
import { useAuth } from "@/auth/useAuth";
import { EquipmentSelect } from "@/pages/equipment/EquipmentSelect";
import { notification } from "@/shared/feedback";

const kinds = [
  "Сервис и ремонт",
  "Опыт ремонта",
  "Общая диагностика",
  "Сервисное руководство",
  "Диагностика",
  "Схемы",
  "Фото и схемы",
  "Техническая документация",
  "Эксплуатация и монтаж",
  "Документ",
  "Ссылка",
].map((value) => ({ value, label: value }));

function ImportDialog({ close }: { close: () => void }) {
  const upload = useImportLibrary();
  const [model, setModel] = useState<number | null>(null);
  const [file, setFile] = useState<File>();
  const [rights, setRights] = useState(false);
  const [kind, setKind] = useState<string>();
  const [source, setSource] = useState("");
  const large = file && file.size > 20 * 1024 * 1024;
  function submit() {
    if (!file || !rights || large) return;
    const body = new FormData();
    body.set("file", file);
    body.set("rights_confirmed", "true");
    if (model) body.set("model", String(model));
    if (kind) body.set("kind", kind);
    if (source.trim()) body.set("source", source.trim());
    upload.mutate(body, {
      onSuccess: ({ created, restored, duplicates, skipped }) => {
        notification.success({
          message: `Добавлено ${created}, восстановлено ${restored}, дублей ${duplicates}, пропущено ${skipped}`,
        });
        close();
      },
    });
  }
  return (
    <Modal
      title="Импорт документации"
      open
      onCancel={close}
      closable={!upload.isPending}
      maskClosable={!upload.isPending}
      cancelButtonProps={{ disabled: upload.isPending }}
      okText="Импортировать"
      onOk={submit}
      confirmLoading={upload.isPending}
      okButtonProps={{ disabled: !file || !rights || Boolean(large) }}
    >
      <Space direction="vertical" style={{ width: "100%" }}>
        <Typography.Text>
          ZIP, PDF, TXT до 20 МиБ или JPEG, PNG до 10 МиБ. Для больших архивов используйте серверный
          импорт из storage/knowledge/import/.
        </Typography.Text>
        <input
          type="file"
          aria-label="Документ или архив"
          accept=".zip,.pdf,.txt,.png,.jpeg,.jpg"
          style={{ maxWidth: "100%" }}
          onChange={(e) => setFile(e.target.files?.[0])}
        />
        {large && (
          <Alert type="warning" message="Файл больше 20 МиБ. Используйте серверный импорт." />
        )}
        <EquipmentSelect
          path="equipment-models"
          placeholder="Привязать к модели (необязательно)"
          value={model}
          onChange={setModel}
        />
        <Select
          allowClear
          placeholder="Тип из каталога или выбрать для всех"
          style={{ width: "100%" }}
          options={kinds}
          value={kind}
          onChange={setKind}
        />
        <Input
          placeholder="Ссылка на источник, если её нет в каталоге"
          value={source}
          onChange={(e) => setSource(e.target.value)}
        />
        <Checkbox checked={rights} onChange={(e) => setRights(e.target.checked)}>
          Подтверждаю право хранить и использовать все выбранные материалы
        </Checkbox>
        {upload.isError && (
          <Alert
            type="error"
            message={getApiErrorDetail(upload.error, "Не удалось импортировать файлы")}
          />
        )}
      </Space>
    </Modal>
  );
}

function DocumentActions({ row }: { row: DocumentRow }) {
  const [preview, setPreview] = useState<string>();
  const [loading, setLoading] = useState(false);
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );
  async function open(inline: boolean) {
    setLoading(true);
    try {
      const url = await libraryBlob(row);
      if (inline) {
        setPreview(url);
        return;
      }
      const link = document.createElement("a");
      link.href = url;
      link.download = row.filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch {
      notification.error({
        message: "Не удалось открыть документ. Проверьте доступ и целостность файла.",
      });
    } finally {
      setLoading(false);
    }
  }
  return (
    <Space wrap>
      {row.filename.toLowerCase().endsWith(".pdf") && (
        <Button disabled={loading} onClick={() => void open(true)}>
          Просмотр PDF
        </Button>
      )}
      {row.filename && (
        <Button loading={loading} onClick={() => void open(false)}>
          Скачать
        </Button>
      )}
      {row.source && (
        <a href={row.source} target="_blank" rel="noopener noreferrer">
          Источник
        </a>
      )}
      {preview && (
        <Modal
          title={row.title}
          width="90vw"
          open
          onCancel={() => setPreview(undefined)}
          footer={null}
        >
          <iframe
            title={row.title}
            src={preview}
            style={{ width: "100%", height: "72vh", border: 0 }}
          />
        </Modal>
      )}
    </Space>
  );
}

export function TechnicalLibrary({
  initialModel = null,
  inOrder = false,
}: {
  initialModel?: number | null;
  inOrder?: boolean;
}) {
  const { role } = useAuth();
  const [model, setModel] = useState(initialModel);
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<string>();
  const [page, setPage] = useState(1);
  const [local, setLocal] = useState(false);
  const [dialog, setDialog] = useState(false);
  const docs = useLibrary({ q, model, kind, page, local });
  return (
    <Space direction="vertical" style={{ width: "100%" }} size="middle">
      {inOrder && !initialModel && (
        <Typography.Text type="secondary">
          Модель не выбрана. Доступен поиск по всей библиотеке.
        </Typography.Text>
      )}
      <Input
        allowClear
        maxLength={150}
        placeholder="Модель, компонент или код ошибки"
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setPage(1);
        }}
      />
      <Space wrap>
        <div style={{ width: 230 }}>
          <EquipmentSelect
            path="equipment-models"
            placeholder="Все модели"
            value={model}
            onChange={(v) => {
              setModel(v);
              setPage(1);
            }}
          />
        </div>
        <Select
          style={{ width: 235 }}
          placeholder="Все типы документов"
          options={kinds}
          allowClear
          value={kind}
          onChange={(v) => {
            setKind(v);
            setPage(1);
          }}
        />
        <Checkbox
          checked={local}
          onChange={(e) => {
            setLocal(e.target.checked);
            setPage(1);
          }}
        >
          Только с файлами
        </Checkbox>
        {role === "admin" && !inOrder && (
          <Button type="primary" onClick={() => setDialog(true)}>
            Загрузить документы
          </Button>
        )}
      </Space>
      {docs.isError && <Alert type="error" message={getApiErrorDetail(docs.error)} />}
      {docs.isFetching && <Typography.Text>Загрузка…</Typography.Text>}
      {docs.data && (
        <Typography.Text type="secondary">
          {docs.data.count
            ? `Найдено документов — ${docs.data.count}`
            : "Документов по этим условиям нет"}
        </Typography.Text>
      )}
      {docs.data?.results.map((row) => (
        <Card key={row.id} size="small">
          <Space direction="vertical" style={{ width: "100%", overflowWrap: "anywhere" }}>
            <Typography.Text strong>{row.title}</Typography.Text>
            <Space wrap>
              <Tag color="blue">{row.kind}</Tag>
              {row.category && <Tag>{row.category}</Tag>}
              {row.filename
                ? `${row.filename.split(".").pop()?.toUpperCase()} · ${Math.ceil(row.size / 1024)} КиБ`
                : "Только ссылка"}
              {model && (
                <Tag>
                  {row.equipment_models.includes(model)
                    ? "Привязан к модели"
                    : "Совпадение по названию"}
                </Tag>
              )}
            </Space>
            {row.page_hints && (
              <Typography.Text type="secondary">
                Поиск по страницам PDF — {row.page_hints}
              </Typography.Text>
            )}
            {row.codes && <Typography.Text type="secondary">Коды — {row.codes}</Typography.Text>}
            <DocumentActions row={row} />
          </Space>
        </Card>
      ))}
      <Pagination
        current={page}
        total={docs.data?.count}
        pageSize={25}
        onChange={setPage}
        showSizeChanger={false}
        hideOnSinglePage
      />
      {dialog && <ImportDialog close={() => setDialog(false)} />}
    </Space>
  );
}
