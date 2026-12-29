# Minimal — Inventario y Ventas

Empezó como refactorización de un monolito legacy (Java 6/Tomcat/iBatis) a
un microservicio Flask minimalista de clientes/pedidos. Ahora es una
aplicación web de **inventario + ventas**: catálogo de productos (con
imagen y etiquetas), control de stock con trazabilidad completa
(compras/ventas) y ventas asociadas a clientes con historial. Sigue el
mismo diseño de dos capas backend (Data Layer + REST Layer) más una View
Layer con Jinja2, sin ORM ni DTOs — los registros viajan como dicts.
nativos de Python.

## Estructura

```
app/
  __init__.py     # factory de Flask, extensiones de seguridad, blueprints
  data.py         # Data Layer: SQL puro parametrizado + transacciones atómicas
  api.py          # REST Layer: endpoints JSON protegidos con JWT
  routes.py       # View Layer: vistas HTML con sesión + patrón PRG
  auth.py         # hashing bcrypt y verificación resistente a timing attacks
  uploads.py      # validación y almacenamiento seguro de imágenes de producto
  utils.py        # config, filtros Jinja, validación de payloads, RUT
  cli.py          # comando `flask create-admin` (bootstrap)
  templates/      # Jinja2 + Bootstrap (CDN con SRI)
  static/         # JS/CSS propios + uploads/ (imágenes de producto)
config/settings.yaml  # configuración NO sensible
schema.sql             # esquema MySQL/Percona
tests/                 # suite de integración (pytest)
```

## Arranque local (sin Docker)

```bash
python -m venv .venv
.venv/Scripts/activate        # Windows
pip install -r requirements.txt
cp .env.example .env          # y completa los valores
python run.py
```

Necesitas una instancia MySQL/Percona accesible con el esquema de
`schema.sql` ya aplicado (`mysql -u root -p < schema.sql`).

## Arranque con Docker Compose

```bash
cp .env.example .env          # y completa los valores (nunca el ejemplo)
docker compose up --build
```

`docker-compose.yml` levanta `db` (Percona 8.0), `redis` (backend del rate
limiter) y `api` (gunicorn, usuario no-root, filesystem de solo lectura) —
`db` y `redis` no exponen su puerto al host, solo son alcanzables dentro de
la red interna de compose. El esquema de `schema.sql` se aplica
automáticamente en el primer arranque. Las imágenes de producto se
guardan en el volumen nombrado `uploads_data` (única excepción al
filesystem de solo lectura del contenedor `api`).

### Actualizar una instalación existente

`schema.sql` solo inicializa bases nuevas; no modifica tablas ya creadas.
Para una instalación anterior al inventario, haz una copia de seguridad y
detén el stack anterior con `docker compose --project-name minimalcrud stop`;
no uses `down -v`, que elimina volúmenes. `db_data` conserva el nombre físico
`minimalcrud_db_data` aunque cambie el nombre del proyecto Compose. Ejecuta
una sola vez `mysql -u root -p nombre_bd <
migrations/001_inventory_upgrade.sql`. La migración conserva los clientes
y añade su RUT como `NULL`; completa cada RUT real consultando
`SELECT id, nombre FROM clientes WHERE rut IS NULL`, y luego aplica
`ALTER TABLE clientes MODIFY rut VARCHAR(12) NOT NULL;` antes de iniciar
la API. No uses RUT ficticios ni vuelvas a ejecutar la migración.

## Autenticación y roles

- **API JSON** (`/api/...`): stateless vía JWT.
  `POST /api/auth/login` → devuelve `access_token`; envíalo como
  `Authorization: Bearer <token>` en el resto de peticiones.
  `POST /api/auth/register` crea usuarios nuevos (password ≥ 8 caracteres,
  hasheada con bcrypt) pero **requiere un JWT de admin** — no es público.
