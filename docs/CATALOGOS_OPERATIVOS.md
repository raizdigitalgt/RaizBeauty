# Catálogos operativos

Desde **Configuración → Catálogos operativos** se administran cargos, tipos de empleado, especialidades, orígenes, etiquetas, tipos de recurso y tipos de ausencia. Cada entrada tiene nombre, código, color, descripción, orden y estado. Nombre normalizado y código son únicos por tipo y negocio. Archivar conserva la entrada y los vínculos históricos.

Los formularios pueden usar referencias o valores heredados. Los registros antiguos conservan sus textos. Los nuevos vínculos se validan por UUID, negocio, tipo y estado; editar otra parte del registro conserva los vínculos archivados existentes. Se usan `tenant.operational_catalogs.view` y `tenant.operational_catalogs.manage` y el entitlement de configuración del negocio.

El selector `GET /tenant/customers/options?q=` busca nombre, código, teléfono o correo y devuelve solo identificador, nombre y código de clientes activos. El listado admite filtros por sucursal, origen, etiqueta y estado.
