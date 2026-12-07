"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import {
  ActionDialog,
  mutate,
  string,
  useResource,
  type Action,
  type Data,
  type RecordRow,
} from "@/features/commercial/ui";
import { message, type Page } from "@/lib/api";
import { useQueryClient } from "@tanstack/react-query";

export function AssignmentMatrix({
  scope,
  manage,
}: {
  scope: string;
  manage: boolean;
}) {
  const [service, selectService] = useState("");
  const [changed, setChanged] = useState<Record<string, boolean>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const catalog = useResource<Page<RecordRow>>(
    scope,
    "/tenant/services?size=100",
  );
  const staff = useResource<Page<RecordRow>>(
    scope,
    "/tenant/specialists?size=100",
  );
  const path = "/tenant/services/" + service + "/specialists";
  const relations = useResource<RecordRow[]>(scope, path, !!service);
  const client = useQueryClient();
  const selected = new Set((relations.data ?? []).map((row) => row.id));
  const available =
    staff.data?.items.filter((row) => row.state === "ACTIVE") ?? [];
  async function save() {
    setBusy(true);
    setError("");
    try {
      await mutate(scope, path, "PATCH", changed);
      await client.invalidateQueries();
      setChanged({});
    } catch (failure) {
      setError(message(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel padded commercial-stack">
      <h2>Matriz de especialistas</h2>
      <label>
        Servicio de la matriz
        <select
          value={service}
          onChange={(event) => {
            selectService(event.target.value);
            setChanged({});
          }}
        >
          <option value="">Selecciona un servicio</option>
          {catalog.data?.items.map((row) => (
            <option key={row.id} value={row.id}>
              {string(row.name)}
            </option>
          ))}
        </select>
      </label>
      {service && relations.data && (
        <fieldset>
          <legend>
            Especialistas autorizados para{" "}
            {string(
              catalog.data?.items.find((row) => row.id === service)?.name,
            )}
          </legend>
          {available.map((row) => (
            <label key={row.id} className="check-row">
              <input
                type="checkbox"
                checked={changed[row.id] ?? selected.has(row.id)}
                disabled={!manage || busy}
                onChange={(event) =>
                  setChanged({ ...changed, [row.id]: event.target.checked })
                }
              />
              {string(row.name)}
            </label>
          ))}
        </fieldset>
      )}
      {manage && relations.data && (
        <Button disabled={busy || !Object.keys(changed).length} onClick={save}>
          Guardar asignaciones
        </Button>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}

export function PackageSequence({
  row,
  scope,
  close,
}: {
  row: RecordRow;
  scope: string;
  close: () => void;
}) {
  const [steps, setSteps] = useState<Data[]>(
    (row.items as Data[]).map((item) => ({ ...item })),
  );
  const [action, setAction] = useState<Action | null>(null);
  const catalog = useResource<Page<RecordRow>>(
    scope,
    "/tenant/services?size=100",
  );
  const path = "/tenant/service-packages/" + row.id;
  function move(index: number, offset: number) {
    const other = index + offset;
    const next = [...steps];
    [next[index], next[other]] = [next[other], next[index]];
    setSteps(next);
  }
  return (
    <>
      <Dialog
        open
        title="Secuencia y variantes del paquete"
        description={string(row.name)}
        onOpenChange={(open) => !open && close()}
      >
        {steps.map((step, index) => {
          const service = catalog.data?.items.find(
            (item) => item.id === step.service_id,
          );
          const variants = service?.variants as Data[] | undefined;
          return (
            <fieldset className="panel padded" key={string(step.service_id)}>
              <legend>
                {index + 1}. {string(service?.name)}
              </legend>
              <div className="inline-actions">
                <Button
                  size="small"
                  variant="outline"
                  disabled={!index}
                  onClick={() => move(index, -1)}
                >
                  Subir
                </Button>
                <Button
                  size="small"
                  variant="outline"
                  disabled={index === steps.length - 1}
                  onClick={() => move(index, 1)}
                >
                  Bajar
                </Button>
              </div>
              <p>Variantes permitidas</p>
              {variants?.map((variant) => (
                <label className="check-row" key={string(variant.code)}>
                  <input
                    type="checkbox"
                    checked={(step.variant_codes as string[]).includes(
                      string(variant.code),
                    )}
                    onChange={(event) => {
                      const codes = step.variant_codes as string[];
                      const key = string(variant.code);
                      setSteps(
                        steps.map((item, i) =>
                          i === index
                            ? {
                                ...item,
                                variant_codes: event.target.checked
                                  ? [...codes, key]
                                  : codes.filter((code) => code !== key),
                              }
                            : item,
                        ),
                      );
                    }}
                  />
                  {string(variant.name)}
                </label>
              ))}
            </fieldset>
          );
        })}
        <Button
          onClick={() =>
            setAction({
              title: "Guardar secuencia del paquete",
              run: () => mutate(scope, path, "PATCH", { items: steps }),
              result: close,
            })
          }
        >
          Guardar secuencia
        </Button>
      </Dialog>
      {action && <ActionDialog action={action} close={() => setAction(null)} />}
    </>
  );
}
