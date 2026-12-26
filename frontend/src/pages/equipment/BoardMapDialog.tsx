import { Table } from "@/components/AdaptiveTable";
import {
  Alert,
  Button,
  Checkbox,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Spin,
  Upload,
} from "antd";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useBoardImage,
  useBoardMarkerCreate,
  useBoardMarkers,
  useBoardPhotos,
  useBoardPhotoUpload,
  type BoardMarker,
  type BoardMarkerWrite,
  type BoardPhoto,
  type BoardPhotoWrite,
} from "@/api/hooks/useBoardMap";
import { useTechnicalList } from "@/api/hooks/useDiagnostics";
import { EntitySelect } from "@/components/EntitySelect";

function PhotoForm({ board, done }: { board: number; done: (photo: BoardPhoto) => void }) {
  const upload = useBoardPhotoUpload(board);
  const [file, setFile] = useState<File>();
  return (
    <Form<Omit<BoardPhotoWrite, "file">>
      layout="vertical"
      onFinish={(fields) => file && upload.mutate({ ...fields, file }, { onSuccess: done })}
    >
      {upload.isError && <Alert type="error" message={getApiErrorDetail(upload.error)} />}
      <Form.Item label="Источник фото" name="source" rules={[{ required: true, whitespace: true }]}>
        <Input maxLength={255} />
      </Form.Item>
      <Form.Item name="confirmed" valuePropName="checked">
        <Checkbox>Подтверждаю право на фото и отсутствие данных клиента</Checkbox>
      </Form.Item>
      <Space wrap>
        <Upload
          accept=".jpg,.jpeg,.png"
          maxCount={1}
          beforeUpload={(next) => {
            setFile(next);
            return false;
          }}
          onRemove={() => {
            setFile(undefined);
          }}
        >
          <Button>Выбрать фото</Button>
        </Upload>
        <Button htmlType="submit" disabled={!file} loading={upload.isPending}>
          Добавить версию фото
        </Button>
      </Space>
    </Form>
  );
}

