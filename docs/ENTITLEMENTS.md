# Entitlements

El seed habilita la implementación de `appointments` y `basic_reports` para versiones de planes que ya las contrataron. El público requiere `public_booking` y `appointments`. La lista de espera y los anticipos dependen de `appointments` y de sus permisos. Las versiones comerciales vigentes conservan sus asignaciones contratadas.

El catálogo usa claves estables. La versión contratada determina los beneficios comerciales. La implementación, la fecha de disponibilidad, los permisos RBAC y el contexto de sucursal determinan qué operaciones pueden ejecutarse. Los módulos operativos de fases posteriores figuran como futuros en el catálogo.

La API deriva las decisiones de la sesión autenticada. Las cuentas que aún no cuentan con asignación comercial conservan el acceso de la Fase 1. En contratos vencidos se restringen las operaciones del negocio y se conserva el acceso autorizado a suscripción, documentos, avisos y soporte.

Los usuarios globalmente activos con membresía activa y las invitaciones vigentes reservan un cupo. Una invitación vencida o revocada libera el cupo. La reserva, el alta, la reactivación y la aceptación se validan dentro de transacciones de escritura. Cada negocio conserva los límites de la versión contratada.

Toda sucursal activa consume cupo. La segunda sucursal activa también requiere que el plan incluya la gestión multisucursal. El cambio a un plan que exceda la capacidad disponible se rechaza y conserva los datos existentes.

Los límites de almacenamiento se muestran como condiciones comerciales. La aplicación del límite global de almacenamiento requiere medir recursos privados y queda pendiente.

