"use client";

import { useState } from "react";
import { HardDriveDownload, Mail, Plus } from "lucide-react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Empty, Skeleton } from "@/components/common";
import { message } from "@/lib/api";
import {
  ActionDialog,
  Badge,
  date,
  ListScreen,
  mutate,
  protectedDownload,
  string,
  useResource,
  type Action,
  type Data,
  type Field,
  type RecordRow,
} from "./ui";
import type { Can } from "./subscriptions";

export function Backups({ can }: { can: Can }) {
  const [action, setAction] = useState<Action | null>(null);
  const endpoint = "/platform/backups";
  return (
    <>
      <ListScreen
        scope="platform"
        path={endpoint}
        title="Respaldos globales cifrados"
        columns={[
          { label: "Fecha", render: (row) => date(row.created_at) },
          { label: "Tamaño", render: (row) => string(row.size) + " bytes" },
          { label: "Migración", render: (row) => string(row.revision) },
          {
            label: "Integridad",
            render: (row) =>
              row.deleted_at
                ? "Eliminado por retención"
                : row.verified === null
                  ? "Pendiente de verificar"
                  : row.verified
                    ? "Verificado"
                    : "Inválido",
          },
        ]}
        create={
          can("backups.create") && (
            <Button
              onClick={() =>
                setAction({
                  title: "Crear respaldo",
                  description:
                    "Se cifrará una copia consistente de la base SQLite.",
                  run: () => mutate("platform", endpoint, "POST"),
                })
              }
            >
              <Plus size={16} /> Crear respaldo
            </Button>
          )
        }
        actions={(row) =>
          !row.deleted_at && (
            <>
              {can("backups.create") && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Verificar respaldo",
                      description:
                        "Se comprueban el cifrado, el manifiesto y la integridad SQLite.",
                      run: () =>
                        mutate(
                          "platform",
                          endpoint + "/" + row.id + "/verify",
                          "POST",
                        ),
                    })
                  }
                >
                  Verificar
                </Button>
              )}
              {can("backups.download") && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Descargar respaldo",
                      description:
                        "Confirma tu identidad antes de descargar datos globales cifrados.",
                      fields: [
                        {
                          key: "password",
                          label: "Contraseña actual",
                          type: "password",
                          required: true,
                        },
                        {
                          key: "code",
                          label:
                            "TOTP o código de recuperación (si tienes doble factor)",
                        },
                      ],
                      run: (data) =>
                        protectedDownload(
                          endpoint + "/" + row.id + "/download",
                          data,
                        ),
                    })
                  }
                >
                  <HardDriveDownload size={15} /> Descargar
                </Button>
              )}
              {Boolean(row.expired) && can("backups.restore") && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Eliminar respaldo vencido",
                      description:
                        "El archivo cifrado se eliminará. La auditoría conservará la operación.",
                      run: () =>
                        mutate("platform", endpoint + "/" + row.id, "DELETE"),
                    })
                  }
                >
                  Eliminar vencido
                </Button>
              )}
            </>
          )
        }
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

