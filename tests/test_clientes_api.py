"""Tests de /api/clientes: CRUD, validación de payloads y protección FK."""


def _crear_cliente(client, headers, **overrides):
    payload = {"nombre": "Cliente Demo", "email": "cliente@demo.com", "telefono": "555-1234"}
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
    resp = client.post("/api/clientes", json={"email": "sinnombre@demo.com"}, headers=usuario_jwt)
    assert resp.status_code == 400


def test_actualizar_cliente(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    resp = client.put(
        f"/api/clientes/{cliente_id}",
        json={"nombre": "Nombre Actualizado", "email": "cliente@demo.com"},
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
        json={"nombre": "Cliente Demo", "email": "cliente@demo.com", "telefono": "555-1234"},
        headers=usuario_jwt,
    )
    assert resp.status_code == 200


def test_actualizar_cliente_inexistente_devuelve_404(client, usuario_jwt):
    resp = client.put(
        "/api/clientes/999999", json={"nombre": "X", "email": "x@x.com"}, headers=usuario_jwt
    )
    assert resp.status_code == 404


def test_eliminar_cliente(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    resp = client.delete(f"/api/clientes/{cliente_id}", headers=usuario_jwt)
    assert resp.status_code == 204
    assert client.get(f"/api/clientes/{cliente_id}", headers=usuario_jwt).status_code == 404


def test_eliminar_cliente_con_pedidos_devuelve_409(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt).get_json()["id"]
    client.post(
        "/api/pedidos",
        json={"cliente_id": cliente_id, "items": [{"producto": "X", "cantidad": 1, "precio_unitario": 10}]},
        headers=usuario_jwt,
    )
    resp = client.delete(f"/api/clientes/{cliente_id}", headers=usuario_jwt)
    assert resp.status_code == 409
