import { Button, Form, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import dayjs from "dayjs";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCreatePurchase } from "@/api/hooks/usePurchases";
import type { PurchaseItemWrite } from "@/api/types";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { PERM_ADD_PURCHASE, PERM_VIEW_COST } from "@/shared/permissions";
import { useAuth } from "@/auth/useAuth";
import { type HeaderFormValues, purchasePayload } from "./purchaseForms";
import { PurchaseHeaderFields } from "./PurchaseHeaderFields";
import { useInvoiceCheck } from "./useInvoiceCheck";
import { PurchaseDraftLines } from "./PurchaseDraftFields";
export function NewPurchasePage() {
  const navigate = useNavigate();
  const createPurchase = useCreatePurchase();
  const [pendingLine, setPendingLine] = useState(false);
  const [headerForm] = Form.useForm<HeaderFormValues>();
  const supplierId = Form.useWatch("supplier", headerForm);
  const invoice = useInvoiceCheck(headerForm, supplierId);
  const [items, setItems] = useState<PurchaseItemWrite[]>([]);
  const { hasPermission } = useAuth();

  const onCreate = async () => {
    if (pendingLine) {
      notification.warning({ message: "Сначала добавьте позицию или завершите её редактирование" });
      return;
    }
    try {
      const header = await headerForm.validateFields();
      if (items.length === 0) {
        notification.error({ message: "Добавьте хотя бы одну позицию" });
        return;
      }
      const created = await createPurchase.mutateAsync(purchasePayload(header, items));
      notification.success({ message: "Черновик создан" });
      navigate(`/purchases/${created.id}`, { replace: true });
    } catch (error) {
      if (!applyApiFieldErrors(headerForm, error)) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось создать закупку"),
        });
      }
    }
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Новая закупка
        </Typography.Title>
        <Link to="/purchases">← К списку</Link>
      </Space>

      <Form
        form={headerForm}
        layout="vertical"
        initialValues={{ date: dayjs().format("YYYY-MM-DD") }}
      >
        <PurchaseHeaderFields invoice={invoice} hasLines={items.length > 0 || pendingLine} />
      </Form>

      <PurchaseDraftLines
        supplierId={supplierId}
        onPending={setPendingLine}
        items={items}
        setItems={setItems}
        showCost={hasPermission(PERM_VIEW_COST)}
      />
      <Space>
        <RoleGate permission={PERM_ADD_PURCHASE}>
          <Button
            type="primary"
            disabled={invoice.checking}
            loading={createPurchase.isPending}
            onClick={() => void onCreate()}
          >
            Создать черновик
          </Button>
        </RoleGate>
      </Space>
    </Space>
  );
}
