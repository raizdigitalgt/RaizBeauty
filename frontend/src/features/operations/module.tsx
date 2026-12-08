"use client";

import { useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { Link as LinkIcon, Plus } from "lucide-react";
import Link from "next/link";
import { CustomerSales } from "@/features/pos/workspace";
import { CustomerStatement } from "@/features/pos/insights";
import { Button } from "@/components/ui/button";
import { Empty, Skeleton } from "@/components/common";
import { Dialog } from "@/components/ui/dialog";
import {
  BatchSchedules,
  OperationalCatalogs,
  Templates,
  type Shift,
} from "./closing";
import { AssignmentMatrix, PackageSequence } from "./relationships";
import { message, workspaceApi, type Me, type Page } from "@/lib/api";
import {
  BookingRules,
  CustomerAppointments,
} from "@/features/appointments/operations";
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
  type Option,
  type RecordRow,
} from "@/features/commercial/ui";
import {
  blockFields,
  checkbox,
  modules,
  number,
  options,
  pick,
  shiftFields,
  text,
  variantFields,
  type OperationalField,
  type OptionGroup,
} from "./catalog";

const lookup: Record<OptionGroup, string> = {
  branches: "branches",
  categories: "service-categories",
  services: "services",
  employees: "specialists",
  addons: "service-addons",
  resources: "resources",
  materials: "materials",
  media: "media",
  folders: "media/folders",
  members: "users",
  jobs: "operational-catalogs/jobs",
  employeeTypes: "operational-catalogs/employee-types",
  specialties: "operational-catalogs/specialties",
  origins: "operational-catalogs/customer-origins",
  tags: "operational-catalogs/customer-tags",
  resourceTypes: "operational-catalogs/resource-types",
  absenceTypes: "operational-catalogs/absence-types",
};
export const operationalRoutes = new Set([
  ...Object.keys(modules),
  "horarios",
  "ausencias",
  "multimedia",
  "operativa",
  "plantillas-horarios",
  "catalogos-operativos",
]);
const weekdays = [
  "Lunes",
  "Martes",
  "Miércoles",
  "Jueves",
  "Viernes",
  "Sábado",
  "Domingo",
];

function useLookup({
  scope,
  fields,
}: {
  scope: string;
  fields: OperationalField[];
}) {
  const groups = Array.from(
    new Set(fields.flatMap((field) => (field.from ? [field.from] : []))),
  );
  const results = useQueries({
    queries: groups.map((group) => ({
      queryKey: [scope, "operation-options", group],
      queryFn: () =>
        workspaceApi<Page<RecordRow>>(
          scope,
          "/tenant/" + lookup[group] + "?size=100",
        ),
    })),
  });
  const choices = Object.fromEntries(
    groups.map((group, index) => [
      group,
      (results[index].data?.items ?? []).map((row) => ({
        value: row.id,
        label: string(row.name) || string(row.email) || string(row.code),
      })),
    ]),
  ) as Partial<Record<OptionGroup, Option[]>>;
  return { choices, pending: results.some((item) => item.isPending) };
}

type OperationAction = Omit<Action, "fields"> & { fields?: OperationalField[] };

function EditAction({
  scope,
  data,
  close,
}: {
  scope: string;
  data: OperationAction;
  close: () => void;
}) {
  const { choices, pending } = useLookup({ scope, fields: data.fields ?? [] });
  if (pending)
    return (
      <Dialog
        open
        title={data.title}
        description="Cargando opciones"
        onOpenChange={(open) => !open && close()}
      >
        <Skeleton />
      </Dialog>
    );
  return (
    <ActionDialog
      action={{
        ...data,
        fields: data.fields?.map((field) =>
          field.from ? { ...field, options: choices[field.from] ?? [] } : field,
        ),
      }}
      close={close}
    />
  );
}

type SetAction = (action: OperationAction) => void;
type Can = (permission: string) => boolean;

function readValues(row: RecordRow | undefined, fields: OperationalField[]) {
  if (!row) return fields;
  return fields.map((field) => {
    let raw = row[field.key];
    if (field.key === "tags_text")
      raw = ((row.tags as string[]) ?? []).join(", ");
    if (field.key === "service_ids")
      raw = ((row.items ?? []) as Data[]).map((item) => item.service_id);
    return {
      ...field,
      initial:
        field.type === "money" && typeof raw === "number"
          ? raw / 100
          : (raw ?? field.initial),
    };
  });
}

