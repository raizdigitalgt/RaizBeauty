# Planes y suscripciones

Los planes del catálogo contienen datos de presentación. Cada publicación agrega una versión con sus monedas, ciclos disponibles, importes en unidades menores, límites, funcionalidades, condiciones de prueba y gracia. Un contrato conserva la versión, moneda, ciclo e importe que se aprobaron. Los límites y funcionalidades se leen de esa versión histórica. El plan puede archivarse con sus contratos vigentes.

El seed comercial crea Básico (GTQ 199), Profesional (GTQ 349) y Empresarial (GTQ 599) con un ciclo mensual. Los demás ciclos se habilitan al publicar su precio. Un límite nulo representa capacidad ilimitada. Los precios pueden ser cero. Para un contrato gratuito, la extensión se realiza desde el panel, sin emitir un documento de importe cero.

## Estados

| Estado | Operación | Transición |
| --- | --- | --- |
| TRIALING | Funcionalidades contratadas mientras dura la prueba | GRACE_PERIOD o EXPIRED al vencer |
| ACTIVE | Operación contratada | GRACE_PERIOD o PAST_DUE al vencer |
| GRACE_PERIOD | Operación contratada y aviso | EXPIRED si concluyó una prueba, PAST_DUE en contratos pagados |
| PAST_DUE, EXPIRED | Suscripción, cobros, notificaciones y soporte con permiso | Renovación pagada o extensión autorizada |
| CANCELLED | Operaciones de cuenta autorizadas | Reactivación administrativa |
| SUSPENDED | Operaciones de cuenta autorizadas | Reactivación administrativa |

La transición administrativa del negocio es independiente. Un pago carece de efecto sobre el estado administrativo del negocio. El límite de una suscripción por tenant cumple la regla de evitar contratos superpuestos.

Los ciclos avanzan por meses calendario. Al pasar de un día 29, 30 o 31 a un mes más corto se usa su último día. El contrato conserva el día de referencia para los ciclos siguientes. Los instantes se guardan en UTC.

## Prueba local

Desde Superadmin, abre **Planes** y publica una versión. Asigna el plan en el alta del negocio o desde **Suscripciones**. El propietario puede abrir **Configuración → Suscripción** después de activar su cuenta. En una suscripción de pago, genera un cobro de renovación, registra un pago y confírmalo. Comprueba el vencimiento y el historial.

Una solicitud de cambio de plan requiere decisión administrativa. Los cambios programados fijan la versión autorizada. Si al ejecutar el cambio el negocio supera límites o existe un cobro de renovación pendiente, se registra como bloqueado. No se aplican cargos automáticos ni prorrateos.

El límite de almacenamiento se aplica desde la versión contratada. Un cambio a una cuota inferior al consumo se bloquea y permite que el negocio libere espacio antes de una nueva solicitud. [Control de almacenamiento](CONTROL_ALMACENAMIENTO.md)
