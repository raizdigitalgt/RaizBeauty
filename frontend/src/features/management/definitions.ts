import { kinds } from "@/lib/utils";

export type Row = {
  id: string;
  name?: string;
  email?: string;
  status?: string;
  active?: boolean;
  verified?: boolean;
  action?: string;
  result?: string;
  created_at?: string;
  is_primary?: boolean;
  is_demo?: boolean;
  built_in?: boolean;
  all_branches?: boolean;
  user_id?: string;
  roles?: { id: string; code: string; name: string }[];
  branch_ids?: string[];
  permissions?: string[];
  title?: string;
  body?: string;
  [key: string]: unknown;
};

export type Field = {
  key: string;
  label: string;
  type?: string;
  required?: boolean;
  initial?: string | boolean;
  options?: { value: string; label: string }[];
  pattern?: string;
  maxLength?: number;
  nullable?: boolean;
};

export const name: Field = {
  key: "name",
  label: "Nombre",
  required: true,
  maxLength: 120,
};
const email: Field = {
  key: "email",
  label: "Correo electrónico",
  type: "email",
  required: true,
};
const timezone: Field = {
  key: "timezone",
  label: "Zona horaria (IANA)",
  initial: "America/Guatemala",
};
const contact: Field[] = [
  email,
  {
    key: "phone",
    label: "Teléfono",
    type: "tel",
    required: true,
    maxLength: 32,
  },
  { key: "address", label: "Dirección", required: true, maxLength: 240 },
  { key: "department", label: "Departamento", required: true, maxLength: 100 },
  { key: "municipality", label: "Municipio", required: true, maxLength: 100 },
  timezone,
];
export const profile: Field[] = [
  { ...name, label: "Nombre comercial" },
  { key: "legal_name", label: "Razón social", required: true, maxLength: 160 },
  { key: "nit", label: "NIT", nullable: true, maxLength: 32 },
  ...contact,
  { key: "country", label: "País (ISO)", pattern: "[A-Z]{2}", initial: "GT" },
  {
    key: "currency",
    label: "Moneda (ISO)",
    pattern: "[A-Z]{3}",
    initial: "GTQ",
  },
  { key: "language", label: "Idioma", initial: "es" },
  {
    key: "logo_url",
    label: "URL HTTPS del logotipo",
    type: "url",
    nullable: true,
    maxLength: 500,
  },
];
const kind: Field = {
  key: "business_type",
  label: "Tipo de negocio",
  required: true,
  options: Object.entries(kinds).map(([value, label]) => ({ value, label })),
};
export const platformProfile = [...profile, kind];
export const newTenant: Field[] = [
  ...platformProfile,
  {
    key: "slug",
    label: "Identificador público",
    required: true,
    pattern: "[a-z0-9]+(-[a-z0-9]+)*",
    maxLength: 80,
  },
  {
    key: "branch_name",
    label: "Nombre de sucursal principal",
    required: true,
    maxLength: 120,
  },
  {
    key: "owner_name",
    label: "Nombre del propietario",
    required: true,
    maxLength: 120,
  },
  {
    key: "owner_email",
    label: "Correo del propietario",
    type: "email",
    required: true,
  },
  {
    key: "activate",
    label: "Activar negocio al registrar",
    type: "checkbox",
    initial: true,
  },
];
export const branch: Field[] = [
  name,
  {
    key: "code",
    label: "Código interno",
    required: true,
    pattern: "[A-Z0-9_\\-]{2,24}",
  },
  ...contact,
];
export const branding: Field[] = [
  {
    key: "primary_color",
    label: "Color principal",
    type: "color",
    initial: "#b784f5",
  },
  {
    key: "secondary_color",
    label: "Color secundario",
    type: "color",
    initial: "#d4b5ff",
  },
  {
    key: "commercial_email",
    label: "Avisos comerciales por correo",
    type: "checkbox",
    initial: true,
  },
];
export const newMember = [name, email];
export const newRole: Field[] = [
  name,
  {
    key: "code",
    label: "Código del rol",
    pattern: "[A-Z][A-Z0-9_]{2,49}",
    required: true,
  },
];