function actionsFor(
  id: string,
  row: RecordRow,
  scope: string,
  setAction: SetAction,
  can: Can,
  setDetail: (row: RecordRow) => void,
) {
  const path = "/tenant/" + modules[id].path + "/" + row.id;
  const form = (
    title: string,
    fields: OperationalField[],
    run: Action["run"],
    result?: Action["result"],
  ) => (
    <Button
      variant="outline"
      size="small"
      onClick={() => setAction({ title, fields, run, result })}
    >
      {title}
    </Button>
  );
  const append = (field: string, data: Data) =>
    mutate(scope, path, "PATCH", {
      [field]: [...((row[field] as Data[]) ?? []), data],
    });
  if (id === "servicios")
    return (
      <>
        <Button variant="outline" size="small" onClick={() => setDetail(row)}>
          Ficha del servicio
        </Button>
        {can("services.variants.manage") &&
          form("Añadir variante", variantFields, (value) =>
            mutate(scope, path + "/variants", "POST", value),
          )}
        {can("services.addons.manage") &&
          form(
            "Configurar complementos",
            [
              {
                ...pick(
                  "ids",
                  "Complementos compatibles",
                  "addons",
                  false,
                  true,
                ),
                initial: row.addon_ids,
              },
            ],
            (value) =>
              workspaceApi(scope, path + "/addons", {
                method: "PUT",
                body: JSON.stringify(value.ids),
              }),
          )}
        {can("services.prices.manage") &&
          form(
            "Configurar sucursal",
            [
              pick("branch_id", "Sucursal", "branches", true),
              { ...checkbox("enabled", "Disponible"), initial: true },
              {
                ...text("price_minor", "Precio propio", false, "money"),
                nullable: true,
              },
              {
                ...text("duration", "Duración propia", false, "number"),
                nullable: true,
              },
              pick(
                "resource_ids",
                "Recursos requeridos",
                "resources",
                false,
                true,
              ),
            ],
            (value) =>
              mutate(scope, path, "PATCH", {
                offers: [
                  ...(row.offers as Data[]).filter(
                    (item) => item.branch_id !== value.branch_id,
                  ),
                  {
                    ...(row.offers as Data[]).find(
                      (item) => item.branch_id === value.branch_id,
                    ),
                    ...value,
                  },
                ],
              }),
          )}
        {can("services.prices.manage") &&
          form(
            "Añadir requisito de capacidad",
            [
              pick("branch_id", "Sucursal", "branches", true),
              pick("resource_id", "Recurso específico", "resources"),
              text("resource_type", "Tipo de recurso"),
              pick(
                "resource_type_id",
                "Tipo de recurso de catálogo",
                "resourceTypes",
              ),
              number("quantity", "Unidades de capacidad", 1),
              checkbox("optional", "Opcional"),
            ],
            (data) => {
              const { branch_id, ...requirement } = data;
              const offers = row.offers as Data[];
              const current = offers.find(
                (item) => item.branch_id === branch_id,
              );
              return mutate(scope, path, "PATCH", {
                offers: [
                  ...offers.filter((item) => item.branch_id !== branch_id),
                  {
                    ...current,
                    branch_id,
                    requirements: [
                      ...((current?.requirements as Data[]) ?? []),
                      requirement,
                    ],
                  },
                ],
              });
            },
          )}
        {can("services.materials.manage") &&
          form(
            "Añadir material",
            [
              pick("material_id", "Material", "materials", true),
              text("variant_code", "Código de variante"),
              number("quantity_milli", "Cantidad en milésimas", 1000),
              number("waste_bps", "Desperdicio en puntos básicos", 0),
            ],
            (value) => append("materials", value),
          )}
        {can("services.create") &&
          form(
            "Duplicar",
            [
              text("name", "Nombre", true),
              text("code", "Código interno", true),
            ],
            (value) => mutate(scope, path + "/duplicate", "POST", value),
          )}
        {row.state !== "ARCHIVED" &&
          can("services.archive") &&
          form("Archivar", [], () => mutate(scope, path + "/archive", "POST"))}
      </>
    );
  if (id === "clientes")
    return (
      <>
        <Button variant="outline" size="small" onClick={() => setDetail(row)}>
          Abrir expediente
        </Button>
        {row.state !== "ARCHIVED" &&
          can("customers.archive") &&
          form("Archivar", [], () => mutate(scope, path + "/archive", "POST"))}
      </>
    );
  if (id === "especialistas")
    return (
      <>
        {can("specialists.manage") &&
          form(
            "Asignar servicio",
            [
              pick("service_id", "Servicio", "services", true),
              pick(
                "branches",
                "Sucursales autorizadas",
                "branches",
                false,
                true,
              ),
              {
                ...text("duration", "Duración propia", false, "number"),
                nullable: true,
              },
              {
                ...text("price_minor", "Precio propio", false, "money"),
                nullable: true,
              },
              text("starts_on", "Desde", false, "date"),
              text("ends_on", "Hasta", false, "date"),
              text(
                "commission_bps",
                "Comisión en puntos básicos",
                false,
                "number",
              ),
              { ...checkbox("enabled", "Asignación activa"), initial: true },
            ],
            (value) =>
              mutate(scope, path, "PATCH", {
                assignments: [
                  ...(row.assignments as Data[]).filter(
                    (item) => item.service_id !== value.service_id,
                  ),
                  value,
                ],
              }),
          )}
        <Button asChild variant="outline" size="small">
          <Link href={`/app/horarios?empleado=${row.id}`}>Horario</Link>
        </Button>
      </>
    );
  if (id === "recursos" && can("resources.manage"))
    return (
      <>
        {form("Bloquear recurso", blockFields, (value) =>
          mutate(scope, path + "/blocks", "POST", value),
        )}
        {form("Añadir horario", shiftFields, (value) =>
          append("shifts", shift(value)),
        )}
      </>
    );
  if (id === "galeria" && can("gallery.manage"))
    return form(
      "Añadir fotografía",
      [
        pick("media_id", "Imagen comercial", "media", true),
        text("title", "Título"),
        text("description", "Descripción", false, "textarea"),
        pick("service_id", "Servicio", "services"),
        pick("employee_id", "Especialista", "employees"),
        checkbox("featured", "Destacada"),
      ],
      (value) =>
        mutate(scope, path, "PATCH", {
          name: row.name,
          state: row.state,
          published: row.published,
          items: [...(row.items as Data[]), value],
        }),
    );
  return null;
}

function shift(value: Data) {
  const { pause_start, pause_end, ...fields } = value;
  if (Boolean(pause_start) !== Boolean(pause_end))
    throw new Error("Registra ambas horas del descanso.");
  return {
    ...fields,
    weekday: Number(fields.weekday),
    breaks: pause_start ? [{ start: pause_start, end: pause_end }] : [],
  };
}

