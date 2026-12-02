"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Ban,
  Bell,
  Building2,
  CalendarDays,
  CalendarRange,
  ChartNoAxesCombined,
  CircleDollarSign,
  Scissors,
  Store,
  UserCheck,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Empty, Skeleton, Status } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api, message, workspaceApi, type Me, type Page } from "@/lib/api";
import { formatDate, kinds } from "@/lib/utils";

type Event = { id: string; action: string; result: string; created_at: string };
type Metrics = {
  tenants: number;
  active_tenants: number;
  suspended_tenants: number;
  branches: number;
  users: number;
  active_users: number;
  recent_tenants: {
    id: string;
    name: string;
    slug: string;
    status: string;
    created_at: string;
    is_demo: boolean;
  }[];
  recent_activity: Event[];
  distribution: { type: string; count: number }[];
};
type Notification = {
  id: string;
  title: string;
  body: string;
  created_at: string;
};

function Metric({
  label,
  value,
  detail,
  icon,
}: {
  label: string;
  value: number | string;
  detail?: string;
  icon: ReactNode;
}) {
  return (
    <article className="panel metric">
      <div>
        <span className="metric-label">{label}</span>
        <span className="metric-icon">{icon}</span>
      </div>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </article>
  );
}

export function actionLabel(action: string) {
  const labels: Record<string, string> = {
    "auth.login": "Inicio de sesión",
    "auth.logout": "Cierre de sesión",
    "auth.refresh_reuse": "Sesión revocada por reutilización",
    "auth.accept_invitation": "Invitación aceptada",
    "auth.password_change": "Contraseña actualizada",
    "auth.password_reset": "Contraseña restablecida",
    "auth.verify_email": "Correo verificado",
    "auth.mfa_enabled": "Doble factor activado",
    "auth.mfa_disabled": "Doble factor desactivado",
    "session.revoke": "Sesión revocada",
    "platform.tenant_created": "Negocio registrado",
    "platform.tenant_active": "Negocio activado",
    "platform.tenant_suspended": "Negocio suspendido",
    "platform.tenant_archived": "Negocio archivado",
    "platform.tenant_updated": "Negocio actualizado",
    "platform.branch_created": "Sucursal principal creada",
    "platform.owner_invited": "Propietario invitado",
    "tenant.branch_created": "Sucursal creada",
    "platform.owner_reinvited": "Invitación de propietario reenviada",
    "platform.owner_invitation_generated": "Enlace de propietario generado",
    "platform.invitation_revoked": "Invitación revocada",
    "platform.user_activated": "Usuario global activado",
    "platform.user_deactivated": "Usuario global desactivado",
    "platform.superadmin_created": "Superadministrador creado",
    "tenant.branch_updated": "Sucursal actualizada",
    "tenant.user_invited": "Usuario invitado",
    "tenant.user_reinvited": "Invitación reenviada",
    "tenant.membership_updated": "Membresía actualizada",
    "tenant.profile_updated": "Perfil actualizado",
    "tenant.settings_updated": "Personalización actualizada",
    "tenant.role_created": "Rol creado",
    "tenant.role_updated": "Rol actualizado",
  };
  return labels[action] ?? action;
}

