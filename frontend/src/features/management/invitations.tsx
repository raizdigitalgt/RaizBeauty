"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Link2, Mail, ShieldX } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { NotificationsPanel } from "@/features/commercial/administration";
import { PlatformBilling } from "@/features/commercial/billing";
import { BusinessStorage } from "@/features/commercial/storage";
import { PlatformSubscriptions } from "@/features/commercial/subscriptions";
import { SupportPanel } from "@/features/commercial/support";
import {
  ListScreen,
  date,
  string,
  useResource,
  type Data,
} from "@/features/commercial/ui";
import { toast } from "sonner";
import { Empty, Skeleton, Spinner, Status } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { api, message, write, type Page } from "@/lib/api";
import { formatDate } from "@/lib/utils";

type DeliveryStatus =
  "UNKNOWN" | "NOT_CONFIGURED" | "NOT_REQUESTED" | "SENT" | "FAILED";
type Invitation = {
  id: string;
  email: string;
  created_at: string;
  expires_at: string;
  status: "PENDING" | "ACCEPTED" | "EXPIRED" | "REVOKED";
  delivery_status: DeliveryStatus;
};
export type GeneratedInvitation = Invitation & { activation_link: string };
type InvitationHistory = Page<Invitation> & {
  smtp_available: boolean;
  can_generate: boolean;
};

const invitationLabels = {
  PENDING: "Pendiente",
  ACCEPTED: "Aceptada",
  EXPIRED: "Vencida",
  REVOKED: "Revocada",
};
const deliveryLabels = {
  UNKNOWN: "Sin registro de entrega",
  NOT_CONFIGURED: "SMTP sin configurar",
  NOT_REQUESTED: "Envío no solicitado",
  SENT: "Enviado por SMTP",
  FAILED: "Falló el envío",
};
const generatedMessages = {
  NOT_CONFIGURED:
    "Invitación generada correctamente. El servicio de correo electrónico no está configurado. Puedes copiar el enlace y compartirlo directamente con el propietario.",
  SENT: "Invitación generada correctamente. El servidor de correo aceptó el envío al propietario.",
  FAILED:
    "El servidor SMTP no aceptó el envío. Puedes copiar el enlace y compartirlo con el propietario.",
  NOT_REQUESTED:
    "Invitación generada correctamente. Copia el enlace para compartirlo con el propietario.",
  UNKNOWN:
    "Invitación generada correctamente. Copia el enlace para compartirlo con el propietario.",
};