function Upload({
  customer,
  setAction,
  scope,
}: {
  customer?: string;
  setAction: SetAction;
  scope: string;
}) {
  return (
    <Button
      onClick={() =>
        setAction({
          title: customer ? "Cargar archivo privado" : "Cargar imagen",
          fields: [
            text("name", "Nombre", true),
            {
              ...text("file", "Archivo", true, "file"),
              accept: customer
                ? ".pdf,.png,.jpg,.jpeg,.webp,.avif"
                : ".png,.jpg,.jpeg,.webp,.avif",
            },
            text("description", "Descripción"),
            ...(customer
              ? [
                  options(
                    "purpose",
                    "Finalidad",
                    {
                      CUSTOMER_PHOTO: "Fotografía privada",
                      CUSTOMER_DOCUMENT: "Documento privado",
                    },
                    "CUSTOMER_PHOTO",
                  ),
                ]
              : [pick("folder_id", "Carpeta", "folders")]),
          ],
          run: (data) =>
            mutate(scope, "/tenant/media/upload", "POST", {
              ...data,
              ...(customer ? { customer_id: customer } : {}),
            }),
        })
      }
    >
      <Plus size={16} />
      {customer ? "Cargar archivo privado" : "Cargar imagen"}
    </Button>
  );
}

function Files({
  scope,
  can,
  setAction,
  customer,
}: {
  scope: string;
  can: Can;
  setAction: SetAction;
  customer?: string;
}) {
  const [lookAt, setLookAt] = useState<RecordRow | null>(null);
  const [folder, setFolder] = useState("");
  const folders = useResource<Page<RecordRow>>(
    scope,
    "/tenant/media/folders?size=100",
    !customer,
  );
  const url = "/tenant/media/" + lookAt?.id;
  const uses = useResource<Data[]>(
    scope,
    url + "/usages",
    !!lookAt && !customer,
  );
  return (
    <>
      {!customer && (
        <label>
          Carpeta{" "}
          <select
            value={folder}
            onChange={(event) => setFolder(event.target.value)}
          >
            <option value="">Todas</option>
            {folders.data?.items.map((row) => (
              <option key={row.id} value={row.id}>
                {row.name as string}
              </option>
            ))}
          </select>
        </label>
      )}
      <ListScreen
        scope={scope}
        path={
          "/tenant/media" +
          (customer
            ? "?customer_id=" + customer
            : folder
              ? "?folder_id=" + folder
              : "")
        }
        title="Archivos"
        search
        columns={[
          {
            label: "Nombre",
            render: (row) => (
              <span className="operation-media-cell">
                {row.purpose !== "CUSTOMER_DOCUMENT" &&
                  row.state === "ACTIVE" && (
                    /* eslint-disable-next-line @next/next/no-img-element */
                    <img
                      src={`/api/v1/tenant/media/${row.id}/file`}
                      alt=""
                      width={44}
                      height={44}
                      loading="lazy"
                    />
                  )}
                {string(row.name)}
              </span>
            ),
          },
          { label: "Tamaño", render: (row) => string(row.size) + " B" },
          { label: "Estado", render: (row) => <Badge value={row.state} /> },
        ]}
        create={
          can("media.upload") && (
            <Upload customer={customer} scope={scope} setAction={setAction} />
          )
        }
        actions={(row) => (
          <>
            {row.state === "ACTIVE" && (
              <DownloadLink path={`/tenant/media/${row.id}/file`}>
                Abrir archivo
              </DownloadLink>
            )}
            {!customer && (
              <Button
                variant="outline"
                size="small"
                onClick={() => setLookAt(row)}
              >
                Ver usos
              </Button>
            )}
            {can("media.manage") && (
              <Button
                variant="outline"
                size="small"
                onClick={() =>
                  setAction({
                    title: "Editar archivo",
                    fields: readValues(row, [
                      text("name", "Nombre", true),
                      text("description", "Descripción"),
                      pick("folder_id", "Carpeta", "folders"),
                    ]),
                    run: (values) =>
                      mutate(scope, `/tenant/media/${row.id}`, "PATCH", {
                        ...values,
                        state: row.state,
                      }),
                  })
                }
              >
                Editar archivo
              </Button>
            )}
            {can("media.delete") && (
              <Button
                variant="outline"
                size="small"
                onClick={() =>
                  setAction({
                    title: "Eliminar archivo",
                    run: () =>
                      mutate(scope, `/tenant/media/${row.id}`, "DELETE"),
                  })
                }
              >
                Eliminar
              </Button>
            )}
          </>
        )}
      />
      {lookAt && (
        <Dialog
          open
          title="Usos del archivo"
          description={string(lookAt.name)}
          onOpenChange={(open) => !open && setLookAt(null)}
        >
          {uses.isPending ? (
            <Skeleton />
          ) : uses.isError ? (
            <p role="alert">{message(uses.error)}</p>
          ) : uses.data.length ? (
            <ul>
              {uses.data.map((item) => (
                <li key={string(item.id)}>{string(item.name)}</li>
              ))}
            </ul>
          ) : (
            <Empty title="Archivo sin referencias" />
          )}
        </Dialog>
      )}
    </>
  );
}