export function PlatformDashboard({ me }: { me: Me }) {
  const metrics = useQuery({
    queryKey: ["platform", "dashboard"],
    queryFn: () => api<Metrics>("/platform/dashboard"),
  });
  const can = (key: string) => me.permissions.includes("platform." + key);
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Dashboard</h1>
          <p>Resumen general de la plataforma Raíz Beauty.</p>
        </div>
        {can("tenants.create") && (
          <Button asChild>
            <Link href="/superadmin/negocios/nuevo">
              <Building2 size={17} /> Nuevo negocio
            </Link>
          </Button>
        )}
      </div>
      {metrics.isPending ? (
        <Skeleton />
      ) : metrics.isError ? (
        <p role="alert" className="alert">
          {message(metrics.error)}
        </p>
      ) : (
        <>
          <div className="metrics-grid six">
            <Metric
              label="Negocios"
              icon={<Building2 size={17} />}
              value={metrics.data.tenants}
            />
            <Metric
              label="Negocios activos"
              icon={<Activity size={17} />}
              value={metrics.data.active_tenants}
            />
            <Metric
              label="Suspendidos"
              icon={<Ban size={17} />}
              value={metrics.data.suspended_tenants}
            />
            <Metric
              label="Sucursales"
              icon={<Store size={17} />}
              value={metrics.data.branches}
            />
            <Metric
              label="Usuarios"
              icon={<Users size={17} />}
              value={metrics.data.users}
            />
            <Metric
              label="Usuarios activos"
              icon={<UserCheck size={17} />}
              value={metrics.data.active_users}
            />
          </div>
          <div className="dashboard-grid">
            <section className="panel padded">
              <h2>Negocios por categoría</h2>
              <p className="muted">Distribución por tipo de negocio</p>
              {metrics.data.distribution.length ? (
                <div
                  className="real-chart"
                  role="img"
                  aria-label={metrics.data.distribution
                    .map((row) => kinds[row.type] + " " + row.count)
                    .join(", ")}
                >
                  <ResponsiveContainer width="100%" height={265}>
                    <BarChart
                      data={metrics.data.distribution.map((row) => ({
                        ...row,
                        name: kinds[row.type] ?? row.type,
                      }))}
                    >
                      <CartesianGrid vertical={false} stroke="var(--border)" />
                      <XAxis
                        dataKey="name"
                        tick={{ fill: "var(--muted)", fontSize: 12 }}
                        tickLine={false}
                      />
                      <YAxis
                        allowDecimals={false}
                        width={28}
                        tick={{ fill: "var(--muted)", fontSize: 12 }}
                        tickLine={false}
                      />
                      <Tooltip
                        contentStyle={{
                          background: "var(--surface)",
                          border: "1px solid var(--border)",
                          borderRadius: 8,
                        }}
                        cursor={{ fill: "var(--surface-alt)" }}
                      />
                      <Bar
                        dataKey="count"
                        name="Negocios"
                        fill="var(--primary)"
                        radius={[5, 5, 0, 0]}
                        maxBarSize={56}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <Empty title="Aún no hay negocios registrados" />
              )}
            </section>
            {can("audit.view") && (
              <section className="panel padded">
                <div className="section-heading">
                  <h2>Actividad reciente</h2>
                  <Link className="text-link" href="/superadmin/auditoria">
                    Ver auditoría
                  </Link>
                </div>
                {metrics.data.recent_activity.length ? (
                  <ul className="activity-list">
                    {metrics.data.recent_activity.map((entry) => (
                      <li key={entry.id}>
                        <span className="empty-icon">
                          <Activity size={15} />
                        </span>
                        <div>
                          <strong>{actionLabel(entry.action)}</strong>
                          <small>
                            {formatDate(entry.created_at)} ·{" "}
                            {entry.result === "success"
                              ? "Correcto"
                              : "Fallido"}
                          </small>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty title="Sin actividad reciente" />
                )}
              </section>
            )}
            {can("tenants.view") && (
              <section className="panel padded grid-wide">
                <div className="section-heading">
                  <h2>Últimos negocios registrados</h2>
                  <Link className="text-link" href="/superadmin/negocios">
                    Ver negocios
                  </Link>
                </div>
                {metrics.data.recent_tenants.length ? (
                  <ul className="activity-list">
                    {metrics.data.recent_tenants.map((row) => (
                      <li key={row.id}>
                        <span className="empty-icon">
                          <Building2 size={16} />
                        </span>
                        <div>
                          <strong>{row.name}</strong>
                          <small>
                            {formatDate(row.created_at)}
                            {row.is_demo ? " · Demostración" : ""}
                          </small>
                        </div>
                        <Status value={row.status} />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty title="Empieza registrando un negocio" />
                )}
              </section>
            )}
          </div>
        </>
      )}
    </>
  );
}

function Calendar({
  now,
}: {
  now: { year: number; month: number; day: number };
}) {
  const [view, setView] = useState({ year: now.year, month: now.month });
  const date = new Date(Date.UTC(view.year, view.month - 1, 1));
  const length = new Date(Date.UTC(view.year, view.month, 0)).getUTCDate();
  const first = (date.getUTCDay() + 6) % 7;
  const caption = new Intl.DateTimeFormat("es-GT", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
  function move(amount: number) {
    const next = new Date(Date.UTC(view.year, view.month - 1 + amount, 1));
    setView({ year: next.getUTCFullYear(), month: next.getUTCMonth() + 1 });
  }
  return (
    <section className="panel padded">
      <div className="section-heading">
        <h2>Calendario</h2>
        <div className="inline-actions">
          <Button
            variant="outline"
            size="small"
            onClick={() => move(-1)}
            aria-label="Mes anterior"
          >
            ‹
          </Button>
          <Button
            variant="outline"
            size="small"
            onClick={() => move(1)}
            aria-label="Mes siguiente"
          >
            ›
          </Button>
        </div>
      </div>
      <p className="calendar-caption">{caption}</p>
      <div className="mini-calendar" aria-label={caption}>
        {["L", "M", "X", "J", "V", "S", "D"].map((day) => (
          <span key={day} className="muted">
            {day}
          </span>
        ))}
        {Array.from({ length: first }, (_, i) => (
          <span key={"empty" + i} />
        ))}
        {Array.from({ length }, (_, i) => (
          <span
            key={i}
            className={
              view.year === now.year &&
              view.month === now.month &&
              i + 1 === now.day
                ? "today"
                : ""
            }
          >
            {i + 1}
          </span>
        ))}
      </div>
    </section>
  );
}

export function SalonDashboard({ me, scope }: { me: Me; scope: string }) {
  const dashboard = useQuery({
    queryKey: [scope, "dashboard"],
    queryFn: () =>
      workspaceApi<{ active_branches: number }>(scope, "/tenant/dashboard"),
  });
  const notifications = useQuery({
    queryKey: [scope, "notifications-preview"],
    queryFn: () =>
      workspaceApi<Page<Notification>>(scope, "/tenant/notifications?size=4"),
  });
  const branch = me.branches.find(({ id }) => id === me.branch_id);
  const zone = branch?.timezone ?? me.tenant?.timezone ?? "America/Guatemala";
  const today = new Date();
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone,
    year: "numeric",
    month: "numeric",
    day: "numeric",
  }).formatToParts(today);
  const part = (type: Intl.DateTimeFormatPartTypes) =>
    Number(parts.find((item) => item.type === type)?.value);
  const date = new Intl.DateTimeFormat("es-GT", {
    dateStyle: "full",
    timeZone: zone,
  }).format(today);
  return (
    <>
      <div className="page-heading">
        <div>
          <h1>Dashboard</h1>
          <p>
            {me.tenant?.name}
            {branch ? " · " + branch.name : ""}
          </p>
        </div>
        <span className="date-chip">
          <CalendarDays size={17} />
          {date}
        </span>
      </div>
      {dashboard.isPending ? (
        <Skeleton />
      ) : dashboard.isError ? (
        <p role="alert" className="alert">
          {message(dashboard.error)}
        </p>
      ) : (
        <>
          <div className="metrics-grid">
            <Metric
              label="Citas de hoy"
              value="—"
              detail="Disponible con Citas"
              icon={<CalendarDays size={17} />}
            />
            <Metric
              label="Clientes"
              value="—"
              detail="Disponible con Clientes"
              icon={<Users size={17} />}
            />
            <Metric
              label="Ingresos del día"
              value="—"
              detail="Disponible con Punto de venta"
              icon={<CircleDollarSign size={17} />}
            />
            <Metric
              label="Especialistas disponibles"
              value="—"
              detail="Disponible con Especialistas"
              icon={<Scissors size={17} />}
            />
          </div>
          <div className="dashboard-grid">
            <section className="panel agenda-panel">
              <div className="panel-header">
                <div>
                  <h2>Agenda del día</h2>
                  <p className="muted">{date}</p>
                </div>
                <span className="date-chip">
                  <CalendarRange size={16} /> Día
                </span>
              </div>
              <div className="agenda-body">
                <div className="agenda-hours" aria-hidden="true">
                  {["08:00", "09:00", "10:00", "11:00", "12:00", "13:00"].map(
                    (hour) => (
                      <div key={hour}>
                        <time>{hour}</time>
                      </div>
                    ),
                  )}
                </div>
                <Empty
                  title="La agenda estará disponible próximamente"
                  detail="Aquí se mostrarán las citas por especialista."
                  icon={<CalendarRange size={22} />}
                />
              </div>
            </section>
            <div className="dashboard-side">
              <Calendar
                now={{
                  year: part("year"),
                  month: part("month"),
                  day: part("day"),
                }}
              />
              <section className="panel padded">
                <h2>Próximas citas</h2>
                <Empty
                  title="Disponible con el módulo de Citas"
                  icon={<CalendarDays size={19} />}
                />
              </section>
              <section className="panel padded">
                <h2>Notificaciones recientes</h2>
                {notifications.isPending ? (
                  <Skeleton />
                ) : notifications.isError ? (
                  <p role="alert" className="alert">
                    {message(notifications.error)}
                  </p>
                ) : notifications.data.items.length ? (
                  <ul className="activity-list">
                    {notifications.data.items.map((row) => (
                      <li key={row.id}>
                        <div>
                          <strong>{row.title}</strong>
                          <small>{row.body}</small>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty title="Sin notificaciones" icon={<Bell size={19} />} />
                )}
              </section>
            </div>
          </div>
          <div className="summary-grid">
            {[
              ["Ingresos", "Disponible con Punto de venta"],
              ["Servicios más solicitados", "Disponible con Servicios y Citas"],
              ["Rendimiento general", "Disponible con Reportes"],
            ].map(([label, detail]) => (
              <section className="panel padded" key={label}>
                <h2>{label}</h2>
                <Empty
                  title={detail}
                  icon={<ChartNoAxesCombined size={20} />}
                />
              </section>
            ))}
          </div>
        </>
      )}
    </>
  );
}
