"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Dialog } from "@/components/ui/dialog";
import { amount } from "@/features/appointments/shared";
import { message, workspaceApi } from "@/lib/api";
import { quantity, type Action, type Field } from "./forms";

type Event = {
  id: string;
  action?: string;
  kind?: string;
  version?: number;
  created_at?: string;
  recorded_at?: string;
  reference?: string;
  amount_minor?: number;
  has_attachment?: boolean;
  data?: { note?: string; invoice?: string; has_attachment?: boolean };
};
type Move = {
  id: string;
  kind: string;
  origin_id: string;
  item_id: string;
  quantity_milli: number;
  value_minor: number;
  currency: string;
};
type History = {
  document?: { kind: string; version: number; status: string };
  events: Event[];
  movements?: Move[];
};
const eventNames: Record<string, string> = {
  submit: "Envío a revisión",
  approve: "Aprobación",
  reject: "Rechazo",
  confirm: "Confirmación",
  capture: "Captura",
  receive: "Recepción",
  dispatch: "Despacho",
  resolve: "Resolución",
  vendor_return: "Devolución al proveedor",
  vendor_credit: "Crédito del proveedor",
  PAYMENT: "Pago",
  CREDIT: "Crédito",
};
const note: Field = {
  name: "note",
  label: "Motivo o referencia de verificación",
};

export function InventoryHistory({
  scope,
  id,
  target,
  close,
  permissions,
  setAction,
}: {
  scope: string;
  id: string;
  target: "document" | "payable";
  close: () => void;
  permissions: string[];
  setAction: (action: Action) => void;
}) {
  const [busy, setBusy] = useState(false);
  const history = useQuery({
    queryKey: ["inventory", scope, "history", target, id],
    queryFn: () =>
      workspaceApi<History>(
        scope,
        "/tenant/inventory/" +
          (target === "document" ? "documents/" : "payables/") +
          id +
          "/history",
      ),
  });
  async function download(kind: string, source: string) {
    setBusy(true);
    try {
      const response = await fetch(
        "/api/v1/tenant/inventory/attachments/" + kind + "/" + source,
        {
          headers: { "X-Raiz-Workspace": scope, "X-Raiz-Request": "1" },
        },
      );
      if (!response.ok) throw new Error();
      const name = /filename="?([^";]+)/.exec(
        response.headers.get("Content-Disposition") ?? "",
      )?.[1];
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = name ?? "comprobante";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      toast.error("No se pudo descargar el comprobante.");
    } finally {
      setBusy(false);
    }
  }
  const doc = history.data?.document;
  const purchase =
    doc?.kind === "PURCHASE" && ["RECEIVED", "PARTIAL"].includes(doc.status);
  const actions = (action: Action) => {
    close();
    setAction(action);
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
      title="Historial del documento"
      description="Movimientos, evidencias y acciones registradas."
    >
      {history.isPending && <p role="status">Consultando historial…</p>}
      {history.isError && <p role="alert">{message(history.error)}</p>}
      <div className="booking-form">
        {history.data?.events.map((event) => {
          const kind = event.action || event.kind || "";
          const received =
            history.data?.movements?.filter(
              (move) => move.origin_id === event.id,
            ) ?? [];
          return (
            <article key={event.id} className="notice booking-form">
              <strong>
                {eventNames[kind] ?? kind}
                {event.data?.invoice ? " · " + event.data.invoice : ""}
              </strong>
              <span>
                {new Date(
                  event.created_at ?? event.recorded_at ?? "",
                ).toLocaleString("es-GT")}{" "}
                {event.reference}
              </span>
              {event.amount_minor !== undefined && (
                <span>{amount(event.amount_minor)}</span>
              )}
              {event.data?.note && <p>{event.data.note}</p>}
              {(event.has_attachment || event.data?.has_attachment) && (
                <button
                  type="button"
                  className="button"
                  disabled={busy}
                  onClick={() =>
                    void download(
                      event.has_attachment ? "payment" : "receipt",
                      event.id,
                    )
                  }
                >
                  Descargar comprobante
                </button>
              )}
              {received.map((move) => (
                <span key={move.id}>
                  {quantity(move.quantity_milli)} ·{" "}
                  {amount(move.value_minor, move.currency)}
                </span>
              ))}
              {purchase &&
                kind === "receive" &&
                received.length > 0 &&
                permissions.includes("tenant.inventory.receive") && (
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      actions({
                        title: "Devolución al proveedor",
                        path: "purchases/" + id + "/returns",
                        values: { version: doc?.version, receipt_id: event.id },
                        fields: [
                          {
                            name: "movement_id",
                            label: "Línea de recepción",
                            options: received.map((move) => ({
                              id: move.id,
                              name:
                                move.item_id +
                                " · " +
                                quantity(move.quantity_milli),
                            })),
                          },
                          {
                            name: "quantity_milli",
                            label: "Cantidad devuelta",
                            type: "quantity",
                            min: 0.001,
                            step: 0.001,
                          },
                          note,
                        ],
                      })
                    }
                  >
                    Devolver mercancía
                  </button>
                )}
              {purchase &&
                kind === "vendor_return" &&
                permissions.includes("tenant.inventory.pay") && (
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      actions({
                        title: "Crédito de proveedor",
                        path: "purchases/" + id + "/supplier-credits",
                        values: { version: doc?.version, return_id: event.id },
                        fields: [
                          {
                            name: "amount_minor",
                            label: "Importe",
                            type: "money",
                            min: 0.01,
                            step: 0.01,
                          },
                          {
                            name: "reference",
                            label: "Referencia del proveedor",
                          },
                          note,
                        ],
                      })
                    }
                  >
                    Registrar crédito
                  </button>
                )}
            </article>
          );
        })}
        {history.data?.events.length === 0 && <p>Sin eventos registrados.</p>}
      </div>
    </Dialog>
  );
}
