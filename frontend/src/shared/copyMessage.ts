import { notification } from "@/shared/feedback";

export async function copyMessage(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    notification.success({ message: "Текст скопирован" });
  } catch {
    notification.warning({ message: "Выделите текст и скопируйте вручную" });
  }
}
