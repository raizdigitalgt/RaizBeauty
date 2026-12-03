"use client";

import { useResource } from "./ui";
import { Skeleton } from "@/components/common";
import { message } from "@/lib/api";

export type Storage = {
  used_bytes: number;
  limit_bytes: number | null;
  available_bytes: number | null;
  percent: number | null;
  categories: Record<string, number>;
};

const names: Record<string, string> = {
  logos: "Logotipos",
  images: "Imágenes",
  payments: "Comprobantes",
  support: "Adjuntos de soporte",
  documents: "Documentos",
};

function bytes(value: number | null) {
  if (value === null) return "Ilimitado";
  if (value === 0) return "0 B";
  const scale =
    value >= 1024 ** 3 ? 3 : value >= 1024 ** 2 ? 2 : value >= 1024 ? 1 : 0;
  return (
    new Intl.NumberFormat("es-GT", { maximumFractionDigits: 2 }).format(
      value / 1024 ** scale,
    ) +
    " " +
    ["B", "KB", "MB", "GB"][scale]
  );
}

export function StorageIndicator({ storage }: { storage: Storage }) {
  const percent = storage.percent;
  return (
    <section
      className="panel padded commercial-stack"
      aria-label="Almacenamiento"
    >
      <h2>Almacenamiento</h2>
      <p>
        Usado {bytes(storage.used_bytes)} · Contratado{" "}
        {bytes(storage.limit_bytes)} · Disponible{" "}
        {bytes(storage.available_bytes)}
      </p>
      {percent !== null && (
        <>
          <progress
            className="storage-progress"
            aria-label="Consumo de almacenamiento"
            max={100}
            value={Math.min(100, percent)}
          />
          <p>{percent} % utilizado</p>
        </>
      )}
      {percent !== null && percent >= 80 && (
        <p className="alert" role="status">
          {percent >= 100
            ? "El almacenamiento alcanzó el límite. Los archivos guardados siguen disponibles."
            : percent >= 95
              ? "Has utilizado al menos el 95 % del espacio contratado."
              : "Has utilizado al menos el 80 % del espacio contratado."}
        </p>
      )}
      <dl className="details-grid">
        {Object.entries(names).map(([key, label]) => (
          <div key={key}>
            <dt>{label}</dt>
            <dd>{bytes(storage.categories[key] ?? 0)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function BusinessStorage({ id }: { id: string }) {
  const result = useResource<Storage>(
    "platform",
    `/platform/tenants/${id}/storage`,
  );
  if (result.isPending) return <Skeleton />;
  if (result.isError)
    return (
      <p role="alert" className="alert">
        {message(result.error)}
      </p>
    );
  return <StorageIndicator storage={result.data} />;
}
