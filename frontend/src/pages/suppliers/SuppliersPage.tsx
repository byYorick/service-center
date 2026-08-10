import { Button, Form, Input, Modal, Space, Switch, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  useCreateSupplier,
  useDeactivateSupplier,
  useSuppliers,
  useUpdateSupplier,
} from "@/api/hooks/useSuppliers";
import type { Supplier, SupplierWrite } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import {
  PERM_ADD_SUPPLIER,
  PERM_CHANGE_SUPPLIER,
  PERM_DELETE_SUPPLIER,
} from "@/shared/permissions";

function SupplierFormFields() {
  return (
    <>
      <Form.Item name="name" label="Наименование" rules={[{ required: true }]}>
        <Input />
      </Form.Item>
      <Form.Item name="phone" label="Телефон">
        <Input placeholder="+7…" />
      </Form.Item>
      <Form.Item name="contact_person" label="Контактное лицо">
        <Input />
      </Form.Item>
      <Form.Item name="note" label="Комментарий">
        <Input.TextArea rows={2} />
      </Form.Item>
      <Form.Item name="is_active" label="Активен" valuePropName="checked">
        <Switch />
      </Form.Item>
    </>
  );
}

export function SuppliersPage() {
  const { params, apiParams, setPage, setOrdering, setSearch } = useDataTableParams();
  const listQuery = useSuppliers(apiParams);
  const createItem = useCreateSupplier();
  const updateItem = useUpdateSupplier();
  const deactivateItem = useDeactivateSupplier();
  const [createOpen, setCreateOpen] = useState(false);
  const [editItem, setEditItem] = useState<Supplier | null>(null);
  const [createForm] = Form.useForm<SupplierWrite>();
  const [editForm] = Form.useForm<SupplierWrite>();

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Поставщики
        </Typography.Title>
        <RoleGate permission={PERM_ADD_SUPPLIER}>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => {
              createForm.setFieldsValue({
                name: "",
                phone: "",
                contact_person: "",
                note: "",
                is_active: true,
              });
              setCreateOpen(true);
            }}
          >
            Добавить
          </Button>
        </RoleGate>
      </Space>

      <DataTable<Supplier>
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
        emptyText="Поставщики не найдены"
        emptyDescription="Добавьте поставщика"
        toolbar={
          <Input.Search
            allowClear
            placeholder="Название, телефон, контакт"
            defaultValue={params.search}
            onSearch={setSearch}
            style={{ width: 300, marginBottom: 16 }}
          />
        }
        columns={[
          { title: "Наименование", dataIndex: "name", sorter: true },
          { title: "Телефон", dataIndex: "phone" },
          { title: "Контакт", dataIndex: "contact_person" },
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
                <RoleGate permission={PERM_CHANGE_SUPPLIER}>
                  <Button
                    type="link"
                    onClick={() => {
                      setEditItem(record);
                      editForm.setFieldsValue({
                        name: record.name,
                        phone: record.phone,
                        contact_person: record.contact_person,
                        note: record.note,
                        is_active: record.is_active,
                      });
                    }}
                  >
                    Изменить
                  </Button>
                </RoleGate>
                {record.is_active ? (
                  <RoleGate permission={PERM_DELETE_SUPPLIER}>
                    <Button
                      type="link"
                      danger
                      onClick={async () => {
                        try {
                          await deactivateItem.mutateAsync(record.id);
                          notification.success({ message: "Поставщик деактивирован" });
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
        title="Новый поставщик"
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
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
              notification.success({ message: "Поставщик создан" });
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
          <SupplierFormFields />
        </Form>
      </Modal>

      <Modal
        title={editItem ? `Поставщик «${editItem.name}»` : "Поставщик"}
        open={Boolean(editItem)}
        onCancel={() => setEditItem(null)}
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
              notification.success({ message: "Поставщик обновлён" });
              setEditItem(null);
            } catch (error) {
              applyApiFieldErrors(editForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <SupplierFormFields />
        </Form>
      </Modal>
    </Space>
  );
}
