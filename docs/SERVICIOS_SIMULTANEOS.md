# Servicios simultáneos

Configura pares físicamente compatibles por sucursal en las políticas del salón. Un paso admite un inicio en minutos relativo al inicio de la visita. Cero significa inicio simultáneo. Si el campo está vacío, el servicio comienza al final de los pasos anteriores. Los pasos mantienen su orden de inicio y el paquete conserva su secuencia.

La disponibilidad usa horas laborales, descansos, preparación, limpieza, ocupaciones, retenciones y capacidad persistida. Comprueba todos los solapamientos del conjunto. La visita dura hasta el fin del último paso, mientras que los minutos de trabajo acumulan las duraciones de cada paso. La búsqueda se limita a 3.000 asignaciones y explora hasta 12 órdenes de prioridad para estaciones. Un conjunto sin solución puede consultarse como secuencial.

El deslizador de una tarjeta permite revisar un cambio de duración y luego confirmarlo. El backend comprueba versión, duración y ocupaciones. Los precios históricos permanecen independientes de los minutos ajustados.
