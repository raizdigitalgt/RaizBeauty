# Integración de citas con POS

Al completar la atención, se registra el evento y, para un tenant habilitado, se crea la cuenta en la misma transacción. El worker y la recuperación bajo demanda usan la misma restricción de unicidad por cita. Se cobran pasos completados y precios históricos. En paquetes, se distribuye el importe original entre todos los pasos por su peso de precio histórico y solo se incluye la parte de los ejecutados.

Un anticipo confirmado de la agenda requiere una conciliación explícita. Cada tramo aplicado conserva una referencia al anticipo y a la venta. Sumar las aplicaciones y descontar las liberaciones y devoluciones registradas permite reconstruir el saldo. La conciliación de un cobro previo no añade efectivo a la caja.