export function GeneratedInvitationDialog({
  invitation,
  title,
  detailsHref,
  onClose,
}: {
  invitation: GeneratedInvitation;
  title: string;
  detailsHref?: string;
  onClose: () => void;
}) {
  const linkInput = useRef<HTMLInputElement>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(invitation.activation_link);
      toast.success("Enlace copiado.");
    } catch {
      linkInput.current?.focus();
      linkInput.current?.select();
      toast.info("El enlace está seleccionado para que lo copies.");
    }
  }

  return (
    <Dialog
      title={title}
      description={generatedMessages[invitation.delivery_status]}
      open
      onOpenChange={(open) => !open && onClose()}
    >
      <div className="form-stack">
        <p>
          <strong>{invitation.email}</strong> · Vence el{" "}
          {formatDate(invitation.expires_at)}
        </p>
        <label>
          Enlace de activación
          <input
            ref={linkInput}
            value={invitation.activation_link}
            readOnly
            spellCheck={false}
            autoComplete="off"
          />
        </label>
        <div className="invitation-actions">
          <Button type="button" onClick={copy}>
            <Copy size={16} /> Copiar enlace
          </Button>
          {detailsHref && (
            <Button asChild variant="outline">
              <Link href={detailsHref}>Ver invitaciones</Link>
            </Button>
          )}
          <Button type="button" variant="ghost" onClick={onClose}>
            Listo
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

type InvitationAction =
  { kind: "generate" | "send" } | { kind: "revoke"; invitation: Invitation };

function InvitationSection({ endpoint }: { endpoint: string }) {
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [action, setAction] = useState<InvitationAction | null>(null);
  const [generated, setGenerated] = useState<GeneratedInvitation | null>(null);
  const [busy, setBusy] = useState(false);
  const history = useQuery({
    queryKey: ["platform", endpoint, page],
    queryFn: () => api<InvitationHistory>(endpoint + "?page=" + page),
  });

  async function confirm() {
    if (!action || busy) return;
    setBusy(true);
    try {
      if (action.kind === "revoke") {
        await write(endpoint + "/" + action.invitation.id, "DELETE");
        toast.success("Invitación revocada.");
      } else {
        const invitation = await write<GeneratedInvitation>(endpoint, "POST", {
          send_email: action.kind === "send",
        });
        setGenerated(invitation);
        setPage(1);
      }
      setAction(null);
      void client.invalidateQueries({ queryKey: ["platform", endpoint] });
    } catch (error) {
      toast.error(message(error));
    } finally {
      setBusy(false);
    }
  }

  const confirmationTitle =
    action?.kind === "revoke"
      ? "Revocar invitación"
      : action?.kind === "send"
        ? "Reenviar al propietario"
        : "Generar nuevo enlace";

  return (
    <section className="panel padded" aria-labelledby="business-invitations">
      <div className="invitation-header">
        <div>
          <h2 id="business-invitations">Invitaciones</h2>
          {history.data && (
            <p className="muted">
              {history.data.smtp_available
                ? "SMTP configurado"
                : "SMTP sin configurar"}
            </p>
          )}
        </div>
        {history.data?.can_generate && (
          <div className="invitation-actions">
            <Button onClick={() => setAction({ kind: "generate" })}>
              <Link2 size={16} /> Generar nuevo enlace
            </Button>
            {history.data.smtp_available && (
              <Button
                variant="outline"
                onClick={() => setAction({ kind: "send" })}
              >
                <Mail size={16} /> Reenviar al propietario
              </Button>
            )}
          </div>
        )}
      </div>
      {history.isPending ? (
        <Skeleton />
      ) : history.isError ? (
        <p role="alert" className="alert">
          {message(history.error)}
        </p>
      ) : history.data.items.length ? (
        <>
          <ul className="table-list invitation-list">
            {history.data.items.map((entry) => (
              <li key={entry.id}>
                <div>
                  <strong>{entry.email}</strong>
                  <small>
                    Creada el {formatDate(entry.created_at)} · Vence el{" "}
                    {formatDate(entry.expires_at)}
                  </small>
                  <small>
                    Correo · {deliveryLabels[entry.delivery_status]}
                  </small>
                </div>
                <span
                  className={
                    "status status-invitation-" + entry.status.toLowerCase()
                  }
                >
                  <i />
                  {invitationLabels[entry.status]}
                </span>
                {entry.status === "PENDING" && (
                  <Button
                    variant="outline"
                    size="small"
                    onClick={() =>
                      setAction({ kind: "revoke", invitation: entry })
                    }
                  >
                    <ShieldX size={15} /> Revocar
                  </Button>
                )}
              </li>
            ))}
          </ul>
          {history.data.total > history.data.size && (
            <footer className="pagination">
              <span>
                {history.data.total} invitaciones · Página {page}
              </span>
              <div className="inline-actions">
                <Button
                  size="small"
                  variant="outline"
                  disabled={page === 1}
                  onClick={() => setPage(page - 1)}
                >
                  Anterior
                </Button>
                <Button
                  size="small"
                  variant="outline"
                  disabled={page * history.data.size >= history.data.total}
                  onClick={() => setPage(page + 1)}
                >
                  Siguiente
                </Button>
              </div>
            </footer>
          )}
        </>
      ) : (
        <Empty title="Aún no hay invitaciones" />
      )}
      {action && (
        <Dialog
          title={confirmationTitle}
          description={
            action.kind === "revoke"
              ? "El enlace de " +
                action.invitation.email +
                " quedará invalidado."
              : "Se creará una invitación para el propietario y se invalidará su enlace pendiente anterior."
          }
          open
          onOpenChange={(open) => !open && !busy && setAction(null)}
        >
          <div className="inline-actions form-actions">
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setAction(null)}
            >
              Cancelar
            </Button>
            <Button disabled={busy} onClick={confirm}>
              {busy && <Spinner />}Confirmar
            </Button>
          </div>
        </Dialog>
      )}
      {generated && (
        <GeneratedInvitationDialog
          title="Invitación generada"
          invitation={generated}
          onClose={() => setGenerated(null)}
        />
      )}
    </section>
  );
}