function PhotoCanvas({
  photo,
  blob,
  markers,
  pick,
}: {
  photo: BoardPhoto;
  blob: Blob;
  markers: BoardMarker[];
  pick?: (x: string, y: string) => void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const scale = Math.min(1, 780 / photo.width, 900 / photo.height);
  const width = Math.max(1, Math.round(photo.width * scale));
  const height = Math.max(1, Math.round(photo.height * scale));
  useEffect(() => {
    const ctx = canvas.current?.getContext("2d");
    if (!ctx) return;
    const url = URL.createObjectURL(blob);
    const image = new Image();
    image.onload = () => {
      ctx.clearRect(0, 0, width, height);
      ctx.drawImage(image, 0, 0, width, height);
      for (const marker of markers) {
        const x = Number(marker.x) * (width - 1);
        const y = Number(marker.y) * (height - 1);
        ctx.beginPath();
        ctx.arc(x, y, 5, 0, Math.PI * 2);
        ctx.fillStyle = "#ffb838";
        ctx.strokeStyle = "#1f1f1f";
        ctx.fill();
        ctx.stroke();
        ctx.font = "bold 13px sans-serif";
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 3;
        const labelX = Math.max(
          2,
          Math.min(x + 7, width - ctx.measureText(marker.position).width - 2),
        );
        const labelY = Math.max(14, Math.min(y - 4, height - 2));
        ctx.strokeText(marker.position, labelX, labelY);
        ctx.fillStyle = "#1f1f1f";
        ctx.fillText(marker.position, labelX, labelY);
      }
    };
    image.src = url;
    return () => {
      image.onload = null;
      URL.revokeObjectURL(url);
    };
  }, [blob, width, height, markers]);
  function handle(event: MouseEvent<HTMLCanvasElement>) {
    if (!pick) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const relative = (position: number, start: number, size: number) =>
      Math.min(1, Math.max(0, (position - start) / size)).toFixed(6);
    pick(
      relative(event.clientX, bounds.left, bounds.width),
      relative(event.clientY, bounds.top, bounds.height),
    );
  }
  return (
    <canvas
      ref={canvas}
      width={width}
      height={height}
      onClick={pick ? handle : undefined}
      role="img"
      aria-label="Фото платы с позициями компонентов"
      style={{ maxWidth: "100%", height: "auto" }}
    />
  );
}

function MeasurementSelect({
  order,
  value,
  onChange,
}: {
  order: number;
  value?: number;
  onChange?: (id?: number) => void;
}) {
  const [page, setPage] = useState(1);
  const entries = useTechnicalList(order, "diagnostics", page);
  return (
    <Space wrap>
      <Select
        value={value}
        onChange={onChange}
        allowClear
        placeholder="Измерение из журнала"
        loading={entries.isFetching}
        options={entries.data?.results.flatMap((entry) =>
          entry.measurements.map((row) => ({
            value: row.id,
            label: `${entry.position || entry.text.slice(0, 24)} · ${row.name}`,
          })),
        )}
      />
      {page > 1 && <Button onClick={() => setPage(page - 1)}>Назад</Button>}
      {page * 25 < (entries.data?.count ?? 0) && (
        <Button onClick={() => setPage(page + 1)}>Далее</Button>
      )}
    </Space>
  );
}

function PhotoPositions({
  photo,
  editable,
  order,
}: {
  photo: BoardPhoto;
  editable: boolean;
  order?: number;
}) {
  const [form] = Form.useForm<BoardMarkerWrite>();
  const image = useBoardImage(photo.board, photo.id);
  const markers = useBoardMarkers(photo.board, photo.id);
  const create = useBoardMarkerCreate(photo.board, photo.id);
  const error = image.error || markers.error || create.error;
  return (
    <Space direction="vertical" size="middle">
      {error && <Alert type="error" message={getApiErrorDetail(error)} />}
      {image.isLoading && <Spin />}
      {image.data && (
        <PhotoCanvas
          photo={photo}
          blob={image.data}
          markers={markers.data ?? []}
          pick={editable ? (x, y) => form.setFieldsValue({ x, y }) : undefined}
        />
      )}
      {editable && (
        <Form
          form={form}
          layout="vertical"
          onFinish={(fields) => create.mutate(fields, { onSuccess: () => form.resetFields() })}
        >
          <Space wrap align="baseline">
            <Form.Item name="position" label="Позиция" rules={[{ required: true }]}>
              <Input maxLength={32} placeholder="Q17" />
            </Form.Item>
            {(["x", "y"] as const).map((axis) => (
              <Form.Item
                key={axis}
                name={axis}
                label={axis.toUpperCase()}
                rules={[{ required: true }]}
              >
                <InputNumber stringMode min="0" max="1" precision={6} step="0.001" />
              </Form.Item>
            ))}
            <Form.Item name="part" label="Запчасть">
              <EntitySelect entity="part" />
            </Form.Item>
            {order && (
              <Form.Item name="measurement" label="Связанное измерение">
                <MeasurementSelect order={order} />
              </Form.Item>
            )}
          </Space>
          <Button htmlType="submit" type="primary" loading={create.isPending}>
            Отметить позицию
          </Button>
        </Form>
      )}
      <Table
        rowKey="id"
        dataSource={markers.data}
        size="small"
        loading={markers.isLoading}
        columns={[
          { title: "Позиция", dataIndex: "position" },
          { title: "Артикул", dataIndex: "part_article" },
          { title: "Координаты", render: (_, row) => `${row.x} · ${row.y}` },
          {
            title: "Измерение",
            render: (_, row) =>
              row.order && <Link to={`/orders/${row.order}`}>№{row.measurement} в заказе</Link>,
          },
        ]}
      />
    </Space>
  );
}

export function BoardMapDialog({
  board,
  order,
  close,
  editable,
}: {
  board: number;
  order?: number;
  close: () => void;
  editable: boolean;
}) {
  const photos = useBoardPhotos(board);
  const [selected, setSelected] = useState<number>();
  const photo = photos.data?.find((row) => row.id === selected) ?? photos.data?.[0];
  return (
    <Modal title="Карта платы" open width={900} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {photos.isError && <Alert type="error" message={getApiErrorDetail(photos.error)} />}
        {editable && <PhotoForm board={board} done={(row) => setSelected(row.id)} />}
        <Select
          aria-label="Версия фото"
          loading={photos.isLoading}
          placeholder="Выберите версию фото"
          value={photo?.id}
          onChange={setSelected}
          options={photos.data?.map((row) => ({
            value: row.id,
            label: `Версия ${row.version} · ${row.filename}`,
          }))}
        />
        {photos.isSuccess && !photo && (
          <Alert
            type="info"
            message="У этой платы ещё нет фотографий. Для разметки нужна версия фото."
          />
        )}
        {photo && <PhotoPositions key={photo.id} photo={photo} editable={editable} order={order} />}
      </Space>
    </Modal>
  );
}
