"use client";

import { useState } from "react";
import { MessageSquarePlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Skeleton } from "@/components/common";
import { message, type Page } from "@/lib/api";
import {
  ActionDialog,
  Badge,
  date,
  DownloadLink,
  label,
  ListScreen,
  mutate,
  string,
  useResource,
  type Action,
  type Field,
  type RecordRow,
} from "./ui";
import type { Can } from "./subscriptions";

const categories = Object.entries({
  TECHNICAL: "Problema técnico",
  SUBSCRIPTION: "Suscripción",
  PAYMENT: "Pagos",
  SECURITY: "Acceso y seguridad",
  FEATURE: "Solicitud de funcionalidad",
  TRAINING: "Capacitación",
  OTHER: "Otro",
}).map(([value, label]) => ({ value, label }));
const states = [
  "OPEN",
  "IN_PROGRESS",
  "WAITING_CUSTOMER",
  "RESOLVED",
  "CLOSED",
].map((value) => ({ value, label: label(value) }));
const reply: Field[] = [
  { key: "body", label: "Mensaje", type: "textarea", required: true },
  { key: "attachment", label: "Adjunto PDF, PNG o JPEG", type: "file" },
];

export function SupportPanel({
  scope,
  can,
  tenantId,
}: {
  scope: string;
  can: Can;
  tenantId?: string;
}) {
  const staff = scope === "platform";
  const base = staff ? "/platform/support/tickets" : "/tenant/support/tickets";
  const [selected, setSelected] = useState<RecordRow | null>(null);
  const [action, setAction] = useState<Action | null>(null);
  const [filter, setFilter] = useState("");
  const agents = useResource<Page<RecordRow>>(
    scope,
    "/platform/platform-staff?size=100",
    staff && can("support.manage"),
  );
  const endpoint = base + "/" + selected?.id;
  const detail = useResource<
    RecordRow & { messages: RecordRow[]; history?: RecordRow[] }
  >(scope, endpoint, !!selected);
  const query = new URLSearchParams({
    ...(tenantId ? { tenant_id: tenantId } : {}),
    ...(filter ? { state: filter } : {}),
  });
  const row = detail.data;
  function create() {
    setAction({
      title: "Crear ticket",
      fields: [
        { key: "subject", label: "Asunto", required: true },
        {
          key: "category",
          label: "Categoría",
          options: categories,
          required: true,
        },
        ...reply,
      ],
      run: (data) => mutate(scope, base, "POST", data),
    });
  }
  return (
    <>
      {staff && (
        <div className="toolbar">
          <select
            aria-label="Estado del ticket"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
          >
            <option value="">Todos los estados</option>
            {states.map((state) => (
              <option key={state.value} value={state.value}>
                {state.label}
              </option>
            ))}
          </select>
        </div>
      )}
      <ListScreen
        key={query.toString()}
        scope={scope}
        path={base + (query.size ? "?" + query : "")}
        title="Tickets de soporte"
        search={staff}
        columns={[
          {
            label: "Asunto",
            render: (item) => <strong>{string(item.subject)}</strong>,
          },
          ...(staff
            ? [
                {
                  label: "Negocio",
                  render: (item: RecordRow) => string(item.business),
                },
              ]
            : []),
          { label: "Prioridad", render: (item) => label(item.priority) },
          { label: "Estado", render: (item) => <Badge value={item.state} /> },
          { label: "Creado", render: (item) => date(item.created_at) },
        ]}
        create={
          !staff &&
          can("support.create") && (
            <Button onClick={create}>
              <MessageSquarePlus size={16} /> Crear ticket
            </Button>
          )
        }
        actions={(item) => (
          <Button
            variant="outline"
            size="small"
            onClick={() => setSelected(item)}
          >
            Ver conversación
          </Button>
        )}
      />
      {selected && (
        <Dialog
          title={string(selected.subject)}
          description="Historial y respuestas del ticket."
          open
          onOpenChange={(open) => !open && setSelected(null)}
        >
          {detail.isPending ? (
            <Skeleton />
          ) : detail.isError ? (
            <p className="alert" role="alert">
              {message(detail.error)}
            </p>
          ) : (
            row && (
              <>
                <div className="invitation-actions">
                  <Badge value={row.state} />
                  <span className="muted">
                    Prioridad {label(row.priority).toLowerCase()}
                  </span>
                </div>
                <ul className="activity-list">
                  {row.messages.map((entry) => (
                    <li key={entry.id}>
                      <div>
                        <strong>
                          {entry.platform && !staff
                            ? "Raíz Digital"
                            : string(entry.author)}
                          {entry.internal ? " · Nota interna" : ""}
                        </strong>
                        <small>{date(entry.created_at)}</small>
                        <p className="commercial-message">
                          {string(entry.body)}
                        </p>
                        {entry.attachment_id ? (
                          <DownloadLink
                            path={
                              endpoint + "/messages/" + entry.id + "/attachment"
                            }
                          >
                            Adjunto
                          </DownloadLink>
                        ) : null}
                        {Boolean(entry.attachment_id) &&
                          (staff
                            ? can("support.manage")
                            : entry.own_attachment === true &&
                              can("support.reply")) && (
                            <Button
                              size="small"
                              variant="outline"
                              onClick={() =>
                                setAction({
                                  title: "Eliminar adjunto",
                                  run: () =>
                                    mutate(
                                      scope,
                                      endpoint +
                                        "/messages/" +
                                        entry.id +
                                        "/attachment",
                                      "DELETE",
                                    ),
                                })
                              }
                            >
                              Eliminar adjunto
                            </Button>
                          )}
                      </div>
                    </li>
                  ))}
                </ul>
                {staff && Array.isArray(row.history) && (
                  <details>
                    <summary>Historial de estado</summary>
                    {row.history.map((event) => (
                      <p key={event.id}>
                        {label(event.previous)} → {label(event.state)} ·{" "}
                        {date(event.created_at)}
                      </p>
                    ))}
                  </details>
                )}
                <div className="invitation-actions">
                  {(staff ? can("support.manage") : can("support.reply")) &&
                    row.state !== "CLOSED" &&
                    (staff || row.state !== "RESOLVED") && (
                      <Button
                        onClick={() =>
                          setAction({
                            title: "Responder ticket",
                            fields: staff
                              ? [
                                  ...reply,
                                  {
                                    key: "internal",
                                    label: "Nota interna",
                                    type: "checkbox",
                                  },
                                ]
                              : reply,
                            run: (data) =>
                              mutate(scope, endpoint + "/reply", "POST", data),
                          })
                        }
                      >
                        Responder
                      </Button>
                    )}
                  {staff && can("support.manage") && (
                    <Button
                      variant="outline"
                      onClick={() =>
                        setAction({
                          title: "Actualizar ticket",
                          fields: [
                            {
                              key: "state",
                              label: "Estado",
                              options: states,
                              initial: row.state,
                            },
                            {
                              key: "priority",
                              label: "Prioridad",
                              options: ["LOW", "NORMAL", "HIGH", "URGENT"].map(
                                (value) => ({ value, label: label(value) }),
                              ),
                              initial: row.priority,
                            },
                            {
                              key: "assigned_to",
                              label: "Responsable",
                              nullable: true,
                              initial: row.assigned_to,
                              options: (agents.data?.items ?? []).map(
                                (item) => ({
                                  value: item.id,
                                  label: string(item.name),
                                }),
                              ),
                            },
                          ],
                          run: (data) => mutate(scope, endpoint, "PATCH", data),
                        })
                      }
                    >
                      Actualizar ticket
                    </Button>
                  )}
                  {!staff && can("support.reply") && (
                    <Button
                      variant="outline"
                      onClick={() => {
                        const reopen =
                          row.state === "CLOSED" || row.state === "RESOLVED";
                        setAction({
                          title: reopen ? "Reabrir ticket" : "Cerrar ticket",
                          run: () =>
                            mutate(scope, endpoint, "PATCH", {
                              state: reopen ? "OPEN" : "CLOSED",
                            }),
                        });
                      }}
                    >
                      {row.state === "CLOSED" || row.state === "RESOLVED"
                        ? "Reabrir"
                        : "Cerrar ticket"}
                    </Button>
                  )}
                </div>
              </>
            )
          )}
        </Dialog>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}
