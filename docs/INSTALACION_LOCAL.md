# Instalación local

Los scripts `scripts/setup.ps1` y `scripts/setup.sh` crean el entorno virtual, instalan dependencias, generan un secreto aleatorio, aplican migraciones y cargan el catálogo. Si Windows resuelve `python` a un alias, usa `./scripts/setup.ps1 -Python "C:\ruta\python.exe"`.

Los datos de desarrollo quedan en `backend/var`. Los archivos `.env.example` describen la configuración. El backend lee `backend/.env` y permite sobreescribir valores mediante variables del entorno. En el frontend, `API_BASE_URL` se configura en `frontend/.env.local` o en el proceso si se usa otro puerto.

| Entorno | Base de datos | Configuración |
| --- | --- | --- |
| Development | `backend/var/raiz-beauty.sqlite3` | HTTP local y buzón de archivos cuando no se configura SMTP. |
| Testing | Una base SQLite por ejecución de pytest o Playwright | Clave y contraseñas de prueba, correo sustituido en pruebas unitarias. |
| Production | URL persistente configurada | HTTPS y clave secreta obligatorios. SMTP habilita la entrega por correo. |

## Docker opcional

Genera `backend/.env` con `python -m app.cli init-env` desde `backend`, o crea el archivo a partir del ejemplo y configura una clave aleatoria de alta entropía. Desde la raíz:

```bash
docker compose up -d --build
docker compose exec backend python -m app.cli create-superadmin
# Solo si deseas datos ficticios:
docker compose exec backend python -m app.cli demo
```

El volumen `raiz-data` conserva la base y el buzón local. Los archivos del buzón se generan dentro de `/srv/raiz/var/mail` en el contenedor. Los puertos se publican en loopback.

