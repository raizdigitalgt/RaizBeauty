# Control de almacenamiento

El límite pertenece a la versión inmutable del plan. En el Superadmin se puede introducir un límite en MB o GB, o dejar el importe vacío para guardar `null` como ilimitado. El catálogo inicial de nuevas instalaciones ofrece 500 MB para Básico, 2 GB para Profesional y 10 GB para Empresarial. Se usan múltiplos binarios de 1024. Las versiones existentes conservan el límite publicado. Para modificarlo, publica una nueva versión y aplica un cambio de plan autorizado.

El backend suma los bytes persistidos en `private_files` por negocio y categoría. Incluye logotipos cargados, comprobantes adjuntos, archivos de soporte y documentos persistentes que utilicen el servicio. Los PDF generados bajo demanda, los enlaces externos, los archivos temporales y los respaldos globales quedan fuera de la cuota. Cada archivo físico independiente cuenta una vez, aunque se cargue contenido idéntico en dos operaciones distintas.

Las cargas adquieren el mismo bloqueo que el cambio de plan. En SQLite, `BEGIN IMMEDIATE` serializa las escrituras. El cálculo y la carga se confirman en una sola transacción. Cuando falla la carga o falla la creación del recurso relacionado, la transacción revierte también el archivo. Una sustitución inválida conserva el logotipo anterior y su consumo. Las descargas conservan su alcance cuando la cuota está llena.

La pantalla **Suscripción** del salón y la pestaña **Suscripción** de la ficha del negocio muestran el consumo real, el desglose, el espacio libre y las advertencias de 80 %, 95 % y límite alcanzado. Un cambio a un plan cuya cuota sea menor que el consumo se bloquea hasta liberar espacio. Los archivos quedan disponibles durante ese proceso.

Al eliminar un logotipo cargado se actualiza el consumo de inmediato. El autor puede eliminar sus propios adjuntos de soporte en el panel. El personal autorizado puede retirar adjuntos de soporte y comprobantes de pagos rechazados o anulados. El registro de la operación y los comprobantes de pagos confirmados se conservan.

Los archivos de galería y expedientes reutilizan `store_file` y consumen su cuota. El respaldo ahora comprime, cifra y restaura por bloques. Se verificó una base SQLite de 143.933.440 bytes. Antes de usar cuotas de varios gigabytes, valida el tamaño representativo y el espacio de trabajo requerido. [Respaldos](RESPALDOS_RESTAURACION.md)
