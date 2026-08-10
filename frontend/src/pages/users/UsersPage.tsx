import {
  Alert,
  Button,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { getApiErrorDetail, getApiFieldErrors } from "@/api/errors";
import { useCreateUser, useUpdateUser, useUsers } from "@/api/hooks/useUsers";
import type { Role, User, UserCreate, UserUpdate } from "@/api/types";
import { asRole } from "@/api/types";
import { RoleGate } from "@/components/RoleGate";
import { ROLE_LABELS, ROLE_OPTIONS } from "@/shared/permissions";

type CreateForm = UserCreate;
type EditForm = UserUpdate & { role: Role; is_active: boolean };

export function UsersPage() {
  const usersQuery = useUsers();
  const createUser = useCreateUser();
  const updateUser = useUpdateUser();
  const [createOpen, setCreateOpen] = useState(false);
  const [editUser, setEditUser] = useState<User | null>(null);
  const [createForm] = Form.useForm<CreateForm>();
  const [editForm] = Form.useForm<EditForm>();

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Сотрудники
        </Typography.Title>
        <RoleGate permission="accounts.add_user">
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
            Добавить
          </Button>
        </RoleGate>
      </Space>

      {usersQuery.isError && (
        <Alert
          type="error"
          showIcon
          message={getApiErrorDetail(usersQuery.error, "Не удалось загрузить сотрудников")}
        />
      )}

      <Table<User>
        rowKey="id"
        loading={usersQuery.isLoading}
        dataSource={usersQuery.data?.results ?? []}
        pagination={false}
        columns={[
          { title: "Логин", dataIndex: "username" },
          { title: "ФИО", dataIndex: "full_name" },
          { title: "Телефон", dataIndex: "phone" },
          {
            title: "Роль",
            dataIndex: "role",
            render: (role: User["role"]) => {
              const normalized = asRole(role);
              return normalized ? (ROLE_LABELS[normalized] ?? normalized) : "—";
            },
          },
          {
            title: "Статус",
            dataIndex: "is_active",
            render: (active: boolean) =>
              active ? <Tag color="success">Активен</Tag> : <Tag>Отключён</Tag>,
          },
          {
            title: "",
            key: "actions",
            render: (_, record) => (
              <Button
                type="link"
                onClick={() => {
                  setEditUser(record);
                  editForm.setFieldsValue({
                    full_name: record.full_name ?? "",
                    phone: record.phone ?? "",
                    role: asRole(record.role) ?? "receptionist",
                    is_active: record.is_active ?? true,
                    password: undefined,
                  });
                }}
              >
                Изменить
              </Button>
            ),
          },
        ]}
      />

      <Modal
        title="Новый сотрудник"
        open={createOpen}
        onCancel={() => {
          setCreateOpen(false);
          createForm.resetFields();
        }}
        onOk={() => createForm.submit()}
        confirmLoading={createUser.isPending}
        destroyOnHidden
        okText="Создать"
        cancelText="Отмена"
      >
        <Form<CreateForm>
          form={createForm}
          layout="vertical"
          initialValues={{ role: "receptionist", is_active: true }}
          onFinish={async (values) => {
            try {
              await createUser.mutateAsync(values);
              notification.success({ message: "Сотрудник создан" });
              setCreateOpen(false);
              createForm.resetFields();
            } catch (error) {
              const fields = getApiFieldErrors(error);
              if (Object.keys(fields).length > 0) {
                createForm.setFields(
                  Object.entries(fields).map(([name, errors]) => ({
                    name: name as keyof CreateForm,
                    errors,
                  })),
                );
              }
              notification.error({
                message: getApiErrorDetail(error, "Не удалось создать сотрудника"),
              });
            }
          }}
        >
          <Form.Item
            name="username"
            label="Логин"
            rules={[{ required: true, message: "Укажите логин" }]}
          >
            <Input autoComplete="off" />
          </Form.Item>
          <Form.Item
            name="password"
            label="Пароль"
            rules={[
              { required: true, message: "Укажите пароль" },
              { min: 8, message: "Не менее 8 символов" },
            ]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
          <Form.Item name="full_name" label="ФИО">
            <Input />
          </Form.Item>
          <Form.Item name="phone" label="Телефон">
            <Input />
          </Form.Item>
          <Form.Item name="role" label="Роль" rules={[{ required: true }]}>
            <Select options={[...ROLE_OPTIONS]} />
          </Form.Item>
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editUser ? `Сотрудник «${editUser.username}»` : "Сотрудник"}
        open={Boolean(editUser)}
        onCancel={() => {
          setEditUser(null);
          editForm.resetFields();
        }}
        onOk={() => editForm.submit()}
        confirmLoading={updateUser.isPending}
        destroyOnHidden
        okText="Сохранить"
        cancelText="Отмена"
      >
        <Form<EditForm>
          form={editForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!editUser) {
              return;
            }
            try {
              const payload = { ...values };
              if (!payload.password) {
                delete payload.password;
              }
              await updateUser.mutateAsync({ id: editUser.id, ...payload });
              notification.success({ message: "Сотрудник обновлён" });
              setEditUser(null);
              editForm.resetFields();
            } catch (error) {
              const fields = getApiFieldErrors(error);
              if (Object.keys(fields).length > 0) {
                editForm.setFields(
                  Object.entries(fields).map(([name, errors]) => ({
                    name: name as keyof EditForm,
                    errors,
                  })),
                );
              }
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <Form.Item name="full_name" label="ФИО">
            <Input />
          </Form.Item>
          <Form.Item name="phone" label="Телефон">
            <Input />
          </Form.Item>
          <Form.Item name="role" label="Роль" rules={[{ required: true }]}>
            <Select options={[...ROLE_OPTIONS]} />
          </Form.Item>
          <Form.Item
            name="password"
            label="Новый пароль"
            rules={[{ min: 8, message: "Не менее 8 символов" }]}
          >
            <Input.Password
              placeholder="Оставьте пустым, чтобы не менять"
              autoComplete="new-password"
            />
          </Form.Item>
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
