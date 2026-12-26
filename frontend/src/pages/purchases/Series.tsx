import { keys } from "@/api/keys";
import { useState } from "react";
import { Alert, Button, Checkbox, Select, Space } from "antd";
import Decimal from "decimal.js";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/api/client";
import type { components } from "@/api/generated/schema";
import type { Purchase, PrintJob, PartLabelImage, PartLabelPrint } from "@/api/types";
import { usePrintLabel, useRetryPrintJob } from "@/api/hooks/usePrinting";
import { useReplayablePost } from "@/api/hooks/useReplayablePost";
import { useLayouts } from "../parts/useLayouts";
import { getApiErrorDetail } from "@/api/errors";
type Address = components["schemas"]["PrintAddress"];
type Row = {
  id: number;
  label: string;
  copies: number;
  text?: Pick<PartLabelPrint, "media" | "lines">;
  job?: PrintJob;
  unknown?: string;
};
export function Series({
  purchase,
  busy,
  setBusy,
}: {
  purchase: Purchase;
  busy: boolean;
  setBusy: (busy: boolean) => void;
}) {
  const [mode, choose] = useState("lots");
  const [size, resize] = useState<PartLabelPrint["media"]>("15x15");
  const [ready, confirm] = useState(false);
  const [batch, set] = useState<Row[]>();
  const print = usePrintLabel();
  const retry = useRetryPrintJob();
  const post = useReplayablePost();
  const layouts = useLayouts();
  const address = mode === "address";
  const media = address ? size : "30x20";
  const q = useQuery({
    enabled: address && !batch,
    queryKey: keys.purchases.addresses(purchase.id),
    staleTime: 0,
    queryFn: async () =>
      (await apiClient.get<Address[]>("/purchases/" + purchase.id + "/print-addresses/")).data,
  });
  const rows: Row[] = [];
  let warning = "";
  if (address) {
    if (q.isError || layouts.query.isError || layouts.categories.isError)
      warning = "Не удалось проверить размещение или шаблоны";
    else if (q.isFetching || layouts.query.isPending || layouts.categories.isPending)
      warning = "Проверяем адреса…";
    else if (!q.data?.length)
      warning = "Нет остатков в ячейках. Сначала разместите партии на складе.";
    const seen = new Set<number>();
    for (const a of q.data ?? []) {
      if (seen.has(a.location_id)) continue;
      seen.add(a.location_id);
      const style = layouts
        .find(a.category, media, "address")
        ?.lines.find((l) => l.field === "cell");
      const ctx = document.createElement("canvas").getContext("2d");
      if (ctx) ctx.font = "bold 14px sans-serif";
      if (
        (ctx?.measureText(a.code).width ?? a.code.length * 10) >
        Number(media.split("x")[0]) * 8 - 16
      )
        warning =
          "Адрес " +
          a.code +
          " слишком длинный. Выберите больший рулон или короткий адрес. Код не обрезается.";
      rows.push({
        label: a.code,
        id: a.part,
        copies: 1,
        text: {
          media,
          lines: [
            {
              text: a.code,
              size: style?.size ?? 34,
              bold: style?.bold ?? true,
              align: style?.align ?? "center",
            },
          ],
        },
      });
    }
  } else
    for (const item of purchase.items) {
      if (!item.lot) continue;
      const n =
        mode === "lots"
          ? new Decimal(1)
          : item.pack_size
            ? new Decimal(item.quantity).div(item.pack_size)
            : new Decimal(0);
      if (!n.isInteger() || !n.gt(0) || n.gt(10000)) {
        warning =
          item.part_article + " · проверьте фасовку. Нужны целые упаковки, до 10 000 на строку.";
        continue;
      }
      for (let k = n.toNumber(); k > 0; k -= 100)
        rows.push({
          id: item.lot,
          label: item.part_article + " · партия №" + item.lot,
          copies: Math.min(100, k),
        });
    }
  const jobs = batch ?? rows;
  const count = jobs.reduce((a, r) => a + r.copies, 0);
  async function run(index?: number) {
    if (busy || !ready) return;
    setBusy(true);
    const list = jobs.slice();
    set(list);
    try {
      for (const [i, row] of list.entries()) {
        if (index !== undefined ? i !== index : row.job || row.unknown) continue;
        try {
          let job: PrintJob;
          if (row.job) job = await retry.mutateAsync(row.job.id);
          else if (row.text) {
            const base = "/labels/parts/" + row.id + "/";
            const { data } = await apiClient.post<PartLabelImage>(base + "preview/", row.text);
            job = (
              await post<PrintJob>(base + "print/", { ...row.text, device: data.device, copies: 1 })
            ).data;
          } else
            job = await print.mutateAsync({
              object_id: row.id,
              template: "lot",
              copies: row.copies,
            });
          list[i] = { ...row, job };
          set(list.slice());
          if (job.status !== "printed") break;
        } catch (e) {
          list[i] = { ...row, job: undefined, unknown: getApiErrorDetail(e, "Ответ не получен") };
          set(list.slice());
          break;
        }
      }
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Space wrap>
        <Select
          disabled={!!batch}
          style={{ width: 215 }}
          value={mode}
          onChange={(v) => {
            choose(v);
            confirm(false);
          }}
          options={[
            { value: "lots", label: "По партиям" },
            { value: "packs", label: "По упаковкам" },
            { value: "address", label: "Уникальные адреса" },
          ]}
        />
        {address && (
          <Select
            disabled={!!batch}
            value={size}
            onChange={(v) => {
              resize(v);
              confirm(false);
            }}
            options={["15x15", "20x20", "30x20"].map((value) => ({
              value,
              label: value.replace("x", "×") + " мм",
            }))}
          />
        )}
        <strong>{count} шт.</strong>
        <Checkbox checked={ready} disabled={busy} onChange={(e) => confirm(e.target.checked)}>
          Рулон {media.replace("x", "×")} мм установлен
        </Checkbox>
        {(!batch || batch.some((r) => !r.job && !r.unknown)) && (
          <Button
            type="primary"
            loading={busy}
            disabled={!ready || !count || (!batch && !!warning)}
            onClick={() => run()}
          >
            {batch
              ? "Продолжить с неотправленных"
              : mode === "lots"
                ? "Все партии (" + count + ")"
                : "Печатать серию"}
          </Button>
        )}
      </Space>
      {address && <p>Печатается только адрес, без штрихкода партии.</p>}
      {warning && !batch && <Alert type="warning" message={warning} />}
      {batch && (
        <div>
          Отправлено {batch.filter((r) => r.job?.status === "printed").length} · В очереди{" "}
          {batch.filter((r) => r.job?.status === "queued").length} · Ошибок{" "}
          {batch.filter((r) => r.job?.status === "failed").length}
        </div>
      )}
      <div style={{ maxHeight: 145, overflow: "auto" }}>
        {jobs.map((r, i) => (
          <div key={i}>
            {r.label} × {r.copies}{" "}
            {r.job &&
              " · №" +
                r.job.id +
                " · " +
                { printed: "отправлено", queued: "в очереди", failed: "ошибка" }[r.job.status]}{" "}
            {r.job?.error} {r.unknown}
            {(r.unknown || r.job?.status === "queued") &&
              " · Проверьте ленту и журнал перед повторной печатью."}
            {r.job?.status === "failed" && (
              <Button
                disabled={!ready || busy}
                onClick={() => {
                  if (window.confirm("Проверили ленту? Повторить только эту строку?")) void run(i);
                }}
              >
                Повторить строку
              </Button>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
