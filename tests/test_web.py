"""Tests de la View Layer: sesión de servidor, CSRF y patrón Post/Redirect/Get."""


def test_pagina_protegida_sin_sesion_redirige_a_login(client):
    resp = client.get("/clientes")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_login_web_con_csrf_redirige_a_clientes(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    pagina = client.get("/login").get_data(as_text=True)
    csrf = pagina.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]

    resp = client.post(
        "/login",
        data={"email": credenciales["email"], "password": credenciales["password"], "csrf_token": csrf},
    )

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/clientes")


def test_login_web_sin_csrf_token_es_rechazado(client, credenciales, admin_jwt):
    client.post("/api/auth/register", json=credenciales, headers=admin_jwt)
    resp = client.post(
        "/login", data={"email": credenciales["email"], "password": credenciales["password"]}
    )
    assert resp.status_code == 400


def test_crear_cliente_web_prg_y_aparece_en_listado(sesion_web):
    resp = sesion_web.get("/clientes/nuevo").get_data(as_text=True)
    csrf = resp.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]

    resp = sesion_web.post(
        "/clientes/nuevo",
        data={"nombre": "Cliente Web", "email": "web@demo.com", "csrf_token": csrf},
    )
    assert resp.status_code == 302  # Post/Redirect/Get, no re-renderiza el form

    listado = sesion_web.get(resp.headers["Location"]).get_data(as_text=True)
    assert "Cliente Web" in listado


def test_logout_borra_la_sesion(sesion_web):
    pagina = sesion_web.get("/clientes").get_data(as_text=True)
    csrf = pagina.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]

    sesion_web.post("/logout", data={"csrf_token": csrf})

    resp = sesion_web.get("/clientes")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]
