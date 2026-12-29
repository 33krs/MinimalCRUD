"""Tests de la capa de datos: transacciones atómicas contra MySQL real.

test_commit_persiste_realmente y test_rollback_ante_excepcion son tests de
regresión directos del bug encontrado en desarrollo: pymysql.Connection
.__exit__ solo cierra la conexión, no hace commit por sí solo. Sin un test
que reabra una conexión nueva y confirme que los datos siguen ahí, ese bug
(cualquier escritura se perdía silenciosamente) podía volver a colarse.
"""
import pytest

from app.data import (
    crear_cliente,
    crear_producto,
    crear_venta,
    eliminar_venta,
    obtener_cliente,
    obtener_resumen_dashboard,
    obtener_venta,
    transaction,
)

RUT_VALIDO = "12345678-5"  # dígito verificador real (módulo 11), no inventado


def test_commit_persiste_realmente():
    cliente_id = crear_cliente("Ana", RUT_VALIDO, "ana@example.com", None, None)

    # obtener_cliente abre una CONEXIÓN NUEVA: si el commit no ocurrió de
    # verdad, esta lectura no vería la fila (o vería una tabla vacía).
    cliente = obtener_cliente(cliente_id)

    assert cliente is not None
    assert cliente["nombre"] == "Ana"


def test_rollback_ante_excepcion_no_deja_nada_a_medias():
    with pytest.raises(RuntimeError):
        with transaction() as cur:
            cur.execute(
                "INSERT INTO clientes (nombre, rut, email) VALUES (%s, %s, %s)",
                ("No debería persistir", RUT_VALIDO, "rollback@example.com"),
            )
            raise RuntimeError("fallo simulado a mitad de la transacción")

    with transaction() as cur:
        cur.execute("SELECT * FROM clientes WHERE email = %s", ("rollback@example.com",))
        assert cur.fetchone() is None


def test_crear_venta_calcula_total_e_inserta_items_atomicamente():
    cliente_id = crear_cliente("Bruno", RUT_VALIDO, "bruno@example.com", None, None)
    producto_id = crear_producto("TECL-1", "Teclado", None, 25.5, 10, None, [])

    venta_id = crear_venta(cliente_id, [{"producto_id": producto_id, "cantidad": 2}])
    venta = obtener_venta(venta_id)

    assert float(venta["total"]) == 51.0
    assert len(venta["items"]) == 1


def test_eliminar_venta_borra_items_y_venta_en_una_sola_transaccion():
    cliente_id = crear_cliente("Carla", RUT_VALIDO, "carla@example.com", None, None)
    producto_id = crear_producto("MON-1", "Monitor", None, 199.99, 5, None, [])
    venta_id = crear_venta(cliente_id, [{"producto_id": producto_id, "cantidad": 1}])

    filas_borradas = eliminar_venta(venta_id)

    assert filas_borradas == 1
    assert obtener_venta(venta_id) is None

    with transaction() as cur:
        cur.execute("SELECT * FROM venta_items WHERE venta_id = %s", (venta_id,))
        assert cur.fetchone() is None


def test_resumen_dashboard_agrega_correctamente():
    cliente_id = crear_cliente("Dana", RUT_VALIDO, "dana@example.com", None, None)
    # uno con stock alto (no debe salir en "stock bajo") y otro con stock 1
    con_stock = crear_producto("STK-1", "Con stock", None, 100, 50, None, [])
    poco_stock = crear_producto("STK-2", "Con poco stock", None, 200, 1, None, [])

    crear_venta(cliente_id, [{"producto_id": con_stock, "cantidad": 3}])
    crear_venta(cliente_id, [{"producto_id": poco_stock, "cantidad": 1}])

    resumen = obtener_resumen_dashboard(stock_bajo_umbral=5)

    assert resumen["total_productos"] == 2
    assert resumen["stock_bajo"] == 1
    assert resumen["total_clientes"] == 1
    assert resumen["ventas_mes_cantidad"] == 2
    # valor de inventario: (50-3)*100 + (1-1)*200 = 4700
    assert float(resumen["valor_inventario"]) == 4700.0
    assert len(resumen["ventas_recientes"]) == 2
    assert {p["codigo"] for p in resumen["productos_stock_bajo"]} == {"STK-2"}
    assert resumen["top_productos"][0]["codigo"] == "STK-1"  # más unidades vendidas (3 > 1)
