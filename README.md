# Microservicio Clientes y Pedidos

Refactorización de un monolito legacy (Java 6/Tomcat/iBatis) a un
microservicio Flask minimalista: dos capas backend (Data Layer + REST Layer)
más una View Layer con Jinja2, sin ORM ni DTOs — los registros viajan como
dicts nativos de Python.

## Estructura

```
app/
  __init__.py     # factory de Flask, extensiones de seguridad, blueprints
  data.py         # Data Layer: SQL puro parametrizado + transacciones atómicas
  api.py          # REST Layer: endpoints JSON protegidos con JWT
  routes.py       # View Layer: vistas HTML con sesión + patrón PRG
  auth.py         # hashing bcrypt y verificación resistente a timing attacks
  utils.py        # carga de settings.yaml, filtros Jinja, validación de payloads
  templates/      # Jinja2 + Bootstrap (CDN con SRI)
  static/         # JS/CSS propios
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
`schema.sql` ya aplicado (`mysql -u root -p < schema.sql`), y crear al menos
un usuario manualmente o vía `POST /api/auth/register`.

## Arranque con Docker Compose

```bash
cp .env.example .env          # y completa los valores (nunca el ejemplo)
docker compose up --build
```

`docker-compose.yml` levanta `db` (Percona 8.0), `redis` (backend del rate
limiter) y `api` (gunicorn, usuario no-root, filesystem de solo lectura) —
`db` y `redis` no exponen su puerto al host, solo son alcanzables dentro de
la red interna de compose. El esquema de `schema.sql` se aplica
automáticamente en el primer arranque.

## Autenticación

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
  (pide nombre, email y password por prompt). A partir de ahí, ese admin
  puede usar `POST /api/auth/register` (opcionalmente con `"rol": "admin"`
  en el payload) para dar de alta al resto. Un usuario con `rol: "user"`
  puede seguir usando clientes/pedidos con normalidad; solo se le bloquea
  crear cuentas nuevas (`403 Requiere rol de administrador`).
- **UI web** (`/clientes`, `/pedidos`): sesión de servidor firmada
  (`/login` con formulario), independiente del JWT, protegida con CSRF
  (Flask-WTF) en todos los formularios POST.

## Medidas de seguridad implementadas

- Contraseñas con bcrypt (12 rounds) + comparación con hash señuelo para
  mitigar enumeración de usuarios por temporización.
- JWT firmado (`Flask-JWT-Extended`) con expiración configurable, endpoints
  de escritura y lectura de recursos protegidos con `@jwt_required()`.
- CORS restringido a orígenes explícitos vía `CORS_ORIGINS` (nunca `*`).
- Rate limiting (`Flask-Limiter`) en `/api/auth/login`, `/api/auth/register`
  y `/login` (5 peticiones/minuto) para frenar fuerza bruta. El contador vive
  en Redis (servicio dedicado, con password, sin exponer puerto al host) para
  que el límite sea el mismo sin importar cuál de los workers de gunicorn
  atienda la petición.
- SQL parametrizado en toda la capa de datos (sin concatenación de strings).
- Validación de tipos/longitud de payloads JSON antes de tocar la DB (400
  Bad Request ante datos malformados).
- Transacciones atómicas con commit/rollback explícito en cualquier
  operación multi-paso (crear/editar pedido + ítems, borrar pedido + ítems).
- Secretos fuera del código: `.env` (ignorado por git) inyectado vía
  `docker-compose.yml`/`python-dotenv`; `config/settings.yaml` solo contiene
  valores no sensibles.
- Cabeceras de seguridad (`X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`) y límite de tamaño de payload (1 MB).
- Cookies de sesión `HttpOnly` + `SameSite=Lax` (+ `Secure` en producción) y
  CSRF en formularios web (la API JSON queda exenta por ser JWT stateless).
- Docker: imagen `python:3.12-slim`, usuario `appuser` sin privilegios,
  filesystem raíz de solo lectura, puerto de base de datos no expuesto al
  host, gunicorn en vez del servidor de desarrollo de Werkzeug.

## Tests

39 tests de integración (`tests/`) contra MySQL y Redis reales — sin mocks,
a propósito: mockear la DB habría escondido el bug de transacciones que
encontramos en desarrollo (ver más abajo). Usan una base de datos separada
(`microservicio_api_test`), recreada desde `schema.sql` al arrancar la
suite y con las tablas vaciadas antes de cada test.

El contenedor `api` corre con `read_only: true`, así que no se puede
instalar `pytest` ahí dentro. Con la pila ya levantada (`docker compose up`),
corre los tests en un contenedor efímero y escribible en la misma red:

```bash
docker run --rm --network minimalcrud_default --env-file .env minimalcrud-api \
  sh -c "pip install --no-cache-dir -q -r requirements-dev.txt && python -m pytest -q"
```

(`python -m pytest`, no el script `pytest` a secas — así `app/` queda en el
`sys.path`). Cobertura actual: registro/login/JWT y sus casos de seguridad
(401 sin token, 403 sin rol admin, sin distinguir "no existe" de "password
mala"), el comando CLI `create-admin`, CRUD de clientes y pedidos vía API,
transacciones multi-tabla, protección por FK (409), y la capa web (sesión,
CSRF, patrón PRG).

## Pendiente / decisiones a revisar antes de producción

- Generar `SECRET_KEY`, `JWT_SECRET_KEY` y `REDIS_PASSWORD` con
  `python -c "import secrets; print(secrets.token_hex(32))"` (16 bytes basta
  para `REDIS_PASSWORD`). Uno distinto por entorno (dev/staging/prod), nunca
  reutilizados, nunca commiteados.
- No hay una forma de promover a un usuario existente a admin (solo crear
  admins nuevos, vía CLI o vía otro admin). Si hace falta, es una función
  corta en `data.py` + un flag en el CLI.
- `.github/workflows/ci.yml` existe pero nunca corrió de verdad: este
  directorio todavía no es un repositorio git. En cuanto se inicialice y se
  suba a GitHub, el workflow debería empezar a correr solo en cada push/PR
  (usa los mismos comandos ya validados a mano, ver sección "Tests").

### Resuelto

- ~~`RATELIMIT_STORAGE_URI=memory://` no comparte el contador entre workers
  de gunicorn~~ → ahora usa Redis (servicio `redis` en `docker-compose.yml`,
  con `--requirepass`, sin exponer puerto al host). Verificado: 15 intentos
  de login en ráfaga dan exactamente 5×`401` + 10×`429`, sin importar el
  worker que atienda cada petición. Fuera de Docker (`python run.py`) sigue
  usando `memory://`, válido para un solo proceso de desarrollo.
- ~~Sin tests automatizados~~ → 39 tests de integración en `tests/` contra
  MySQL/Redis reales (ver sección "Tests"). Verificado que la suite detecta
  regresiones de verdad: reintroduje a propósito el bug del commit/rollback
  y los 4 tests de `test_data_layer.py` fallaron inmediatamente con el mismo
  error que vimos en producción.
- ~~`POST /api/auth/register` era público~~ → ahora exige `@jwt_required()`
  + rol `admin` (`app/api.py`). El primer admin se crea vía
  `flask --app run create-admin` (`app/cli.py`), sin pasar por la API — no
  toca disco, así que funciona incluso con el contenedor `read_only: true`.
  Verificado en vivo: registro sin token → `401`; con un usuario normal →
  `403`; con el admin recién creado por CLI → `201`, y ese usuario normal
  sigue pudiendo usar clientes/pedidos con normalidad.