export function BusinessDetails({
  id,
  manageInvitations,
  permissions,
  initialTab,
}: {
  id: string;
  manageInvitations: boolean;
  permissions: string[];
  initialTab: string;
}) {
  const [tab, setTab] = useState(initialTab);
  const endpoint = "/platform/tenants/" + id;
  const can = (permission: string) =>
    permissions.includes("platform." + permission);
  const tabs = [
    ["Información general", "tenants.view"],
    ["Suscripción", "subscriptions.view"],
    ["Pagos", "payments.view"],
    ["Usuarios", "users.manage"],
    ["Sucursales", "tenants.view"],
    ["Invitaciones", "tenants.create"],
    ["Configuración", "tenants.view"],
    ["Notificaciones", "notifications.manage"],
    ["Soporte", "support.view"],
    ["Auditoría", "audit.view"],
  ];
  const configuration = useResource<Data>(
    "platform",
    endpoint + "/operations/settings",
    tab === "Configuración",
  );
  const result = useQuery({
    queryKey: ["platform", "business-details", id],
    queryFn: () =>
      api<Data & { name: string; email: string; slug: string; status: string }>(
        endpoint,
      ),
  });
  if (result.isPending) return <Skeleton />;
  if (result.isError)
    return (
      <p role="alert" className="alert">
        {message(result.error)}
      </p>
    );
  const business = result.data;
  return (
    <>
      <Link className="text-link" href="/superadmin/negocios">
        Volver a negocios
      </Link>
      <div className="page-heading">
        <div>
          <h1>{business.name}</h1>
          <p>{business.email}</p>
        </div>
        <Status value={business.status} />
      </div>
      <div className="commercial-tabs" aria-label="Información del negocio">
        {tabs
          .filter(([, permission]) => can(permission))
          .map(([name]) => (
            <Button
              key={name}
              variant={name === tab ? "default" : "outline"}
              aria-pressed={name === tab}
              onClick={() => setTab(name)}
            >
              {name}
            </Button>
          ))}
      </div>
      {tab === "Información general" && (
        <section className="panel padded">
          <dl className="details-grid">
            {Object.entries({
              legal_name: "Razón social",
              slug: "Identificador público",
              phone: "Teléfono",
              address: "Dirección",
              department: "Departamento",
              municipality: "Municipio",
              created_at: "Registro",
            }).map(([key, label]) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd>
                  {key === "created_at"
                    ? date(business[key])
                    : string(business[key]) || "—"}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {tab === "Suscripción" && (
        <>
          <BusinessStorage id={id} />
          <PlatformSubscriptions can={can} tenantId={id} />
        </>
      )}
      {tab === "Pagos" && (
        <>
          <PlatformBilling can={can} kind="payments" tenantId={id} />
          {can("billing.view") && (
            <PlatformBilling can={can} kind="documents" tenantId={id} />
          )}
        </>
      )}
      {tab === "Usuarios" && (
        <ListScreen
          scope="platform"
          path={endpoint + "/operations/users"}
          title="Usuarios del negocio"
          columns={[
            { label: "Usuario", render: (row) => string(row.name) },
            { label: "Correo", render: (row) => string(row.email) },
            {
              label: "Estado",
              render: (row) => (row.active ? "Activo" : "Inactivo"),
            },
            { label: "Último acceso", render: (row) => date(row.last_access) },
          ]}
        />
      )}
      {tab === "Sucursales" && (
        <ListScreen
          scope="platform"
          path={endpoint + "/operations/branches"}
          title="Sucursales del negocio"
          columns={[
            { label: "Sucursal", render: (row) => string(row.name) },
            { label: "Código", render: (row) => string(row.code) },
            {
              label: "Estado",
              render: (row) => (row.active ? "Activa" : "Inactiva"),
            },
          ]}
        />
      )}
      {tab === "Invitaciones" && manageInvitations && (
        <InvitationSection endpoint={endpoint + "/invitations"} />
      )}
      {tab === "Configuración" && (
        <section className="panel padded">
          <h2>Configuración del negocio</h2>
          <p>
            {string(business.language)} · {string(business.currency)} ·{" "}
            {string(business.timezone)}
          </p>
          {configuration.data && (
            <p>
              Colores {string(configuration.data.primary_color)} ·{" "}
              {string(configuration.data.secondary_color)}
            </p>
          )}
        </section>
      )}
      {tab === "Notificaciones" && (
        <NotificationsPanel scope="platform" can={can} tenantId={id} />
      )}
      {tab === "Soporte" && (
        <SupportPanel scope="platform" can={can} tenantId={id} />
      )}
      {tab === "Auditoría" && (
        <ListScreen
          scope="platform"
          path={endpoint + "/operations/audit"}
          title="Auditoría del negocio"
          columns={[
            { label: "Operación", render: (row) => string(row.action) },
            { label: "Resultado", render: (row) => string(row.result) },
            { label: "Fecha", render: (row) => date(row.created_at) },
          ]}
        />
      )}
    </>
  );
}
