"use client";

import { useState } from "react";
import { CalendarClock, CreditCard, Plus } from "lucide-react";
import Link from "next/link";
import { Empty, Skeleton } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import type { Page } from "@/lib/api";
import { message } from "@/lib/api";
import { availableVersions, cycles, reasons } from "./plans";
import { StorageIndicator, type Storage } from "./storage";
import {
  ActionDialog,
  Badge,
  date,
  DownloadLink,
  label,
  ListScreen,
  money,
  mutate,
  string,
  useResource,
  type Action,
  type Data,
  type Field,
  type RecordRow,
} from "./ui";

export type Can = (permission: string) => boolean;
const businessChoice = (rows: RecordRow[] = []) =>
  rows.map((row) => ({ value: row.id, label: string(row.name) }));
const dateField: Field = {
  key: "effective_at",
  label: "Vigente desde (opcional)",
  type: "datetime-local",
};

export function PlatformSubscriptions({
  can,
  tenantId,
}: {
  can: Can;
  tenantId?: string;
}) {
  const [action, setAction] = useState<Action | null>(null);
  const [history, setHistory] = useState<RecordRow | null>(null);
  const businesses = useResource<Page<RecordRow>>(
    "platform",
    "/platform/tenants?size=100",
    !tenantId && can("subscriptions.manage"),
  );
  const plans = useResource<Page<RecordRow>>(
    "platform",
    "/platform/plans?size=100",
    can("subscriptions.manage"),
  );
  const versions = availableVersions(plans.data);
  const view =
    "/platform/subscriptions" + (tenantId ? "?tenant_id=" + tenantId : "");
  const add = () =>
    setAction({
      title: "Asignar suscripción",
      fields: [
        ...(!tenantId
          ? [
              {
                key: "tenant_id",
                label: "Negocio",
                required: true,
                options: businessChoice(businesses.data?.items),
              },
            ]
          : []),
        {
          key: "version_id",
          label: "Versión del plan",
          options: versions,
          required: true,
        },
        {
          key: "cycle",
          label: "Ciclo",
          options: cycles,
          initial: "MONTHLY",
          required: true,
        },
        { key: "trial", label: "Iniciar período de prueba", type: "checkbox" },
        {
          key: "automatic",
          label: "Generar cobros de renovación automáticamente",
          type: "checkbox",
        },
        { key: "notes", label: "Observaciones", type: "textarea" },
      ],
      run: (data) =>
        mutate("platform", "/platform/subscriptions", "POST", {
          ...data,
          tenant_id: tenantId ?? data.tenant_id,
        }),
    });
  return (
    <>
      <ListScreen
        scope="platform"
        path={view}
        title="Suscripciones"
        create={
          can("subscriptions.manage") && (
            <Button onClick={add} disabled={!versions.length}>
              <Plus size={16} /> Asignar suscripción
            </Button>
          )
        }
        columns={[
          {
            label: "Negocio",
            render: (row) => (
              <Link
                className="text-link"
                href={"/superadmin/negocios/" + row.tenant_id}
              >
                {string(row.business)}
              </Link>
            ),
          },
          {
            label: "Plan",
            render: (row) => string(row.plan_name) + " · " + label(row.cycle),
          },
          {
            label: "Importe contratado",
            render: (row) => money(row.price_minor, string(row.currency)),
          },
          { label: "Vencimiento", render: (row) => date(row.period_end) },
          { label: "Estado", render: (row) => <Badge value={row.state} /> },
        ]}
        actions={(row) => {
          const path = "/platform/subscriptions/" + row.id;
          const terminal =
            row.state === "CANCELLED" || row.state === "SUSPENDED";
          const offer = (
            title: string,
            suffix: string,
            fields: Field[] = [],
          ) => (
            <Button
              size="small"
              variant="outline"
              onClick={() =>
                setAction({
                  title,
                  fields,
                  run: (data) =>
                    mutate(
                      "platform",
                      path + suffix,
                      "POST",
                      fields.length ? data : undefined,
                    ),
                })
              }
            >
              {title}
            </Button>
          );
          return (
            <>
              <Button
                size="small"
                variant="outline"
                onClick={() => setHistory(row)}
              >
                Historial
              </Button>
              {!terminal &&
                can("billing.manage") &&
                offer("Generar cobro de renovación", "/renew")}
              {can("subscriptions.manage") &&
                (terminal ? (
                  offer("Reactivar", "/reactivate", reasons)
                ) : (
                  <>
                    {offer("Cambiar plan", "/change-plan", [
                      {
                        key: "version_id",
                        label: "Versión nueva",
                        options: versions,
                        required: true,
                      },
                      {
                        key: "cycle",
                        label: "Ciclo",
                        options: cycles,
                        initial: row.cycle,
                        required: true,
                      },
                      dateField,
                      ...reasons,
                    ])}
                    {offer("Extender", "/extend", [
                      {
                        key: "ends_at",
                        label: "Nuevo vencimiento",
                        type: "datetime-local",
                        required: true,
                      },
                      ...reasons,
                    ])}
                    {offer("Suspender suscripción", "/suspend", reasons)}
                    {offer("Cancelar suscripción", "/cancel", reasons)}
                  </>
                ))}
            </>
          );
        }}
      />
      {history && (
        <Dialog
          open
          title={"Historial · " + history.business}
          description="Cambios en las condiciones del contrato."
          onOpenChange={(open) => !open && setHistory(null)}
        >
          <ListScreen
            scope="platform"
            path={"/platform/subscriptions/" + history.id + "/history"}
            title="Eventos"
            columns={[
              { label: "Operación", render: (row) => string(row.action) },
              { label: "Fecha", render: (row) => date(row.created_at) },
              { label: "Motivo", render: (row) => string(row.reason) },
            ]}
          />
        </Dialog>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export function Requests({ can }: { can: Can }) {
  const [action, setAction] = useState<Action | null>(null);
  return (
    <>
      <ListScreen
        scope="platform"
        path="/platform/subscription-requests"
        title="Solicitudes comerciales"
        columns={[
          {
            label: "Negocio",
            render: (row) => (
              <Link
                className="text-link"
                href={"/superadmin/negocios/" + row.tenant_id}
              >
                Ver negocio
              </Link>
            ),
          },
          { label: "Tipo", render: (row) => label(row.kind) },
          { label: "Comentario", render: (row) => string(row.comment) },
          { label: "Estado", render: (row) => <Badge value={row.state} /> },
          { label: "Vigencia", render: (row) => date(row.effective_at) },
        ]}
        actions={(row) =>
          row.state === "PENDING" &&
          can("subscriptions.manage") &&
          [true, false].map((approve) => (
            <Button
              key={String(approve)}
              size="small"
              variant="outline"
              onClick={() =>
                setAction({
                  title: approve ? "Aprobar solicitud" : "Rechazar solicitud",
                  fields: approve ? [dateField, ...reasons] : reasons,
                  run: (data) =>
                    mutate(
                      "platform",
                      "/platform/subscription-requests/" + row.id + "/decide",
                      "POST",
                      { ...data, approve },
                    ),
                })
              }
            >
              {approve ? "Aprobar" : "Rechazar"}
            </Button>
          ))
        }
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

type Feature = {
  code: string;
  name: string;
  contracted: boolean;
  implemented: boolean;
  available: boolean;
};
type Usage = {
  storage: Storage;
  used: Record<string, number>;
  limits: Record<string, number | null>;
  available: Record<string, number | null>;
};

export function TenantSubscription({
  scope,
  can,
}: {
  scope: string;
  can: Can;
}) {
  const [action, setAction] = useState<Action | null>(null);
  const [tab, setTab] = useState("Resumen");
  const base = "/tenant/subscription";
  const contract = useResource<Data>(scope, base);
  const usage = useResource<Usage>(scope, base + "/usage");
  const features = useResource<Feature[]>(scope, base + "/features");
  const plans = useResource<Page<RecordRow>>(
    scope,
    base + "/plans?size=100",
    tab === "Planes",
  );
  const versionOptions = availableVersions(plans.data);
  const row = contract.data;
  const balances = row?.balances as Record<string, number> | undefined;
  const assigned = row?.state !== "UNASSIGNED";
  const comment: Field = {
    key: "comment",
    label: "Comentario",
    type: "textarea",
  };
  const actions = can("subscription.request_change") && assigned;
  const requestRenew = () =>
    setAction({
      title: "Solicitar renovación",
      fields: [comment],
      run: (data) =>
        mutate(scope, base + "/change-request", "POST", {
          ...data,
          kind: "RENEW",
        }),
    });
  const tabs = [
    "Resumen",
    "Planes",
    ...(can("billing.view") ? ["Documentos"] : []),
    ...(can("payments.view") ? ["Pagos"] : []),
  ];
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Suscripción</h1>
          <p>Consulta las condiciones y los cobros de tu negocio.</p>
        </div>
        {actions && (
          <Button onClick={requestRenew}>
            <CalendarClock size={16} /> Solicitar renovación
          </Button>
        )}
      </div>
      <div className="commercial-tabs" aria-label="Secciones de suscripción">
        {tabs.map((item) => (
          <Button
            key={item}
            variant={item === tab ? "default" : "outline"}
            onClick={() => setTab(item)}
            aria-pressed={item === tab}
          >
            {item}
          </Button>
        ))}
        {can("support.view") && (
          <Button asChild variant="outline">
            <Link href="/app/soporte">Contactar a soporte</Link>
          </Button>
        )}
      </div>
      {contract.isPending ? (
        <Skeleton />
      ) : contract.isError ? (
        <p className="alert" role="alert">
          {message(contract.error)}
        </p>
      ) : (
        <>
          {tab === "Resumen" && (
            <>
              {assigned ? (
                <div className="summary-grid">
                  <section className="panel padded">
                    <h2>Plan contratado</h2>
                    <strong>{string(row?.plan_name)}</strong>
                    <p>
                      <Badge value={row?.state} />
                    </p>
                  </section>
                  <section className="panel padded">
                    <h2>Precio contratado</h2>
                    <strong>
                      {money(row?.price_minor, string(row?.currency))}
                    </strong>
                    <p className="muted">{label(row?.cycle)}</p>
                  </section>
                  <section className="panel padded">
                    <h2>Próximo vencimiento</h2>
                    <strong>{date(row?.period_end)}</strong>
                    <p className="muted">
                      {string(row?.days_remaining)} días restantes · Inicio{" "}
                      {date(row?.started_at)}
                    </p>
                  </section>
                </div>
              ) : (
                <section className="panel">
                  <Empty
                    title="Pendiente de asignación comercial"
                    detail="Raíz Digital puede asignar un plan a tu negocio."
                  />
                </section>
              )}
              {usage.data && <StorageIndicator storage={usage.data.storage} />}
              {assigned && (
                <section className="panel padded">
                  <h2>Uso y límites</h2>
                  {usage.data && (
                    <p>
                      Usuarios e invitaciones {usage.data.used.users} /{" "}
                      {usage.data.limits.users ?? "ilimitados"} · Sucursales{" "}
                      {usage.data.used.branches} /{" "}
                      {usage.data.limits.branches ?? "ilimitadas"}
                    </p>
                  )}
                  {balances && (
                    <p className="muted">
                      Saldo pendiente{" "}
                      {Object.entries(balances)
                        .map(([currency, amount]) => money(amount, currency))
                        .join(" · ") || money(0, string(row?.currency))}
                    </p>
                  )}
                </section>
              )}
              {assigned && (
                <section className="panel padded">
                  <h2>Funcionalidades contratadas</h2>
                  <ul className="commercial-features">
                    {features.data
                      ?.filter((feature) => feature.contracted)
                      .map((feature) => (
                        <li key={feature.code}>
                          <strong>{feature.name}</strong>
                          <span>
                            {feature.available
                              ? "Disponible"
                              : feature.implemented
                                ? "Restringida"
                                : "Futura"}
                          </span>
                        </li>
                      ))}
                  </ul>
                </section>
              )}
              {Array.isArray(row?.requests) && row.requests.length > 0 && (
                <section className="panel padded">
                  <h2>Solicitudes</h2>
                  <ul className="activity-list">
                    {(row.requests as RecordRow[]).map((item) => (
                      <li key={item.id}>
                        <div>
                          <strong>{label(item.kind)}</strong>
                          <small>
                            {date(item.created_at)} · {string(item.resolution)}
                          </small>
                        </div>
                        <Badge value={item.state} />
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}
          {tab === "Planes" && (
            <div className="summary-grid">
              {plans.data?.items.map((plan) => {
                const version = plan.current_version as Data;
                const limits = version.limits as Data;
                return (
                  <section
                    key={plan.id}
                    className="panel padded commercial-stack"
                  >
                    <h2>{string(plan.name)}</h2>
                    <p>
                      {money(
                        (version.prices_minor as Data).MONTHLY,
                        string(version.currency),
                      )}{" "}
                      al mes
                    </p>
                    <p>
                      Usuarios {string(limits.users ?? "ilimitados")} ·
                      Sucursales {string(limits.branches ?? "ilimitadas")}
                    </p>
                    <p className="muted">
                      {(version.features as string[])
                        .map(
                          (code) =>
                            features.data?.find(
                              (feature) => feature.code === code,
                            )?.name ?? code,
                        )
                        .join(" · ")}
                    </p>
                    {actions && versionOptions.length > 0 && (
                      <Button
                        variant="outline"
                        onClick={() =>
                          setAction({
                            title: "Solicitar " + plan.name,
                            fields: [
                              {
                                key: "cycle",
                                label: "Ciclo",
                                options: cycles.filter(
                                  (cycle) =>
                                    cycle.value in
                                    (version.prices_minor as Data),
                                ),
                                required: true,
                              },
                              comment,
                            ],
                            run: (data) =>
                              mutate(scope, base + "/change-request", "POST", {
                                ...data,
                                kind: "CHANGE",
                                version_id: version.id,
                              }),
                          })
                        }
                      >
                        Solicitar cambio
                      </Button>
                    )}
                  </section>
                );
              })}
            </div>
          )}
          {tab === "Documentos" && (
            <ListScreen
              scope={scope}
              path="/tenant/billing"
              title="Documentos internos de cobro"
              create={
                <DownloadLink path="/tenant/billing-export">
                  Exportar CSV
                </DownloadLink>
              }
              columns={documentColumns}
              actions={(doc) => (
                <>
                  <DownloadLink path={"/tenant/billing/" + doc.id + "/pdf"}>
                    PDF
                  </DownloadLink>
                  {can("payments.submit_proof") &&
                    Number(doc.balance_minor) > 0 && (
                      <Button
                        variant="outline"
                        size="small"
                        onClick={() =>
                          setAction({
                            title: "Adjuntar comprobante",
                            fields: [
                              {
                                key: "reference",
                                label: "Referencia",
                                required: true,
                              },
                              {
                                key: "amount_minor",
                                label: "Importe",
                                type: "money",
                                required: true,
                              },
                              {
                                key: "attachment",
                                label: "Comprobante",
                                type: "file",
                                required: true,
                              },
                            ],
                            run: (data) =>
                              mutate(
                                scope,
                                "/tenant/payments/submit-proof",
                                "POST",
                                { ...data, document_id: doc.id },
                              ),
                          })
                        }
                      >
                        <CreditCard size={15} /> Adjuntar pago
                      </Button>
                    )}
                </>
              )}
            />
          )}
          {tab === "Pagos" && (
            <ListScreen
              scope={scope}
              path="/tenant/payments"
              title="Historial de pagos"
              columns={paymentColumns}
              actions={(payment) => (
                <>
                  {payment.has_attachment === true && (
                    <DownloadLink
                      path={"/tenant/payments/" + payment.id + "/attachment"}
                    >
                      Adjunto
                    </DownloadLink>
                  )}
                  {payment.state === "CONFIRMED" && (
                    <DownloadLink
                      path={"/tenant/payments/" + payment.id + "/pdf"}
                    >
                      Comprobante
                    </DownloadLink>
                  )}
                </>
              )}
            />
          )}
        </>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export const documentColumns = [
  { label: "Documento", render: (row: RecordRow) => string(row.number_label) },
  {
    label: "Total",
    render: (row: RecordRow) => money(row.total_minor, string(row.currency)),
  },
  {
    label: "Saldo",
    render: (row: RecordRow) => money(row.balance_minor, string(row.currency)),
  },
  { label: "Vence", render: (row: RecordRow) => date(row.due_at) },
  { label: "Estado", render: (row: RecordRow) => <Badge value={row.state} /> },
];

export const paymentColumns = [
  { label: "Referencia", render: (row: RecordRow) => string(row.reference) },
  { label: "Concepto", render: (row: RecordRow) => string(row.concept) },
  {
    label: "Importe",
    render: (row: RecordRow) => money(row.amount_minor, string(row.currency)),
  },
  { label: "Fecha", render: (row: RecordRow) => date(row.paid_at) },
  { label: "Estado", render: (row: RecordRow) => <Badge value={row.state} /> },
];
