import {
  App,
  Modal as StaticModal,
  notification as staticNotification,
  type NotificationInstance,
} from "antd";
import type { ModalStaticFunctions } from "antd/es/modal/confirm";

type ModalApi = Omit<ModalStaticFunctions, "warn">;

/**
 * Прокси к API из <App>, чтобы static-вызовы брали тему/контекст (antd warning).
 * До монтирования FeedbackBridge — fallback на static API.
 */
const holders: {
  notification: NotificationInstance;
  modal: ModalApi;
} = {
  notification: staticNotification,
  modal: StaticModal,
};

export function FeedbackBridge() {
  const api = App.useApp();
  holders.notification = api.notification;
  holders.modal = api.modal;
  return null;
}

export const notification: NotificationInstance = new Proxy({} as NotificationInstance, {
  get(_target, prop, receiver) {
    const value = Reflect.get(holders.notification, prop, receiver);
    return typeof value === "function" ? value.bind(holders.notification) : value;
  },
});

export const modal: ModalApi = new Proxy({} as ModalApi, {
  get(_target, prop, receiver) {
    const value = Reflect.get(holders.modal, prop, receiver);
    return typeof value === "function" ? value.bind(holders.modal) : value;
  },
});
