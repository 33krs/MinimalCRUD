"""Tests de /api/auth: login (público) y registro (solo admin), con los
casos de seguridad clave."""


def test_registro_sin_jwt_es_rechazado(client, credenciales):
    resp = client.post("/api/auth/register", json=credenciales)
    assert resp.status_code == 401


def test_registro_con_usuario_no_admin_es_rechazado(client, usuario_jwt):
    resp = client.post(
        "/api/auth/register",
        json={"nombre": "Otro", "email": "otro@example.com", "password": "claveDePrueba123"},
        headers=usuario_jwt,
    )
    assert resp.status_code == 403


def test_registro_con_admin_es_exitoso(client, credenciales, admin_jwt):
    resp = client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    assert resp.status_code == 201
    assert resp.get_json()["email"] == credenciales["email"]
    assert resp.get_json()["rol"] == "user"


def test_registro_password_corta_es_rechazada(client, credenciales, admin_jwt):
    credenciales["password"] = "corta"
    resp = client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    assert resp.status_code == 400


def test_registro_campos_faltantes_devuelve_400(client, admin_jwt):
    resp = client.post("/api/auth/register", json={"email": "solo@email.com"}, headers=admin_jwt)
    assert resp.status_code == 400
    assert "errors" in resp.get_json()


def test_registro_email_duplicado_devuelve_409(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    resp = client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    assert resp.status_code == 409


def test_registro_puede_crear_otro_admin(client, admin_jwt):
    resp = client.post(
        "/api/auth/register",
        json={"nombre": "Otro Admin", "email": "otroadmin@example.com", "password": "claveDePrueba123", "rol": "admin"},
        headers=admin_jwt,
    )
    assert resp.status_code == 201
    assert resp.get_json()["rol"] == "admin"


def test_registro_rol_invalido_devuelve_400(client, admin_jwt):
    resp = client.post(
        "/api/auth/register",
        json={"nombre": "X", "email": "x@x.com", "password": "claveDePrueba123", "rol": "superadmin"},
        headers=admin_jwt,
    )
    assert resp.status_code == 400


def test_login_exitoso_devuelve_jwt(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    resp = client.post(
        "/api/auth/login", json={"email": credenciales["email"], "password": credenciales["password"]}
    )
    assert resp.status_code == 200
    assert resp.get_json()["access_token"]


def test_login_password_incorrecta_devuelve_401(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    resp = client.post("/api/auth/login", json={"email": credenciales["email"], "password": "otraClave"})
    assert resp.status_code == 401


def test_login_email_inexistente_devuelve_401_no_404(client):
    """No debe distinguir entre 'no existe' y 'password mala': evita
    enumeración de usuarios."""
    resp = client.post("/api/auth/login", json={"email": "fantasma@example.com", "password": "loquesea"})
    assert resp.status_code == 401


def test_endpoint_protegido_sin_token_devuelve_401(client):
    resp = client.get("/api/clientes")
    assert resp.status_code == 401


def test_endpoint_protegido_con_token_valido_funciona(client, usuario_jwt):
    resp = client.get("/api/clientes", headers=usuario_jwt)
    assert resp.status_code == 200
