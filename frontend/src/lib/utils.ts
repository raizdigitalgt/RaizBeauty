import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatDate(
  value: string | Date,
  timezone = "America/Guatemala",
) {
  return new Intl.DateTimeFormat("es-GT", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: timezone,
  }).format(new Date(value));
}

export const kinds: Record<string, string> = {
  BEAUTY_SALON: "Salón de belleza",
  NAIL_STUDIO: "Estudio de uñas",
  HAIR_SALON: "Peluquería",
  BARBERSHOP: "Barbería",
  SPA: "Spa",
  MAKEUP: "Centro de maquillaje",
  LASH_BROW: "Pestañas y cejas",
  ESTHETICS: "Centro de estética",
  MIXED: "Negocio mixto",
  OTHER: "Otro",
};

export const statuses: Record<string, string> = {
  ACTIVE: "Activo",
  PENDING: "Pendiente",
  SUSPENDED: "Suspendido",
  INACTIVE: "Inactivo",
  ARCHIVED: "Archivado",
};
