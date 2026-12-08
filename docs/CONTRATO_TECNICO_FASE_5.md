# Contrato técnico de la Fase 5

La implementación crea una sola cuenta por cita mediante una restricción de unicidad. El worker recupera citas completadas que todavía carecen de cuenta. Las líneas de paquete se prorratean sobre todos sus pasos originales y conservan únicamente las proporciones ejecutadas. Un anticipo confirmado requiere conciliación auditada y una aplicación única. [Integración de citas y POS](INTEGRACION_CITAS_POS.md)

El evento `appointment.complete` incorpora moneda, cliente, sucursal, pasos realizados, IDs excluidos y anticipos confirmados con unidades menores. Los pasos incluyen su identificador histórico, variante, complementos, especialista que lo realizó, minutos y precio. El consumidor debe releer el saldo y la vigencia de los anticipos al aplicar cada uno. Una operación de cobro futura tendrá una clave idempotente propia y deberá imponer unicidad de aplicación por anticipo.

Una visita puede agrupar pasos solapados. La duración de visita se obtiene de sus extremos y el importe se obtiene de las líneas autorizadas. En paquetes, el precio de catálogo histórico por paso difiere del total del paquete. El futuro POS tendrá que definir una asignación explícita antes de generar líneas cobrables. Las líneas canceladas quedan excluidas de la cuenta ordinaria.

El POS podrá consumir el evento persistente `appointment.complete` una vez por cita. La clave de consumo deberá combinar la identidad del evento, el tenant y el consumidor. Los servicios ejecutados son la base operativa para facturar, aplicar anticipos conciliados, calcular comisiones y registrar materiales.

La cita conserva precios estimados y anticipos. Los importes definitivos, movimientos de caja, facturas, comisiones liquidables y ajustes de inventario se materializarán en sus respectivos libros. Cada documento deberá enlazar su cita y las líneas históricas de servicio. La cancelación de un anticipo confirmado requiere revisión y un movimiento futuro explícito.

~~~mermaid
erDiagram
    CUSTOMER ||--o{ APPOINTMENT : solicita
    APPOINTMENT ||--|{ APPOINTMENT_SERVICE : contiene
    APPOINTMENT_SERVICE ||--o{ ALLOCATION : ocupa
    APPOINTMENT ||--o{ DEPOSIT : registra
    APPOINTMENT ||--o{ BOOKING_EVENT : genera
    HOLD ||--o{ ALLOCATION : retiene
~~~
