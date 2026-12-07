import type { Field } from "@/features/commercial/ui";

export type OptionGroup =
  | "branches"
  | "categories"
  | "services"
  | "employees"
  | "addons"
  | "resources"
  | "materials"
  | "media"
  | "folders"
  | "members"
  | "jobs"
  | "employeeTypes"
  | "specialties"
  | "origins"
  | "tags"
  | "resourceTypes"
  | "absenceTypes";
export type OperationalField = Field & { from?: OptionGroup };
export type Definition = {
  path: string;
  permission: string;
  fields: OperationalField[];
  singular: string;
};

export const pick = (
  key: string,
  label: string,
  from: OptionGroup,
  required = false,
  multiple = false,
): OperationalField => ({
  key,
  label,
  from,
  required,
  multiple,
  nullable: !required && !multiple,
});
export const text = (
  key: string,
  label: string,
  required = false,
  type?: string,
): OperationalField => ({ key, label, required, type });
export const number = (
  key: string,
  label: string,
  initial: number,
  type = "number",
): OperationalField => ({ key, label, initial, required: true, type });
export const checkbox = (key: string, label: string): OperationalField => ({
  key,
  label,
  type: "checkbox",
});
export const options = (
  key: string,
  label: string,
  entries: Record<string, string>,
  initial?: string,
): OperationalField => ({
  key,
  label,
  initial,
  options: Object.entries(entries).map(([value, label]) => ({ value, label })),
});

const name = text("name", "Nombre", true);
const code = text("code", "Código interno", true);
const description = text("description", "Descripción", false, "textarea");
const state = options(
  "state",
  "Estado",
  { ACTIVE: "Activo", INACTIVE: "Inactivo", ARCHIVED: "Archivado" },
  "ACTIVE",
);
const price = number("price_minor", "Precio", 0, "money");
const duration = number("duration", "Duración en minutos", 30);
const priceType = options(
  "price_type",
  "Tipo de precio",
  { FIXED: "Fijo", FROM: "Desde", VARIABLE: "Variable", QUOTE: "Cotización" },
  "FIXED",
);

const employeeFields = [
  name,
  code,
  text("given_name", "Nombres"),
  text("family_name", "Apellidos"),
  text("email", "Correo", false, "email"),
  text("phone", "Teléfono", false, "tel"),
  text("position", "Cargo"),
  text("employee_type", "Tipo de empleado"),
  pick("job_id", "Cargo de catálogo", "jobs"),
  pick("employee_type_id", "Tipo de catálogo", "employeeTypes"),
  {
    ...text("hired_on", "Fecha de contratación", false, "date"),
    nullable: true,
  },
  pick("branches", "Sucursales", "branches", true, true),
  pick("primary_branch", "Sucursal principal", "branches"),
  pick("membership_id", "Cuenta existente", "members"),
  state,
];
const specialistFields = [
  ...employeeFields,
  text("professional_name", "Nombre profesional"),
  text("biography", "Biografía", false, "textarea"),
  text("experience", "Experiencia", false, "textarea"),
  text("certifications", "Certificaciones"),
  pick("specialty_ids", "Especialidades", "specialties", false, true),
  { key: "color", label: "Color", type: "color", initial: "#B784F5" },
  pick("image_ids", "Fotografías y portafolio", "media", false, true),
  checkbox("public", "Visible en el portal público"),
  checkbox("accepts_public", "Admite reservaciones futuras"),
];

