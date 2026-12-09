"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  Building2,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Clock3,
  LogOut,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Store,
  UserRound,
} from "lucide-react";
import Link from "next/link";
import Image from "next/image";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { appearanceTokens } from "@/lib/appearance";
import { useAppearance } from "@/providers/appearance";
import { toast } from "sonner";
import { Brand, Empty, Skeleton } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { useMe, useSessionActions } from "@/features/auth/account";
import { destination } from "@/features/auth/login";
import {
  PlatformDashboard,
  SalonDashboard,
} from "@/features/dashboard/dashboards";
import { Module } from "@/features/management/module";
import { BusinessDetails } from "@/features/management/invitations";
import {
  CommercialModule,
  managedPlatform,
  managedTenant,
} from "@/features/commercial/workspace";
import { CommercialOverview } from "@/features/commercial/reports";
import { message, workspaceApi, type Me } from "@/lib/api";
import { platformNav, tenantNav } from "./navigation";
import {
  OperationsModule,
  operationalRoutes,
} from "@/features/operations/module";
import { OperationalDashboard } from "@/features/operations/dashboard";
import { Agenda } from "@/features/appointments/agenda";
import { FinancialWorkspace } from "@/features/pos/workspace";
import { InventoryWorkspace } from "@/features/inventory/workspace";
import {
  AppointmentReport,
  Waitlist,
} from "@/features/appointments/operations";

type Area = "platform" | "tenant";
const bases = { platform: "/superadmin", tenant: "/app" };

