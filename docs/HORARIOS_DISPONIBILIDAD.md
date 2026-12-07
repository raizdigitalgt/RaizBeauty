# Horarios y disponibilidad

Configura primero las aperturas en **Configuración operativa** y después turnos y descansos en **Horarios laborales**. Un día admite varios turnos que no se superpongan. Cada turno define horas locales, sucursal, día semanal y vigencia. Bloqueos, cierres y ausencias almacenan instantes con zona horaria y se comparan en UTC.

`POST /tenant/availability/preview` intersecta la apertura, el turno y la disponibilidad de recursos. Descuenta pausas, ausencias, cierres y bloqueos y elimina intervalos menores que la duración operativa. Devuelve intervalos en UTC con la zona de la sucursal. Las plantillas de turnos y su aplicación también están disponibles por API.

La vista es preliminar. La Fase 4 debe incorporar citas existentes, reservas temporales, capacidad concurrente y transacciones de confirmación. Los turnos cruzando medianoche se representan con dos intervalos locales.
[Plantillas y copia transaccional](PLANTILLAS_HORARIOS.md) · [Motor de disponibilidad y capacidad](MOTOR_DISPONIBILIDAD.md)
