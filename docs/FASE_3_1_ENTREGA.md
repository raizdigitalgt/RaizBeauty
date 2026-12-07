# Fase 3.1 · Cierre operativo y preparación de la agenda

## Implementación

- Plantillas semanales y cambios de horario masivos con vista previa, copia, vigencias, conservación del historial y confirmación revalidada.
- Catálogos operativos por negocio. Referencias asociables al personal, clientes, recursos y ausencias. Filtros de clientes y selector de identidad mínima.
- Matriz de especialistas, secuencia y variantes de paquetes y capacidad por recurso específico o tipo. Estimaciones detalladas y candidatos preliminares.
- Contrato técnico de agenda, estrategia SQLite y pruebas concurrentes sobre cambios de horario.

## Archivos y esquema

La revisión `0008_operational_catalogs.py` añade `operational_catalog_entries` con unicidad por tipo y tenant. La validación reutiliza entidades existentes para horarios, recursos y asignaciones.

| Área | Archivos principales |
| --- | --- |
| Lógica operativa | `backend/app/modules/operations/{scheduling,references,appointments_prep,router,schemas,service}.py` |
| Configuración y demostración | `backend/app/{cli,main}.py`, `backend/app/modules/roles/policy.py` |
| Interfaz del salón | `frontend/src/features/operations/{closing,relationships,module}.tsx`, `frontend/src/features/operations/catalog.ts`, `frontend/src/layouts/navigation.ts` |
| Pruebas | `backend/tests/test_operational_closure.py`, `frontend/tests/{phase-three,phase-three-closure}.spec.ts` |
| Documentación actualizada | `README.md`, `docs/{API,ROADMAP,HORARIOS_DISPONIBILIDAD,CLIENTES_CRM,RECURSOS_ESTACIONES,CATALOGO_SERVICIOS}.md` |

| Área | Operaciones nuevas bajo `/api/v1/tenant` |
| --- | --- |
| Horarios | `POST /schedule-changes/preview`, `POST /schedule-changes/apply`, `POST /schedule-templates/{id}/duplicate` |
| Catálogos | `GET /operational-catalogs/{tipo}`, `POST /operational-catalogs/{tipo}`, `PATCH /operational-catalogs/{tipo}/{id}` |
| Clientes | `GET /customers/options` |
| Cálculos y asignaciones | `POST /services/estimate-detail`, `PATCH /services/{id}/specialists`, `POST /service-packages/{id}/estimate` |
| Disponibilidad | `POST /availability/candidates`, `POST /service-packages/{id}/availability` |

## Ejecución

Desde `backend`, con el entorno virtual activo:

```powershell
python -m alembic upgrade head
python -m app.cli seed
python -m alembic check
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Inicia el frontend desde `frontend` con `npm.cmd run dev`. Ejecuta `python -m app.cli demo` desde `backend` para actualizar Bella Studio y Glamour Nails.

## Verificaciones

| Verificación | Resultado local en Windows |
| --- | --- |
| Pytest y Coverage.py | 74 pruebas aprobadas. Cobertura final de 90,50 %, por encima del mínimo de 85 % y del objetivo de 90 %. |
| Ruff, ESLint, TypeScript y Prettier | Sin errores. |
| Playwright | 15 pruebas aprobadas, incluidas las suites previas y los flujos nuevos del salón. |
| Compilación de producción | `npm run build` completó correctamente. |
| Migración SQLite | `0008` aplicada en una copia con datos. Se conservaron las filas de 11 tablas, `foreign_key_check` quedó limpio y `alembic check` no detectó diferencias pendientes. |
| Datos de demostración | Dos ejecuciones sin duplicados. Se verificaron 14 entradas de catálogo en los negocios de demostración. |
| Disponibilidad | Pruebas de intervalos contiguos, cambios de hora, ausencias, capacidad simultánea y continuidad del recurso, duración por especialista y secuencia de paquete. |
| Concurrencia | Dos solicitudes simultáneas con la misma vista previa obtuvieron `200` y `409`. La lectura posterior confirmó una sola escritura. |
| Respaldos | Se restauraron un catálogo y una imagen con control del consumo de almacenamiento. La suite también restauró una base SQLite de 143.974.400 bytes a partir de datos sintéticos. |

## Documentación técnica

- [Plantillas y copia](PLANTILLAS_HORARIOS.md)
- [Catálogos y CRM](CATALOGOS_OPERATIVOS.md)
- [Motor de cálculo y disponibilidad](MOTOR_DISPONIBILIDAD.md)
- [Concurrencia](CONCURRENCIA_RESERVACIONES.md)
- [Contrato técnico de agenda](CONTRATO_TECNICO_FASE_4.md)

Para la Fase 4, el contrato propone guardar la cita, sus ocupaciones, una copia de los importes y duraciones y la clave de idempotencia dentro de una única transacción `BEGIN IMMEDIATE`. La validación de capacidad y disponibilidades se ejecutará de nuevo dentro de esa transacción antes de escribir.

## Límites

Los resultados de disponibilidad son preliminares y las comprobaciones concurrentes se aplican a horarios laborales. Los candidatos de paquetes están disponibles por API. La interfaz del salón consulta candidatos de servicios individuales. Los requisitos por tipo usan el nombre de recurso registrado en su configuración. Si se cambia el nombre, revisa los requisitos existentes. En solicitudes que cruzan medianoche se conservan ventanas separadas cuando hay recursos requeridos. Las comprobaciones cruzadas de turnos recurrentes en zonas distintas inspeccionan hasta 54 semanas por par. Los selectores de catálogos y la matriz usan las primeras cien opciones de cada consulta.

Los datos de contacto mostrados por el portal son los públicos definidos para el negocio y sus sucursales. Quedan pendientes la verificación externa con SMTP real, Docker y Linux. Las verificaciones de respaldo no establecen soporte con bases de varios GiB. En la Fase 4 se deberá validar la disponibilidad dentro de la misma transacción que guarde la cita y todas sus ocupaciones.
