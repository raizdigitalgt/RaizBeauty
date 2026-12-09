# Entitlements

El dashboard usa el entitlement de reportes básicos y muestra secciones según permisos y funcionalidades vigentes. Antigüedad y ajustes requieren finanzas avanzadas. La consolidación y las exportaciones avanzadas conservan sus propios entitlements. [Dashboard financiero](DASHBOARD_FINANCIERO.md)

La Fase 5 activa las claves contratadas `pos`, `receipts`, `cash_register` y `advanced_finance` mediante el seed. Crédito y finanzas operativas requieren `advanced_finance`. Las comisiones, exportaciones avanzadas y consultas multisucursal comprueban sus entitlements respectivos. Las versiones de plan conservan sus claves contratadas.

El seed habilita la implementación de `appointments` y `basic_reports` para versiones de planes que ya las contrataron. El público requiere `public_booking` y `appointments`. La lista de espera y los anticipos dependen de `appointments` y de sus permisos. Las versiones comerciales vigentes conservan sus asignaciones contratadas.

El catálogo usa claves estables. La versión contratada determina los beneficios comerciales. La implementación, la fecha de disponibilidad, los permisos RBAC y el contexto de sucursal determinan qué operaciones pueden ejecutarse. Los módulos operativos de fases posteriores figuran como futuros en el catálogo.

La API deriva las decisiones de la sesión autenticada. Las cuentas que aún no cuentan con asignación comercial conservan el acceso de la Fase 1. En contratos vencidos se restringen las operaciones del negocio y se conserva el acceso autorizado a suscripción, documentos, avisos y soporte.

Los usuarios globalmente activos con membresía activa y las invitaciones vigentes reservan un cupo. Una invitación vencida o revocada libera el cupo. La reserva, el alta, la reactivación y la aceptación se validan dentro de transacciones de escritura. Cada negocio conserva los límites de la versión contratada.

Toda sucursal activa consume cupo. La segunda sucursal activa también requiere que el plan incluya la gestión multisucursal. El cambio a un plan que exceda la capacidad disponible se rechaza y conserva los datos existentes.

Los límites de almacenamiento se muestran como condiciones comerciales. La aplicación del límite global de almacenamiento requiere medir recursos privados y queda pendiente.


## Inventario

`inventory` habilita inventario físico y sus informes. `purchases` habilita compra, aprobación y recepción. `suppliers` habilita proveedores. `advanced_finance` habilita cuentas por pagar. La exportación exige además `advanced_reports`. Los planes Profesional y Empresarial pueden incluir estas funciones en su versión contratada. La activación del catálogo se realiza con `python -m app.cli seed`.
