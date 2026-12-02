# Arquitectura

Next.js App Router organiza la interfaz en acceso, cuenta, plataforma, negocio y portal público. TanStack Query carga y vuelve a validar los datos de sesión y de cada contexto. React Hook Form y Zod validan los formularios de acceso y recuperación. Las vistas administrativas comparten editores, listas, diálogos y controles accesibles. Tailwind y las variables CSS definen el tema.

FastAPI reúne rutas por dominio bajo `/api/v1`. SQLAlchemy gestiona sesiones por solicitud. Las rutas de escritura confirman cambios y auditoría en una misma unidad de trabajo. Pydantic valida los datos de entrada con campos extra prohibidos. El navegador usa un proxy del mismo origen que expone la API mediante Next.js.

```mermaid
flowchart LR
  B[Navegador] --> N[Next.js App Router]
  N -->|Proxy REST /api/v1| F[FastAPI]
  F --> A[Autenticación y contexto]
  A --> P[Permisos por área]
  P --> D[Dominios]
  D --> S[(SQLite WAL)]
  D --> M[SMTP o buzón local]
  L[Alembic] --> S
```

Los módulos de backend cubren autenticación, usuarios, sesiones, negocios, sucursales, membresías, roles, auditoría, ajustes y notificaciones. Sucursales y membresías comparten el dominio de negocios para reutilizar sus invariantes y las consultas con alcance. La resolución pública usa una proyección explícita de campos para negocios activos.

## Versiones y reproducibilidad

- Next.js 16, React 19, TypeScript 5.9 y Tailwind 4. El lockfile fija las versiones exactas de Node en el proyecto.
- FastAPI 0.165.0, SQLAlchemy 2.0.58, Alembic 1.20.1, Pydantic 2.14.4 y Uvicorn 0.55.0 están fijados en `backend/requirements*.txt`.
- CI utiliza Python 3.14 y Node.js 24. SQLite se distribuye con Python y requiere una versión que admita las consultas y migraciones incluidas.

[Instalación oficial de Next.js](https://nextjs.org/docs/app/getting-started/installation) · [Transacciones y claves foráneas de SQLite en SQLAlchemy](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html)

