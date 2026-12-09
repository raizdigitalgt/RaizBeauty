"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PackageCheck } from "lucide-react";
import { amount } from "@/features/appointments/shared";
import { message, workspaceApi } from "@/lib/api";
import { InventoryDialog, type Action, type Field, type Option } from "./forms";

type Availability = {
  active: boolean;
  warehouses: (Option & { kind: string })[];
  lines: Record<
    string,
    {
      tracked: boolean;
      status: string | null;
      reserved: boolean;
      actual_minor: number | null;
      estimated_minor: number;
    }
  >;
};
type Line = {
  id: string;
  name: string;
  product_id?: string;
  step_id?: string;
  service_id?: string;
};

export function SaleInventory({
  scope,
  sale,
  lines,
  status,
  currency,
  changed,
}: {
  scope: string;
  sale: string;
  lines: Line[];
  status: string;
  currency: string;
  changed: () => void;
}) {
  const queryClient = useQueryClient();
  const [action, setAction] = useState<Action>();
  const key = ["inventory", scope, "sale", sale];
  const inventory = useQuery({
    queryKey: key,
    queryFn: () =>
      workspaceApi<Availability>(
        scope,
        "/tenant/inventory/sales/" + sale + "/status",
      ),
  });
  if (inventory.isError)
    return (
      <p role="alert" className="notice">
        {message(inventory.error)}
      </p>
    );
  if (!inventory.data?.active) return null;
  const warehouses = inventory.data.warehouses;
  const canDeliver = ![
    "VOIDED",
    "ON_HOLD",
    "REFUNDED",
    "PARTIALLY_REFUNDED",
  ].includes(status);
  const house: Field = {
    name: "warehouse_id",
    label: "Almacén",
    options: warehouses.filter((wh) => wh.kind !== "QUARANTINE"),
  };
  const note: Field = {
    name: "note",
    label: "Motivo o referencia de verificación",
  };
  return (
    <section
      className="notice booking-form"
      aria-label="Inventario de la venta"
    >
      <h3>
        <PackageCheck size={18} aria-hidden /> Entregas y consumos
      </h3>
      {lines
        .filter((line) => inventory.data?.lines[line.id]?.tracked)
        .map((line) => {
          const detail = inventory.data!.lines[line.id];
          const path = "sales/" + sale + "/lines/" + line.id + "/";
          return (
            <article key={line.id} className="booking-form">
              <strong>{line.name}</strong>
              <p>
                Estimado {amount(detail.estimated_minor, currency)}
                {detail.actual_minor !== null &&
                  " · Real " + amount(detail.actual_minor, currency)}
                {detail.status === "PENDING" && " · Consumo pendiente"}
                {detail.reserved && " · Reservado"}
              </p>
              <div className="pos-actions">
                {canDeliver && !detail.status && !line.step_id && (
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      setAction({
                        title: line.product_id
                          ? "Registrar entrega"
                          : "Registrar realización",
                        path: path + (line.product_id ? "deliver" : "perform"),
                        fields: [house, note],
                      })
                    }
                  >
                    {line.product_id
                      ? "Entregar producto"
                      : "Confirmar servicio realizado"}
                  </button>
                )}
                {canDeliver &&
                  line.product_id &&
                  !detail.status &&
                  !detail.reserved && (
                    <button
                      type="button"
                      className="button"
                      onClick={() =>
                        setAction({
                          title: "Reservar producto",
                          path: path + "reserve",
                          fields: [
                            house,
                            note,
                            {
                              name: "minutes",
                              label: "Vigencia en minutos",
                              type: "number",
                              min: 1,
                              value: 30,
                            },
                          ],
                        })
                      }
                    >
                      Reservar producto
                    </button>
                  )}
                {detail.reserved && (
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      setAction({
                        title: "Liberar reserva",
                        path: path + "release",
                        fields: [note],
                      })
                    }
                  >
                    Liberar reserva
                  </button>
                )}
                {line.product_id && detail.status === "RECORDED" && (
                  <button
                    type="button"
                    className="button"
                    onClick={() =>
                      setAction({
                        title: "Registrar devolución física",
                        path: path + "returns",
                        fields: [
                          { ...house, options: warehouses },
                          {
                            name: "quantity_milli",
                            label: "Unidades devueltas",
                            type: "quantity",
                            min: 1,
                            step: 1,
                          },
                          {
                            name: "condition",
                            label: "Condición",
                            options: [
                              { id: "SELLABLE", name: "Vendible" },
                              { id: "DAMAGED", name: "Dañado para cuarentena" },
                              { id: "DISCARDED", name: "No recuperable" },
                            ],
                          },
                          note,
                        ],
                      })
                    }
                  >
                    Devolución física
                  </button>
                )}
              </div>
            </article>
          );
        })}
      {action && (
        <InventoryDialog
          scope={scope}
          action={action}
          close={() => setAction(undefined)}
          saved={() => {
            void queryClient.invalidateQueries({
              queryKey: ["inventory", scope],
            });
            changed();
          }}
        />
      )}
    </section>
  );
}
