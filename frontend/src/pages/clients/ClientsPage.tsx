import { Button, Form, Input, Modal, Select, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useClients,
  useCreateClient,
  useDeactivateClient,
  useUpdateClient,
} from "@/api/hooks/useClients";
import type { Client, ClientKind, ClientWrite } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { CLIENT_KIND_LABELS, CLIENT_KIND_OPTIONS } from "@/shared/labels";
import { PERM_ADD_CLIENT, PERM_CHANGE_CLIENT, PERM_DELETE_CLIENT } from "@/shared/permissions";
import { ClientFormFields } from "./ClientFormFields";

const FILTER_KEYS = ["kind", "is_active"];

type ClientFormValues = ClientWrite;

export function ClientsPage() {
  const { params, apiParams, setPage, setOrdering, setSearch, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const listQuery = useClients(apiParams);
  const createClient = useCreateClient();
  const updateClient = useUpdateClient();
  const deactivateClient = useDeactivateClient();

  const [createOpen, setCreateOpen] = useState(false);
  const [editClient, setEditClient] = useState<Client | null>(null);
  const [createForm] = Form.useForm<ClientFormValues>();
  const [editForm] = Form.useForm<ClientFormValues>();
  const createKind = Form.useWatch("kind", createForm) as ClientKind | undefined;
  const editKind = Form.useWatch("kind", editForm) as ClientKind | undefined;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Клиенты
        </Typography.Title>
        <RoleGate permission={PERM_ADD_CLIENT}>
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => {
              createForm.setFieldsValue({
                kind: "person",
                is_active: true,
                name: "",
                phone: "",
                social: "",
                email: "",
                inn: "",
                legal_address: "",
                note: "",
                skip_approval: false,
              });
              setCreateOpen(true);
            }}
          >
            Добавить
          </Button>
        </RoleGate>
      </Space>

      <DataTable<Client>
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
        emptyText="Клиенты не найдены"
        emptyDescription="Измените поиск или добавьте клиента"
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Input.Search
              allowClear
              placeholder="Имя, телефон, соцсети, email, ИНН"
              defaultValue={params.search}
              onSearch={setSearch}
              style={{ width: 280 }}
            />
            <Select
              allowClear
              placeholder="Вид"
              style={{ width: 180 }}
              value={params.filters.kind}
              options={CLIENT_KIND_OPTIONS}
              onChange={(value) => setFilter("kind", value)}
            />
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 160 }}
              value={params.filters.is_active}
              options={[
                { value: "true", label: "Активные" },
                { value: "false", label: "Неактивные" },
              ]}
              onChange={(value) => setFilter("is_active", value)}
            />
          </Space>
        }
        columns={[
          {
            title: "Имя",
            dataIndex: "name",
            sorter: true,
            render: (name: string, record) => <Link to={`/clients/${record.id}`}>{name}</Link>,
          },
          {
            title: "Вид",
            dataIndex: "kind",
            render: (kind: ClientKind) => CLIENT_KIND_LABELS[kind] ?? kind,
          },
          { title: "Телефон", dataIndex: "phone", sorter: true },
          { title: "Соцсети", dataIndex: "social" },
          { title: "ИНН", dataIndex: "inn" },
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
                <RoleGate permission={PERM_CHANGE_CLIENT}>
                  <Button
                    type="link"
                    onClick={() => {
                      setEditClient(record);
                      editForm.setFieldsValue({
                        kind: record.kind,
                        name: record.name,
                        phone: record.phone,
                        social: record.social,
                        email: record.email,
                        inn: record.inn,
                        legal_address: record.legal_address,
                        note: record.note,
                        skip_approval: record.skip_approval,
                        is_active: record.is_active,
                      });
                    }}
                  >
                    Изменить
                  </Button>
                </RoleGate>
                {record.is_active ? (
                  <RoleGate permission={PERM_DELETE_CLIENT}>
                    <Button
                      type="link"
                      danger
                      onClick={async () => {
                        try {
                          await deactivateClient.mutateAsync(record.id);
                          notification.success({ message: "Клиент деактивирован" });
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
        title="Новый клиент"
        open={createOpen}
        onCancel={() => {
          setCreateOpen(false);
          createForm.resetFields();
        }}
        onOk={() => createForm.submit()}
        confirmLoading={createClient.isPending}
        destroyOnHidden
        okText="Создать"
        cancelText="Отмена"
      >
        <Form<ClientFormValues>
          form={createForm}
          layout="vertical"
          onFinish={async (values) => {
            try {
              await createClient.mutateAsync(values);
              notification.success({ message: "Клиент создан" });
              setCreateOpen(false);
              createForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(createForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось создать клиента"),
              });
            }
          }}
        >
          <ClientFormFields kind={createKind} />
        </Form>
      </Modal>

      <Modal
        title={editClient ? `Клиент «${editClient.name}»` : "Клиент"}
        open={Boolean(editClient)}
        onCancel={() => {
          setEditClient(null);
          editForm.resetFields();
        }}
        onOk={() => editForm.submit()}
        confirmLoading={updateClient.isPending}
        destroyOnHidden
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form<ClientFormValues>
          form={editForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!editClient) {
              return;
            }
            try {
              await updateClient.mutateAsync({ id: editClient.id, ...values });
              notification.success({ message: "Клиент обновлён" });
              setEditClient(null);
              editForm.resetFields();
            } catch (error) {
              applyApiFieldErrors(editForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <ClientFormFields kind={editKind} exclude={editClient?.id} />
        </Form>
      </Modal>
    </Space>
  );
}
