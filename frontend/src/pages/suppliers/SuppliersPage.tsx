import { Button, Input, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useDeactivateSupplier, useSuppliers } from "@/api/hooks/useSuppliers";
import type { Supplier } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { RoleGate } from "@/components/RoleGate";
import { SupplierDialog } from "./SupplierDialog";
import { useAuth } from "@/auth/useAuth";
import {
  PERM_ADD_SUPPLIER,
  PERM_CHANGE_SUPPLIER,
  PERM_DELETE_SUPPLIER,
} from "@/shared/permissions";

export function SuppliersPage() {
  const { params, apiParams, setPage, setOrdering, setSearch } = useDataTableParams();
  const listQuery = useSuppliers(apiParams);
  const { hasPermission } = useAuth();
  const deactivateItem = useDeactivateSupplier();
  const [createOpen, setCreateOpen] = useState(false);
  const [editItem, setEditItem] = useState<Supplier | null>(null);

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }}>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Поставщики
        </Typography.Title>
        <RoleGate permission={PERM_ADD_SUPPLIER}>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreateOpen(true)}>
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
            placeholder="Название, телефон, контакт, сайт"
            defaultValue={params.search}
            onSearch={setSearch}
            style={{ width: "100%", maxWidth: 350, marginBottom: 16 }}
          />
        }
        columns={[
          { title: "Наименование", dataIndex: "name", sorter: true },
          { title: "Телефон", dataIndex: "phone" },
          { title: "Контакт", dataIndex: "contact_person" },
          {
            title: "Сайт",
            dataIndex: "website",
            render: (value?: string) =>
              value && /^https?:\/\//i.test(value) ? (
                <a href={value} target="_blank" rel="noopener noreferrer">
                  {value.replace(/^https?:\/\//i, "")}
                </a>
              ) : (
                "—"
              ),
          },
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
                  <Button type="link" onClick={() => setEditItem(record)}>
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

      {createOpen && (
        <SupplierDialog
          onClose={() => setCreateOpen(false)}
          onChoose={hasPermission(PERM_CHANGE_SUPPLIER) ? setEditItem : undefined}
        />
      )}
      {editItem && <SupplierDialog supplier={editItem} onClose={() => setEditItem(null)} />}
    </Space>
  );
}
