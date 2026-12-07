# Contrato técnico de la Fase 5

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
