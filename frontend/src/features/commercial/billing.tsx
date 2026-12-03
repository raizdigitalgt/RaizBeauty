"use client";

import { useState } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Page } from "@/lib/api";
import { reasons } from "./plans";
import { documentColumns, paymentColumns, type Can } from "./subscriptions";
import {
  ActionDialog,
  DownloadLink,
  ListScreen,
  money,
  mutate,
  string,
  useResource,
  type Action,
  type Field,
  type RecordRow,
} from "./ui";

const methods = Object.entries({
  CASH: "Efectivo",
  TRANSFER: "Transferencia",
  DEPOSIT: "Depósito",
  MANUAL_CARD: "Tarjeta registrada manualmente",
  OTHER: "Otro",
}).map(([value, label]) => ({ value, label }));

export function PlatformBilling({
  can,
  kind,
  tenantId,
}: {
  can: Can;
  kind: "documents" | "payments";
  tenantId?: string;
}) {
  const [action, setAction] = useState<Action | null>(null);
  const scope = "platform";
  const documents = kind === "documents";
  const path = documents ? "/platform/billing" : "/platform/payments";
  const suffix = tenantId ? "?tenant_id=" + tenantId : "";
  const contracts = useResource<Page<RecordRow>>(
    scope,
    "/platform/subscriptions" + (tenantId ? suffix + "&size=100" : "?size=100"),
    documents && can("billing.manage"),
  );
  const billable = useResource<Page<RecordRow>>(
    scope,
    "/platform/billing" + (tenantId ? suffix + "&size=100" : "?size=100"),
    !documents && can("payments.create"),
  );
  const bills = (billable.data?.items ?? [])
    .filter((row) => Number(row.balance_minor) > 0)
    .map((row) => ({
      value: row.id,
      label:
        string(row.number_label) +
        " · " +
        money(row.balance_minor, string(row.currency)),
    }));
  const register = (identifier?: string) =>
    setAction({
      title: "Registrar pago",
      fields: [
        ...(!identifier
          ? [
              {
                key: "document_id",
                label: "Documento de cobro",
                options: bills,
                required: true,
              },
            ]
          : []),
        {
          key: "concept",
          label: "Concepto",
          initial: "Suscripción Raíz Beauty",
          required: true,
        },
        {
          key: "method",
          label: "Método",
          options: methods,
          initial: "TRANSFER",
          required: true,
        },
        { key: "reference", label: "Referencia", required: true },
        {
          key: "amount_minor",
          label: "Importe",
          type: "money",
          required: true,
        },
        { key: "paid_at", label: "Fecha de pago", type: "datetime-local" },
        { key: "notes", label: "Observaciones", type: "textarea" },
        { key: "attachment", label: "Comprobante", type: "file" },
      ],
      run: (values) =>
        mutate(scope, "/platform/payments", "POST", {
          ...values,
          document_id: identifier ?? values.document_id,
        }),
    });
  const createDoc = () =>
    setAction({
      title: "Crear documento de cobro",
      fields: [
        {
          key: "subscription_id",
          label: "Suscripción",
          required: true,
          options: (contracts.data?.items ?? []).map((row) => ({
            value: row.id,
            label: string(row.business) + " · " + row.plan_name,
          })),
        },
        { key: "concept", label: "Concepto", initial: "Suscripción SaaS" },
        {
          key: "subtotal",
          label: "Subtotal (vacío para usar el precio contratado)",
          type: "money",
        },
        { key: "discount_minor", label: "Descuento", type: "money" },
        { key: "tax_minor", label: "Impuestos", type: "money" },
        {
          key: "starts_at",
          label: "Inicio del período",
          type: "datetime-local",
        },
        { key: "ends_at", label: "Fin del período", type: "datetime-local" },
        { key: "due_at", label: "Vence el", type: "datetime-local" },
        { key: "draft", label: "Guardar en borrador", type: "checkbox" },
      ],
      run: ({ concept, subtotal, ...data }) =>
        mutate(scope, path, "POST", {
          ...data,
          items:
            subtotal === undefined ? [] : [{ concept, amount_minor: subtotal }],
        }),
    });
  return (
    <>
      <ListScreen
        scope={scope}
        path={path + suffix}
        title={
          documents ? "Documentos de cobro SaaS" : "Pagos de suscripciones"
        }
        columns={documents ? documentColumns : paymentColumns}
        create={
          documents
            ? can("billing.manage") && (
                <Button onClick={createDoc}>
                  <Plus size={16} /> Crear documento
                </Button>
              )
            : can("payments.create") && (
                <Button onClick={() => register()}>
                  <Plus size={16} /> Registrar pago
                </Button>
              )
        }
        actions={(row) => {
          const endpoint = path + "/" + row.id;
          const offer = (
            title: string,
            operation: string,
            fields: Field[] = [],
          ) => (
            <Button
              size="small"
              variant="outline"
              onClick={() =>
                setAction({
                  title,
                  fields,
                  run: (values) =>
                    mutate(
                      scope,
                      endpoint + "/" + operation,
                      "POST",
                      fields.length ? values : undefined,
                    ),
                })
              }
            >
              {title}
            </Button>
          );
          return documents ? (
            <>
              <DownloadLink path={endpoint + "/pdf"}>PDF</DownloadLink>
              {row.state === "DRAFT" &&
                can("billing.manage") &&
                offer("Emitir documento", "issue")}
              {Number(row.balance_minor) > 0 && can("payments.create") && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() => register(row.id)}
                >
                  Registrar pago
                </Button>
              )}
              {["ISSUED", "DRAFT", "OVERDUE"].includes(string(row.state)) &&
                can("billing.manage") &&
                offer("Anular", "void", reasons)}
            </>
          ) : (
            <>
              {row.attachment_id ? (
                <DownloadLink path={endpoint + "/attachment"}>
                  Adjunto
                </DownloadLink>
              ) : null}
              {Boolean(row.attachment_id) &&
                ["REJECTED", "VOIDED"].includes(string(row.state)) &&
                can("payments.void") && (
                  <Button
                    size="small"
                    variant="outline"
                    onClick={() =>
                      setAction({
                        title: "Eliminar comprobante adjunto",
                        run: () =>
                          mutate(scope, endpoint + "/attachment", "DELETE"),
                      })
                    }
                  >
                    Eliminar adjunto
                  </Button>
                )}
              {row.state === "CONFIRMED" && (
                <DownloadLink path={endpoint + "/pdf"}>
                  Comprobante
                </DownloadLink>
              )}
              {row.state === "PENDING" && can("payments.confirm") && (
                <>
                  {offer("Confirmar pago", "confirm")}
                  {offer("Rechazar", "reject", reasons)}
                </>
              )}
              {["PENDING", "CONFIRMED"].includes(string(row.state)) &&
                can("payments.void") &&
                offer("Anular", "void", reasons)}
              {row.state === "CONFIRMED" &&
                can("payments.refund") &&
                offer("Registrar devolución", "refund", [
                  {
                    key: "reference",
                    label: "Referencia de devolución",
                    required: true,
                  },
                  {
                    key: "amount_minor",
                    label: "Importe",
                    type: "money",
                    required: true,
                  },
                  ...reasons,
                ])}
            </>
          );
        }}
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}