function Smtp({ can }: { can: Can }) {
  const [action, setAction] = useState<Action | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const path = "/platform/settings/smtp";
  const data = useResource<Data>("platform", path, can("smtp.manage"));
  const row = data.data ?? {};
  const server = () =>
    setAction({
      title: "Configurar correo SMTP",
      fields: [
        {
          key: "host",
          label: "Servidor autorizado",
          initial: row.host,
          required: true,
        },
        {
          key: "port",
          label: "Puerto",
          type: "number",
          initial: row.port ?? 587,
          required: true,
        },
        {
          key: "encryption",
          label: "Cifrado",
          initial: row.encryption ?? "STARTTLS",
          required: true,
          options: [
            { value: "STARTTLS", label: "STARTTLS" },
            { value: "TLS", label: "SSL/TLS" },
            { value: "PLAIN", label: "Sin cifrado" },
          ],
        },
        { key: "username", label: "Usuario", initial: row.username },
        {
          key: "password",
          label: row.has_password
            ? "Contraseña nueva (actual guardada)"
            : "Contraseña",
          type: "password",
        },
        {
          key: "sender",
          label: "Remitente",
          type: "email",
          initial: row.sender,
          required: true,
        },
        {
          key: "sender_name",
          label: "Nombre del remitente",
          initial: row.sender_name ?? "Raíz Beauty",
        },
        {
          key: "reply_to",
          label: "Responder a",
          type: "email",
          nullable: true,
          initial: row.reply_to,
        },
        {
          key: "timeout",
          label: "Tiempo de espera en segundos",
          type: "number",
          initial: row.timeout ?? 8,
        },
        {
          key: "enabled",
          label: "Activar SMTP",
          type: "checkbox",
          initial: row.enabled ?? true,
        },
      ],
      run: (values) => mutate("platform", path, "PUT", values),
    });
  return (
    <section className="panel padded commercial-stack">
      <div className="section-heading">
        <h2>
          <Mail size={17} /> Correo electrónico (SMTP)
        </h2>
        {can("smtp.manage") && (
          <Button onClick={server}>Configurar SMTP</Button>
        )}
      </div>
      {data.isPending ? (
        <Skeleton />
      ) : data.isError ? (
        <p role="alert" className="alert">
          {message(data.error)}
        </p>
      ) : (
        <>
          <p>
            <Badge value={row.enabled ? "ACTIVE" : "INACTIVE"} />{" "}
            {string(row.host ?? "Configuración del entorno")}
          </p>
          <p className="muted">
            Credencial {row.has_password ? "••••••••" : "sin configurar"} ·
            Última prueba {date(row.last_test_at)}
          </p>
          {(result || row.last_test) && (
            <p role="status">
              <Badge value={result ?? row.last_test} />
            </p>
          )}
          {can("smtp.test") && row.source === "DATABASE" && (
            <Button
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Enviar correo de prueba",
                  fields: [
                    {
                      key: "recipient",
                      label: "Correo destinatario",
                      type: "email",
                      required: true,
                    },
                  ],
                  run: (values) =>
                    mutate("platform", path + "/test", "POST", values),
                  result: (data) => setResult(string((data as Data).outcome)),
                })
              }
            >
              Enviar prueba
            </Button>
          )}
        </>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </section>
  );
}

