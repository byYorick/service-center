import { Alert, Button, Form, Space } from "antd";
import { Link } from "react-router-dom";
import { useClients } from "@/api/hooks/useClients";
import { useClientDevices } from "@/api/hooks/useDevices";
import type { Client, Device } from "@/api/types";

export function ClientMatches({
  exclude,
  onPick,
}: {
  exclude?: number;
  onPick?: (client: Client) => void;
}) {
  const form = Form.useFormInstance();
  const phone = Form.useWatch("phone", form)?.trim();
  const email = Form.useWatch("email", form)?.trim();
  const name = Form.useWatch("name", form)?.trim();
  const inn = Form.useWatch("inn", form)?.trim();
  const params = {
    match_phone: phone?.replace(/\D/g, "").length >= 5 ? phone : undefined,
    match_email: email?.includes("@") ? email : undefined,
    match_name: name?.length >= 2 ? name : undefined,
    match_inn: inn?.length >= 4 ? inn : undefined,
  };
  const query = useClients(params, Object.values(params).some(Boolean));
  if (!Object.values(params).some(Boolean)) return null;
  const matches = query.data?.results.filter((item) => item.id !== exclude) ?? [];
  if (query.isError)
    return <Alert type="warning" message="Не удалось проверить совпадения клиентов" />;
  if (!matches.length) return null;
  return (
    <Alert
      type="warning"
      showIcon
      message="Возможные совпадения клиентов"
      description={
        <Space direction="vertical">
          {matches.map((item) => (
            <div key={item.id} style={{ overflowWrap: "anywhere" }}>
              {[item.name, item.phone, item.email, item.inn].filter(Boolean).join(" · ")}{" "}
              {onPick ? (
                <Button size="small" onClick={() => onPick(item)}>
                  Выбрать клиента
                </Button>
              ) : (
                <Link target="_blank" to={`/clients/${item.id}`}>
                  Карточка
                </Link>
              )}
            </div>
          ))}
          Создавайте отдельную карточку, только если это другой клиент.
        </Space>
      }
    />
  );
}
export function DeviceMatches({
  clientId,
  exclude,
  onPick,
}: {
  clientId: number;
  exclude?: number;
  onPick?: (device: Device) => void;
}) {
  const form = Form.useFormInstance();
  const serial = Form.useWatch("serial_number", form)?.trim();
  const query = useClientDevices(serial ? clientId : undefined, { serial_number: serial });
  const matches = query.data?.results.filter((item) => item.id !== exclude) ?? [];
  if (query.isError) return <Alert type="warning" message="Не удалось проверить серийный номер" />;
  if (!matches.length) return null;
  return (
    <Alert
      type="warning"
      showIcon
      message="У клиента уже есть оборудование с этим серийным номером"
      description={
        <Space direction="vertical">
          {matches.map((item) => (
            <div key={item.id}>
              {[
                item.kind,
                item.brand,
                item.equipment_model_name || item.model,
                item.equipment_revision_code,
                item.serial_number,
              ]
                .filter(Boolean)
                .join(" · ")}{" "}
              {onPick && (
                <Button size="small" onClick={() => onPick(item)}>
                  Выбрать аппарат
                </Button>
              )}{" "}
              <Link target="_blank" to={`/orders?device=${item.id}`}>
                История ремонтов
              </Link>
            </div>
          ))}
        </Space>
      }
    />
  );
}
