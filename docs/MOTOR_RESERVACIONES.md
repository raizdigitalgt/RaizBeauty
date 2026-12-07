# Motor de reservaciones

La disponibilidad teórica surge de los horarios de sucursal, jornada, descansos, cierres, ausencias y mantenimiento. La disponibilidad consultada descuenta citas y retenciones vigentes. El motor recalcula la disponibilidad confirmable en la transacción que guarda el cambio.

La prioridad de estimación es especialista, variante, oferta de sucursal y servicio base. Los complementos suman precio y tiempo por cantidad. Los paquetes aplican el precio del conjunto y los complementos, con sus pasos en el orden configurado. La asignación automática recorre especialistas de forma determinista. Para cada combinación verifica la rama de disponibilidad de los pasos siguientes.

Las ocupaciones usan intervalos semiabiertos y tiempos UTC. Un recurso mantiene capacidad durante toda la atención. El máximo concurrente se calcula recorriendo los cambios en carga dentro del intervalo. Un día puede terminar a las 00:00 del siguiente día y las ventanas se unen si el mismo especialista y los recursos pueden cubrir el tramo completo.

Los tipos de recurso usan IDs del catálogo. La migración asigna un ID cuando el nombre normalizado corresponde a una entrada del mismo tenant. Los nombres sin un vínculo inequívoco se conservan para revisión.