- **Bootstrap del primer admin**: como `register` exige un admin que
  todavía no existe, el primero se crea desde la línea de comandos:
  ```bash
  docker compose exec api flask --app run create-admin
  ```
  (pide nombre, email y password por prompt).
- **Reparto de permisos**: crear/editar/eliminar productos y registrar una
  venta → cualquier usuario autenticado (uso pensado para un equipo
  pequeño/personal, no multi-tenant). Registrar una **compra** (entrada de
  stock) y eliminar una **venta** (revierte stock) → solo `rol: "admin"`,
  porque son las dos acciones que alteran el inventario o el historial sin
  pasar por el flujo normal de venta.
- **UI web** (`/productos`, `/ventas`, `/clientes`): sesión de servidor
  firmada (`/login` con formulario), independiente del JWT, protegida con
  CSRF (Flask-WTF). Los botones de acciones de admin se ocultan para
  usuarios normales, pero el control real es del servidor
  (`admin_required_web` en `routes.py`) — ocultar un botón nunca es la
  medida de seguridad en sí misma.

## Inventario: consistencia y trazabilidad

- **Stock nunca se edita a mano**: `actualizar_producto` deliberadamente
  NO toca `stock`. Solo cambia vía `crear_compra` (entrada, admin),
  `crear_venta` (salida) o `eliminar_venta` (reversión) — así
  `movimientos_stock` es SIEMPRE la explicación completa de cómo llegó el
  inventario a su número actual, nunca un número editado a ciegas.
- **Condición de carrera de inventario resuelta con `SELECT ... FOR
  UPDATE`**: al crear una venta, cada fila de producto se bloquea antes de
  leer su stock, así que dos ventas concurrentes del mismo producto no
  pueden ambas ver "stock: 1" y ambas descontarlo (lo que dejaría stock
  negativo). Si cualquier ítem no tiene stock suficiente, la venta entera
  se revierte — no queda nada a medias (ver `crear_venta` en
  `app/data.py`, y los tests de `test_ventas_api.py`).
- **Precio de venta es snapshot**: `venta_items.precio_unitario` se copia
  del producto al momento de la venta. Si el precio del producto cambia
  después, las ventas viejas no se alteran.
- **Imágenes de producto**: subida validada con Pillow (no basta con la
  extensión ni el `Content-Type` que manda el navegador — ambos los
  controla quien ataca). El nombre en disco SIEMPRE lo genera el servidor
  (uuid4), nunca el nombre que sube el usuario, así que la path traversal
  queda eliminada de raíz. La imagen se re-codifica al guardarla (limpia
  metadata EXIF y cualquier contenido incrustado que no sea la imagen en
  sí — protección contra polyglots).



## Tests

Tests de integración (`tests/`) contra MySQL y Redis reales — sin mocks,
a propósito: mockear la DB habría escondido el bug de transacciones que
encontramos en desarrollo. Usan una base de datos separada
(`microservicio_api_test`), recreada desde `schema.sql` al arrancar la
suite y con las tablas vaciadas antes de cada test.

El contenedor `api` corre con `read_only: true`, así que no se puede
instalar `pytest` ahí dentro. Con la pila ya levantada (`docker compose up`),
corre los tests en un contenedor efímero y escribible en la misma red:

```bash
docker run --rm --network minimal_default --env-file .env minimal-api \
  sh -c "pip install --no-cache-dir -q -r requirements-dev.txt && python -m pytest -q"
```

(`python -m pytest`, no el script `pytest` a secas — así `app/` queda en el
`sys.path`). Cobertura: registro/login/JWT y RBAC (401/403), CRUD de
clientes con validación real de RUT, CRUD de productos con subida real de
imágenes (una PNG válida generada en memoria, y el rechazo de un archivo
no-imagen con extensión falsa), compras con historial, y el bloque más
estricto de todos — ventas: descuento de stock, venta exacta al stock
disponible, venta que excede el stock (409 sin dejar nada a medias),
reversión de stock al eliminar, y precio como snapshot.