function Customer({
  row,
  close,
  scope,
  can,
  setAction,
  me,
}: {
  row: RecordRow;
  close: () => void;
  scope: string;
  can: Can;
  setAction: SetAction;
  me: Me;
}) {
  const [tab, setTab] = useState("Información");
  const endpoint = "/tenant/customers/" + row.id;
  const notes = useResource<RecordRow[]>(
    scope,
    endpoint + "/notes",
    tab === "Observaciones",
  );
  const consents = useResource<RecordRow[]>(
    scope,
    endpoint + "/consents",
    tab === "Consentimientos" && can("customers.consents.manage"),
  );
  const duplicates = useResource<RecordRow[]>(
    scope,
    endpoint + "/duplicates",
    tab === "Información",
  );
  const data = useResource<RecordRow>(scope, endpoint);
  const client = data.data ?? row;
  const tabs = [
    "Información",
    "Preferencias",
    "Observaciones",
    "Fotografías",
    "Historial de servicios",
    "Historial de citas",
    "Historial de compras",
    "Fidelización",
    "Documentos",
    "Consentimientos",
  ];
  return (
    <Dialog
      open
      title={string(client.name) + " " + string(client.family_name)}
      description={"Expediente · " + string(client.code)}
      onOpenChange={(open) => !open && close()}
    >
      <div className="commercial-tabs">
        {tabs.map((key) => (
          <Button
            key={key}
            size="small"
            aria-pressed={tab === key}
            variant={tab === key ? "default" : "outline"}
            onClick={() => setTab(key)}
          >
            {key}
          </Button>
        ))}
      </div>
      {tab === "Información" && (
        <>
          <p>
            {[client.phone, client.email, client.address]
              .filter(Boolean)
              .join(" · ") || "Sin información de contacto"}
          </p>
          {duplicates.data?.map((other) => (
            <p key={other.id}>
              Posible duplicado · {string(other.name)}{" "}
              {can("customers.merge") && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() =>
                    setAction({
                      title: "Fusionar expediente",
                      description:
                        "El expediente duplicado se archivará. El expediente abierto conservará sus datos.",
                      run: () =>
                        mutate(scope, "/tenant/customers/merge", "POST", {
                          source_id: other.id,
                          destination_id: row.id,
                        }),
                    })
                  }
                >
                  Fusionar
                </Button>
              )}
            </p>
          ))}
        </>
      )}
      {tab === "Preferencias" && (
        <p>{string(client.preferences) || "Sin preferencias registradas."}</p>
      )}
      {tab === "Observaciones" && (
        <>
          {can("customers.notes.manage") && (
            <Button
              onClick={() =>
                setAction({
                  title: "Nueva observación",
                  fields: [
                    text("category", "Categoría", true),
                    text("content", "Observación", true, "textarea"),
                    ...(can("customers.sensitive.manage")
                      ? [
                          checkbox(
                            "sensitive",
                            "Información opcional restringida",
                          ),
                        ]
                      : []),
                  ],
                  run: (data) =>
                    mutate(scope, endpoint + "/notes", "POST", data),
                })
              }
            >
              Añadir observación
            </Button>
          )}
          {notes.data?.map((item) => (
            <p key={item.id}>
              <strong>{string(item.name)}</strong> · {string(item.content)}{" "}
              <small>{date(item.created_at)}</small>
            </p>
          ))}
        </>
      )}
      {tab === "Consentimientos" && can("customers.consents.manage") && (
        <>
          <Button
            onClick={() =>
              setAction({
                title: "Registrar consentimiento",
                fields: [
                  options("type", "Tipo", {
                    MARKETING: "Comunicaciones comerciales",
                    REMINDERS: "Recordatorios",
                    PRIVATE_PHOTO: "Fotografía privada",
                    PUBLIC_PHOTO: "Publicación de fotografía",
                    OPTIONAL_DATA: "Información opcional",
                  }),
                  text("text_version", "Versión aceptada", true),
                  text("representative", "Responsable legal, si aplica"),
                  checkbox("granted", "Otorgado"),
                ],
                run: (data) =>
                  mutate(scope, endpoint + "/consents", "POST", data),
              })
            }
          >
            Registrar o revocar
          </Button>
          {consents.data?.map((item) => (
            <p key={item.id}>
              {string(item.name)} · {item.granted ? "Otorgado" : "Revocado"} ·{" "}
              {date(item.created_at)}
            </p>
          ))}
        </>
      )}
      {["Fotografías", "Documentos"].includes(tab) && can("media.view") && (
        <Files
          scope={scope}
          can={can}
          setAction={setAction}
          customer={row.id}
        />
      )}
      {["Historial de servicios", "Historial de citas"].includes(tab) &&
        (can("appointments.view") ? (
          <CustomerAppointments
            scope={scope}
            id={row.id}
            servicesOnly={tab === "Historial de servicios"}
          />
        ) : (
          <Empty title="Historial no disponible para tu cuenta" />
        ))}
      {tab === "Historial de compras" && can("sales.view") && (
        <>
          {can("receivables.view") && (me.branch_id || me.branches[0]) && (
            <CustomerStatement
              scope={scope}
              id={row.id}
              branch={me.branch_id ?? me.branches[0].id}
              zone={
                me.branches.find((item) => item.id === me.branch_id)
                  ?.timezone ??
                me.tenant?.timezone ??
                "America/Guatemala"
              }
              permissions={me.permissions}
            />
          )}
          <CustomerSales scope={scope} id={row.id} />
        </>
      )}
      {(tab === "Fidelización" ||
        (tab === "Historial de compras" && !can("sales.view"))) && (
        <Empty title="Disponible en una fase posterior" />
      )}
    </Dialog>
  );
}