function Shell({ me, area }: { me: Me; area: Area }) {
  const base = bases[area];
  const pathname = usePathname();
  const initialCreate = pathname === "/superadmin/negocios/nuevo";
  const businessId = pathname.match(
    /^\/superadmin\/negocios\/([0-9a-f-]{36})(?:\/invitaciones)?$/i,
  )?.[1];
  const route =
    initialCreate || businessId
      ? "negocios"
      : pathname.slice(base.length).replace(/^\//, "");
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(
    () =>
      typeof window !== "undefined" &&
      localStorage.getItem("rb-menu") === "collapsed",
  );
  const [mobile, setMobile] = useState(false);
  const [search, setSearch] = useState(false);
  const [query, setQuery] = useState("");
  const [switching, setSwitching] = useState(false);
  const auth = useSessionActions();
  const { data: appearance } = useAppearance();
  const platformAppearance = area === "platform" ? appearance : undefined;
  const groups = area === "platform" ? platformNav : tenantNav;
  const items = groups.flatMap((group) => group.items);
  const current = items.find((item) => item.id === route);
  const permitted =
    current?.permission && me.permissions.includes(current.permission);
  const scope =
    area === "tenant" ? me.tenant?.id + ":" + (me.branch_id ?? "") : "platform";
  const theme = useQuery({
    queryKey: [scope, "theme"],
    queryFn: () =>
      workspaceApi<{
        primary_color: string;
        secondary_color: string;
        name: string;
        logo_url: string | null;
      }>(scope, "/tenant/theme"),
    enabled:
      area === "tenant" && me.permissions.includes("tenant.dashboard.view"),
  });
  const tenantLogo = theme.data?.logo_url ?? me.tenant?.logo_url;
  const tenantName = theme.data?.name ?? me.tenant?.name;
  const inboxAllowed = me.permissions.includes(area + ".notifications.view");
  const unread = useQuery({
    queryKey: [scope, "notifications-unread"],
    enabled: inboxAllowed,
    queryFn: () =>
      workspaceApi<{ count: number }>(
        scope,
        "/" + area + "/notifications/unread",
      ),
  });
  const href = (id: string) => base + (id ? "/" + id : "");

  function toggle() {
    const next = !collapsed;
    localStorage.setItem("rb-menu", next ? "collapsed" : "expanded");
    setCollapsed(next);
  }

  async function branch(id: string) {
    setSwitching(true);
    try {
      await auth.select("select-branch", { branch_id: id });
    } catch (error) {
      toast.error(message(error));
    } finally {
      setSwitching(false);
    }
  }

  const nav = (onNavigate?: () => void) => (
    <nav aria-label="Navegación principal" className="side-nav">
      {groups.map((group) => {
        const visible = group.items.filter(
          (item) =>
            !item.permission || me.permissions.includes(item.permission),
        );
        return (
          visible.length > 0 && (
            <div className="nav-group" key={group.title}>
              <h2>{group.title}</h2>
              {visible.map(({ id, label, icon: Icon, permission }) => (
                <Link
                  key={id}
                  href={href(id)}
                  onClick={onNavigate}
                  title={permission ? label : label + " · Próximamente"}
                  aria-current={route === id ? "page" : undefined}
                  className={"nav-item" + (permission ? "" : " future")}
                >
                  <Icon size={17} />
                  <span>{label}</span>
                  {!permission && <Clock3 className="future-icon" size={12} />}
                </Link>
              ))}
            </div>
          )
        );
      })}
    </nav>
  );

  return (
    <div
      className={"workspace" + (collapsed ? " collapsed" : "")}
      style={appearanceTokens(
        platformAppearance?.accent ?? theme.data?.primary_color,
        platformAppearance?.secondary ?? theme.data?.secondary_color,
      )}
    >
      <aside className="sidebar">
        <div className="sidebar-brand">
          <Brand
            compact={collapsed}
            name={platformAppearance?.platform_name}
            company={platformAppearance?.commercial_name}
            logo={platformAppearance?.logo_url}
          />
        </div>
        <div className="workspace-label">
          <span className="workspace-icon">
            {tenantLogo ? (
              <Image
                src={tenantLogo}
                alt=""
                height={28}
                className="branding-image"
                width={28}
                unoptimized
                referrerPolicy="no-referrer"
              />
            ) : area === "platform" ? (
              <Building2 size={17} />
            ) : (
              <Store size={17} />
            )}
          </span>
          <span className="workspace-label-text">
            <strong>
              {tenantName ??
                platformAppearance?.commercial_name ??
                "Raíz Digital"}
            </strong>
            <small>{area === "platform" ? "Plataforma" : "Negocio"}</small>
          </span>
        </div>
        {nav()}
        <div className="sidebar-bottom">
          <Button
            variant="ghost"
            size="icon"
            title={collapsed ? "Expandir menú" : "Colapsar menú"}
            aria-label={collapsed ? "Expandir menú" : "Colapsar menú"}
            onClick={toggle}
          >
            {collapsed ? (
              <PanelLeftOpen size={18} />
            ) : (
              <PanelLeftClose size={18} />
            )}
          </Button>
        </div>
      </aside>

      <Dialog
        title="Menú principal"
        description="Módulos de Raíz Beauty"
        open={mobile}
        onOpenChange={setMobile}
        drawer
      >
        <div className="sidebar-brand">
          <Brand
            name={platformAppearance?.platform_name}
            company={platformAppearance?.commercial_name}
            logo={platformAppearance?.logo_url}
          />
        </div>
        {nav(() => setMobile(false))}
      </Dialog>
      <div className="workspace-body">
        <header className="topbar">
          <Button
            className="mobile-menu"
            aria-label="Abrir menú"
            variant="ghost"
            size="icon"
            onClick={() => setMobile(true)}
          >
            <Menu size={21} />
          </Button>
          <div className="breadcrumbs">
            <span>{area === "platform" ? "Plataforma" : tenantName}</span>
            <ChevronRight size={14} />
            <strong>{current?.label ?? "Módulo"}</strong>
          </div>
          <div className="topbar-actions">
            {area === "tenant" && (
              <label className="branch-picker" title="Sucursal activa">
                <Store size={17} />
                <span className="sr-only">Sucursal activa</span>
                <select
                  disabled={switching || !me.branches.length}
                  value={me.branch_id ?? ""}
                  onChange={(e) => branch(e.target.value)}
                >
                  {!me.branches.some((row) => row.id === me.branch_id) && (
                    <option value="">Seleccionar sucursal</option>
                  )}
                  {me.branches.map((row) => (
                    <option value={row.id} key={row.id}>
                      {row.name}
                    </option>
                  ))}
                </select>
                <ChevronDown size={14} />
              </label>
            )}
            <Button
              size="icon"
              variant="ghost"
              title="Buscar módulos"
              aria-label="Buscar módulos"
              onClick={() => setSearch(true)}
            >
              <Search size={19} />
            </Button>
            {inboxAllowed && (
              <Button asChild size="icon" variant="ghost">
                <Link
                  href={base + "/notificaciones"}
                  aria-label="Notificaciones"
                  title="Notificaciones"
                >
                  <Bell size={18} />
                  {Boolean(unread.data?.count) && (
                    <span
                      className="notification-count"
                      aria-label={unread.data?.count + " sin leer"}
                    >
                      {(unread.data?.count ?? 0) > 99
                        ? "99+"
                        : unread.data?.count}
                    </span>
                  )}
                </Link>
              </Button>
            )}
            <details className="account-menu">
              <summary aria-label="Menú de cuenta">
                <span className="avatar">
                  {me.user.name
                    .split(" ")
                    .slice(0, 2)
                    .map((part) => part[0])
                    .join("")
                    .toUpperCase()}
                </span>
                <ChevronDown size={13} />
              </summary>
              <div className="account-popover">
                <strong>{me.user.name}</strong>
                <small>{me.roles.join(", ")}</small>
                <Link href="/cuenta">
                  <UserRound size={16} /> Mi cuenta y negocios
                </Link>
                <button
                  onClick={() =>
                    auth.logout().catch((error) => toast.error(message(error)))
                  }
                >
                  <LogOut size={16} /> Cerrar sesión
                </button>
              </div>
            </details>
          </div>
        </header>
        <main className="workspace-content">
          {me.tenant?.is_demo && (
            <p className="notice">
              Modo demostración · Negocio y cuentas ficticios
            </p>
          )}
          {me.commercial_state === "GRACE_PERIOD" && (
            <p className="notice" role="status">
              Tu suscripción está en período de gracia. Consulta la renovación
              en Suscripción.
            </p>
          )}
          {me.commercial_state &&
            ["PAST_DUE", "EXPIRED", "SUSPENDED", "CANCELLED"].includes(
              me.commercial_state,
            ) && (
              <p className="notice" role="status">
                Tu suscripción requiere atención. Los módulos comerciales
                autorizados siguen disponibles.
              </p>
            )}
          {!current || (current.permission && !permitted) ? (
            <Empty
              title="Módulo no disponible"
              detail="Verifica tus permisos o elige otro módulo del menú."
              icon={<CircleHelp size={22} />}
            />
          ) : !current.permission ? (
            <>
              <h1>{current.label}</h1>
              <section className="panel">
                <Empty
                  title="Próximamente"
                  detail="Este módulo se habilitará en una fase posterior."
                  icon={<Clock3 size={22} />}
                />
              </section>
            </>
          ) : route === "" ? (
            area === "platform" ? (
              <>
                <PlatformDashboard me={me} />
                {me.permissions.includes("platform.reports.view") && (
                  <CommercialOverview />
                )}
              </>
            ) : (
              <>
                <SalonDashboard key={scope} me={me} scope={scope} />
                <OperationalDashboard scope={scope} me={me} />
                {me.permissions.includes("tenant.appointment_reports.view") && (
                  <AppointmentReport scope={scope} me={me} compact />
                )}
              </>
            )
          ) : businessId ? (
            <BusinessDetails
              key={pathname}
              id={businessId}
              manageInvitations={me.permissions.includes(
                "platform.tenants.create",
              )}
              permissions={me.permissions}
              initialTab={
                pathname.endsWith("/invitaciones")
                  ? "Invitaciones"
                  : "Información general"
              }
            />
          ) : area === "tenant" &&
            ["agenda", "citas", "mi-agenda"].includes(route) ? (
            <Suspense fallback={<p role="status">Cargando agenda…</p>}>
              <Agenda key={scope + route} scope={scope} me={me} route={route} />
            </Suspense>
          ) : area === "tenant" && route === "lista-espera" ? (
            <Waitlist key={scope} scope={scope} me={me} />
          ) : area === "tenant" && route === "reportes-citas" ? (
            <AppointmentReport key={scope} scope={scope} me={me} />
          ) : area === "tenant" &&
            [
              "inventario",
              "compras",
              "proveedores",
              "cuentas-por-pagar",
            ].includes(route) ? (
            <InventoryWorkspace
              key={scope + route + me.branch_id}
              scope={scope}
              me={me}
              route={route}
            />
          ) : area === "tenant" &&
            [
              "pos",
              "cuentas-pendientes",
              "ventas",
              "caja",
              "productos",
              "finanzas",
              "cuentas-por-cobrar",
              "comisiones-pos",
              "mis-comisiones",
              "propinas",
              "configuracion-pos",
              "autorizaciones",
            ].includes(route) ? (
            <Suspense fallback={<p role="status">Cargando operaciones…</p>}>
              <FinancialWorkspace
                key={scope + route}
                scope={scope}
                me={me}
                route={route}
              />
            </Suspense>
          ) : area === "tenant" && operationalRoutes.has(route) ? (
            <OperationsModule
              key={scope + route}
              route={route}
              scope={scope}
              me={me}
              title={current.label}
            />
          ) : (area === "platform" ? managedPlatform : managedTenant).has(
              route,
            ) ? (
            <CommercialModule
              key={scope + route}
              route={route}
              scope={scope}
              me={me}
              title={current.label}
            />
          ) : (
            <Module
              key={scope + pathname}
              area={area}
              route={route}
              title={current.label}
              me={me}
              scope={scope}
              initialCreate={initialCreate}
            />
          )}
        </main>
      </div>
      <Dialog
        title="Buscar módulos"
        description="Busca por nombre dentro de este panel."
        open={search}
        onOpenChange={setSearch}
      >
        <input
          autoFocus
          aria-label="Nombre del módulo"
          placeholder="Ej. Sucursales"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="search-results">
          {items
            .filter(
              (item) =>
                item.permission &&
                me.permissions.includes(item.permission) &&
                item.label.toLowerCase().includes(query.trim().toLowerCase()),
            )
            .map((item) => (
              <Button
                variant="ghost"
                key={item.id}
                onClick={() => {
                  setSearch(false);
                  setQuery("");
                  router.push(href(item.id));
                }}
              >
                <item.icon size={16} />
                {item.label}
              </Button>
            ))}
        </div>
      </Dialog>
    </div>
  );
}

export function Workspace({ area }: { area: Area }) {
  const query = useMe();
  if (query.isPending)
    return (
      <main className="center-screen">
        <Skeleton />
      </main>
    );
  if (query.isError)
    return (
      <main className="center-screen">
        <section className="panel padded">
          <Empty title={message(query.error)} />
          <Button asChild>
            <Link href="/acceso">Ir al acceso</Link>
          </Button>
        </section>
      </main>
    );
  const me = query.data;
  if (
    me.area !== area ||
    (area === "tenant" && !me.tenant) ||
    me.mfa_enrollment_required
  ) {
    return (
      <main className="center-screen">
        <section className="panel padded">
          <Empty title="Elige un espacio de trabajo autorizado" />
          <Button asChild>
            <Link href={me.area !== area ? destination(me) : "/cuenta"}>
              Continuar
            </Link>
          </Button>
        </section>
      </main>
    );
  }
  return <Shell me={me} area={area} />;
}