export const modules: Record<string, Definition> = {
  categorias: {
    path: "service-categories",
    permission: "services.categories.manage",
    singular: "categoría",
    fields: [
      name,
      description,
      text("icon", "Icono"),
      { key: "color", label: "Color", type: "color", initial: "#B784F5" },
      number("order", "Orden", 0),
      pick("image_id", "Imagen", "media"),
      state,
    ],
  },
  servicios: {
    path: "services",
    permission: "services.create",
    singular: "servicio",
    fields: [
      name,
      code,
      pick("category_id", "Categoría", "categories", true),
      text("summary", "Descripción corta"),
      description,
      price,
      priceType,
      duration,
      number("preparation", "Preparación en minutos", 0),
      number("cleanup", "Limpieza en minutos", 0),
      number("order", "Orden", 0),
      checkbox("public", "Publicar en el catálogo"),
      state,
      options(
        "deposit_type",
        "Modalidad de anticipo",
        { NONE: "Sin anticipo", FIXED: "Monto fijo", PERCENT: "Porcentaje" },
        "NONE",
      ),
      number("deposit", "Anticipo en centavos o en puntos básicos", 0),
      text("instructions", "Indicaciones previas", false, "textarea"),
      text("aftercare", "Recomendaciones posteriores", false, "textarea"),
      pick("image_ids", "Imágenes", "media", false, true),
    ],
  },
  complementos: {
    path: "service-addons",
    permission: "services.addons.manage",
    singular: "complemento",
    fields: [
      name,
      description,
      price,
      number("duration", "Minutos adicionales", 0),
      number("max_quantity", "Cantidad máxima", 1),
      state,
    ],
  },
  paquetes: {
    path: "service-packages",
    permission: "services.packages.manage",
    singular: "paquete",
    fields: [
      name,
      description,
      price,
      duration,
      pick("service_ids", "Servicios incluidos", "services", true, true),
      checkbox("public", "Publicar en el portal"),
      pick("branches", "Sucursales", "branches", false, true),
      pick("image_id", "Imagen", "media"),
      state,
    ],
  },
  empleados: {
    path: "employees",
    permission: "employees.manage",
    singular: "empleado",
    fields: [
      ...employeeFields,
      text("notes", "Observaciones", false, "textarea"),
    ],
  },
  especialistas: {
    path: "specialists",
    permission: "specialists.manage",
    singular: "especialista",
    fields: specialistFields,
  },
  clientes: {
    path: "customers",
    permission: "customers.create",
    singular: "cliente",
    fields: [
      name,
      code,
      text("family_name", "Apellidos"),
      text("preferred_name", "Nombre preferido"),
      text("phone", "Teléfono", false, "tel"),
      text("alternate_phone", "Teléfono alternativo", false, "tel"),
      { ...text("email", "Correo", false, "email"), nullable: true },
      {
        ...text("birth_date", "Fecha de nacimiento", false, "date"),
        nullable: true,
      },
      text("address", "Dirección"),
      text("department", "Departamento"),
      text("municipality", "Municipio"),
      pick("branch_id", "Sucursal habitual", "branches"),
      pick("specialist_id", "Especialista preferido", "employees"),
      text("channel", "Canal de contacto"),
      text("origin", "Origen"),
      text("preferences", "Preferencias", false, "textarea"),
      text("tags_text", "Etiquetas separadas por comas"),
      pick("origin_id", "Origen de catálogo", "origins"),
      pick("tag_ids", "Etiquetas de catálogo", "tags", false, true),
      state,
    ],
  },
  recursos: {
    path: "resources",
    permission: "resources.manage",
    singular: "recurso",
    fields: [
      name,
      code,
      pick("branch_id", "Sucursal", "branches", true),
      text("resource_type", "Tipo de recurso"),
      pick("resource_type_id", "Tipo de recurso de catálogo", "resourceTypes"),
      pick("service_ids", "Servicios compatibles", "services", false, true),
      number("capacity", "Capacidad", 1),
      description,
      text("notes", "Observaciones", false, "textarea"),
      pick("image_id", "Fotografía", "media"),
      options(
        "operational_status",
        "Disponibilidad",
        {
          AVAILABLE: "Disponible",
          OUT_OF_SERVICE: "Fuera de servicio",
          MAINTENANCE: "En mantenimiento",
        },
        "AVAILABLE",
      ),
      state,
    ],
  },
  materiales: {
    path: "materials",
    permission: "services.materials.manage",
    singular: "material",
    fields: [
      name,
      code,
      description,
      text("unit", "Unidad", true),
      number("cost_minor", "Costo unitario", 0, "money"),
      state,
    ],
  },
  comisiones: {
    path: "commission-rules",
    permission: "commissions.rules.manage",
    singular: "regla de comisión",
    fields: [
      name,
      pick("service_id", "Servicio", "services"),
      pick("employee_id", "Especialista", "employees"),
      options(
        "kind",
        "Tipo",
        {
          NONE: "Sin comisión",
          FIXED: "Monto fijo",
          GROSS: "Porcentaje bruto",
          NET: "Porcentaje neto",
        },
        "NONE",
      ),
      number(
        "amount",
        "Centavos para monto fijo o puntos básicos para porcentaje",
        0,
      ),
      { ...text("valid_from", "Vigente desde", false, "date"), nullable: true },
      {
        ...text("valid_until", "Vigente hasta", false, "date"),
        nullable: true,
      },
      state,
    ],
  },
  carpetas: {
    path: "media/folders",
    permission: "media.manage",
    singular: "carpeta",
    fields: [name, description, state],
  },
  galeria: {
    path: "galleries",
    permission: "gallery.manage",
    singular: "álbum",
    fields: [name, checkbox("published", "Publicar álbum"), state],
  },
};

export const variantFields = [
  name,
  code,
  description,
  { ...text("price_minor", "Precio propio", false, "money"), nullable: true },
  { ...text("duration", "Duración propia", false, "number"), nullable: true },
  state,
];
export const blockFields = [
  text("start", "Inicio", true, "datetime-local"),
  text("end", "Fin", true, "datetime-local"),
  text("kind", "Tipo", true),
  text("reason", "Motivo", false, "textarea"),
  checkbox("all_day", "Día completo"),
];
export const shiftFields = [
  options(
    "weekday",
    "Día",
    Object.fromEntries(
      [
        "Lunes",
        "Martes",
        "Miércoles",
        "Jueves",
        "Viernes",
        "Sábado",
        "Domingo",
      ].map((day, i) => [String(i), day]),
    ),
    "0",
  ),
  text("start", "Entrada", true, "time"),
  text("end", "Salida", true, "time"),
  text("valid_from", "Vigente desde", false, "date"),
  text("valid_until", "Vigente hasta", false, "date"),
  text("pause_start", "Inicio de descanso", false, "time"),
  text("pause_end", "Fin de descanso", false, "time"),
];
