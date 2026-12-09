# Roles y permisos

`tenant.sales.approvals.review` habilita la decisión de solicitudes con un usuario distinto y se combina con el permiso de la operación. Se comprueban tenant, sucursal, versión y alcance del plan. [Autorizaciones financieras](AUTORIZACIONES_FINANCIERAS.md)

POS, ventas, caja, comprobantes, finanzas, crédito, comisiones y propinas tienen permisos separados. El especialista consulta sus propias comisiones. Los cajeros cobran y operan cajas autorizadas. El acceso a comprobantes privados de pago requiere autorización de revisión.

Los reportes multisucursal exigen `tenant.appointment_reports.consolidated` y el entitlement `consolidated_reports`. El historial y el reenvío de comunicaciones tienen permisos independientes. El socket distingue agenda general y propia y vuelve a comprobar la sesión en cada ciclo.

Los permisos `tenant.calendar.*`, `tenant.appointments.*` y `tenant.waitlist.*` se vinculan al entitlement `appointments`. Los administradores y propietarios mantienen sus permisos de gestión. Recepción y gerencia de sucursal reciben permisos de operación dentro de sus sucursales, con revisión de anticipos reservada a roles autorizados. Especialistas consultan sus citas y actualizan sus pasos cuando su perfil laboral está vinculado a la membresía.

| Ámbito | Rol | Permisos de la Fase 1 |
| --- | --- | --- |
| Plataforma | SUPER_ADMIN | Dashboard, alta y gestión de negocios, usuarios globales, catálogo de roles y auditoría. TOTP obligatorio en producción. |
| Plataforma | PLATFORM_ADMIN | Dashboard, gestión de negocios, catálogo de roles y auditoría. |
| Plataforma | PLATFORM_SUPPORT | Dashboard agregado. |
| Negocio | OWNER, ADMIN | Dashboard, ajustes, usuarios, roles, sucursales y auditoría. La membresía del propietario está protegida. |
| Negocio | BRANCH_MANAGER | Dashboard, sucursales asignadas y auditoría de su sucursal activa. |
| Negocio | RECEPTIONIST, SPECIALIST, CASHIER, INVENTORY_MANAGER, ACCOUNTANT | Dashboard y consulta de sucursales asignadas. |
| Negocio | CUSTOMER | Rol reservado para el portal público. |

Los roles incorporados son de solo lectura desde los paneles. Los roles personalizados usan claves `tenant.*`. Su creación y edición requieren permisos delegables por el actor. Las asignaciones administrativas a usuarios se limitan a actores con acceso a todas las sucursales y con los permisos correspondientes. Los roles de plataforma viven en un contexto separado y la CLI crea el superadministrador inicial.

La interfaz usa el inventario de permisos del servidor para decidir qué acciones mostrar. Cada ejecución en la API comprueba el permiso de nuevo.

## Permisos operativos

`app/modules/operations/access.py` define permisos y claves de entitlement. Propietarios y administradores reciben los permisos nuevos al ejecutar el seed. Los roles restringidos requieren una asignación explícita. Exportación, fusión, observaciones sensibles, consentimientos y publicación tienen permisos independientes. Las operaciones globales de configuración se reservan a membresías con alcance completo del salón.

## Inventario

Los permisos `tenant.inventory.*` separan consultas, configuración, apertura, proveedores, compras, aprobación, recepción, pagos, transferencias, conteo, ajustes, cumplimiento y reportes. Propietario y administrador disponen de los permisos integrados sujetos a su contrato. Responsable de inventario y gerente operan dentro de su alcance. El cajero puede registrar entregas y el contador puede consultar inventario, acceder a cuentas por pagar y consultar reportes cuando su plan lo permite.
