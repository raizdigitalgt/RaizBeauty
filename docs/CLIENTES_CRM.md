# Clientes y CRM

Registra clientes desde **Operaciones → Clientes**. Busca por nombre, código, teléfono o correo y consulta el expediente individual. El servicio normaliza teléfonos y correos. Los candidatos a duplicado se detectan por teléfono o correo, y un usuario autorizado decide la fusión. La fusión conserva los datos del destino y archiva el origen. Si el origen contiene archivos privados o consentimientos, el sistema requiere resolverlos antes de fusionar.

Los expedientes contienen información general, preferencias, observaciones, archivos y consentimientos. Los historiales de citas, compras, servicios realizados y fidelización quedan reservados para sus módulos. La exportación usa el permiso independiente `tenant.customers.export`; la operación POST deja constancia en auditoría.
[Filtros, catálogos y selector de clientes](CATALOGOS_OPERATIVOS.md)
