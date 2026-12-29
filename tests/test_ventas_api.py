"""Tests de /api/ventas: la parte más importante del módulo de inventario.

Estos tests son deliberadamente los más estrictos de toda la suite: una
venta descuenta stock real, y si algo falla a mitad de camino no debe
quedar nada a medias (ni la venta, ni los items, ni el stock descontado).
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock

import app.data as data



def _crear_venta(client, headers, cliente_id, items):
    return client.post("/api/ventas", json={"cliente_id": cliente_id, "items": items}, headers=headers)


def test_crear_venta_descuenta_stock_y_calcula_total(client, usuario_jwt, cliente_id, crear_producto_test):
    producto_id = crear_producto_test(precio=1000, stock=10)

    resp = _crear_venta(client, usuario_jwt, cliente_id, [{"producto_id": producto_id, "cantidad": 3}])

    assert resp.status_code == 201
    body = resp.get_json()
    assert float(body["total"]) == 3000.0

    producto = client.get(f"/api/productos/{producto_id}", headers=usuario_jwt).get_json()
    assert producto["stock"] == 7


def test_vender_exactamente_el_stock_disponible_lo_deja_en_cero(
    client, usuario_jwt, cliente_id, crear_producto_test
):
    producto_id = crear_producto_test(stock=5)

    resp = _crear_venta(client, usuario_jwt, cliente_id, [{"producto_id": producto_id, "cantidad": 5}])

    assert resp.status_code == 201
    producto = client.get(f"/api/productos/{producto_id}", headers=usuario_jwt).get_json()
    assert producto["stock"] == 0


def test_vender_una_unidad_mas_del_stock_falla_409_sin_dejar_nada_a_medias(
    client, usuario_jwt, cliente_id, crear_producto_test
):
    producto_id = crear_producto_test(stock=5)

    resp = _crear_venta(client, usuario_jwt, cliente_id, [{"producto_id": producto_id, "cantidad": 6}])

    assert resp.status_code == 409
    body = resp.get_json()
    assert body["disponible"] == 5
    assert body["solicitado"] == 6

    # Nada debe haber cambiado: ni el stock, ni debe existir la venta.
    producto = client.get(f"/api/productos/{producto_id}", headers=usuario_jwt).get_json()
    assert producto["stock"] == 5
    assert client.get("/api/ventas", headers=usuario_jwt).get_json() == []


def test_venta_con_un_item_sin_stock_revierte_toda_la_venta(
    client, usuario_jwt, cliente_id, crear_producto_test
):
    """Dos items, uno con stock de sobra y otro sin stock suficiente: la
    venta completa debe fallar, incluido el item que sí tenía stock."""
    producto_ok = crear_producto_test(nombre="Con stock", stock=100)
    producto_sin_stock = crear_producto_test(nombre="Sin stock", stock=1)

    resp = _crear_venta(
        client,
        usuario_jwt,
        cliente_id,
        [
            {"producto_id": producto_ok, "cantidad": 5},
            {"producto_id": producto_sin_stock, "cantidad": 10},
        ],
    )

    assert resp.status_code == 409
    producto_ok_actual = client.get(f"/api/productos/{producto_ok}", headers=usuario_jwt).get_json()
    assert producto_ok_actual["stock"] == 100  # no se tocó, pese a que sí tenía stock


def test_crear_venta_cliente_inexistente_devuelve_400(client, usuario_jwt, crear_producto_test):
    producto_id = crear_producto_test(stock=5)
    resp = _crear_venta(client, usuario_jwt, 999999, [{"producto_id": producto_id, "cantidad": 1}])
    assert resp.status_code == 400


def test_crear_venta_sin_items_devuelve_400(client, usuario_jwt, cliente_id):
    resp = _crear_venta(client, usuario_jwt, cliente_id, [])
    assert resp.status_code == 400


def test_precio_de_venta_es_snapshot_no_cambia_si_el_producto_cambia_despues(
    client, usuario_jwt, admin_jwt, cliente_id, crear_producto_test
):
    producto_id = crear_producto_test(precio=1000, stock=10)
    venta_id = _crear_venta(
        client, usuario_jwt, cliente_id, [{"producto_id": producto_id, "cantidad": 1}]
    ).get_json()["id"]

    resp_put = client.put(
        f"/api/productos/{producto_id}",
        data={"codigo": "TEST-X", "nombre": "Cambiado", "precio": "5000", "etiquetas": ""},
        headers=admin_jwt,
    )
    assert resp_put.status_code == 200  # confirma que el precio SÍ cambió en el producto

    venta = client.get(f"/api/ventas/{venta_id}", headers=usuario_jwt).get_json()
    assert float(venta["items"][0]["precio_unitario"]) == 1000.0


def test_eliminar_venta_restaura_stock(client, usuario_jwt, admin_jwt, cliente_id, crear_producto_test):
    producto_id = crear_producto_test(stock=10)
    venta_id = _crear_venta(
        client, usuario_jwt, cliente_id, [{"producto_id": producto_id, "cantidad": 4}]
    ).get_json()["id"]

    resp = client.delete(f"/api/ventas/{venta_id}", headers=admin_jwt)

    assert resp.status_code == 204
    producto = client.get(f"/api/productos/{producto_id}", headers=usuario_jwt).get_json()
    assert producto["stock"] == 10
    assert client.get(f"/api/ventas/{venta_id}", headers=usuario_jwt).status_code == 404


def test_eliminar_venta_concurrentemente_restaura_stock_una_sola_vez(
    cliente_id, crear_producto_test, monkeypatch
):
    producto_id = crear_producto_test(stock=10)
    venta_id = data.crear_venta(cliente_id, [{"producto_id": producto_id, "cantidad": 4}])
    conexiones = set()
    conexiones_lock = Lock()
    ambas_conectadas = Barrier(2)
    get_connection = data.get_connection

    def conexion_sincronizada():
        conexion = get_connection()
        with conexiones_lock:
            conexiones.add(id(conexion))
        ambas_conectadas.wait(timeout=10)
        return conexion

    monkeypatch.setattr(data, "get_connection", conexion_sincronizada)
    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(data.eliminar_venta, (venta_id, venta_id)))

    monkeypatch.undo()
    assert len(conexiones) == 2
    assert sorted(resultados) == [0, 1]
    with data.transaction() as cur:
        cur.execute("SELECT stock FROM productos WHERE id = %s", (producto_id,))
        assert cur.fetchone()["stock"] == 10
        cur.execute(
            "SELECT COUNT(*) AS n FROM movimientos_stock WHERE motivo = %s",
            (f"Reversión de venta #{venta_id}",),
        )
        assert cur.fetchone()["n"] == 1


def test_eliminar_venta_requiere_admin(client, usuario_jwt, cliente_id, crear_producto_test):
    producto_id = crear_producto_test(stock=10)
    venta_id = _crear_venta(
        client, usuario_jwt, cliente_id, [{"producto_id": producto_id, "cantidad": 1}]
    ).get_json()["id"]

    resp = client.delete(f"/api/ventas/{venta_id}", headers=usuario_jwt)
    assert resp.status_code == 403
