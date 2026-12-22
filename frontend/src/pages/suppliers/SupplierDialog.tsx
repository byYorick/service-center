import { Alert, Button, Col, Form, Input, Modal, Row, Space, Switch, Typography } from "antd";
import { useRef, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useCreateSupplier, useSupplierMatches, useUpdateSupplier } from "@/api/hooks/useSuppliers";
import type { Supplier, SupplierWrite } from "@/api/types";
import { notification } from "@/shared/feedback";
import { applyApiFieldErrors } from "@/shared/form";

type Props = {
  supplier?: Supplier;
  onClose: () => void;
  onChoose?: (supplier: Supplier) => void;
  onCreated?: (supplier: Supplier) => void;
};

function websiteUrl(raw = "") {
  const address = raw.trim();
  if (!address || /^[a-z][a-z0-9+.-]*:/i.test(address)) return address;
  return "https://" + address;
}

export function SupplierDialog({ supplier, onChoose, onCreated, onClose }: Props) {
  const [form] = Form.useForm<SupplierWrite>();
  const check = useSupplierMatches();
  const create = useCreateSupplier();
  const update = useUpdateSupplier();
  const [matches, setMatches] = useState<Supplier[]>([]);
  const locked = useRef(false);
  const busy = check.isPending || create.isPending || update.isPending;
  const review = matches.length > 0;
  const save = async (values: SupplierWrite) => {
    if (locked.current) return;
    locked.current = true;
    try {
      if (
        !review &&
        (!supplier || values.name !== supplier.name || values.phone !== supplier.phone)
      ) {
        const found = await check.mutateAsync({
          name: values.name,
          phone: values.phone,
          exclude_id: supplier?.id,
        });
        if (found.length) {
          setMatches(found);
          return;
        }
      }
      const payload = { ...values, website: websiteUrl(values.website) };
      if (supplier) {
        await update.mutateAsync({ id: supplier.id, ...payload });
      } else {
        const created = await create.mutateAsync({ ...payload, is_active: true });
        onCreated?.(created);
      }
      notification.success({ message: supplier ? "Поставщик обновлён" : "Поставщик создан" });
      onClose();
    } catch (error) {
      setMatches([]);
      if (!applyApiFieldErrors(form, error))
        notification.error({
          message: getApiErrorDetail(error, "Не удалось проверить или сохранить поставщика"),
        });
    } finally {
      locked.current = false;
    }
  };

  return (
    <Modal
      open
      title={review ? "Похожие поставщики" : supplier ? "Изменить поставщика" : "Новый поставщик"}
      onCancel={onClose}
      closable={!busy}
      maskClosable={false}
      keyboard={!busy}
      onOk={() => form.submit()}
      confirmLoading={busy}
      cancelButtonProps={{ disabled: busy }}
      okText={
        review
          ? supplier
            ? "Сохранить изменения"
            : "Создать нового"
          : supplier
            ? "Сохранить"
            : "Создать"
      }
      cancelText="Отмена"
      footer={(_, { OkBtn, CancelBtn }) => (
        <Space wrap>
          <CancelBtn />
          {review && (
            <Button disabled={busy} onClick={() => setMatches([])}>
              К полям
            </Button>
          )}
          <OkBtn />
        </Space>
      )}
    >
      {review && (
        <>
          <Alert
            type="warning"
            showIcon
            message="Совпадает название или телефон"
            description={
              onChoose
                ? "Выберите карточку из списка или создайте отдельную запись."
                : "Проверьте данные перед сохранением."
            }
          />
          <div style={{ maxHeight: "45vh", overflowY: "auto" }}>
            {matches.map((item) => (
              <div
                key={item.id}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 12,
                  paddingBlock: 12,
                  borderBottom: "1px solid #eee",
                }}
              >
                <div style={{ flex: 1, minWidth: 0, overflowWrap: "anywhere" }}>
                  <Typography.Text strong>{item.name}</Typography.Text>
                  <div>{[item.phone, item.contact_person].filter(Boolean).join(" · ")}</div>
                  <Typography.Text type="secondary">{item.website}</Typography.Text>
                </div>
                {onChoose && (
                  <Button
                    disabled={busy}
                    onClick={() => {
                      onChoose(item);
                      onClose();
                    }}
                  >
                    {onCreated ? "Выбрать" : "Открыть"}
                  </Button>
                )}
              </div>
            ))}
          </div>
        </>
      )}
      <Form
        form={form}
        layout="vertical"
        disabled={busy}
        style={{ display: review ? "none" : undefined }}
        initialValues={
          supplier ?? { name: "", phone: "", contact_person: "", website: "", note: "" }
        }
        onFinish={save}
      >
        <Form.Item
          name="name"
          label="Наименование"
          rules={[{ required: true, whitespace: true, message: "Укажите название поставщика" }]}
        >
          <Input autoFocus maxLength={255} />
        </Form.Item>
        <Row gutter={12}>
          <Col xs={24} sm={12}>
            <Form.Item
              name="phone"
              label="Телефон"
              rules={[{ pattern: /\d/, message: "Укажите номер телефона" }]}
            >
              <Input type="tel" placeholder="+7…" maxLength={32} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12}>
            <Form.Item name="contact_person" label="Контактное лицо">
              <Input maxLength={255} />
            </Form.Item>
          </Col>
        </Row>
        <Form.Item
          name="website"
          label="Сайт"
          rules={[
            {
              type: "url",
              transform: websiteUrl,
              pattern: /^https?:\/\//i,
              message: "Укажите адрес сайта, например example.ru",
            },
          ]}
        >
          <Input maxLength={500} placeholder="example.ru" />
        </Form.Item>
        <Form.Item name="note" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>
        {supplier && (
          <Form.Item name="is_active" label="Активен" valuePropName="checked">
            <Switch />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
