"""Tests de /api/clientes: CRUD, validación de payloads, RUT y protección FK."""

RUT_VALIDO = "12345678-5"  # dígito verificador real (módulo 11), no inventado


def _crear_cliente(client, headers, **overrides):
    payload = {"nombre": "Cliente Demo", "rut": RUT_VALIDO, "email": "cliente@demo.com", "telefono": "555-1234"}
    payload.update(overrides)
    return client.post("/api/clientes", json=payload, headers=headers)


def test_crear_y_obtener_cliente(client, usuario_jwt):
    resp = _crear_cliente(client, usuario_jwt)
    assert resp.status_code == 201
    cliente_id = resp.get_json()["id"]

    resp = client.get(f"/api/clientes/{cliente_id}", headers=usuario_jwt)
    assert resp.status_code == 200
    assert resp.get_json()["email"] == "cliente@demo.com"


def test_crear_cliente_sin_nombre_devuelve_400(client, usuario_jwt):
    resp = client.post(
        "/api/clientes", json={"rut": RUT_VALIDO, "email": "sinnombre@demo.com"}, headers=usuario_jwt
    )
    assert resp.status_code == 400


def test_crear_cliente_rut_invalido_devuelve_400(client, usuario_jwt):
    resp = client.post(
        "/api/clientes",
        json={"nombre": "X", "rut": "11111111-2", "email": "x@demo.com"},  # dígito verificador real es -1
        headers=usuario_jwt,
    )
    assert resp.status_code == 400


def test_crear_cliente_rut_duplicado_devuelve_409(client, usuario_jwt):
    _crear_cliente(client, usuario_jwt)
    resp = _crear_cliente(client, usuario_jwt, email="otro@demo.com")
    assert resp.status_code == 409


def test_actualizar_cliente(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    resp = client.put(
        f"/api/clientes/{cliente_id}",
        json={"nombre": "Nombre Actualizado", "rut": RUT_VALIDO, "email": "cliente@demo.com"},
        headers=usuario_jwt,
    )
    assert resp.status_code == 200
    assert resp.get_json()["nombre"] == "Nombre Actualizado"


def test_actualizar_cliente_con_mismos_valores_no_da_404(client, usuario_jwt):
    """Regresión: sin CLIENT_FOUND_ROWS, un UPDATE que no cambia nada
    devuelve rowcount=0 y la API lo confundía con un 404."""
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    resp = client.put(
        f"/api/clientes/{cliente_id}",
        json={"nombre": "Cliente Demo", "rut": RUT_VALIDO, "email": "cliente@demo.com", "telefono": "555-1234"},
        headers=usuario_jwt,
    )
    assert resp.status_code == 200


def test_actualizar_cliente_inexistente_devuelve_404(client, usuario_jwt):
    resp = client.put(
        "/api/clientes/999999",
        json={"nombre": "X", "rut": RUT_VALIDO, "email": "x@x.com"},
        headers=usuario_jwt,
    )
    assert resp.status_code == 404


def test_eliminar_cliente(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    resp = client.delete(f"/api/clientes/{cliente_id}", headers=usuario_jwt)
    assert resp.status_code == 204
    assert client.get(f"/api/clientes/{cliente_id}", headers=usuario_jwt).status_code == 404


def test_eliminar_cliente_con_ventas_devuelve_409(client, usuario_jwt, crear_producto_test):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    producto_id = crear_producto_test(stock=5)
    client.post(
        "/api/ventas",
        json={"cliente_id": cliente_id, "items": [{"producto_id": producto_id, "cantidad": 1}]},
        headers=usuario_jwt,
    )
    resp = client.delete(f"/api/clientes/{cliente_id}", headers=usuario_jwt)
    assert resp.status_code == 409


def test_historial_cliente(client, usuario_jwt, crear_producto_test):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    producto_id = crear_producto_test(stock=5)
    client.post(
        "/api/ventas",
        json={"cliente_id": cliente_id, "items": [{"producto_id": producto_id, "cantidad": 2}]},
        headers=usuario_jwt,
    )
    resp = client.get(f"/api/clientes/{cliente_id}/historial", headers=usuario_jwt)
    assert resp.status_code == 200
    assert len(resp.get_json()) == 1
