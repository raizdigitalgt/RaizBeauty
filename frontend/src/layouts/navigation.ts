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
      {
        id: "planes",
        label: "Planes",
        icon: Tags,
        permission: "platform.plans.view",
      },
      {
        id: "suscripciones",
        label: "Suscripciones",
        icon: BookOpen,
        permission: "platform.subscriptions.view",
      },
      {
        id: "cobros",
        label: "Documentos de cobro",
        icon: Receipt,
        permission: "platform.billing.view",
      },
      {
        id: "pagos",
        label: "Pagos",
        icon: CreditCard,
        permission: "platform.payments.view",
      },
      {
        id: "solicitudes",
        label: "Solicitudes comerciales",
        icon: ClipboardList,
        permission: "platform.subscriptions.view",
      },
    ],
  },
  {
    title: "Comunicaciones",
    items: [
      {
        id: "notificaciones",
        label: "Notificaciones",
        icon: Bell,
        permission: "platform.notifications.view",
      },
      {
        id: "plantillas",
        label: "Plantillas de correo",
        icon: FileText,
        permission: "platform.email_templates.manage",
      },
      {
        id: "envios",
        label: "Historial de envíos",
        icon: Archive,
        permission: "platform.email_templates.manage",
      },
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
      {
        id: "sesiones",
        label: "Sesiones",
        icon: ShieldCheck,
        permission: "platform.sessions.revoke",
      },
    ],
  },
  {
    title: "Soporte",
    items: [
      {
        id: "soporte",
        label: "Tickets",
        icon: Headphones,
        permission: "platform.support.view",
      },
      {
        id: "reportes",
        label: "Reportes",
        icon: BarChart3,
        permission: "platform.reports.view",
      },
    ],
  },
  {
    title: "Sistema",
    items: [
      {
        id: "respaldos",
        label: "Respaldos",
        icon: DatabaseBackup,
        permission: "platform.backups.view",
      },
      {
        id: "configuracion",
        label: "Configuración",
        icon: Settings2,
        permission: "platform.settings.manage",
      },
      {
        id: "estado",
        label: "Estado del sistema",
        icon: ClipboardList,
        permission: "platform.settings.manage",
      },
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
      {
        id: "agenda",
        label: "Agenda",
        icon: CalendarDays,
        permission: "tenant.calendar.view",
      },
      {
        id: "citas",
        label: "Citas",
        icon: CalendarRange,
        permission: "tenant.calendar.view_all",
      },
      {
        id: "lista-espera",
        label: "Lista de espera",
        icon: CalendarRange,
        permission: "tenant.waitlist.view",
      },
      {
        id: "reportes-citas",
        label: "Reportes de citas",
        icon: CalendarDays,
        permission: "tenant.appointment_reports.view",
      },
      {
        id: "clientes",
        label: "Clientes",
        icon: Users,
        permission: "tenant.customers.view",
      },
      {
        id: "servicios",
        label: "Servicios",
        icon: Flower2,
        permission: "tenant.services.view",
      },
      {
        id: "categorias",
        label: "Categorías",
        icon: Tags,
        permission: "tenant.services.view",
      },
      {
        id: "complementos",
        label: "Complementos",
        icon: Tags,
        permission: "tenant.services.view",
      },
      {
        id: "paquetes",
        label: "Paquetes",
        icon: PackageOpen,
        permission: "tenant.services.view",
      },
      {
        id: "pos",
        label: "Punto de venta",
        icon: ShoppingBag,
        permission: "tenant.pos.view",
      },
      {
        id: "cuentas-pendientes",
        label: "Cuentas pendientes",
        icon: Receipt,
        permission: "tenant.sales.view",
      },
      {
        id: "ventas",
        label: "Historial de ventas",
        icon: Receipt,
        permission: "tenant.sales.view",
      },
    ],
  },
  {
    title: "Equipo",
    items: [
      {
        id: "mi-agenda",
        label: "Mi agenda",
        icon: CalendarDays,
        permission: "tenant.calendar.view_own",
      },
      {
        id: "empleados",
        label: "Empleados",
        icon: Users,
        permission: "tenant.employees.view",
      },
      {
        id: "especialistas",
        label: "Especialistas",
        icon: Scissors,
        permission: "tenant.specialists.view",
      },
      {
        id: "horarios",
        label: "Horarios laborales",
        icon: CalendarRange,
        permission: "tenant.schedules.view",
      },
      {
        id: "plantillas-horarios",
        label: "Plantillas laborales",
        icon: CalendarRange,
        permission: "tenant.schedules.view",
      },
      {
        id: "ausencias",
        label: "Ausencias",
        icon: CalendarDays,
        permission: "tenant.absences.manage",
      },
      {
        id: "comisiones",
        label: "Reglas de comisión",
        icon: Receipt,
        permission: "tenant.commissions.rules.manage",
      },
    ],
  },
  {
    title: "Administración",
    items: [
      {
        id: "inventario",
        label: "Inventario",
        icon: Boxes,
        permission: "tenant.inventory.view",
      },
      {
        id: "compras",
        label: "Compras",
        icon: PackageOpen,
        permission: "tenant.inventory.purchases",
      },
      {
        id: "proveedores",
        label: "Proveedores",
        icon: Store,
        permission: "tenant.inventory.suppliers",
      },
      {
        id: "cuentas-por-pagar",
        label: "Cuentas por pagar",
        icon: Wallet,
        permission: "tenant.inventory.pay",
      },
      {
        id: "caja",
        label: "Caja",
        icon: Wallet,
        permission: "tenant.cash_register.view",
      },
      {
        id: "finanzas",
        label: "Finanzas",
        icon: HandCoins,
        permission: "tenant.financial_reports.view",
      },
      {
        id: "autorizaciones",
        label: "Autorizaciones",
        icon: CreditCard,
        permission: "tenant.pos.view",
      },
      {
        id: "productos",
        label: "Productos comerciales",
        icon: ShoppingBag,
        permission: "tenant.pos.products.manage",
      },
      {
        id: "cuentas-por-cobrar",
        label: "Cuentas por cobrar",
        icon: Wallet,
        permission: "tenant.receivables.view",
      },
      {
        id: "comisiones-pos",
        label: "Liquidaciones",
        icon: Receipt,
        permission: "tenant.commissions.view_all",
      },
      {
        id: "mis-comisiones",
        label: "Mis comisiones",
        icon: Receipt,
        permission: "tenant.commissions.view_own",
      },
      {
        id: "propinas",
        label: "Propinas",
        icon: HandCoins,
        permission: "tenant.tips.settle",
      },
      {
        id: "configuracion-pos",
        label: "Configuración financiera",
        icon: Wallet,
        permission: "tenant.pos.settings.manage",
      },
      {
        id: "materiales",
        label: "Materiales de servicio",
        icon: Boxes,
        permission: "tenant.services.materials.manage",
      },
      { id: "facturacion", label: "Facturación", icon: FileText },
    ],
  },
  {
    title: "Crecimiento",
    items: [
      { id: "promociones", label: "Promociones", icon: Tags },
      { id: "fidelizacion", label: "Fidelización", icon: HeartHandshake },
      { id: "marketing", label: "Marketing", icon: Megaphone },
      {
        id: "galeria",
        label: "Galería",
        icon: GalleryHorizontal,
        permission: "tenant.gallery.manage",
      },
      {
        id: "multimedia",
        label: "Multimedia",
        icon: GalleryHorizontal,
        permission: "tenant.media.view",
      },
      {
        id: "carpetas",
        label: "Carpetas",
        icon: Boxes,
        permission: "tenant.media.view",
      },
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
        id: "recursos",
        label: "Recursos y estaciones",
        icon: Boxes,
        permission: "tenant.resources.view",
      },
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
        id: "operativa",
        label: "Configuración operativa",
        icon: ClipboardList,
        permission: "tenant.booking_settings.manage",
      },
      {
        id: "catalogos-operativos",
        label: "Catálogos operativos",
        icon: Tags,
        permission: "tenant.operational_catalogs.view",
      },
      {
        id: "personalizacion",
        label: "Personalización",
        icon: Sparkles,
        permission: "tenant.settings.view",
      },
      {
        id: "suscripcion",
        label: "Suscripción",
        icon: Archive,
        permission: "tenant.subscription.view",
      },
      {
        id: "soporte",
        label: "Soporte",
        icon: Headphones,
        permission: "tenant.support.view",
      },
      {
        id: "notificaciones",
        label: "Notificaciones",
        icon: Bell,
        permission: "tenant.notifications.view",
      },
    ],
  },
];
