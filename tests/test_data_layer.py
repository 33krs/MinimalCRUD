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
    crear_pedido,
    eliminar_pedido,
    obtener_cliente,
    obtener_pedido,
    transaction,
)


def test_commit_persiste_realmente():
    cliente_id = crear_cliente("Ana", "ana@example.com", None, None)

    # obtener_cliente abre una CONEXIÓN NUEVA: si el commit no ocurrió de
    # verdad, esta lectura no vería la fila (o vería una tabla vacía).
    cliente = obtener_cliente(cliente_id)

    assert cliente is not None
    assert cliente["nombre"] == "Ana"


def test_rollback_ante_excepcion_no_deja_nada_a_medias():
    with pytest.raises(RuntimeError):
        with transaction() as cur:
            cur.execute(
                "INSERT INTO clientes (nombre, email) VALUES (%s, %s)",
                ("No debería persistir", "rollback@example.com"),
            )
            raise RuntimeError("fallo simulado a mitad de la transacción")

    with transaction() as cur:
        cur.execute("SELECT * FROM clientes WHERE email = %s", ("rollback@example.com",))
        assert cur.fetchone() is None


def test_crear_pedido_calcula_total_e_inserta_items_atomicamente():
    cliente_id = crear_cliente("Bruno", "bruno@example.com", None, None)
    items = [
        {"producto": "Teclado", "cantidad": 2, "precio_unitario": 25.5},
        {"producto": "Mouse", "cantidad": 1, "precio_unitario": 15},
    ]

    pedido_id = crear_pedido(cliente_id, "pendiente", items)
    pedido = obtener_pedido(pedido_id)

    assert float(pedido["total"]) == 66.0
    assert len(pedido["items"]) == 2


def test_eliminar_pedido_borra_items_y_pedido_en_una_sola_transaccion():
    cliente_id = crear_cliente("Carla", "carla@example.com", None, None)
    pedido_id = crear_pedido(
        cliente_id, "pendiente", [{"producto": "Monitor", "cantidad": 1, "precio_unitario": 199.99}]
    )

    filas_borradas = eliminar_pedido(pedido_id)

    assert filas_borradas == 1
    assert obtener_pedido(pedido_id) is None

    with transaction() as cur:
        cur.execute("SELECT * FROM pedido_items WHERE pedido_id = %s", (pedido_id,))
        assert cur.fetchone() is None
