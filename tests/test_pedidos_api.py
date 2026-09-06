"""Tests de /api/pedidos: transacciones multi-tabla vía la capa REST."""


def _crear_cliente(client, headers):
    resp = client.post(
        "/api/clientes", json={"nombre": "Cliente", "email": "c@demo.com"}, headers=headers
    )
    return resp.get_json()["id"]


def test_crear_pedido_calcula_total(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt)
    resp = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente_id,
            "items": [
                {"producto": "Teclado", "cantidad": 2, "precio_unitario": 25.5},
                {"producto": "Mouse", "cantidad": 1, "precio_unitario": 15},
            ],
        },
        headers=usuario_jwt,
    )
    assert resp.status_code == 201
    assert float(resp.get_json()["total"]) == 66.0


def test_crear_pedido_cliente_inexistente_devuelve_400(client, usuario_jwt):
    resp = client.post(
        "/api/pedidos",
        json={"cliente_id": 999999, "items": [{"producto": "X", "cantidad": 1, "precio_unitario": 1}]},
        headers=usuario_jwt,
    )
    assert resp.status_code == 400


def test_crear_pedido_sin_items_devuelve_400(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt)
    resp = client.post("/api/pedidos", json={"cliente_id": cliente_id, "items": []}, headers=usuario_jwt)
    assert resp.status_code == 400


def test_crear_pedido_cantidad_negativa_devuelve_400(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt)
    resp = client.post(
        "/api/pedidos",
        json={
            "cliente_id": cliente_id,
            "items": [{"producto": "X", "cantidad": -1, "precio_unitario": 10}],
        },
        headers=usuario_jwt,
    )
    assert resp.status_code == 400


def test_actualizar_pedido_reemplaza_items(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt)
    pedido_id = client.post(
        "/api/pedidos",
        json={"cliente_id": cliente_id, "items": [{"producto": "A", "cantidad": 1, "precio_unitario": 10}]},
        headers=usuario_jwt,
    ).get_json()["id"]

    resp = client.put(
        f"/api/pedidos/{pedido_id}",
        json={
            "estado": "confirmado",
            "items": [{"producto": "B", "cantidad": 3, "precio_unitario": 5}],
        },
        headers=usuario_jwt,
    )

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["estado"] == "confirmado"
    assert len(body["items"]) == 1
    assert body["items"][0]["producto"] == "B"
    assert float(body["total"]) == 15.0


def test_eliminar_pedido(client, usuario_jwt):
    cliente_id = _crear_cliente(client, usuario_jwt)
    pedido_id = client.post(
        "/api/pedidos",
        json={"cliente_id": cliente_id, "items": [{"producto": "A", "cantidad": 1, "precio_unitario": 10}]},
        headers=usuario_jwt,
    ).get_json()["id"]

    resp = client.delete(f"/api/pedidos/{pedido_id}", headers=usuario_jwt)
    assert resp.status_code == 204
    assert client.get(f"/api/pedidos/{pedido_id}", headers=usuario_jwt).status_code == 404
