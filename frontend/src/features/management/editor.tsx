"use client";

import { useQuery } from "@tanstack/react-query";
import { cycles } from "@/features/commercial/plans";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/common";
import { Dialog } from "@/components/ui/dialog";
import { message, workspaceApi, type Me, type Page } from "@/lib/api";
import {
  branding,
  branch,
  name,
  newMember,
  newRole,
  newTenant,
  platformProfile,
  profile,
  type Field,
  type Row,
} from "./definitions";

export type EditorKind =
  | "new-tenant"
  | "tenant"
  | "branch"
  | "invite"
  | "member"
  | "role"
  | "profile"
  | "branding";
export type Edit = {
  kind: EditorKind;
  row?: Row;
  endpoint: string;
  title: string;
};

function fieldValue(field: Field, row?: Row) {
  return row?.[field.key] ?? field.initial ?? "";
}

function FieldControl({ field, row }: { field: Field; row?: Row }) {
  const value = fieldValue(field, row);
  if (field.type === "checkbox") {
    return (
      <label className="check-row">
        <input
          type="checkbox"
          name={field.key}
          defaultChecked={value === true}
        />
        {field.label}
      </label>
    );
  }
  return (
    <label>
      {field.label}
      {field.options ? (
        <select
          name={field.key}
          required={field.required}
          defaultValue={String(value)}
        >
          <option value="">Seleccionar</option>
          {field.options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      ) : (
        <input
          type={field.type ?? "text"}
          name={field.key}
          defaultValue={String(value)}
          required={field.required}
          pattern={field.pattern}
          maxLength={field.maxLength}
        />
      )}
    </label>
  );
}

export function Editor({
  edit,
  me,
  scope,
  onClose,
  save,
}: {
  edit: Edit;
  me: Me;
  scope: string;
  onClose: (saved?: boolean) => void;
  save: (values: object) => Promise<void>;
}) {
  const row = edit.row;
  const membership = edit.kind === "invite" || edit.kind === "member";
  const role = edit.kind === "role";
  const [allBranches, setAllBranches] = useState(row?.all_branches ?? false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [planVersion, setPlanVersion] = useState("");
  const commercial =
    edit.kind === "new-tenant" &&
    me.permissions.includes("platform.subscriptions.manage");
  const plans = useQuery({
    queryKey: [scope, "onboarding-plans"],
    enabled: commercial,
    queryFn: () =>
      workspaceApi<
        Page<{
          id: string;
          name: string;
          state: string;
          current_version: { id: string; prices_minor: Record<string, number> };
        }>
      >(scope, "/platform/plans?size=100"),
  });
  const options =
    plans.data?.items.filter((plan) => plan.state === "ACTIVE") ?? [];
  const currentPlan = options.find(
    (plan) => plan.current_version.id === planVersion,
  );
  const roles = useQuery({
    queryKey: [scope, "role-options"],
    enabled: membership && me.permissions.includes("tenant.roles.view"),
    queryFn: () => workspaceApi<Page<Row>>(scope, "/tenant/roles?size=100"),
  });
  const branches = useQuery({
    queryKey: [scope, "branch-options"],
    enabled: membership,
    queryFn: () => workspaceApi<Page<Row>>(scope, "/tenant/branches?size=100"),
  });
  const permissions = useQuery({
    queryKey: [scope, "permission-options"],
    enabled: role,
    queryFn: () =>
      workspaceApi<{ key: string; assignable: boolean }[]>(
        scope,
        "/tenant/permissions",
      ),
  });
  const fields: Record<EditorKind, Field[]> = {
    "new-tenant": newTenant,
    tenant: platformProfile,
    branch,
    invite: newMember,
    member: [],
    role: row ? [name] : newRole,
    profile,
    branding,
  };
  const selectedFields = fields[edit.kind];

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const values: Record<string, unknown> = {};
    for (const field of selectedFields) {
      const value =
        field.type === "checkbox"
          ? data.has(field.key)
          : String(data.get(field.key) ?? "").trim();
      if (value !== "") values[field.key] = value;
      else if (field.nullable && row) values[field.key] = null;
    }
    if (membership) {
      if (roles.data || !row) values.role_ids = data.getAll("roles");
      values.all_branches = allBranches;
      values.branch_ids = allBranches ? [] : data.getAll("branches");
    }
    if (role) values.permissions = data.getAll("permissions");
    if (commercial && planVersion)
      values.subscription = {
        version_id: planVersion,
        cycle: data.get("subscription-cycle"),
        trial: data.has("subscription-trial"),
        automatic: data.has("subscription-automatic"),
      };
    setBusy(true);
    setError("");
    try {
      await save(values);
      onClose(true);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  const assignable =
    roles.data?.items.filter(
      (r) =>
        r.code !== "OWNER" &&
        r.permissions?.every((p) => me.permissions.includes(p)),
    ) ?? [];
  const waiting =
    (membership &&
      (branches.isPending || (roles.isEnabled && roles.isPending))) ||
    (role && permissions.isPending);
  const failed =
    (membership && (branches.isError || (roles.isEnabled && roles.isError))) ||
    (role && permissions.isError);
  return (
    <Dialog
      title={edit.title}
      description="Completa los campos para guardar los cambios."
      open
      onOpenChange={(open) => !open && !busy && onClose()}
    >
      <form className="form-stack" onSubmit={submit}>
        {commercial && (
          <fieldset>
            <legend>Asignación comercial</legend>
            <label>
              Plan inicial
              <select
                value={planVersion}
                onChange={(event) => setPlanVersion(event.target.value)}
              >
                <option value="">Asignar más adelante</option>
                {options.map((plan) => (
                  <option key={plan.id} value={plan.current_version.id}>
                    {plan.name}
                  </option>
                ))}
              </select>
            </label>
            {currentPlan && (
              <div className="form-grid" key={planVersion}>
                <label>
                  Ciclo
                  <select name="subscription-cycle" required>
                    {cycles
                      .filter(
                        (cycle) =>
                          cycle.value in
                          currentPlan.current_version.prices_minor,
                      )
                      .map((cycle) => (
                        <option key={cycle.value} value={cycle.value}>
                          {cycle.label}
                        </option>
                      ))}
                  </select>
                </label>
                <label className="check-row">
                  <input type="checkbox" name="subscription-trial" /> Iniciar
                  período de prueba
                </label>
                <label className="check-row">
                  <input type="checkbox" name="subscription-automatic" />{" "}
                  Generar cobros de renovación automáticamente
                </label>
              </div>
            )}
          </fieldset>
        )}
        <div className="form-grid">
          {selectedFields.map((field) => (
            <FieldControl key={field.key} field={field} row={row} />
          ))}
        </div>
        {membership && (
          <>
            {roles.isEnabled && (
              <fieldset>
                <legend>Roles</legend>
                <div className="check-grid">
                  {assignable.map((r) => (
                    <label className="check-row" key={r.id}>
                      <input
                        type="checkbox"
                        name="roles"
                        value={r.id}
                        defaultChecked={row?.roles?.some((v) => v.id === r.id)}
                      />
                      {r.name}
                    </label>
                  ))}
                </div>
              </fieldset>
            )}
            <fieldset>
              <legend>Sucursales asignadas</legend>
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={allBranches}
                  onChange={(event) => setAllBranches(event.target.checked)}
                />
                Todas las sucursales
              </label>
              <div className="check-grid">
                {branches.data?.items.map((r) => (
                  <label className="check-row" key={r.id}>
                    <input
                      type="checkbox"
                      name="branches"
                      value={r.id}
                      disabled={allBranches}
                      defaultChecked={row?.branch_ids?.includes(r.id)}
                    />
                    {r.name}
                  </label>
                ))}
              </div>
            </fieldset>
          </>
        )}
        {role && (
          <fieldset>
            <legend>Permisos</legend>
            <div className="check-grid">
              {permissions.data?.map((p) => (
                <label className="check-row" key={p.key}>
                  <input
                    type="checkbox"
                    name="permissions"
                    value={p.key}
                    disabled={!p.assignable}
                    defaultChecked={row?.permissions?.includes(p.key)}
                  />
                  {p.key}
                </label>
              ))}
            </div>
          </fieldset>
        )}
        {(error || failed) && (
          <p role="alert" className="alert">
            {error || "No se pudieron cargar las opciones."}
          </p>
        )}
        <div className="inline-actions form-actions">
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => onClose()}
          >
            Cancelar
          </Button>
          <Button disabled={busy || waiting || failed}>
            {busy && <Spinner />}Guardar
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