function ServiceDetails({
  row,
  scope,
  can,
  close,
  setAction,
}: {
  row: RecordRow;
  scope: string;
  can: Can;
  close: () => void;
  setAction: SetAction;
}) {
  const prefix = "/tenant/services/" + row.id;
  const [estimate, setEstimate] = useState<Data>();
  const materials = useResource<Data>(
    scope,
    prefix + "/material-estimate",
    can("services.materials.manage"),
  );
  const specialists = useResource<Data[]>(
    scope,
    prefix + "/specialists",
    can("specialists.view"),
  );
  return (
    <Dialog
      open
      title={string(row.name)}
      description={string(row.summary) || "Configuración del servicio"}
      onOpenChange={(open) => !open && close()}
    >
      <p>
        {money(row.price_minor)} · {string(row.duration)} min
      </p>
      <h3>Variantes</h3>
      <ul>
        {(row.variants as Data[]).map((item) => (
          <li key={string(item.code)}>
            {string(item.name)} ·{" "}
            {item.price_minor == null ? "Precio base" : money(item.price_minor)}{" "}
            ·{" "}
            {item.duration == null
              ? "Duración base"
              : string(item.duration) + " min"}
          </li>
        ))}
      </ul>
      <h3>Especialistas</h3>
      <p>
        {specialists.data?.map((item) => string(item.name)).join(", ") ||
          "Sin asignaciones visibles"}
      </p>
      {materials.data && (
        <p>Costo estimado de materiales · {money(materials.data.cost_minor)}</p>
      )}
      <Button
        variant="outline"
        onClick={() =>
          setAction({
            title: "Estimar servicio",
            fields: [
              pick("branch_id", "Sucursal", "branches", true),
              options(
                "variant_code",
                "Variante",
                Object.fromEntries(
                  (row.variants as Data[]).map((item) => [
                    string(item.code),
                    string(item.name),
                  ]),
                ),
              ),
              pick("addon_ids", "Complementos", "addons", false, true),
            ],
            run: (values) =>
              mutate(scope, "/tenant/services/estimate", "POST", {
                service_id: row.id,
                branch_id: values.branch_id,
                variant_code: values.variant_code,
                addons: (values.addon_ids as string[]).map((id) => ({
                  id,
                  quantity: 1,
                })),
              }),
            result: (data) => setEstimate(data as Data),
          })
        }
      >
        Estimar precio y duración
      </Button>
      {estimate && (
        <p role="status">
          Estimación · {money(estimate.price_minor)} ·{" "}
          {string(estimate.total_minutes)} min
        </p>
      )}
    </Dialog>
  );
}

