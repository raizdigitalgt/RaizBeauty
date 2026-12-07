# Reportes multisucursal

El reporte consolidado requiere el entitlement `consolidated_reports` y acceso a la agenda general. Acepta todas las sucursales autorizadas o una selección, y filtros de fechas, estado, origen, servicio, categoría y especialista. Los estimados y anticipos se agrupan por moneda.

Ocupación de especialistas = minutos reservados dentro de jornada disponible / minutos de jornada disponible. Los intervalos del mismo especialista se unen antes de sumar. Utilización de recursos = unidades-minuto ocupadas dentro de ventanas operativas / unidades-minuto disponibles. El consolidado divide las sumas de numerador y denominador. Los minutos de atención efectiva se muestran por separado cuando existen horas reales. La disponibilidad histórica se calcula con las jornadas que conserva el catálogo.

CSV y Excel reutilizan la protección contra fórmulas. Excel y PDF requieren el permiso y entitlement de exportación avanzada. Los informes no exponen expedientes ni observaciones.
