"""Configuración de tests: contra MySQL y Redis reales, sin mocks.

Filosofía: el propio proyecto evita abstracciones (sin ORM); mockear la
base de datos en los tests escondería justo el tipo de bug que ya nos
mordió una vez (una transacción que nunca hacía commit). Así que los tests
de integración hablan con un Percona real, en una base de datos de test
separada que se recrea desde schema.sql en cada sesión de pytest.

Requiere las mismas variables DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/
DB_ROOT_PASSWORD que usa la app (las inyecta docker-compose). SECRET_KEY,
JWT_SECRET_KEY, CORS_ORIGINS y RATELIMIT_STORAGE_URI se fijan aquí mismo
con valores de test deterministas, para que la suite no dependa de los
secretos reales del .env de desarrollo ni de un Redis compartido.
"""
import os
import secrets

os.environ["SECRET_KEY"] = secrets.token_hex(16)
os.environ["JWT_SECRET_KEY"] = secrets.token_hex(16)
os.environ["JWT_EXPIRES_MINUTES"] = "60"
os.environ["CORS_ORIGINS"] = "http://localhost"
os.environ["RATELIMIT_STORAGE_URI"] = "memory://"
os.environ["DB_NAME"] = os.environ.get("TEST_DB_NAME", "microservicio_api_test")

import pymysql  # noqa: E402
import pytest  # noqa: E402

from app import create_app  # noqa: E402
from app.auth import hash_password  # noqa: E402
from app.data import crear_cliente, crear_producto, crear_usuario, get_connection  # noqa: E402

RUT_VALIDO = "12345678-5"  # dígito verificador real (módulo 11), no inventado

_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "..", "schema.sql")
_TABLAS = (
    "movimientos_stock",
    "venta_items",
    "ventas",
    "producto_etiquetas",
    "etiquetas",
    "productos",
    "clientes",
    "usuarios",
)


def _root_connection(database=None):
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        user="root",
        password=os.environ["DB_ROOT_PASSWORD"],
        database=database,
        charset="utf8mb4",
    )


def _sentencias_schema():
    with open(_SCHEMA_PATH, encoding="utf-8") as f:
        sin_comentarios = "\n".join(
            line for line in f.read().splitlines() if not line.strip().startswith("--")
        )
    return [s.strip() for s in sin_comentarios.split(";") if s.strip()]


@pytest.fixture(scope="session", autouse=True)
def _test_database():
    """Recrea la base de datos de test desde cero al arrancar la suite."""
    db_name = os.environ["DB_NAME"]

    con = _root_connection()
    with con.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
        cur.execute(f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4")
        # DB_USER (el usuario con el que corre la app) solo tiene permisos
        # sobre la DB de desarrollo por defecto (MYSQL_DATABASE en
        # docker-compose); hay que concedérselos también en la de test.
        cur.execute(f"GRANT ALL PRIVILEGES ON `{db_name}`.* TO %s", (os.environ["DB_USER"],))
        cur.execute("FLUSH PRIVILEGES")
    con.commit()
    con.close()

    con = _root_connection(database=db_name)
    with con.cursor() as cur:
        for statement in _sentencias_schema():
            cur.execute(statement)
    con.commit()
    con.close()
    yield


@pytest.fixture(autouse=True)
def _tablas_limpias():
    """Vacía todas las tablas antes de cada test: aislamiento real, sin mocks."""
    con = get_connection()
    with con.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        for tabla in _TABLAS:
            cur.execute(f"TRUNCATE TABLE {tabla}")
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
    con.commit()
    con.close()
    yield


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def credenciales():
    return {"nombre": "Usuario Test", "email": "test@example.com", "password": "claveDePrueba123"}


@pytest.fixture
def admin_jwt(client):
    """Crea un admin directamente en la DB (como haría `flask create-admin`,
    sin pasar por la API) y devuelve sus cabeceras de Authorization con JWT."""
    crear_usuario("Admin Test", "admin@example.com", hash_password("claveAdmin123"), "admin")
    resp = client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "claveAdmin123"}
    )
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def usuario_jwt(client, credenciales, admin_jwt):
    """Un admin registra un usuario normal vía la API (flujo real); devuelve
    las cabeceras JWT de ESE usuario normal, no las del admin."""
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    resp = client.post(
        "/api/auth/login", json={"email": credenciales["email"], "password": credenciales["password"]}
    )
    token = resp.get_json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sesion_web(client, credenciales, admin_jwt):
    """Un admin registra un usuario normal y devuelve un test client con
    sesión web iniciada como ESE usuario normal."""
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    pagina = client.get("/login").get_data(as_text=True)
    csrf = pagina.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    client.post(
        "/login",
        data={"email": credenciales["email"], "password": credenciales["password"], "csrf_token": csrf},
    )
    return client


@pytest.fixture
def cliente_id():
    """Crea un cliente de prueba con un RUT real y válido, devuelve su id."""
    return crear_cliente("Cliente Test", RUT_VALIDO, "cliente@example.com", None, None)


@pytest.fixture
def crear_producto_test():
    """Factory fixture: crea un producto con el stock que se le pida y
    devuelve su id. Útil para los tests de ventas/compras que necesitan
    inventario real, no solo un cliente."""

    contador = {"n": 0}

    def _crear(nombre="Producto de prueba", precio=1000, stock=10, etiquetas=None):
        contador["n"] += 1
        codigo = f"TEST-{contador['n']}"
        return crear_producto(codigo, nombre, None, precio, stock, None, etiquetas or [])

    return _crear
