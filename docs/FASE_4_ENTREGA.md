# Fase 4 · Agenda, citas y reservaciones

La agenda integra clientes, catálogo operativo, especialistas y recursos. Una cita confirmada conserva su precio, sus servicios, su historial y sus ocupaciones en SQLite.

| Área | Archivos principales |
| --- | --- |
| Motor y persistencia | `backend/app/modules/appointments/{engine,service,models,guards}.py` |
| API | `backend/app/modules/appointments/{router,public,extended,schemas}.py` |
| Worker | `backend/app/modules/appointments/automation.py`, `backend/app/modules/automation/worker.py` |
| Migración | `backend/alembic/versions/0009_appointments_and_bookings.py` |
| Panel y portal | `frontend/src/features/appointments/`, `frontend/src/app/reservar/[slug]/page.tsx` |
| Pruebas | `backend/tests/test_appointments.py`, `frontend/tests/phase-four.spec.ts`, `frontend/tests/phase-three.spec.ts` |

## Ejecución local

Con el entorno virtual activado, desde `backend`:

~~~powershell
python -m alembic upgrade head
python -m app.cli seed
python -m app.cli demo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

En terminales separadas, ejecuta `python -m app.modules.automation.worker` desde `backend` y `npm.cmd run dev` desde `frontend`. El demo solo se habilita fuera de producción y solicita una contraseña de forma interactiva. Los correos están en el [README](../README.md).

Entra como propietario, abre **Agenda**, elige la sucursal y selecciona **Nueva cita**. Busca un cliente existente o registra uno nuevo. Añade servicios o un paquete, consulta disponibilidad, elige la hora y registra la cita. Abre el detalle para confirmar, registrar llegada, iniciar y completar cada servicio, y completar la cita. Una cita con anticipo exige revisar el monto antes de confirmar.

## Operaciones y entidades

El detalle de rutas está en [API](API.md). La revisión 0009 incorpora citas, pasos históricos, ocupaciones, retenciones, eventos, idempotencia, tokens públicos, límites persistentes de frecuencia, anticipos y solicitudes de lista de espera. Las series agrupan citas mediante una referencia común.

## Verificaciones locales

| Prueba | Resultado |
| --- | --- |
| Pytest y Coverage.py | 84 pruebas aprobadas y 88,51 % de cobertura de líneas y ramas. Se superó el mínimo de 85 % y quedó pendiente alcanzar el objetivo de 90 %. |
| Playwright | 16 recorridos aprobados, incluido el registro y atención desde la agenda y la reservación móvil con gestión segura. |
| Calidad frontend y backend | Ruff, ESLint, TypeScript y Prettier aprobados. La compilación Next.js de producción completó correctamente. |
| Migración | Copia de 0008 actualizada a 0009. Conteo de filas conservado en 62 tablas preexistentes, sin errores de claves foráneas. Alembic check sin diferencias. |
| Concurrencia | Se serializaron las escrituras de citas, las dos reprogramaciones y el cambio de jornada simultáneo. La capacidad tres admitió tres de cuatro solicitudes. La retención pública y la cita interna compitieron por un solo espacio. |
| Disponibilidad y precios | Se comprobó la continuidad al cruzar medianoche, la colisión durante tiempos adicionales, el precio de un paquete con complementos y la conservación de precios y tiempos históricos al mover una cita. |
| Respaldos | Se restauró una base de 1.470.464 bytes con cita, servicios, ocupaciones, historial y anticipo. El comprobante y su acceso se comprobaron por separado. La prueba heredada también restauró una base sintética de 144.220.160 bytes. |
| Datos de demostración | Dos ejecuciones conservaron 15 citas y dos perfiles de especialista vinculados. |

El esquema de OpenAPI registró 322 operaciones. La validación se hizo en Windows con SQLite y navegador Chromium. Quedan pendientes las pruebas con SMTP real, Linux, Docker y servicios externos.

## Límites actuales

Esta sección describe el estado al cierre de la Fase 4. Consulta [Fase 4.1](FASE_4_1_ENTREGA.md) para el alcance y la validación más recientes.

Las actualizaciones del panel usan consultas periódicas. El motor reserva pasos secuenciales. El calendario permite arrastrar citas y la duración de un servicio único se ajusta mediante formulario. La administración de series se realiza por API y permite cancelar ocurrencias futuras. El calendario y los formularios introducidos en esta fase usan selectores paginados. Los formularios clásicos y la matriz de la Fase 3.1 conservan sus selectores anteriores.

El worker genera recordatorios internos y encola correo para administradores inscritos mediante el sistema existente. Falta la entrega automática a contactos del CRM y la notificación de todas las transiciones de citas y ofertas. El portal permite elegir varios servicios cuando la política lo habilita, con paquetes disponibles por API. Los reportes ofrecen JSON y CSV, con Excel y PDF para planes y usuarios autorizados. Quedan pendientes el reporte consolidado multisucursal y el tablero ampliado de métricas.

Consulta [la estrategia SQLite](CONCURRENCIA_CITAS.md) y [el contrato de la Fase 5](CONTRATO_TECNICO_FASE_5.md).
