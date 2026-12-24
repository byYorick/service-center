import { Button, Form, Input, Radio, Select, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import dayjs from "dayjs";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useLoanerItems } from "@/api/hooks/useLoaners";
import { useLots } from "@/api/hooks/useLots";
import { useCreateTeardown } from "@/api/hooks/useTeardowns";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { formatQuantity } from "@/shared/quantity";

const PERM_ADD_TEARDOWN = "trade.add_teardown";
type SourceKind = "lot" | "loaner";

type CreateFormValues = {
  source_kind: SourceKind;
  source_lot?: number;
  source_loaner_item?: number;
  date?: string;
  comment?: string;
};

export function NewTeardownPage() {
  const navigate = useNavigate();
  const createTeardown = useCreateTeardown();
  const [form] = Form.useForm<CreateFormValues>();
  const sourceKind = Form.useWatch("source_kind", form) as SourceKind | undefined;

  const [lotSearch, setLotSearch] = useState("");
  const lotsQuery = useLots(
    { owner: "service", only_positive: true, search: lotSearch || undefined, page_size: 30 },
    sourceKind === "lot",
  );
  const loanersQuery = useLoanerItems({ page_size: 100 });

  const loanerOptions = useMemo(() => {
    return (loanersQuery.data?.results ?? [])
      .filter((item) => item.state === "in_fund" || item.state === "repairing")
      .map((item) => ({
        value: item.id,
        label: `${item.inventory_no} — ${item.part_article} ${item.part_name}`.trim(),
      }));
  }, [loanersQuery.data]);

  const onCreate = async () => {
    try {
      const values = await form.validateFields();
      const payload =
        values.source_kind === "lot"
          ? {
              source_lot: values.source_lot,
              source_loaner_item: null,
              date: values.date || undefined,
              comment: values.comment || "",
            }
          : {
              source_lot: null,
              source_loaner_item: values.source_loaner_item,
              date: values.date || undefined,
              comment: values.comment || "",
            };
      const created = await createTeardown.mutateAsync(payload);
      notification.success({ message: "Черновик разборки создан" });
      navigate(`/teardowns/${created.id}`, { replace: true });
    } catch (error) {
      if (!applyApiFieldErrors(form, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось создать разборку"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Новая разборка
        </Typography.Title>
        <Link to="/teardowns">← К списку</Link>
      </Space>

      <Form
        form={form}
        layout="vertical"
        style={{ maxWidth: 640 }}
        initialValues={{
          source_kind: "lot",
          date: dayjs().format("YYYY-MM-DD"),
        }}
      >
        <Form.Item name="source_kind" label="Тип донора" rules={[{ required: true }]}>
          <Radio.Group
            options={[
              { value: "lot", label: "Партия на складе" },
              { value: "loaner", label: "Подменная единица" },
            ]}
            onChange={() => {
              form.setFieldsValue({
                source_lot: undefined,
                source_loaner_item: undefined,
              });
            }}
          />
        </Form.Item>

        {sourceKind === "lot" ? (
          <Form.Item
            name="source_lot"
            label="Партия-донор"
            rules={[{ required: true, message: "Выберите партию" }]}
          >
            <Select
              showSearch
              filterOption={false}
              placeholder="Поиск по штрихкоду или номенклатуре"
              loading={lotsQuery.isFetching}
              onSearch={setLotSearch}
              options={(lotsQuery.data?.results ?? []).map((lot) => ({
                value: lot.id,
                label:
                  `${lot.barcode || `#${lot.id}`} — ${lot.part_article ?? ""} ${lot.part_name ?? ""} · ост. ${formatQuantity(lot.balance)}`.trim(),
              }))}
            />
          </Form.Item>
        ) : (
          <Form.Item
            name="source_loaner_item"
            label="Подменная единица"
            rules={[{ required: true, message: "Выберите единицу" }]}
          >
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="В фонде или на восстановлении"
              loading={loanersQuery.isFetching}
              options={loanerOptions}
            />
          </Form.Item>
        )}

        <Form.Item name="date" label="Дата">
          <Input type="date" />
        </Form.Item>
        <Form.Item name="comment" label="Комментарий">
          <Input.TextArea rows={2} />
        </Form.Item>
      </Form>

      <RoleGate permission={PERM_ADD_TEARDOWN}>
        <Button type="primary" loading={createTeardown.isPending} onClick={() => void onCreate()}>
          Создать черновик
        </Button>
      </RoleGate>
    </Space>
  );
}
