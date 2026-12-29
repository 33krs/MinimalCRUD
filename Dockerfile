FROM python:3.12-slim

# PyMySQL es pure-Python y bcrypt distribuye wheels precompiladas para este
# target, así que no se necesitan herramientas de compilación en la imagen
# final: menos paquetes instalados = menor superficie de ataque.
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# El directorio de uploads debe existir ANTES del chown y de que
# docker-compose monte el volumen nombrado ahí: así el volumen hereda
# la propiedad de appuser en vez de quedar root:root (que el proceso
# no-root no podría escribir).
RUN mkdir -p app/static/uploads

# Usuario sin privilegios: el proceso del servidor nunca corre como root.
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "3", "--access-logfile", "-", "run:app"]
