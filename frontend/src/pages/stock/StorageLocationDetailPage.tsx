import { Table } from "@/components/AdaptiveTable";
import { DefectDialog } from "./DefectDialog";
import { decimalInput, quantityRules } from "./stockInput";
import { routeId } from "@/shared/routeId";
import {
  Alert,
  Button,
  Descriptions,
  Form,
  Input,
  Modal,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateTransfer } from "@/api/hooks/useLots";
import {
  useLocationContents,
  useReleaseQuarantine,
  useSaveStorageLocation,
  useStorageLocation,
  type LocationContents,
  type StorageLocation,
} from "@/api/hooks/useStorageLocations";
import { useAuth } from "@/auth/useAuth";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { canOperateWarehouse } from "@/shared/permissions";
import { notification } from "@/shared/feedback";
import { formatQuantity } from "@/shared/quantity";
import { StorageLocationSelect } from "./StorageLocationSelect";
import { LOCATION_NAMES } from "./storageLocationLabels";

type MoveValues = { to_location: number; quantity: string; comment?: string };

function LocationMove({
  location,
  row,
  onClose,
}: {
  location: StorageLocation;
  row: LocationContents;
  onClose: () => void;
}) {
  const [form] = Form.useForm<MoveValues>();
  const target = useStorageLocation(Form.useWatch("to_location", form));
  const transfer = useCreateTransfer();
  const release = useReleaseQuarantine();
  const quarantine = location.kind === "quarantine";
  return (
    <Modal
      open
      title={quarantine ? "Допуск из карантина" : "Перемещение из ячейки"}
      onCancel={onClose}
      onOk={() => form.submit()}
      okText={quarantine ? "Подтвердить допуск" : "Переместить"}
      cancelText="Отмена"
      confirmLoading={release.isPending || transfer.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ quantity: row.quantity }}
        onFinish={async (values) => {
          const data = {
            ...values,
            lot: row.lot_id,
            owner: row.owner_id,
            from_location: location.id,
          };
          try {
            if (quarantine) {
              await release.mutateAsync({ ...data, comment: values.comment ?? "" });
            } else {
              await transfer.mutateAsync({
                ...data,
                comment: values.comment ?? "",
                from_warehouse: location.warehouse,
                to_warehouse: location.warehouse,
              });
            }
            notification.success({
              message: quarantine ? "Допуск подтверждён" : "Перемещение выполнено",
            });
            onClose();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось провести перемещение"),
            });
          }
        }}
      >
        <Typography.Paragraph>
          {row.article} · {row.name} · {row.barcode} · {row.owner_name || "Сервис"}
        </Typography.Paragraph>
        <Form.Item name="to_location" label="Адрес назначения" rules={[{ required: true }]}>
          <StorageLocationSelect
            warehouse={location.warehouse}
            exclude={location.id}
            allowedKinds={quarantine ? ["cell", "unplaced"] : undefined}
            placeholder="Выберите адрес"
          />
        </Form.Item>
        <Form.Item
          name="quantity"
          label="Количество"
          normalize={decimalInput}
          rules={quantityRules}
        >
          <Input inputMode="decimal" />
        </Form.Item>
        <Form.Item
          name="comment"
          label="Причина"
          rules={
            quarantine || target.data?.kind === "quarantine"
              ? [{ required: true, whitespace: true, message: "Укажите причину" }]
              : undefined
          }
        >
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function RenameLocation({ location, onClose }: { location: StorageLocation; onClose: () => void }) {
  const [form] = Form.useForm<{ name: string }>();
  const save = useSaveStorageLocation();
  return (
    <Modal
      open
      title="Переименовать место хранения"
      onCancel={onClose}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ name: location.name }}
        onFinish={async ({ name }) => {
          try {
            await save.mutateAsync({ id: location.id, name });
            onClose();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось переименовать адрес"),
            });
          }
        }}
      >
        <Form.Item name="name" label="Наименование" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={120} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function StorageLocationDetailPage() {
  const id = routeId(useParams().id);
  const { role, permissions } = useAuth();
  const [page, setPage] = useState(1);
  const [defect, setDefect] = useState<LocationContents>();
  const [moving, setMoving] = useState<LocationContents>();
  const detail = useStorageLocation(id);
  const contents = useLocationContents(id ?? 0, page);
  const [renaming, setRenaming] = useState(false);
  if (!id)
    return <Alert type="error" showIcon message="Некорректный идентификатор места хранения" />;
  const location = detail.data;
  const canOperate = canOperateWarehouse(role, permissions);
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Link to="/stock/locations">К местам хранения</Link>
      {detail.isLoading && <Spin />}
      {(detail.error || contents.error) && (
        <Alert
          type="error"
          message={getApiErrorDetail(detail.error ?? contents.error, "Не удалось загрузить адрес")}
        />
      )}
      {location && (
        <>
          <Space wrap>
            <Typography.Title level={3} style={{ margin: 0, overflowWrap: "anywhere" }}>
              {location.code} — {location.name}
            </Typography.Title>
            <PrintLabelButton template="location" objectId={location.id} />
            {canOperate && !["unplaced", "quarantine", "repair"].includes(location.kind) && (
              <Button onClick={() => setRenaming(true)}>Переименовать</Button>
            )}
            {renaming && <RenameLocation location={location} onClose={() => setRenaming(false)} />}
          </Space>
          <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
            <Descriptions.Item label="Склад">{location.warehouse_name}</Descriptions.Item>
            <Descriptions.Item label="Тип">
              <Tag color={location.kind === "quarantine" ? "warning" : undefined}>
                {LOCATION_NAMES[location.kind]}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label="Штрихкод">{location.barcode}</Descriptions.Item>
            {location.parent && (
              <Descriptions.Item label="Родитель">
                <Link to={`/stock/locations/${location.parent}`}>{location.parent_code}</Link>
              </Descriptions.Item>
            )}
          </Descriptions>
          <Table<LocationContents>
            rowKey={(row) => `${row.lot_id}:${row.owner_id ?? ""}`}
            dataSource={contents.data?.results}
            loading={contents.isFetching}
            pagination={{
              current: page,
              total: contents.data?.count,
              pageSize: 25,
              showSizeChanger: false,
              onChange: setPage,
            }}
            locale={{ emptyText: "Остатков по этому адресу нет" }}
            columns={[
              {
                title: "Партия",
                render: (_, row) => <Link to={`/stock/lots/${row.lot_id}`}>{row.barcode}</Link>,
              },
              { title: "Артикул", dataIndex: "article" },
              { title: "Наименование", dataIndex: "name" },
              { title: "Владелец", render: (_, row) => row.owner_name || "Сервис" },
              { title: "Количество", render: (_, row) => formatQuantity(row.quantity) },
              {
                title: "",
                render: (_, row) =>
                  canOperate && location.kind !== "repair" ? (
                    <Space wrap>
                      <Button onClick={() => setMoving(row)}>
                        {location.kind === "quarantine"
                          ? "Допустить к использованию"
                          : "Переместить"}
                      </Button>
                      <Button danger onClick={() => setDefect(row)}>
                        Списать брак
                      </Button>
                    </Space>
                  ) : null,
              },
            ]}
          />
          {defect && (
            <DefectDialog row={defect} location={location} onClose={() => setDefect(undefined)} />
          )}
          {moving && (
            <LocationMove location={location} row={moving} onClose={() => setMoving(undefined)} />
          )}
        </>
      )}
    </Space>
  );
}
