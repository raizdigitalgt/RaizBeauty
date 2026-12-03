"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Search } from "lucide-react";
import Link from "next/link";
import Image from "next/image";
import {
  ActionDialog,
  Badge,
  mutate,
  type Action,
  type Data,
} from "@/features/commercial/ui";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { Empty, Skeleton, Status } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { actionLabel } from "@/features/dashboard/dashboards";
import { message, workspaceApi, type Me, type Page } from "@/lib/api";
import { formatDate, kinds, statuses } from "@/lib/utils";
import type { Row } from "./definitions";
import { Editor, type Edit } from "./editor";
import {
  GeneratedInvitationDialog,
  type GeneratedInvitation,
} from "./invitations";

type Area = "platform" | "tenant";
const endpoints: Record<Area, Record<string, string>> = {
  platform: {
    negocios: "/platform/tenants",
    sucursales: "/platform/branches",
    usuarios: "/platform/users",
    roles: "/platform/roles",
    auditoria: "/platform/audit",
  },
  tenant: {
    sucursales: "/tenant/branches",
    usuarios: "/tenant/users",
    auditoria: "/tenant/audit",
    roles: "/tenant/roles",
    perfil: "/tenant/profile",
    personalizacion: "/tenant/settings",
    notificaciones: "/tenant/notifications",
  },
};
type Change = {
  title: string;
  endpoint: string;
  method: "POST" | "PATCH";
  values?: object;
};

