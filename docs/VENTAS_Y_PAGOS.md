# Ventas y pagos

Las líneas nuevas guardan el contexto de cotización del servicio. Los paquetes distribuyen su importe por línea. [Variantes y complementos](VARIANTES_COMPLEMENTOS_POS.md)

El pago electrónico pendiente permite confirmación o rechazo manual versionado. La deuda se reduce al confirmar. La referencia bancaria y el adjunto privado se consultan desde la cuenta. [Conciliación financiera](CONCILIACION_FINANCIERA.md)

Los importes se almacenan en unidades menores enteras. Un porcentaje usa redondeo al entero más cercano con medios hacia arriba. Los descuentos globales se distribuyen por restos mayores y conservan la suma exacta.

Se admiten pagos combinados y parciales. Los métodos manuales pueden exigir referencia, archivo o confirmación. Un pago en revisión reserva saldo sin registrarlo como recibido. El vuelto reduce el efectivo neto informado.

```mermaid
stateDiagram-v2
    OPEN --> ON_HOLD
    ON_HOLD --> OPEN
    OPEN --> PARTIALLY_PAID
    OPEN --> CREDIT
    OPEN --> PAID
    CREDIT --> PAID
    PARTIALLY_PAID --> PAID
    OPEN --> VOIDED
    PAID --> PARTIALLY_REFUNDED
    PARTIALLY_REFUNDED --> REFUNDED
    PAID --> REFUNDED
```
