"""Tests de /api/productos/<id>/compras: entradas de stock con historial."""


def test_registrar_compra_incrementa_stock(client, admin_jwt, crear_producto_test):
    producto_id = crear_producto_test(stock=5)

    resp = client.post(
        f"/api/productos/{producto_id}/compras",
        json={"cantidad": 20, "motivo": "Reposición proveedor X"},
        headers=admin_jwt,
    )

    assert resp.status_code == 201
    assert resp.get_json()["stock"] == 25


def test_registrar_compra_requiere_admin(client, usuario_jwt, crear_producto_test):
    producto_id = crear_producto_test(stock=5)
    resp = client.post(
        f"/api/productos/{producto_id}/compras", json={"cantidad": 10}, headers=usuario_jwt
    )
    assert resp.status_code == 403


def test_registrar_compra_producto_inexistente_devuelve_404(client, admin_jwt):
    resp = client.post("/api/productos/999999/compras", json={"cantidad": 10}, headers=admin_jwt)
    assert resp.status_code == 404


def test_registrar_compra_cantidad_invalida_devuelve_400(client, admin_jwt, crear_producto_test):
    producto_id = crear_producto_test(stock=5)
    resp = client.post(
        f"/api/productos/{producto_id}/compras", json={"cantidad": 0}, headers=admin_jwt
    )
    assert resp.status_code == 400


def test_movimientos_quedan_registrados_con_compras_y_ventas(
    client, admin_jwt, usuario_jwt, cliente_id, crear_producto_test
):
    producto_id = crear_producto_test(stock=5)
    client.post(f"/api/productos/{producto_id}/compras", json={"cantidad": 10}, headers=admin_jwt)
    client.post(
        "/api/ventas",
        json={"cliente_id": cliente_id, "items": [{"producto_id": producto_id, "cantidad": 3}]},
        headers=usuario_jwt,
    )

    movimientos = client.get(f"/api/productos/{producto_id}/movimientos", headers=usuario_jwt).get_json()

    # 3 movimientos: el stock inicial al crear (crear_producto_test con
    # stock=5), la compra registrada arriba, y la venta.
    tipos = sorted(m["tipo"] for m in movimientos)
    assert tipos == ["compra", "compra", "venta"]
