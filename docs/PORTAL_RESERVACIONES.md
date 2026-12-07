# Portal de reservaciones

El negocio habilita el portal y selecciona sus políticas. El cliente elige sucursal, servicios publicados, variantes, complementos y especialista cuando se autoriza. El portal muestra espacios compatibles, mantiene una retención temporal y solicita contacto y aceptación de políticas. La confirmación puede ser manual o automática. La solicitud pública crea un expediente independiente para revisión.

El enlace de gestión lleva la credencial en el fragmento. El navegador la transmite en `X-Booking-Token`. El servidor almacena su hash, comprueba vencimiento y revocación, y no usa el código visible para autorizar accesos. Los resultados de disponibilidad excluyen contactos, notas, ocupaciones y detalles de terceros. Los precios variables se marcan como sujetos a cotización.

La frecuencia de búsqueda, retenciones y confirmaciones se limita mediante contadores persistentes por dirección observada por el backend. La configuración de proxy determina si esa dirección representa al visitante o a un intermediario. El portal conserva las restricciones de negocio, catálogo, suscripción y permisos públicos.