const sections: Record<string, { label: string; fields: Field[] }> = {
  general: {
    label: "General",
    fields: [
      {
        key: "platform_name",
        label: "Nombre de plataforma",
        initial: "Raíz Beauty",
        required: true,
      },
      {
        key: "commercial_name",
        label: "Nombre comercial",
        initial: "Raíz Digital",
      },
      {
        key: "support_email",
        label: "Correo de soporte",
        type: "email",
        nullable: true,
      },
      { key: "support_phone", label: "Teléfono de soporte" },
      { key: "address", label: "Dirección" },
      { key: "language", label: "Idioma", initial: "es-GT" },
      { key: "currency", label: "Moneda", initial: "GTQ" },
      { key: "timezone", label: "Zona horaria", initial: "America/Guatemala" },
      { key: "logo_url", label: "Logotipo", type: "url", nullable: true },
      { key: "favicon_url", label: "Favicon", type: "url", nullable: true },
    ],
  },
  appearance: {
    label: "Apariencia",
    fields: [
      {
        key: "login_logo_url",
        label: "Logotipo de acceso",
        type: "url",
        nullable: true,
      },
      {
        key: "login_image_url",
        label: "Imagen de acceso",
        type: "url",
        nullable: true,
      },
      {
        key: "accent",
        label: "Color principal",
        type: "color",
        initial: "#b784f5",
      },
      {
        key: "secondary",
        label: "Color secundario",
        type: "color",
        initial: "#d4b5ff",
      },
      {
        key: "slogan",
        label: "Eslogan",
        initial: "La belleza de tener todo bajo control.",
      },
      {
        key: "welcome",
        label: "Texto de bienvenida",
        initial: "Bienvenido a Raíz Beauty",
      },
    ],
  },
  commercial: {
    label: "Comercial",
    fields: [
      {
        key: "trial_days",
        label: "Días de prueba",
        type: "number",
        initial: 14,
      },
      {
        key: "grace_days",
        label: "Días de gracia",
        type: "number",
        initial: 5,
      },
      {
        key: "reminders",
        label: "Días de recordatorio separados por comas",
        initial: "7, 3, 1, 0",
      },
      {
        key: "automatic_documents",
        label: "Generar cobros automáticos",
        type: "checkbox",
      },
      {
        key: "payment_methods",
        label: "Métodos habilitados",
        multiple: true,
        initial: ["CASH", "TRANSFER", "DEPOSIT", "MANUAL_CARD", "OTHER"],
        options: Object.entries({
          CASH: "Efectivo",
          TRANSFER: "Transferencia",
          DEPOSIT: "Depósito",
          MANUAL_CARD: "Tarjeta manual",
          OTHER: "Otro",
        }).map(([value, label]) => ({ value, label })),
      },
      {
        key: "transfer_instructions",
        label: "Instrucciones de transferencia",
        type: "textarea",
      },
      {
        key: "billing_information",
        label: "Información de cobro",
        type: "textarea",
      },
    ],
  },
  security: {
    label: "Seguridad",
    fields: [
      {
        key: "invitation_hours",
        label: "Vigencia de invitación en horas",
        type: "number",
        initial: 72,
      },
    ],
  },
  maintenance: {
    label: "Mantenimiento",
    fields: [
      {
        key: "automatic_backups",
        label: "Crear respaldo diario",
        type: "checkbox",
      },
      {
        key: "retention_days",
        label: "Retención en días",
        type: "number",
        initial: 30,
      },
    ],
  },
};

