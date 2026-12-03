FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/raiz
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY alembic alembic
COPY alembic.ini .
RUN groupadd --system raiz && useradd --system --gid raiz raiz \
    && install -o raiz -g raiz -m 0700 -d /srv/raiz/var /var/lib/raizbeauty/backups
USER raiz
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

