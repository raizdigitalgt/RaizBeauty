# Bloqueos temporales

Una selección del portal crea una retención de cinco minutos por defecto. La política permite entre uno y quince minutos. El cliente recibe un identificador y un vencimiento. Su identificador de sesión se verifica por hash. Solo puede mantener una retención vigente por negocio y sesión.

Los estados son ACTIVE, CONSUMED, EXPIRED y RELEASED. La consulta de ocupaciones excluye las retenciones cuyo instante UTC ya venció. El worker registra la expiración y libera las filas de ocupación. La confirmación consume la retención dentro de la transacción de la cita. Una restauración conserva el instante UTC original.