export function SettingsPanel({ can }: { can: Can }) {
  const [tab, setTab] = useState("general");
  const [action, setAction] = useState<Action | null>(null);
  const data = useResource<{ sections: Record<string, Data> }>(
    "platform",
    "/platform/settings",
    can("settings.manage"),
  );
  const definition = sections[tab];
  const configured = data.data?.sections[tab] ?? {};
  return (
    <>
      <div className="commercial-tabs" aria-label="Configuración">
        {[
          ...Object.entries(sections).map(([value, section]) => [
            value,
            section.label,
          ]),
          ["smtp", "Correo SMTP"],
        ]
          .filter(([value]) => value !== "smtp" || can("smtp.manage"))
          .map(([value, label]) => (
            <Button
              key={value}
              variant={tab === value ? "default" : "outline"}
              aria-pressed={tab === value}
              onClick={() => setTab(value)}
            >
              {label}
            </Button>
          ))}
      </div>
      {tab === "smtp" ? (
        <Smtp can={can} />
      ) : (
        <section className="panel padded commercial-stack">
          <div className="section-heading">
            <h2>{definition.label}</h2>
            <Button
              onClick={() =>
                setAction({
                  title: "Editar " + definition.label.toLowerCase(),
                  fields: definition.fields.map((field) => ({
                    ...field,
                    initial: configured[field.key] ?? field.initial,
                  })),
                  run: (values) =>
                    mutate("platform", "/platform/settings/" + tab, "PUT", {
                      ...values,
                      ...(tab === "commercial"
                        ? {
                            reminders: string(values.reminders)
                              .split(",")
                              .map((value) => Number(value.trim())),
                          }
                        : {}),
                    }),
                })
              }
            >
              Editar ajustes
            </Button>
          </div>
          {tab === "appearance" && (
            <Button
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Restaurar apariencia predeterminada",
                  run: () =>
                    mutate(
                      "platform",
                      "/platform/settings/appearance",
                      "DELETE",
                    ),
                })
              }
            >
              Restaurar apariencia predeterminada
            </Button>
          )}
          <dl className="details-grid">
            {definition.fields.map((field) => (
              <div key={field.key}>
                <dt>{field.label}</dt>
                <dd>
                  {field.type === "checkbox"
                    ? configured[field.key]
                      ? "Sí"
                      : "No"
                    : string(configured[field.key] ?? field.initial) || "—"}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export function Templates({ can }: { can: Can }) {
  const [action, setAction] = useState<Action | null>(null);
  const [preview, setPreview] = useState<Data>();
  const [delivery, setDelivery] = useState<string>();
  return (
    <>
      <ListScreen
        scope="platform"
        path="/platform/email-templates"
        title="Plantillas de correo"
        columns={[
          { label: "Plantilla", render: (row) => string(row.name) },
          {
            label: "Asunto",
            render: (row) => string((row.current as Data).subject),
          },
          {
            label: "Versión",
            render: (row) => string((row.current as Data).version),
          },
        ]}
        actions={(row) => (
          <>
            <Button
              size="small"
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Editar " + row.name,
                  description:
                    "Las variables admiten nombres como {{negocio}}, {{usuario}} y {{enlace_invitacion}}.",
                  fields: [
                    {
                      key: "subject",
                      label: "Asunto",
                      initial: (row.current as Data).subject,
                      required: true,
                    },
                    {
                      key: "body",
                      label: "Contenido",
                      type: "textarea",
                      initial: (row.current as Data).body,
                      required: true,
                    },
                  ],
                  run: (data) =>
                    mutate(
                      "platform",
                      "/platform/email-templates/" + row.id,
                      "PATCH",
                      data,
                    ),
                })
              }
            >
              Editar versión
            </Button>
            <Button
              size="small"
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Vista previa de plantilla",
                  fields: [
                    {
                      key: "negocio",
                      label: "Nombre de negocio de ejemplo",
                      initial: "Raíz Beauty",
                    },
                  ],
                  run: (values) =>
                    mutate(
                      "platform",
                      "/platform/email-templates/" + row.id + "/preview",
                      "POST",
                      { values },
                    ),
                  result: (data) => setPreview(data as Data),
                })
              }
            >
              Vista previa
            </Button>
            {can("smtp.test") && (
              <Button
                size="small"
                variant="outline"
                onClick={() =>
                  setAction({
                    title: "Enviar prueba de " + row.name,
                    fields: [
                      {
                        key: "recipient",
                        label: "Correo",
                        type: "email",
                        required: true,
                      },
                    ],
                    run: (values) =>
                      mutate(
                        "platform",
                        "/platform/email-templates/" + row.id + "/test",
                        "POST",
                        values,
                      ),
                    result: (data) =>
                      setDelivery(string((data as Data).outcome)),
                  })
                }
              >
                Enviar prueba
              </Button>
            )}
          </>
        )}
      />
      {preview && (
        <section className="panel padded">
          <h2>{string(preview.subject)}</h2>
          <p className="commercial-message">{string(preview.body)}</p>
        </section>
      )}
      {delivery && (
        <p className="panel padded" role="status">
          {delivery === "SENT"
            ? "El servidor SMTP aceptó el correo de prueba."
            : "El servidor SMTP no aceptó el correo de prueba."}
        </p>
      )}
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export function NotificationsPanel({
  scope,
  can,
  tenantId,
}: {
  scope: string;
  can: Can;
  tenantId?: string;
}) {
  const [action, setAction] = useState<Action | null>(null);
  const platform = scope === "platform";
  const path = platform ? "/platform/notifications" : "/tenant/notifications";
  return (
    <>
      <ListScreen
        scope={scope}
        path={path}
        title="Notificaciones"
        columns={[
          {
            label: "Mensaje",
            render: (row) => (
              <>
                <strong>{string(row.title)}</strong>
                <p className="muted">{string(row.body)}</p>
              </>
            ),
          },
          { label: "Fecha", render: (row) => date(row.created_at) },
          {
            label: "Prioridad",
            render: (row) => <Badge value={row.priority} />,
          },
          {
            label: "Lectura",
            render: (row) => (row.read ? "Leída" : "Sin leer"),
          },
        ]}
        create={
          platform && can("notifications.manage") ? (
            <Button
              onClick={() =>
                setAction({
                  title: "Enviar comunicado",
                  fields: [
                    { key: "title", label: "Título", required: true },
                    {
                      key: "body",
                      label: "Mensaje",
                      type: "textarea",
                      required: true,
                    },
                    {
                      key: "audience",
                      label: "Destinatarios",
                      initial: "OWNERS",
                      options: [
                        {
                          value: "OWNERS",
                          label: "Propietarios y administradores",
                        },
                        {
                          value: "TENANT_USERS",
                          label: "Usuarios de negocios",
                        },
                        ...(!tenantId
                          ? [
                              {
                                value: "PLATFORM",
                                label: "Personal de plataforma",
                              },
                            ]
                          : []),
                      ],
                    },
                    ...(!tenantId
                      ? [
                          {
                            key: "tenant_id",
                            label: "ID de negocio (opcional)",
                          },
                        ]
                      : []),
                    { key: "plan_id", label: "ID de plan (opcional)" },
                    { key: "user_id", label: "ID de usuario (opcional)" },
                    {
                      key: "kind",
                      label: "Tipo",
                      initial: "SYSTEM",
                      options: Object.entries({
                        COMMERCIAL: "Comercial",
                        FINANCIAL: "Financiera",
                        SECURITY: "Seguridad",
                        SYSTEM: "Sistema",
                        SUPPORT: "Soporte",
                        MAINTENANCE: "Mantenimiento",
                        UPDATE: "Actualización",
                      }).map(([value, label]) => ({ value, label })),
                    },
                    {
                      key: "priority",
                      label: "Prioridad",
                      options: [
                        { value: "NORMAL", label: "Normal" },
                        { value: "HIGH", label: "Alta" },
                      ],
                      initial: "NORMAL",
                    },
                    {
                      key: "link",
                      label: "Enlace interno",
                      options: [
                        "/app/suscripcion",
                        "/app/soporte",
                        "/app/notificaciones",
                        "/superadmin",
                      ].map((value) => ({ value, label: value })),
                    },
                    {
                      key: "expires_at",
                      label: "Expira el",
                      type: "datetime-local",
                    },
                  ],
                  run: (values) =>
                    mutate(scope, path, "POST", {
                      ...values,
                      tenant_id: tenantId ?? values.tenant_id,
                    }),
                })
              }
            >
              Enviar comunicado
            </Button>
          ) : !platform ? (
            <Button
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Marcar todas como leídas",
                  run: () => mutate(scope, path + "/read-all", "POST"),
                })
              }
            >
              Leer todas
            </Button>
          ) : undefined
        }
        actions={(row) => (
          <>
            {typeof row.link === "string" && (
              <Button asChild size="small" variant="outline">
                <Link href={row.link}>Abrir</Link>
              </Button>
            )}
            {!row.read && (
              <Button
                size="small"
                variant="outline"
                onClick={() =>
                  setAction({
                    title: "Marcar como leída",
                    run: () =>
                      mutate(scope, path + "/" + row.id + "/read", "POST"),
                  })
                }
              >
                Marcar leída
              </Button>
            )}
          </>
        )}
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export function Sessions() {
  const [action, setAction] = useState<Action | null>(null);
  return (
    <>
      <ListScreen
        scope="platform"
        path="/platform/sessions"
        title="Sesiones activas"
        columns={[
          { label: "Usuario", render: (row) => string(row.user) },
          { label: "Contexto", render: (row) => string(row.area) },
          { label: "Último acceso", render: (row) => date(row.last_seen_at) },
          { label: "Expira", render: (row) => date(row.expires_at) },
        ]}
        actions={(row) => (
          <Button
            size="small"
            variant="outline"
            onClick={() =>
              setAction({
                title: "Revocar sesión",
                run: () =>
                  mutate("platform", "/platform/sessions/" + row.id, "DELETE"),
              })
            }
          >
            Revocar
          </Button>
        )}
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export function DeliveryHistory({ can }: { can: Can }) {
  const [action, setAction] = useState<Action | null>(null);
  return (
    <>
      <ListScreen
        scope="platform"
        path="/platform/email-outbox"
        title="Cola de correo"
        columns={[
          { label: "Plantilla", render: (row) => string(row.template) },
          { label: "Estado", render: (row) => <Badge value={row.state} /> },
          { label: "Intentos", render: (row) => string(row.attempts) },
          {
            label: "Próximo intento",
            render: (row) =>
              ["PENDING", "SENDING"].includes(string(row.state))
                ? date(row.next_attempt)
                : "—",
          },
        ]}
      />
      <ListScreen
        scope="platform"
        path="/platform/email-deliveries"
        title="Estado de envíos"
        columns={[
          { label: "Operación", render: (row) => string(row.operation) },
          { label: "Fecha", render: (row) => date(row.created_at) },
          {
            label: "Resultado",
            render: (row) => <Badge value={row.outcome} />,
          },
          {
            label: "Código de error",
            render: (row) => string(row.error_code) || "—",
          },
        ]}
        actions={(row) =>
          can("smtp.test") &&
          row.queue_state === "FAILED" && (
            <Button
              size="small"
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Reintentar envío",
                  run: () =>
                    mutate(
                      "platform",
                      `/platform/email-deliveries/${row.id}/retry`,
                      "POST",
                    ),
                })
              }
            >
              Reintentar
            </Button>
          )
        }
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export function SystemStatus() {
  const result = useResource<Data>("platform", "/platform/system");
  if (result.isPending) return <Skeleton />;
  if (result.isError)
    return (
      <p role="alert" className="alert">
        {message(result.error)}
      </p>
    );
  const row = result.data;
  const worker = row.worker as Data;
  const smtp = row.smtp as Data;
  const storage = row.storage as Data;
  const workerState =
    worker.status === "RUNNING"
      ? "Operativo"
      : worker.status === "DEGRADED"
        ? "Con fallos"
        : "Sin actividad reciente";
  return (
    <section className="panel padded">
      <h2>Estado del sistema</h2>
      <p>
        Versión {string(row.app_version)} · Migración {string(row.revision)} ·
        Último respaldo {date(row.latest_backup)}
      </p>
      <dl className="details-grid">
        <div>
          <dt>Base de datos</dt>
          <dd>{row.database === "ready" ? "Disponible" : "Sin respuesta"}</dd>
        </div>
        <div>
          <dt>Almacenamiento privado</dt>
          <dd>
            {storage.status === "ready"
              ? "Disponible"
              : storage.status === "not_initialized"
                ? "Por inicializar"
                : "Sin acceso"}
          </dd>
        </div>
        <div>
          <dt>SMTP</dt>
          <dd>
            {smtp.enabled ? "Habilitado" : "Deshabilitado"}{" "}
            {smtp.last_test ? <Badge value={smtp.last_test} /> : null}
          </dd>
        </div>
        <div>
          <dt>Worker</dt>
          <dd>{workerState}</dd>
        </div>
        <div>
          <dt>Última ejecución</dt>
          <dd>{date(worker.last_run)}</dd>
        </div>
        <div>
          <dt>Último ciclo exitoso</dt>
          <dd>{date(worker.last_success_at)}</dd>
        </div>
        <div>
          <dt>Próxima ejecución prevista</dt>
          <dd>{date(worker.next_run)}</dd>
        </div>
        <div>
          <dt>Pendientes / completadas / fallidas</dt>
          <dd>
            {string(worker.pending)} / {string(worker.completed)} /{" "}
            {string(worker.failed)}
          </dd>
        </div>
      </dl>
      {Array.isArray(row.jobs) && row.jobs.length ? (
        <ul className="activity-list">
          {(row.jobs as RecordRow[]).map((job) => (
            <li key={job.id}>
              <div>
                <strong>{string(job.key)}</strong>
                <small>
                  {job.enabled ? "Habilitado" : "Deshabilitado"} · Última
                  ejecución {date(job.last_run)}
                </small>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <Empty title="El worker aún no ha registrado tareas" />
      )}
    </section>
  );
}
