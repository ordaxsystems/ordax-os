import { assertNotificationsPort } from "../../contracts/notifications.mjs";
import { assertUpdateStatusPort } from "../../contracts/update-status.mjs";
import {
  deliveryLabel,
  updateStatusLabel,
  updateSummaryDetail,
  baseUpdateNeedsAttention,
} from "../update/presentation.mjs";
import { SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID } from "./catalog.mjs";

const DESTINATION = Object.freeze({ appId: "system", target: "updates" });

function presentation(id, values = {}) {
  return Object.freeze({
    id: `system-updates.${id}`,
    values: Object.freeze({ ...values }),
  });
}

function eventSignature(snapshot) {
  if (snapshot === null) return "null";
  return JSON.stringify([
    snapshot.status,
    snapshot.phase,
    snapshot.attemptId,
    snapshot.targetSha,
    snapshot.lastAppliedSha,
    snapshot.rejectedSha,
    snapshot.bootRefreshRequired,
    baseUpdateNeedsAttention(snapshot),
  ]);
}

function actionableNotification(previous, current) {
  if (current === null) return null;

  if (baseUpdateNeedsAttention(current) && !baseUpdateNeedsAttention(previous)) {
    return {
      sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
      level: "warning",
      title: "Atualização de base pendente",
      message: updateSummaryDetail(current),
      presentation: presentation("base-refresh-required", {
        deliveryNumber: current.deliveryNumber,
      }),
      destination: DESTINATION,
    };
  }

  switch (current.status) {
    case "applied":
      return {
        sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
        level: "success",
        title: "Atualização aplicada",
        message: `${deliveryLabel(current.deliveryNumber)} foi aplicada e confirmada pelo atualizador.`,
        presentation: presentation("applied", {
          deliveryNumber: current.deliveryNumber,
        }),
        destination: DESTINATION,
      };
    case "network-error":
      return {
        sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
        level: "warning",
        title: updateStatusLabel(current.status),
        message: "A origem de atualização não pôde ser consultada. A entrega atual continua em uso.",
        presentation: presentation("network-error"),
        destination: DESTINATION,
      };
    case "remote-error":
      return {
        sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
        level: "warning",
        title: updateStatusLabel(current.status),
        message: "A fonte remota ficou indisponível. A entrega atual continua preservada.",
        presentation: presentation("remote-error"),
        destination: DESTINATION,
      };
    case "pull-error":
      return {
        sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
        level: "error",
        title: updateStatusLabel(current.status),
        message: "A tentativa de atualização falhou antes de substituir a entrega funcional.",
        presentation: presentation("pull-error"),
        destination: DESTINATION,
      };
    case "rejected":
      return {
        sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
        level: "warning",
        title: updateStatusLabel(current.status),
        message: "A entrega candidata foi bloqueada antes da ativação e a versão atual foi preservada.",
        presentation: presentation("rejected"),
        destination: DESTINATION,
      };
    case "rolled-back":
      return {
        sourceId: SYSTEM_UPDATES_NOTIFICATION_SOURCE_ID,
        level: "warning",
        title: updateStatusLabel(current.status),
        message: "A tentativa foi revertida e a entrega conhecida foi restaurada.",
        presentation: presentation("rolled-back"),
        destination: DESTINATION,
      };
    default:
      return null;
  }
}

export function createUpdateNotificationBridge(updateStatus, notifications) {
  const source = assertUpdateStatusPort(updateStatus);
  const center = assertNotificationsPort(notifications);
  let previous = source.getSnapshot();
  let previousSignature = eventSignature(previous);

  const unsubscribe = source.subscribe((current) => {
    const signature = eventSignature(current);
    if (signature === previousSignature) return;
    const notification = actionableNotification(previous, current);
    previous = current;
    previousSignature = signature;
    if (notification) center.publish(notification);
  });

  return Object.freeze({
    destroy() {
      unsubscribe();
    },
  });
}
