import { Button, Form, Input, InputNumber, Modal, Space, Switch, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  useCreateWorkType,
  useDeactivateWorkType,
  useUpdateWorkType,
  useWorkTypes,
} from "@/api/hooks/useWorkTypes";
import type { WorkType, WorkTypeWrite } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney } from "@/shared/money";
import {
  PERM_ADD_WORK_TYPE,
  PERM_CHANGE_WORK_TYPE,
  PERM_DELETE_WORK_TYPE,
} from "@/shared/permissions";

function WorkTypeFormFields() {
  return (
    <>
      <Form.Item name="name" label="Наименование" rules={[{ required: true, whitespace: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="category" label="Категория">
        <Input />
      </Form.Item>
      <Form.Item
        name="price"
        label="Цена"
        normalize={(value: string) => value.trim().replace(",", ".")}
        rules={[
          {
            required: true,
            pattern: /^\d{1,10}(\.\d{1,2})?$/,
            message: "Укажите цену с точностью до копеек",
          },
        ]}
      >
        <Input inputMode="decimal" placeholder="0,00" />
      </Form.Item>
      <Form.Item name="default_duration" label="Длительность, мин">
        <InputNumber min={0} precision={0} style={{ width: "100%" }} />
      </Form.Item>
      <Form.Item name="is_active" label="Активен" valuePropName="checked">
        <Switch />
      </Form.Item>
    </>
  );
}

export function WorkTypesPage() {
  const { params, apiParams, setPage, setOrdering, setSearch } = useDataTableParams();
  const listQuery = useWorkTypes(apiParams);
  const createItem = useCreateWorkType();
  const updateItem = useUpdateWorkType();
  const deactivateItem = useDeactivateWorkType();
  const [createOpen, setCreateOpen] = useState(false);
  const [editItem, setEditItem] = useState<WorkType | null>(null);
  const [createForm] = Form.useForm<WorkTypeWrite>();
  const [editForm] = Form.useForm<WorkTypeWrite>();

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Виды работ
        </Typography.Title>
        <RoleGate permission={PERM_ADD_WORK_TYPE}>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => {
              createForm.setFieldsValue({
                name: "",
                category: "",
                price: "0.00",
                default_duration: 0,
                is_active: true,
              });
              setCreateOpen(true);
            }}
          >
            Добавить
          </Button>
        </RoleGate>
      </Space>

      <DataTable<WorkType>
        rowKey="id"
        loading={listQuery.isLoading}
        error={listQuery.error}
        dataSource={listQuery.data?.results}
        total={listQuery.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Виды работ не найдены"
        emptyDescription="Добавьте позицию прайса услуг"
        toolbar={
          <Input.Search
            allowClear
            placeholder="Название или категория"
            defaultValue={params.search}
            onSearch={setSearch}
            style={{ width: 280, marginBottom: 16 }}
          />
        }
        columns={[
          { title: "Наименование", dataIndex: "name", sorter: true },
          { title: "Категория", dataIndex: "category" },
          {
            title: "Цена",
            dataIndex: "price",
            sorter: true,
            render: (price: string) => formatMoney(price),
          },
          { title: "Мин.", dataIndex: "default_duration" },
          {
            title: "Статус",
            dataIndex: "is_active",
            render: (active: boolean) =>
              active ? <Tag color="success">Активен</Tag> : <Tag>Неактивен</Tag>,
          },
          {
            title: "",
            key: "actions",
            render: (_, record) => (
              <Space>
                <RoleGate permission={PERM_CHANGE_WORK_TYPE}>
                  <Button
                    type="link"
                    onClick={() => {
                      setEditItem(record);
                      editForm.setFieldsValue({
                        name: record.name,
                        category: record.category,
                        price: record.price,
                        default_duration: record.default_duration,
                        is_active: record.is_active,
                      });
                    }}
                  >
                    Изменить
                  </Button>
                </RoleGate>
                {record.is_active ? (
                  <RoleGate permission={PERM_DELETE_WORK_TYPE}>
                    <Button
                      type="link"
                      danger
                      onClick={async () => {
                        try {
                          await deactivateItem.mutateAsync(record.id);
                          notification.success({ message: "Вид работ деактивирован" });
                        } catch (error) {
                          notification.error({
                            message: getApiErrorDetail(error, "Не удалось деактивировать"),
                          });
                        }
                      }}
                    >
                      Деактивировать
                    </Button>
                  </RoleGate>
                ) : null}
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title="Новый вид работ"
        open={createOpen}
        onCancel={() => {
          if (!createItem.isPending) setCreateOpen(false);
        }}
        onOk={() => createForm.submit()}
        confirmLoading={createItem.isPending}
        destroyOnHidden
        okText="Создать"
        cancelText="Отмена"
      >
        <Form
          form={createForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await createItem.mutateAsync(values);
              notification.success({ message: "Вид работ создан" });
              setCreateOpen(false);
              createForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(createForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось создать"),
              });
            }
          }}
        >
          <WorkTypeFormFields />
        </Form>
      </Modal>

      <Modal
        title={editItem ? `Вид работ «${editItem.name}»` : "Вид работ"}
        open={Boolean(editItem)}
        onCancel={() => {
          if (!updateItem.isPending) setEditItem(null);
        }}
        onOk={() => editForm.submit()}
        confirmLoading={updateItem.isPending}
        destroyOnHidden
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form
          form={editForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!editItem) {
              return;
            }
            try {
              await updateItem.mutateAsync({ id: editItem.id, ...values });
              notification.success({ message: "Вид работ обновлён" });
              setEditItem(null);
            } catch (error) {
              applyApiFieldErrors(editForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <WorkTypeFormFields />
        </Form>
      </Modal>
    </Space>
  );
}