function Schedules({
  scope,
  can,
  setAction,
  absence,
}: {
  scope: string;
  can: Can;
  setAction: SetAction;
  absence: boolean;
}) {
  const [selected, setSelected] = useState(() =>
    typeof window === "undefined"
      ? ""
      : (new URLSearchParams(window.location.search).get("empleado") ?? ""),
  );
  const [preview, setPreview] = useState<Data>();
  const [candidates, setCandidates] = useState<Data>();
  const [batch, setBatch] = useState<
    { row: Shift; worker: string; day: string } | true | null
  >(null);
  const [week, setWeek] = useState(() => {
    const today = new Date();
    today.setUTCDate(today.getUTCDate() - ((today.getUTCDay() + 6) % 7));
    return today.toISOString().slice(0, 10);
  });
  const [branchFilter, setBranchFilter] = useState("");
  const nextDate = (offset: number) => {
    const next = new Date(week + "T12:00:00Z");
    next.setUTCDate(next.getUTCDate() + offset);
    return next.toISOString().slice(0, 10);
  };
  const staff = useResource<Page<RecordRow>>(
    scope,
    "/tenant/employees?size=100",
  );
  const employee = staff.data?.items.find((item) => item.id === selected);
  const path = "/tenant/employees/" + selected;
  const hours = useResource<Data[]>(
    scope,
    path + (absence ? "/absences" : "/schedules"),
    !!employee,
  );
  const branches = useResource<Page<RecordRow>>(
    scope,
    "/tenant/branches?size=100",
    !absence,
  );
  const absences = useResource<Data[]>(
    scope,
    path + "/absences",
    !absence && !!employee && can("absences.manage"),
  );
  return (
    <section className="panel padded commercial-stack">
      {!absence && (
        <div className="inline-actions">
          <Button variant="outline" onClick={() => setWeek(nextDate(-7))}>
            Semana anterior
          </Button>
          <time dateTime={week}>Semana del {week}</time>
          <Button variant="outline" onClick={() => setWeek(nextDate(7))}>
            Semana siguiente
          </Button>
          {can("schedules.manage") && (
            <Button onClick={() => setBatch(true)}>
              Aplicar o copiar horarios
            </Button>
          )}
          <label>
            Filtrar sucursal
            <select
              value={branchFilter}
              onChange={(event) => setBranchFilter(event.target.value)}
            >
              <option value="">Todas</option>
              {branches.data?.items.map((row) => (
                <option key={row.id} value={row.id}>
                  {string(row.name)}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {!absence && can("services.view") && (
        <Button
          variant="outline"
          onClick={() =>
            setAction({
              title: "Buscar especialistas compatibles",
              fields: [
                pick("service_id", "Servicio", "services", true),
                pick("branch_id", "Sucursal", "branches", true),
                text("variant_code", "Código de variante"),
                text("start", "Inicio", true, "datetime-local"),
                text("end", "Fin", true, "datetime-local"),
              ],
              run: (data) =>
                mutate(scope, "/tenant/availability/candidates", "POST", data),
              result: (data) => setCandidates(data as Data),
            })
          }
        >
          Buscar especialistas compatibles
        </Button>
      )}
      {candidates && (
        <section aria-label="Candidatos preliminares">
          <h3>Candidatos preliminares</h3>
          {(candidates.items as Data[]).length ? (
            (candidates.items as Data[]).map((row) => (
              <p key={string(row.id)}>
                {string(row.name)} · {date(row.start)} — {date(row.end)}
              </p>
            ))
          ) : (
            <p>Sin especialistas compatibles en el intervalo.</p>
          )}
        </section>
      )}
      <label>
        Empleado{" "}
        <select
          value={selected}
          onChange={(event) => setSelected(event.target.value)}
        >
          <option value="">Selecciona un empleado</option>
          {staff.data?.items.map((row) => (
            <option key={row.id} value={row.id}>
              {string(row.name)}
            </option>
          ))}
        </select>
      </label>
      {employee && (
        <>
          {can(absence ? "absences.manage" : "schedules.manage") && (
            <Button
              onClick={() =>
                setAction({
                  title: absence ? "Registrar ausencia" : "Añadir turno",
                  fields: [
                    pick("branch_id", "Sucursal", "branches", !absence),
                    ...(absence
                      ? [
                          ...blockFields,
                          pick(
                            "absence_type_id",
                            "Tipo de ausencia de catálogo",
                            "absenceTypes",
                          ),
                        ]
                      : shiftFields),
                  ],
                  run: (data) =>
                    absence
                      ? mutate(scope, path + "/absences", "POST", data)
                      : workspaceApi(scope, path + "/schedules", {
                          method: "PUT",
                          body: JSON.stringify([
                            ...(hours.data ?? []),
                            shift(data),
                          ]),
                        }),
                })
              }
            >
              {absence ? "Registrar ausencia" : "Añadir turno"}
            </Button>
          )}
          {!absence && employee.specialist === true && (
            <Button
              variant="outline"
              onClick={() =>
                setAction({
                  title: "Consultar disponibilidad preliminar",
                  fields: [
                    pick("service_id", "Servicio", "services", true),
                    pick("branch_id", "Sucursal", "branches", true),
                    text("day", "Fecha", true, "date"),
                    text("variant_code", "Código de variante"),
                  ],
                  run: (data) =>
                    mutate(scope, "/tenant/availability/preview", "POST", {
                      ...data,
                      employee_id: selected,
                    }),
                  result: (data) => setPreview(data as Data),
                })
              }
            >
              Consultar disponibilidad preliminar
            </Button>
          )}
          {preview && !absence && (
            <div role="status">
              <p>Disponibilidad preliminar · {string(preview.timezone)}</p>
              {(preview.intervals as Data[]).length ? (
                (preview.intervals as Data[]).map((item) => (
                  <p key={string(item.start)}>
                    {date(item.start)} — {date(item.end)}
                  </p>
                ))
              ) : (
                <p>Sin intervalos disponibles.</p>
              )}
            </div>
          )}
          {absence ? (
            hours.data?.map((item, index) => (
              <p key={index}>
                {string(item.kind)} · {date(item.start)} — {date(item.end)}
              </p>
            ))
          ) : (
            <div className="operation-week">
              {weekdays.map((day, index) => (
                <article key={day}>
                  <h3>
                    {day} <small>{nextDate(index)}</small>
                  </h3>
                  {hours.data
                    ?.filter(
                      (item) =>
                        item.weekday === index &&
                        (!branchFilter || item.branch_id === branchFilter) &&
                        (string(item.valid_from) || "") <= nextDate(index) &&
                        (string(item.valid_until) || "9999") >= nextDate(index),
                    )
                    .map((item, idx) => (
                      <p key={idx}>
                        {string(item.start).slice(0, 5)}–
                        {string(item.end).slice(0, 5)}
                        {(item.breaks as Data[]).map((pause) => (
                          <small key={string(pause.start)}>
                            Descanso {string(pause.start).slice(0, 5)}–
                            {string(pause.end).slice(0, 5)}
                          </small>
                        ))}
                        <small>
                          {string(
                            branches.data?.items.find(
                              (row) => row.id === item.branch_id,
                            )?.name,
                          )}
                        </small>
                        {can("schedules.manage") &&
                          nextDate(index) >
                            new Date().toISOString().slice(0, 10) && (
                            <Button
                              size="small"
                              variant="outline"
                              onClick={() =>
                                setBatch({
                                  row: item as unknown as Shift,
                                  worker: selected,
                                  day: nextDate(index),
                                })
                              }
                            >
                              Editar turno futuro
                            </Button>
                          )}
                      </p>
                    ))}
                  {absences.data
                    ?.filter(
                      (item) =>
                        item.active === true &&
                        (!branchFilter ||
                          !item.branch_id ||
                          item.branch_id === branchFilter) &&
                        string(item.start).slice(0, 10) <= nextDate(index) &&
                        string(item.end).slice(0, 10) >= nextDate(index),
                    )
                    .map((item, index) => (
                      <p key={index}>Ausencia · {string(item.kind)}</p>
                    ))}
                </article>
              ))}
            </div>
          )}
          {hours.isError && (
            <p role="alert" className="alert">
              {message(hours.error)}
            </p>
          )}
        </>
      )}
      {batch && (
        <BatchSchedules
          scope={scope}
          close={() => setBatch(null)}
          initial={batch === true ? undefined : batch}
        />
      )}
    </section>
  );
}

function Policies({
  scope,
  setAction,
}: {
  scope: string;
  setAction: SetAction;
}) {
  const booking = useResource<Data>(scope, "/tenant/booking-settings");
  const branches = useResource<Page<RecordRow>>(
    scope,
    "/tenant/branches?size=100",
  );
  const [branch, setBranch] = useState("");
  const path = "/tenant/branches/" + branch + "/business-hours";
  const hours = useResource<{
    shifts: Data[];
    closures: Data[];
    directions: string;
    policies: string;
  }>(scope, path, !!branch);
  const settings = booking.data;
  return (
    <section className="panel padded commercial-stack">
      <h2>Políticas del salón</h2>
      {settings && (
        <BookingRules
          key={branch}
          scope={scope}
          branch={branch}
          rules={settings}
          changed={() => void booking.refetch()}
        />
      )}
      <Button
        onClick={() =>
          setAction({
            title: "Editar políticas del salón",
            fields: [
              checkbox("public", "Habilitar catálogo público"),
              text("description", "Descripción pública", false, "textarea"),
              text("portal_text", "Mensaje en el portal", false, "textarea"),
              number("minimum_hours", "Anticipación mínima en horas", 2),
              number("maximum_days", "Anticipación máxima en días", 60),
              number("interval", "Intervalo en minutos", 15),
              pick("default_branch", "Sucursal predeterminada", "branches"),
              checkbox(
                "choose_specialist",
                "Permitir seleccionar especialista",
              ),
              checkbox("automatic_specialist", "Permitir selección automática"),
              options(
                "specialist_strategy",
                "Orden de asignación automática",
                {
                  FIRST: "Primer horario compatible",
                  LOWEST_LOAD: "Menor cantidad de citas",
                  PRIORITY: "Prioridad del especialista",
                },
                "FIRST",
              ),
              checkbox("multiple_services", "Permitir servicios múltiples"),
              checkbox("manual_confirmation", "Confirmación manual"),
              checkbox("deposit_required", "Requiere anticipo"),
              options(
                "deposit_mode",
                "Cálculo de anticipo",
                {
                  SERVICE: "Por servicio",
                  FIXED: "Monto fijo",
                  PERCENT: "Porcentaje",
                },
                "SERVICE",
              ),
              number(
                "deposit_amount",
                "Monto en centavos o porcentaje en puntos básicos",
                0,
              ),
              number(
                "hold_minutes",
                "Duración del bloqueo temporal en minutos",
                5,
              ),
              checkbox("public_cancel", "Permitir cancelación desde el portal"),
              checkbox(
                "public_reschedule",
                "Permitir reprogramación desde el portal",
              ),
              checkbox("require_email", "Exigir correo en la reservación"),
              number(
                "confirmation_minutes",
                "Plazo de confirmación en minutos",
                60,
              ),
              number("tolerance_minutes", "Tolerancia en minutos", 10),
              text(
                "cancellation",
                "Política de cancelación",
                false,
                "textarea",
              ),
              text(
                "rescheduling",
                "Política de reprogramación",
                false,
                "textarea",
              ),
              text("no_show", "Política de ausencias", false, "textarea"),
            ].map((field) => ({
              ...field,
              initial: settings?.[field.key] ?? field.initial,
            })),
            run: (data) =>
              mutate(scope, "/tenant/booking-settings", "PATCH", data),
          })
        }
      >
        Editar políticas
      </Button>
      <h2>Horarios de sucursal</h2>
      <label>
        Sucursal{" "}
        <select
          value={branch}
          onChange={(event) => setBranch(event.target.value)}
        >
          <option value="">Selecciona una sucursal</option>
          {branches.data?.items.map((row) => (
            <option key={row.id} value={row.id}>
              {string(row.name)}
            </option>
          ))}
        </select>
      </label>
      {hours.data && (
        <>
          <Button
            onClick={() =>
              setAction({
                title: "Añadir apertura",
                fields: shiftFields,
                run: (data) =>
                  mutate(scope, path, "PUT", {
                    ...hours.data,
                    shifts: [...hours.data.shifts, shift(data)],
                  }),
              })
            }
          >
            Añadir apertura
          </Button>
          <Button
            variant="outline"
            onClick={() =>
              setAction({
                title: "Registrar cierre",
                fields: blockFields,
                run: (data) =>
                  mutate(scope, path, "PUT", {
                    ...hours.data,
                    closures: [...hours.data.closures, data],
                  }),
              })
            }
          >
            Registrar cierre
          </Button>
          {hours.data.shifts.map((item, i) => (
            <p key={i}>
              {weekdays[Number(item.weekday)]} ·{" "}
              {string(item.start).slice(0, 5)}–{string(item.end).slice(0, 5)}
            </p>
          ))}
        </>
      )}
    </section>
  );
}

export function OperationsModule({
  route,
  scope,
  me,
  title,
}: {
  route: string;
  scope: string;
  me: Me;
  title: string;
}) {
  const can = (permission: string) =>
    me.permissions.includes("tenant." + permission);
  const [action, setAction] = useState<OperationAction | null>(null);
  const [detail, setDetail] = useState<RecordRow | null>(null);
  const [category, setCategory] = useState("");
  const [branch, setBranch] = useState("");
  const [specialist, setSpecialist] = useState("");
  const [origin, setOrigin] = useState("");
  const [tag, setTag] = useState("");
  const [customerState, setCustomerState] = useState("");
  const [commission, setCommission] = useState<Data>();
  const definition = modules[route];
  const catalogFilters = route === "servicios";
  const choices = useLookup({
    scope,
    fields: catalogFilters
      ? [
          pick("category", "Categoría", "categories"),
          pick("branch", "Sucursal", "branches"),
          pick("specialist", "Especialista", "employees"),
        ]
      : route === "clientes"
        ? [
            pick("origin", "Origen", "origins"),
            pick("tag", "Etiqueta", "tags"),
            pick("branch", "Sucursal", "branches"),
          ]
        : [],
  }).choices;
  const filters = new URLSearchParams();
  if (category) filters.set("category_id", category);
  if (branch) filters.set("branch_id", branch);
  if (specialist) filters.set("specialist_id", specialist);
  if (origin) filters.set("origin_id", origin);
  if (tag) filters.set("tag_id", tag);
  if (customerState) filters.set("state", customerState);
  function edit(row?: RecordRow) {
    const fields = readValues(row, definition.fields);
    const path = "/tenant/" + definition.path + (row ? "/" + row.id : "");
    setAction({
      title: (row ? "Editar " : "Registrar ") + definition.singular,
      fields,
      run: (values) => {
        const { tags_text, service_ids, ...data } = values;
        if (route === "clientes")
          data.tags = string(tags_text)
            .split(",")
            .map((tag) => tag.trim())
            .filter(Boolean);
        if (route === "especialistas") data.specialist = true;
        if (route === "paquetes")
          data.items = (service_ids as string[]).map(
            (id) =>
              (row?.items as Data[] | undefined)?.find(
                (item) => item.service_id === id,
              ) ?? { service_id: id },
          );
        if (route === "galeria") data.items = row?.items ?? [];
        return mutate(scope, path, row ? "PATCH" : "POST", data);
      },
    });
  }
  const editPermission =
    route === "servicios"
      ? "services.update"
      : route === "clientes"
        ? "customers.update"
        : definition?.permission;
  return (
    <>
      <div className="page-heading">
        <h1>{title}</h1>
        {route === "clientes" && can("customers.export") && (
          <DownloadLink path="/tenant/customers/export">
            Exportar clientes
          </DownloadLink>
        )}
        {route === "multimedia" && can("media.manage") && (
          <Button asChild variant="outline">
            <Link href="/app/carpetas">
              <LinkIcon size={14} /> Carpetas
            </Link>
          </Button>
        )}
      </div>
      {catalogFilters && (
        <div className="toolbar">
          {(
            [
              ["Categoría", "categories", category, setCategory],
              ["Sucursal", "branches", branch, setBranch],
              ["Especialista", "employees", specialist, setSpecialist],
            ] as const
          ).map(([name, key, value, onChange]) => (
            <label key={key}>
              {name}
              <select
                value={value}
                onChange={(event) => onChange(event.target.value)}
              >
                <option value="">Todos</option>
                {choices[key]?.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      )}
      {route === "clientes" && (
        <div className="toolbar">
          {(
            [
              ["Origen", "origins", origin, setOrigin],
              ["Etiqueta", "tags", tag, setTag],
              ["Sucursal", "branches", branch, setBranch],
            ] as const
          ).map(([title, key, value, update]) => (
            <label key={key}>
              {title}
              <select
                value={value}
                onChange={(event) => update(event.target.value)}
              >
                <option value="">Todos</option>
                {choices[key]?.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
          ))}
          <label>
            Estado
            <select
              value={customerState}
              onChange={(event) => setCustomerState(event.target.value)}
            >
              <option value="">Todos</option>
              <option value="ACTIVE">Activo</option>
              <option value="ARCHIVED">Archivado</option>
              <option value="INACTIVE">Inactivo</option>
            </select>
          </label>
        </div>
      )}
      {route === "comisiones" && (
        <section className="panel padded">
          <Button
            variant="outline"
            onClick={() =>
              setAction({
                title: "Estimar comisión",
                fields: [
                  pick("service_id", "Servicio", "services", true),
                  pick("employee_id", "Especialista", "employees", true),
                  text("day", "Fecha", true, "date"),
                  number("gross_minor", "Precio bruto", 0, "money"),
                  text("net_minor", "Base neta", false, "money"),
                ],
                run: (data) =>
                  mutate(
                    scope,
                    "/tenant/commission-rules/preview",
                    "POST",
                    data,
                  ),
                result: (data) => setCommission(data as Data),
              })
            }
          >
            Estimar comisión
          </Button>
          {commission && (
            <p role="status">
              Comisión estimada · {money(commission.amount_minor)}
            </p>
          )}
        </section>
      )}
      {route === "especialistas" && can("services.view") && (
        <AssignmentMatrix scope={scope} manage={can("specialists.manage")} />
      )}
      {definition && (
        <ListScreen
          key={route + filters.toString()}
          scope={scope}
          path={
            "/tenant/" + definition.path + (filters.size ? "?" + filters : "")
          }
          title={title}
          search
          columns={[
            {
              label: "Nombre",
              render: (row) =>
                string(row.name) +
                (row.family_name ? " " + string(row.family_name) : ""),
            },
            ...(route === "clientes"
              ? [
                  {
                    label: "Teléfono",
                    render: (row: RecordRow) => string(row.phone),
                  },
                  {
                    label: "Correo",
                    render: (row: RecordRow) => string(row.email),
                  },
                ]
              : []),
            ...(route === "servicios"
              ? [
                  {
                    label: "Precio",
                    render: (row: RecordRow) =>
                      ["FIXED", "FROM"].includes(string(row.price_type))
                        ? money(row.price_minor)
                        : label(row.price_type),
                  },
                  {
                    label: "Duración",
                    render: (row: RecordRow) => string(row.duration) + " min",
                  },
                ]
              : []),
            { label: "Estado", render: (row) => <Badge value={row.state} /> },
          ]}
          create={
            can(definition.permission) && (
              <Button onClick={() => edit()}>
                <Plus size={16} />
                Registrar {definition.singular}
              </Button>
            )
          }
          actions={(row) => (
            <>
              {editPermission && can(editPermission) && (
                <Button
                  variant="outline"
                  size="small"
                  onClick={() => edit(row)}
                >
                  Editar
                </Button>
              )}
              {actionsFor(route, row, scope, setAction, can, setDetail)}
              {route === "paquetes" && can("services.packages.manage") && (
                <Button
                  size="small"
                  variant="outline"
                  onClick={() => setDetail(row)}
                >
                  Secuencia y variantes
                </Button>
              )}
            </>
          )}
        />
      )}
      {route === "horarios" || route === "ausencias" ? (
        <Schedules
          scope={scope}
          can={can}
          setAction={setAction}
          absence={route === "ausencias"}
        />
      ) : null}
      {route === "multimedia" && (
        <Files scope={scope} can={can} setAction={setAction} />
      )}
      {route === "operativa" && (
        <Policies scope={scope} setAction={setAction} />
      )}
      {route === "plantillas-horarios" && (
        <Templates scope={scope} manage={can("schedules.manage")} />
      )}
      {route === "catalogos-operativos" && (
        <OperationalCatalogs
          scope={scope}
          manage={can("operational_catalogs.manage")}
        />
      )}
      {detail && route === "clientes" && (
        <Customer
          me={me}
          row={detail}
          scope={scope}
          can={can}
          setAction={setAction}
          close={() => setDetail(null)}
        />
      )}
      {detail && route === "servicios" && (
        <ServiceDetails
          row={detail}
          scope={scope}
          can={can}
          setAction={setAction}
          close={() => setDetail(null)}
        />
      )}
      {detail && route === "paquetes" && (
        <PackageSequence
          scope={scope}
          row={detail}
          close={() => setDetail(null)}
        />
      )}
      {action && (
        <EditAction scope={scope} data={action} close={() => setAction(null)} />
      )}
    </>
  );
}
