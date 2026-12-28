import { Alert, Button, Space, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useRestoreIntake } from "@/api/hooks/useRestoreIntake";
import { readAttempt, storeAttempt, type IntakeAttempt } from "@/shared/intakeAttempt";
import { readDraft, removeDraft, type OrderFormValues } from "@/shared/intakeDraft";
import { OrdersTabs } from "./OrdersTabs";

export function AttemptNotice({
  attempt,
  onFinish,
  disabled,
}: {
  attempt: IntakeAttempt;
  onFinish: () => void;
  disabled: boolean;
}) {
  return (
    <Alert
      type="warning"
      showIcon
      message="Результат приёмки неизвестен"
      description={
        <Space direction="vertical">
          <Link target="_blank" rel="noopener" to={`/orders?client=${attempt.client}`}>
            Сверить заказы клиента
          </Link>
          <span>
            Если заказы уже есть, завершите попытку. Форма очистится. Иначе повторите приёмку с теми
            же данными.
          </span>
          <Button disabled={disabled} onClick={onFinish}>
            Сверил, завершить попытку
          </Button>
        </Space>
      }
    />
  );
}

export type IntakeSession = {
  user: number;
  initial?: OrderFormValues;
  warning?: string;
  reset: () => void;
};

export function IntakeStart({
  user,
  linked,
  children,
}: {
  user: number;
  linked: boolean;
  children: (session: IntakeSession) => React.ReactNode;
}) {
  const [draft, setDraft] = useState(() => readDraft(user));
  const [attempt, setAttempt] = useState(() => readAttempt(user));
  const [generation, setGeneration] = useState(0);
  const restore = useRestoreIntake(user);
  function reset() {
    removeDraft();
    restore.reset();
    setDraft({});
    setGeneration((n) => n + 1);
  }
  if (!draft.values || restore.data)
    return (
      <div key={generation}>
        {children({
          user,
          initial: restore.data?.values,
          warning: restore.data?.warning || draft.warning,
          reset,
        })}
      </div>
    );
  return (
    <div className="repair-page">
      <OrdersTabs />
      <Typography.Title level={3}>Незавершённая приёмка</Typography.Title>
      {attempt && (
        <AttemptNotice
          attempt={attempt}
          disabled={restore.isPending}
          onFinish={() => {
            storeAttempt(null);
            setAttempt(null);
            reset();
          }}
        />
      )}
      <section className="repair-box">
        <Space direction="vertical">
          <strong>Черновик от {new Date(draft.time!).toLocaleString("ru-RU")}</strong>
          <span>Хранится только в этой вкладке в течение 8 часов после изменения.</span>
          {linked && (
            <Alert
              type="warning"
              message="«Продолжить» откроет черновик вместо данных из ссылки. Чтобы использовать ссылку, удалите черновик."
            />
          )}
          {restore.isError && (
            <Alert
              type="error"
              message={getApiErrorDetail(
                restore.error,
                "Не удалось проверить черновик. Повторите попытку.",
              )}
            />
          )}
          <Space wrap>
            <Button type="primary" loading={restore.isPending} onClick={() => restore.mutate()}>
              Продолжить
            </Button>
            <Button danger disabled={restore.isPending} onClick={reset}>
              Удалить черновик
            </Button>
          </Space>
        </Space>
      </section>
    </div>
  );
}
