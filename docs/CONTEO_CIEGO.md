# Conteo ciego

Selecciona sucursal y almacén en **Inventario → Transferencias y conteos**. En **Conteo ciego**, agrega las partidas de producto y lote, indica el motivo y, si corresponde, adjunta evidencia y asigna a un responsable. La modalidad cíclica identifica el conteo en el documento. En **Guardar lecturas**, registra cada cantidad observada y guarda el avance. Envía el documento a revisión cuando todas las partidas tengan lectura.

La API del documento y su historial mantienen oculta la existencia esperada y el costo para el creador y el responsable. Un supervisor independiente con permiso de ajuste puede consultar el resultado al pasar a revisión. El costo de un sobrante ciego se documenta en la aprobación. Se verifica la versión antes de guardar lecturas, enviar o confirmar. La configuración de tolerancia por sucursal exige evidencia si una partida supera el límite de cantidad o de valor. Toda diferencia se aplica con un supervisor distinto de las personas que prepararon y capturaron el conteo.

La captura es el instante certificado por el operador. La transacción toma el saldo del lote en ese mismo instante. El ajuste es la cantidad observada menos ese saldo. El sistema aplica esa diferencia al saldo vigente, conservando los movimientos posteriores y sus costes. Si la diferencia deja el lote sin cantidad suficiente, se solicita un reconteo. Los documentos anteriores con captura sin instante conservan la validación de la Fase 6.

```mermaid
stateDiagram-v2
  [*] --> Borrador
  Borrador --> Borrador: Guardar lecturas
  Borrador --> EnRevision: Enviar
  EnRevision --> Confirmado: Supervisor aplica ajustes
```
