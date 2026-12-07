# Catálogo de servicios

Registra una categoría y un servicio en **Operaciones**. Cada servicio conserva código, precio, duración, preparación, limpieza, tipo de precio y reglas de anticipo. Archivar conserva el registro y lo retira de la disponibilidad. Al duplicarlo se crea un borrador inactivo con código nuevo.

El precio base se expresa en unidades menores. Para la estimación se aplican, en orden de preferencia, el importe específico del especialista, la variante, la sucursal y el servicio. Los complementos añaden su importe y duración multiplicados por cantidad. Preparación y limpieza cuentan para la duración operativa.

Los paquetes guardan el orden de sus servicios y las variantes permitidas. El modelo conserva una referencia a cada servicio para que la agenda futura pueda asignar especialistas por separado. La operación `POST /tenant/services/estimate` devuelve el precio y los minutos estimados sin registrar ningún cobro.
