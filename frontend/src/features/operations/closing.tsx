"use client";

import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import {
  ActionDialog,
  ListScreen,
  mutate,
  string,
  useResource,
  type Action,
  type Data,
  type RecordRow,
} from "@/features/commercial/ui";
import { message, type Page } from "@/lib/api";

export const catalogKinds = {
  jobs: "Cargos",
  "employee-types": "Tipos de empleado",
  specialties: "Especialidades",
  "customer-origins": "Orígenes de clientes",
  "customer-tags": "Etiquetas de clientes",
  "resource-types": "Tipos de recurso",
  "absence-types": "Tipos de ausencia",
};

export function OperationalCatalogs({
  scope,
  manage,
}: {
  scope: string;
  manage: boolean;
}) {
  const [kind, setKind] = useState<keyof typeof catalogKinds>("jobs");
  const [action, setAction] = useState<Action | null>(null);
  const path = "/tenant/operational-catalogs/" + kind;
  function edit(row?: RecordRow) {
    setAction({
      title: row ? "Editar elemento de catálogo" : "Nuevo elemento de catálogo",
      fields: [
        { key: "name", label: "Nombre", required: true, initial: row?.name },
        { key: "code", label: "Código", required: true, initial: row?.code },
        {
          key: "description",
          label: "Descripción",
          type: "textarea",
          initial: row?.description,
        },
        {
          key: "color",
          label: "Color",
          type: "color",
          initial: row?.color ?? "#b784f5",
        },
        {
          key: "order",
          label: "Orden",
          type: "number",
          initial: row?.order ?? 0,
        },
        {
          key: "state",
          label: "Estado",
          initial: row?.state ?? "ACTIVE",
          options: [
            { value: "ACTIVE", label: "Activo" },
            { value: "INACTIVE", label: "Inactivo" },
            { value: "ARCHIVED", label: "Archivado" },
          ],
        },
      ],
      run: (data) =>
        mutate(
          scope,
          path + (row ? "/" + row.id : ""),
          row ? "PATCH" : "POST",
          data,
        ),
    });
  }
  return (
    <>
      <div className="commercial-tabs">
        {Object.entries(catalogKinds).map(([key, title]) => (
          <Button
            key={key}
            variant={key === kind ? "default" : "outline"}
            aria-pressed={key === kind}
            onClick={() => setKind(key as typeof kind)}
          >
            {title}
          </Button>
        ))}
      </div>
      <ListScreen
        key={kind}
        scope={scope}
        path={path}
        title={catalogKinds[kind]}
        columns={[
          { label: "Nombre", render: (row) => string(row.name) },
          { label: "Código", render: (row) => string(row.code) },
          { label: "Orden", render: (row) => string(row.order) },
          { label: "Estado", render: (row) => string(row.state) },
        ]}
        create={
          manage && (
            <Button onClick={() => edit()}>Nuevo elemento de catálogo</Button>
          )
        }
        actions={(row) =>
          manage && (
            <Button variant="outline" size="small" onClick={() => edit(row)}>
              Editar
            </Button>
          )
        }
      />
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}

export const weekDays = [
  "Lunes",
  "Martes",
  "Miércoles",
  "Jueves",
  "Viernes",
  "Sábado",
  "Domingo",
];
type Pause = { start: string; end: string };
export type Shift = {
  weekday: number;
  start: string;
  end: string;
  breaks: Pause[];
  branch_id?: string;
  valid_from?: string | null;
  valid_until?: string | null;
};
type Template = RecordRow & { shifts: Shift[] };
const select = (rows: RecordRow[] | undefined) =>
  rows?.map((row) => (
    <option key={row.id} value={row.id}>
      {string(row.name)}
    </option>
  ));
const newShift = (): Shift => ({
  weekday: 0,
  start: "09:00",
  end: "17:00",
  breaks: [],
});

function ShiftList({
  rows,
  update,
}: {
  rows: Shift[];
  update: (values: Shift[]) => void;
}) {
  return (
    <div className="commercial-stack">
      {rows.map((row, index) => {
        const modify = (values: Partial<Shift>) =>
          update(
            rows.map((item, cursor) =>
              cursor === index ? { ...item, ...values } : item,
            ),
          );
        return (
          <fieldset className="panel padded" key={index}>
            <legend>Turno {index + 1}</legend>
            <div className="form-grid">
              <label>
                Día
                <select
                  value={row.weekday}
                  onChange={(event) =>
                    modify({ weekday: Number(event.target.value) })
                  }
                >
                  {weekDays.map((name, day) => (
                    <option key={name} value={day}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Entrada
                <input
                  type="time"
                  value={row.start.slice(0, 5)}
                  required
                  onChange={(event) => modify({ start: event.target.value })}
                />
              </label>
              <label>
                Salida
                <input
                  type="time"
                  value={row.end.slice(0, 5)}
                  required
                  onChange={(event) => modify({ end: event.target.value })}
                />
              </label>
            </div>
            {row.breaks.map((pause, position) => (
              <div key={position} className="form-grid">
                <label>
                  Inicio de descanso
                  <input
                    type="time"
                    required
                    value={pause.start.slice(0, 5)}
                    onChange={(event) =>
                      modify({
                        breaks: row.breaks.map((item, i) =>
                          i === position
                            ? { ...item, start: event.target.value }
                            : item,
                        ),
                      })
                    }
                  />
                </label>
                <label>
                  Fin de descanso
                  <input
                    type="time"
                    required
                    value={pause.end.slice(0, 5)}
                    onChange={(event) =>
                      modify({
                        breaks: row.breaks.map((item, i) =>
                          i === position
                            ? { ...item, end: event.target.value }
                            : item,
                        ),
                      })
                    }
                  />
                </label>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() =>
                    modify({
                      breaks: row.breaks.filter((_, i) => i !== position),
                    })
                  }
                >
                  Quitar descanso
                </Button>
              </div>
            ))}
            <div className="inline-actions">
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  modify({
                    breaks: [...row.breaks, { start: "12:00", end: "13:00" }],
                  })
                }
              >
                Añadir descanso
              </Button>
              <Button
                type="button"
                variant="ghost"
                onClick={() => update(rows.filter((_, i) => i !== index))}
              >
                Quitar turno
              </Button>
            </div>
          </fieldset>
        );
      })}
      <Button
        type="button"
        variant="outline"
        onClick={() => update([...rows, newShift()])}
      >
        Añadir turno a la lista
      </Button>
    </div>
  );
}

function TemplateEditor({
  scope,
  current,
  close,
}: {
  scope: string;
  current: Template | null;
  close: () => void;
}) {
  const [rows, update] = useState<Shift[]>(current?.shifts ?? [newShift()]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const cache = useQueryClient();
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await mutate(
        scope,
        "/tenant/schedule-templates" + (current ? "/" + current.id : ""),
        current ? "PATCH" : "POST",
        { name: form.get("name"), state: form.get("state"), shifts: rows },
      );
      await cache.invalidateQueries();
      close();
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open
      title={current ? "Editar plantilla semanal" : "Nueva plantilla semanal"}
      description="Los días sin turnos quedan libres."
      onOpenChange={(open) => !open && !busy && close()}
    >
      <form onSubmit={save} className="commercial-stack">
        <label>
          Nombre
          <input
            name="name"
            required
            defaultValue={string(current?.name)}
            maxLength={150}
          />
        </label>
        <label>
          Estado
          <select
            name="state"
            defaultValue={string(current?.state ?? "ACTIVE")}
          >
            <option value="ACTIVE">Activa</option>
            <option value="ARCHIVED">Archivada</option>
          </select>
        </label>
        <ShiftList rows={rows} update={update} />
        {error && <p role="alert">{error}</p>}
        <Button disabled={busy || !rows.length}>Guardar plantilla</Button>
      </form>
    </Dialog>
  );
}

export function Templates({
  scope,
  manage,
}: {
  scope: string;
  manage: boolean;
}) {
  const [editor, setEditor] = useState<Template | null | undefined>(undefined);
  const [duplicate, setDuplicate] = useState<Action | null>(null);
  return (
    <>
      <ListScreen
        scope={scope}
        path="/tenant/schedule-templates"
        title="Plantillas semanales"
        columns={[
          { label: "Plantilla", render: (row) => string(row.name) },
          { label: "Turnos", render: (row) => (row.shifts as Shift[]).length },
          { label: "Estado", render: (row) => string(row.state) },
        ]}
        create={
          manage && (
            <Button onClick={() => setEditor(null)}>
              Nueva plantilla semanal
            </Button>
          )
        }
        actions={(row) =>
          manage && (
            <>
              <Button
                variant="outline"
                size="small"
                onClick={() => setEditor(row as Template)}
              >
                Editar
              </Button>
              {row.state === "ACTIVE" && (
                <Button
                  variant="outline"
                  size="small"
                  onClick={() =>
                    setDuplicate({
                      title: "Duplicar plantilla",
                      fields: [
                        { key: "name", label: "Nombre", required: true },
                      ],
                      run: (data) =>
                        mutate(
                          scope,
                          "/tenant/schedule-templates/" + row.id + "/duplicate",
                          "POST",
                          data,
                        ),
                    })
                  }
                >
                  Duplicar
                </Button>
              )}
            </>
          )
        }
      />
      {editor !== undefined && (
        <TemplateEditor
          scope={scope}
          current={editor}
          close={() => setEditor(undefined)}
        />
      )}
      {duplicate && (
        <ActionDialog action={duplicate} close={() => setDuplicate(null)} />
      )}
    </>
  );
}

type SchedulePreview = {
  conflicts: { id: string; name: string; detail: string }[];
  confirmation: string | null;
  employees: { id: string; name: string; removed: Shift[]; added: Shift[] }[];
};

export function BatchSchedules({
  scope,
  close,
  initial,
}: {
  scope: string;
  close: () => void;
  initial?: { row: Shift; worker: string; day: string };
}) {
  const [source, setSource] = useState(initial ? "MANUAL" : "TEMPLATE");
  const [rows, setRows] = useState<Shift[]>(
    initial ? [initial.row] : [newShift()],
  );
  const [plan, setPlan] = useState<{ body: Data; result: SchedulePreview }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const employees = useResource<Page<RecordRow>>(
    scope,
    "/tenant/employees?size=100",
  );
  const branches = useResource<Page<RecordRow>>(
    scope,
    "/tenant/branches?size=100",
  );
  const templates = useResource<Page<RecordRow>>(
    scope,
    "/tenant/schedule-templates?size=100&state=ACTIVE",
  );
  const client = useQueryClient();
  async function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const weekday = form.get("source_weekday");
    const body: Data = {
      source,
      branch_id: form.get("branch_id"),
      employee_ids: form.getAll("employees"),
      start: form.get("start"),
      end: form.get("end"),
      replace: form.has("replace"),
    };
    if (source === "TEMPLATE") body.template_id = form.get("template_id");
    if (source === "MANUAL")
      body.shifts = rows.map(({ weekday, start, end, breaks }) => ({
        weekday,
        start,
        end,
        breaks,
      }));
    if (initial && source === "MANUAL" && body.replace) {
      body.replace_start = initial.row.start.slice(0, 5);
      body.source_weekday = initial.row.weekday;
    }
    if (source === "EMPLOYEE")
      Object.assign(body, {
        source_employee_id: form.get("source_employee_id"),
        source_branch_id: form.get("source_branch_id"),
        source_week: form.get("source_week"),
        source_weekday: weekday === "" ? null : Number(weekday),
        weekdays: form.getAll("weekdays").map(Number),
      });
    setBusy(true);
    setError("");
    try {
      setPlan({
        body,
        result: await mutate<SchedulePreview>(
          scope,
          "/tenant/schedule-changes/preview",
          "POST",
          body,
        ),
      });
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  async function apply() {
    if (!plan?.result.confirmation) return;
    setBusy(true);
    setError("");
    try {
      await mutate(scope, "/tenant/schedule-changes/apply", "POST", {
        ...plan.body,
        confirmation: plan.result.confirmation,
      });
      await client.invalidateQueries();
      close();
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open
      title="Aplicar o copiar horarios"
      description="Revisa los conflictos y los turnos afectados antes de confirmar."
      onOpenChange={(open) => !open && !busy && close()}
    >
      {plan ? (
        <div className="commercial-stack">
          {plan.result.employees.map((row) => (
            <section key={row.id}>
              <h3>{row.name}</h3>
              <p>
                {row.removed.length} turnos afectados · {row.added.length}{" "}
                registros resultantes
              </p>
              {row.added.map((shift, i) => (
                <p key={i}>
                  {weekDays[shift.weekday]} · {shift.start.slice(0, 5)}–
                  {shift.end.slice(0, 5)} · {shift.valid_from ?? "Sin inicio"} —{" "}
                  {shift.valid_until ?? "Sin fin"}
                </p>
              ))}
            </section>
          ))}
          {plan.result.conflicts.map((row) => (
            <p role="alert" key={row.id}>
              {row.name} · {row.detail}
            </p>
          ))}
          <div className="inline-actions">
            <Button
              variant="outline"
              onClick={() => setPlan(undefined)}
              disabled={busy}
            >
              Volver a configurar
            </Button>
            <Button
              onClick={apply}
              disabled={busy || !plan.result.confirmation}
            >
              Confirmar cambios
            </Button>
          </div>
        </div>
      ) : (
        <form onSubmit={preview} className="commercial-stack">
          <label>
            Origen
            <select
              value={source}
              onChange={(event) => setSource(event.target.value)}
            >
              <option value="TEMPLATE">Plantilla semanal</option>
              <option value="EMPLOYEE">Copiar horarios de empleado</option>
              <option value="MANUAL">Turnos manuales</option>
            </select>
          </label>
          {source === "TEMPLATE" && (
            <label>
              Plantilla
              <select name="template_id" required>
                <option value="">Selecciona</option>
                {select(templates.data?.items)}
              </select>
            </label>
          )}
          {source === "EMPLOYEE" && (
            <div className="form-grid">
              <label>
                Empleado de origen
                <select name="source_employee_id" required>
                  <option value="">Selecciona</option>
                  {select(employees.data?.items)}
                </select>
              </label>
              <label>
                Sucursal de origen
                <select name="source_branch_id" required>
                  <option value="">Selecciona</option>
                  {select(branches.data?.items)}
                </select>
              </label>
              <label>
                Lunes de origen
                <input name="source_week" type="date" required />
              </label>
              <label>
                Día de origen
                <select name="source_weekday">
                  <option value="">Semana completa</option>
                  {weekDays.map((day, i) => (
                    <option key={day} value={i}>
                      {day}
                    </option>
                  ))}
                </select>
              </label>
              <fieldset>
                <legend>Días de destino para copiar un solo día</legend>
                {weekDays.map((day, i) => (
                  <label className="check-row" key={day}>
                    <input name="weekdays" type="checkbox" value={i} />
                    {day}
                  </label>
                ))}
              </fieldset>
            </div>
          )}
          {source === "MANUAL" && <ShiftList rows={rows} update={setRows} />}
          <label>
            Sucursal de destino
            <select
              name="branch_id"
              required
              defaultValue={initial?.row.branch_id ?? ""}
            >
              <option value="">Selecciona</option>
              {select(branches.data?.items)}
            </select>
          </label>
          <fieldset>
            <legend>Empleados de destino</legend>
            {employees.data?.items
              .filter((row) => row.state === "ACTIVE")
              .map((row) => (
                <label className="check-row" key={row.id}>
                  <input
                    name="employees"
                    type="checkbox"
                    value={row.id}
                    defaultChecked={row.id === initial?.worker}
                  />
                  {string(row.name)}
                </label>
              ))}
          </fieldset>
          <div className="form-grid">
            <label>
              Fecha inicial
              <input
                name="start"
                required
                type="date"
                defaultValue={initial?.day}
              />
            </label>
            <label>
              Fecha final
              <input
                name="end"
                required
                type="date"
                defaultValue={initial?.day}
              />
            </label>
          </div>
          <label className="check-row">
            <input
              name="replace"
              type="checkbox"
              defaultChecked={Boolean(initial)}
            />
            Sustituir los turnos coincidentes en este período
          </label>
          <Button disabled={busy}>Ver vista previa</Button>
        </form>
      )}
      {error && (
        <p role="alert" className="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}
