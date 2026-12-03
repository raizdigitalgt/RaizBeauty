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

El volumen `raiz-data` conserva SQLite, incluidos los archivos WAL, y el buzón local. Backend y worker montan el mismo volumen privado. `raiz-backups` conserva los archivos cifrados bajo `/var/lib/raizbeauty/backups`. Los procesos se ejecutan como usuarios sin privilegios y los puertos publicados quedan en loopback. Al reutilizar volúmenes antiguos, revisa que pertenezcan al usuario del nuevo contenedor antes de iniciar. Los respaldos y la base requieren volúmenes separados.

Compose espera a que el backend aplique migraciones y esté listo antes de iniciar frontend y worker. En Ubuntu, configura un proxy HTTPS para el frontend, usa el origen público exacto en `APP_ORIGIN`, guarda `.env` con acceso restringido y verifica el reinicio y los tres health checks con `docker compose ps`. Ejecuta una restauración aislada antes de usar datos reales. En la verificación de esta fase se validó la configuración estática de Compose. La ejecución de contenedores requiere un daemon operativo.

