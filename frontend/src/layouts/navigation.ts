import {
  Archive,
  BarChart3,
  Bell,
  BookOpen,
  Boxes,
  Building2,
  CalendarDays,
  CalendarRange,
  ClipboardList,
  CreditCard,
  DatabaseBackup,
  FileText,
  Flower2,
  GalleryHorizontal,
  HandCoins,
  Headphones,
  HeartHandshake,
  LayoutDashboard,
  Megaphone,
  PackageOpen,
  Receipt,
  Scissors,
  Settings2,
  ShieldCheck,
  ShoppingBag,
  Sparkles,
  Store,
  Tags,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";

export type Item = {
  id: string;
  label: string;
  icon: LucideIcon;
  permission?: string;
};
type Group = { title: string; items: Item[] };

export const platformNav: Group[] = [
  {
    title: "Plataforma",
    items: [
      {
        id: "",
        label: "Dashboard",
        icon: LayoutDashboard,
        permission: "platform.dashboard.view",
      },
      {
        id: "negocios",
        label: "Negocios",
        icon: Building2,
        permission: "platform.tenants.view",
      },
      {
        id: "sucursales",
        label: "Sucursales",
        icon: Store,
        permission: "platform.tenants.view",
      },
    ],
  },
  {
    title: "Comercial",
    items: [
      { id: "planes", label: "Planes", icon: Tags },
      { id: "suscripciones", label: "Suscripciones", icon: BookOpen },
      { id: "pagos", label: "Pagos", icon: CreditCard },
    ],
  },
  {
    title: "Administración",
    items: [
      {
        id: "usuarios",
        label: "Usuarios",
        icon: Users,
        permission: "platform.users.manage",
      },
      {
        id: "roles",
        label: "Roles y permisos",
        icon: ShieldCheck,
        permission: "platform.roles.view",
      },
      {
        id: "auditoria",
        label: "Auditoría",
        icon: ClipboardList,
        permission: "platform.audit.view",
      },
      { id: "notificaciones", label: "Notificaciones", icon: Bell },
    ],
  },
  {
    title: "Sistema",
    items: [
      { id: "soporte", label: "Soporte técnico", icon: Headphones },
      { id: "respaldos", label: "Respaldos", icon: DatabaseBackup },
      { id: "configuracion", label: "Configuración", icon: Settings2 },
    ],
  },
];

export const tenantNav: Group[] = [
  {
    title: "General",
    items: [
      {
        id: "",
        label: "Dashboard",
        icon: LayoutDashboard,
        permission: "tenant.dashboard.view",
      },
    ],
  },
  {
    title: "Operaciones",
    items: [
      { id: "agenda", label: "Agenda", icon: CalendarDays },
      { id: "citas", label: "Citas", icon: CalendarRange },
      { id: "clientes", label: "Clientes", icon: Users },
      { id: "servicios", label: "Servicios", icon: Flower2 },
      { id: "especialistas", label: "Especialistas", icon: Scissors },
      { id: "pos", label: "Punto de venta", icon: ShoppingBag },
    ],
  },
  {
    title: "Administración",
    items: [
      { id: "inventario", label: "Inventario", icon: Boxes },
      { id: "compras", label: "Compras", icon: PackageOpen },
      { id: "proveedores", label: "Proveedores", icon: Store },
      { id: "caja", label: "Caja", icon: Wallet },
      { id: "finanzas", label: "Finanzas", icon: HandCoins },
      { id: "comisiones", label: "Comisiones", icon: Receipt },
      { id: "facturacion", label: "Facturación", icon: FileText },
    ],
  },
  {
    title: "Crecimiento",
    items: [
      { id: "promociones", label: "Promociones", icon: Tags },
      { id: "fidelizacion", label: "Fidelización", icon: HeartHandshake },
      { id: "marketing", label: "Marketing", icon: Megaphone },
      { id: "galeria", label: "Galería", icon: GalleryHorizontal },
    ],
  },
  {
    title: "Gestión",
    items: [
      {
        id: "sucursales",
        label: "Sucursales",
        icon: Store,
        permission: "tenant.branches.view",
      },
      {
        id: "usuarios",
        label: "Usuarios",
        icon: Users,
        permission: "tenant.users.view",
      },
      {
        id: "roles",
        label: "Roles y permisos",
        icon: ShieldCheck,
        permission: "tenant.roles.view",
      },
      { id: "reportes", label: "Reportes", icon: BarChart3 },
      {
        id: "auditoria",
        label: "Auditoría",
        icon: ClipboardList,
        permission: "tenant.audit.view",
      },
    ],
  },
  {
    title: "Configuración",
    items: [
      {
        id: "perfil",
        label: "Perfil del negocio",
        icon: Building2,
        permission: "tenant.settings.view",
      },
      {
        id: "personalizacion",
        label: "Personalización",
        icon: Sparkles,
        permission: "tenant.settings.view",
      },
      { id: "suscripcion", label: "Suscripción", icon: Archive },
      { id: "soporte", label: "Soporte", icon: Headphones },
    ],
  },
];