export function Module({
  area,
  route,
  title,
  me,
  scope,
  initialCreate = false,
}: {
  area: Area;
  route: string;
  title: string;
  me: Me;
  scope: string;
  initialCreate?: boolean;
}) {
  const router = useRouter();
  const path = endpoints[area][route];
  const details = route === "perfil" || route === "personalizacion";
  const search =
    route === "negocios" || route === "sucursales" || route === "usuarios";
  const can = (key: string) => me.permissions.includes(area + "." + key);
  const [term, setTerm] = useState("");
  const [logoAction, setLogoAction] = useState<Action | null>(null);
  const [filter, setFilter] = useState("");
  const [advanced, setAdvanced] = useState<Record<string, string>>({});
  const [page, setPage] = useState(1);
  const [edit, setEdit] = useState<Edit | null>(() => {
    if (initialCreate && can("tenants.create")) {
      return { kind: "new-tenant", title: "Registrar negocio", endpoint: path };
    }
    return null;
  });
  const [change, setChange] = useState<Change | null>(null);
  const [registered, setRegistered] = useState<{
    id: string;
    invitation: GeneratedInvitation;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const client = useQueryClient();
  const params = new URLSearchParams({ page: String(page) });
  if (term.trim()) params.set("q", term.trim());
  if (filter) params.set("status", filter);
  Object.entries(advanced).forEach(([key, value]) => {
    if (value.trim()) params.set(key, value.trim());
  });
  const planOptions = useQuery({
    queryKey: [scope, "business-plan-options"],
    enabled: route === "negocios" && can("plans.view"),
    queryFn: () => workspaceApi<Page<Row>>(scope, "/platform/plans?size=100"),
  });

  const updateFilter = (key: string, value: string) => {
    setAdvanced({ ...advanced, [key]: value });
    setPage(1);
  };
  const result = useQuery({
    queryKey: [scope, route, params.toString()],
    queryFn: () =>
      workspaceApi<Page<Row> | Row>(
        scope,
        details ? path : path + "?" + params,
      ),
  });

  async function save(
    endpoint: string,
    method: "POST" | "PATCH",
    values?: object,
  ) {
    await workspaceApi(scope, endpoint, {
      method,
      body: values === undefined ? undefined : JSON.stringify(values),
    });
    await client.invalidateQueries();
    toast.success("Cambios guardados.");
  }

  async function saveEdit(edit: Edit, values: object) {
    if (edit.kind !== "new-tenant")
      return save(edit.endpoint, edit.row ? "PATCH" : "POST", values);
    const result = await workspaceApi<{
      id: string;
      invitation: GeneratedInvitation;
    }>(scope, edit.endpoint, {
      method: "POST",
      body: JSON.stringify(values),
    });
    setRegistered(result);
    void client.invalidateQueries();
  }

  async function confirm() {
    if (!change) return;
    setBusy(true);
    try {
      await save(change.endpoint, change.method, change.values);
      setChange(null);
    } catch (error) {
      toast.error(message(error));
    } finally {
      setBusy(false);
    }
  }

  const create: Edit | null =
    route === "negocios" && can("tenants.create")
      ? { kind: "new-tenant", title: "Registrar negocio", endpoint: path }
      : route === "sucursales" && can("branches.manage")
        ? { kind: "branch", title: "Crear sucursal", endpoint: path }
        : route === "usuarios" && can("users.create") && can("roles.view")
          ? {
              kind: "invite",
              title: "Invitar usuario",
              endpoint: path + "/invite",
            }
          : route === "roles" && can("roles.manage")
            ? { kind: "role", title: "Crear rol", endpoint: path }
            : null;
  const rows = result.data as Page<Row> | undefined;
  const data = result.data as Row | undefined;
  const zone =
    me.branches.find(({ id }) => id === me.branch_id)?.timezone ??
    me.tenant?.timezone;
  const displayFields: Record<string, string> = {
    name: "Nombre comercial",
    legal_name: "Razón social",
    email: "Correo",
    phone: "Teléfono",
    address: "Dirección",
    country: "País",
    department: "Departamento",
    municipality: "Municipio",
    nit: "NIT",
    logo_url: "URL del logotipo",
    timezone: "Zona horaria",
    currency: "Moneda",
    language: "Idioma",
    primary_color: "Color principal",
    secondary_color: "Color secundario",
    commercial_email: "Avisos comerciales por correo",
  };

  function rowActions(row: Row) {
    const endpoint = path + "/" + row.id;
    const owner = row.roles?.some((role) => role.code === "OWNER");
    const editable =
      route === "negocios" && can("tenants.update")
        ? { kind: "tenant" as const, title: "Editar negocio" }
        : route === "sucursales" && can("branches.manage")
          ? { kind: "branch" as const, title: "Editar sucursal" }
          : route === "usuarios" &&
              can("users.update") &&
              !owner &&
              row.user_id !== me.user.id
            ? { kind: "member" as const, title: "Editar membresía" }
            : route === "roles" && can("roles.manage") && !row.built_in
              ? { kind: "role" as const, title: "Editar rol" }
              : null;
    const state =
      route === "negocios" &&
      can("tenants.suspend") &&
      row.status !== "ARCHIVED"
        ? {
            title:
              row.status === "ACTIVE" ? "Suspender negocio" : "Activar negocio",
            endpoint:
              endpoint + (row.status === "ACTIVE" ? "/suspend" : "/activate"),
            method: "POST" as const,
          }
        : (route === "sucursales" && can("branches.manage")) ||
            (editable?.kind === "member" &&
              can("users.deactivate") &&
              (row.active || row.accepted)) ||
            (route === "usuarios" &&
              area === "platform" &&
              can("users.manage") &&
              !row.protected)
          ? {
              title: row.active ? "Desactivar" : "Activar",
              endpoint,
              method: "PATCH" as const,
              values: { active: !row.active },
            }
          : null;
    return (
      <div className="inline-actions">
        {route === "negocios" && (
          <Button asChild variant="outline" size="small">
            <Link href={"/superadmin/negocios/" + row.id}>Ver detalles</Link>
          </Button>
        )}
        {editable && (
          <Button
            variant="outline"
            size="small"
            onClick={() => setEdit({ ...editable, endpoint, row })}
          >
            <Pencil size={14} /> Editar
          </Button>
        )}
        {state && (
          <Button
            variant="outline"
            size="small"
            onClick={() => setChange(state)}
          >
            {state.title}
          </Button>
        )}
        {route === "negocios" &&
          can("tenants.suspend") &&
          row.status !== "ACTIVE" &&
          row.status !== "ARCHIVED" && (
            <Button
              variant="outline"
              size="small"
              onClick={() =>
                setChange({
                  title: "Archivar negocio",
                  endpoint: endpoint + "/archive",
                  method: "POST",
                })
              }
            >
              Archivar
            </Button>
          )}
        {route === "usuarios" &&
          can("users.create") &&
          row.active === false &&
          !owner && (
            <Button
              variant="outline"
              size="small"
              onClick={() =>
                setChange({
                  title: "Reenviar invitación",
                  endpoint: endpoint + "/reinvite",
                  method: "POST",
                })
              }
            >
              Reenviar invitación
            </Button>
          )}
      </div>
    );
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <h1>{title}</h1>
        </div>
        {create && (
          <Button onClick={() => setEdit(create)}>
            <Plus size={17} />
            {create.title}
          </Button>
        )}
        {details && data && can("settings.manage") && (
          <Button
            onClick={() =>
              setEdit({
                kind: route === "perfil" ? "profile" : "branding",
                endpoint: path,
                row: data,
                title: "Editar " + title.toLowerCase(),
              })
            }
          >
            <Pencil size={16} /> Editar
          </Button>
        )}
        {route === "personalizacion" && data && can("settings.manage") && (
          <div className="inline-actions">
            <Button
              variant="outline"
              onClick={() =>
                setLogoAction({
                  title: "Cargar logotipo",
                  description: "Usa una imagen PNG o JPEG de hasta 2 MB.",
                  fields: [
                    {
                      key: "image",
                      label: "Logotipo",
                      type: "file",
                      required: true,
                    },
                  ],
                  run: (values) =>
                    mutate(scope, path + "/logo", "PUT", values.image as Data),
                })
              }
            >
              Cargar logotipo
            </Button>
            {data.managed_logo === true && (
              <Button
                variant="outline"
                onClick={() =>
                  setLogoAction({
                    title: "Eliminar logotipo",
                    run: () => mutate(scope, path + "/logo", "DELETE"),
                  })
                }
              >
                Eliminar logotipo
              </Button>
            )}
          </div>
        )}
      </div>
      {logoAction && (
        <ActionDialog action={logoAction} close={() => setLogoAction(null)} />
      )}
      {search && (
        <div className="toolbar">
          <label className="input-icon">
            <Search size={17} />
            <input
              placeholder={"Buscar " + title.toLowerCase()}
              aria-label={"Buscar " + title.toLowerCase()}
              maxLength={120}
              value={term}
              onChange={(event) => {
                setTerm(event.target.value);
                setPage(1);
              }}
            />
          </label>
          {route === "negocios" && (
            <select
              aria-label="Estado del negocio"
              value={filter}
              onChange={(event) => {
                setFilter(event.target.value);
                setPage(1);
              }}
            >
              <option value="">Todos los estados</option>
              {Object.entries(statuses).map(([key, label]) => (
                <option value={key} key={key}>
                  {label}
                </option>
              ))}
            </select>
          )}
        </div>
      )}
      {route === "negocios" && (
        <details className="panel padded commercial-stack">
          <summary>Filtros avanzados</summary>
          <div className="toolbar commercial-filters">
            <label>
              Tipo de negocio
              <select
                value={advanced.business_type ?? ""}
                onChange={(event) =>
                  updateFilter("business_type", event.target.value)
                }
              >
                <option value="">Todos</option>
                {Object.entries(kinds).map(([key, value]) => (
                  <option key={key} value={key}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Plan
              <select
                value={advanced.plan_id ?? ""}
                onChange={(event) =>
                  updateFilter("plan_id", event.target.value)
                }
              >
                <option value="">Todos</option>
                {planOptions.data?.items.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Estado comercial
              <select
                value={advanced.subscription_state ?? ""}
                onChange={(event) =>
                  updateFilter("subscription_state", event.target.value)
                }
              >
                <option value="">Todos</option>
                {Object.entries({
                  UNASSIGNED: "Sin asignar",
                  TRIALING: "En prueba",
                  ACTIVE: "Activa",
                  GRACE_PERIOD: "En gracia",
                  PAST_DUE: "Vencida",
                  EXPIRED: "Expirada",
                  SUSPENDED: "Suspendida",
                  CANCELLED: "Cancelada",
                }).map(([key, value]) => (
                  <option key={key} value={key}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
            {[
              ["department", "Departamento"],
              ["municipality", "Municipio"],
              ["registered_after", "Registro desde", "date"],
              ["expires_before", "Vence hasta", "date"],
            ].map(([key, label, type]) => (
              <label key={key}>
                {label}
                <input
                  type={type ?? "text"}
                  maxLength={120}
                  value={advanced[key] ?? ""}
                  onChange={(event) => updateFilter(key, event.target.value)}
                />
              </label>
            ))}
            <Button
              variant="outline"
              onClick={() => {
                setAdvanced({});
                setPage(1);
              }}
            >
              Limpiar filtros
            </Button>
          </div>
        </details>
      )}
      {result.isPending ? (
        <Skeleton />
      ) : result.isError ? (
        <p role="alert" className="alert">
          {message(result.error)}
        </p>
      ) : details && data ? (
        <section className="panel padded">
          <dl className="details-grid">
            {Object.entries(displayFields)
              .filter(([key]) => key in data)
              .map(([key, label]) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>{String(data[key] ?? "—")}</dd>
                </div>
              ))}
          </dl>
        </section>
      ) : !rows?.items.length ? (
        <section className="panel">
          <Empty title="No hay registros para mostrar" />
        </section>
      ) : (
        <section className="panel data-panel">
          <ul className="table-list">
            {rows.items.map((row) => (
              <li key={row.id}>
                <div>
                  {route === "negocios" && typeof row.logo_url === "string" && (
                    <Image
                      src={row.logo_url}
                      alt=""
                      width={28}
                      height={28}
                      unoptimized
                      referrerPolicy="no-referrer"
                    />
                  )}
                  <strong>
                    {row.name ??
                      (row.action
                        ? actionLabel(row.action)
                        : (row.title ?? row.id))}
                  </strong>
                  <small>
                    {[
                      row.email,
                      row.code,
                      row.tenant_name,
                      row.business_type && kinds[String(row.business_type)],
                      route === "negocios" &&
                        [
                          row.phone,
                          row.owner_name,
                          row.plan_name ?? "Sin plan",
                          row.due_at &&
                            "Vence " + formatDate(String(row.due_at)),
                          String(row.users_count) + " usuarios",
                          String(row.branches_count) + " sucursales",
                        ]
                          .filter(Boolean)
                          .join(" · "),
                      row.is_primary && "Principal",
                      row.is_demo && "Demostración",
                      row.is_primary === false && "Sucursal",
                      row.roles?.map((role) => role.name).join(", "),
                      row.permissions?.join(" · "),
                      row.body,
                      row.created_at && formatDate(row.created_at, zone),
                      row.result === "failure" && "Fallido",
                      row.verified === false && "Correo pendiente",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </small>
                </div>
                {route === "negocios" && (
                  <Badge value={row.subscription_state} />
                )}
                {row.status ? (
                  <Status value={row.status} />
                ) : (
                  typeof row.active === "boolean" && (
                    <Status value={row.active ? "ACTIVE" : "INACTIVE"} />
                  )
                )}
                {rowActions(row)}
              </li>
            ))}
          </ul>
          <footer className="pagination">
            <span>
              {rows.total} registros · Página {page}
            </span>
            <div className="inline-actions">
              <Button
                variant="outline"
                size="small"
                disabled={page === 1}
                onClick={() => setPage(page - 1)}
              >
                Anterior
              </Button>
              <Button
                variant="outline"
                size="small"
                disabled={page * rows.size >= rows.total}
                onClick={() => setPage(page + 1)}
              >
                Siguiente
              </Button>
            </div>
          </footer>
        </section>
      )}
      {edit && (
        <Editor
          edit={edit}
          me={me}
          scope={scope}
          onClose={(saved) => {
            setEdit(null);
            if (initialCreate && !saved)
              router.replace("/superadmin/negocios", { scroll: false });
          }}
          save={(values) => saveEdit(edit, values)}
        />
      )}
      {registered && (
        <GeneratedInvitationDialog
          title="Negocio registrado"
          invitation={registered.invitation}
          detailsHref={
            "/superadmin/negocios/" + registered.id + "/invitaciones"
          }
          onClose={() => {
            setRegistered(null);
            if (initialCreate)
              router.replace("/superadmin/negocios", { scroll: false });
          }}
        />
      )}
      {change && (
        <Dialog
          title={change.title}
          description="Confirma el cambio para continuar."
          open
          onOpenChange={(open) => !open && !busy && setChange(null)}
        >
          <div className="inline-actions form-actions">
            <Button
              disabled={busy}
              variant="outline"
              onClick={() => setChange(null)}
            >
              Cancelar
            </Button>
            <Button disabled={busy} onClick={confirm}>
              Confirmar
            </Button>
          </div>
        </Dialog>
      )}
    </>
  );
}
