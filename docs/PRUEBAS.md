# Pruebas

Desde `backend`, con el Python del entorno virtual:

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest --cov --cov-fail-under=90 --cov-report=term-missing --cov-report=xml
python -m alembic check
```

Desde `frontend`, ejecuta:

```bash
npm run lint
npm run typecheck
npx prettier --check .
npm run build
npx playwright install chromium
npm run test:e2e
```

Playwright inicia servicios en `localhost:3101` y `127.0.0.1:8101`, crea una base SQLite exclusiva con nombre aleatorio y prepara identidades de prueba. Usa `RAIZ_TEST_PYTHON` para elegir un intérprete diferente o `RAIZ_BROWSER` para usar un binario Chromium instalado. Pytest aplica las mismas migraciones en una base temporal por prueba. Los recorridos de la Fase 2.1 incluyen personalización del acceso móvil, aislamiento y cuota en solicitudes simultáneas, SMTP simulado, transiciones comerciales y recuperación del worker. [Informe de pruebas de la Fase 2.1](FASE_2_1_ENTREGA.md)

