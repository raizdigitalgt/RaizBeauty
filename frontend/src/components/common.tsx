import { Flower2, Inbox, LoaderCircle } from "lucide-react";
import Image from "next/image";
import type { ReactNode } from "react";
import { statuses } from "@/lib/utils";

export function Brand({
  compact = false,
  name,
  company,
  logo,
}: {
  compact?: boolean;
  name?: string;
  company?: string;
  logo?: string | null;
}) {
  return (
    <div className="brand">
      <span className="brand-mark">
        {logo ? (
          <Image
            src={logo}
            alt={compact ? name || "Raíz Beauty" : ""}
            width={36}
            height={36}
            unoptimized
            referrerPolicy="no-referrer"
            className="branding-image"
          />
        ) : (
          <Flower2 size={22} strokeWidth={1.7} />
        )}
      </span>
      {!compact && (
        <span>
          {name && name !== "Raíz Beauty" ? (
            name
          ) : (
            <>
              Raíz <b>Beauty</b>
            </>
          )}
          <small>{company || "BY RAÍZ DIGITAL"}</small>
        </span>
      )}
    </div>
  );
}

export function Empty({
  title,
  detail,
  icon,
}: {
  title: string;
  detail?: string;
  icon?: ReactNode;
}) {
  return (
    <div className="empty">
      <span className="empty-icon">{icon ?? <Inbox size={20} />}</span>
      <strong>{title}</strong>
      {detail && <p>{detail}</p>}
    </div>
  );
}

export function Skeleton() {
  return (
    <div className="skeleton-grid" role="status" aria-label="Cargando">
      <div className="skeleton" />
      <div className="skeleton" />
      <div className="skeleton" />
    </div>
  );
}

export function Spinner() {
  return <LoaderCircle aria-hidden="true" size={17} className="animate-spin" />;
}

export function Status({ value }: { value: string }) {
  return (
    <span className={"status status-" + value.toLowerCase()}>
      <i />
      {statuses[value] ?? value}
    </span>
  );
}
