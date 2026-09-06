"""Data Layer: conectividad pura y transacciones MySQL/Percona.

Sin ORM ni DTOs: los registros viajan como dicts nativos de Python
(vía DictCursor) desde la base de datos hasta la capa REST/vistas.
Todo SQL usa parámetros posicionales (tuplas) para prevenir inyección SQL.
"""
import os
from contextlib import contextmanager

import pymysql
import pymysql.cursors
from pymysql.constants import CLIENT


def get_connection():
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 3306)),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        # CLIENT_FOUND_ROWS: cur.rowcount refleja filas COINCIDENTES, no
        # solo las modificadas. Sin esto, un UPDATE con los mismos valores
        # devolvería rowcount=0 y la capa REST lo confundiría con un 404.
        client_flag=CLIENT.FOUND_ROWS,
    )


@contextmanager
def transaction():
    """Cursor dentro de una transacción atómica: COMMIT si el bloque termina
    sin excepción, ROLLBACK si se propaga una excepción. Esto garantiza que
    operaciones dependientes (p. ej. borrar items y luego el pedido) se
    ejecuten todas o ninguna.

    Nota: Connection.__exit__ de PyMySQL solo cierra la conexión, no hace
    commit/rollback por sí solo, así que se maneja explícitamente aquí.
    """
    con = get_connection()
    try:
        with con.cursor() as cur:
            yield cur
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


# ---------------------------------------------------------------- usuarios --

def obtener_usuario_por_email(email):
    with transaction() as cur:
        cur.execute("SELECT * FROM usuarios WHERE email = %s", (email,))
        return cur.fetchone()


def crear_usuario(nombre, email, password_hash, rol="user"):
    with transaction() as cur:
        cur.execute(
            "INSERT INTO usuarios (nombre, email, password_hash, rol) VALUES (%s, %s, %s, %s)",
            (nombre, email, password_hash, rol),
        )
        return cur.lastrowid


def obtener_usuario(usuario_id):
    with transaction() as cur:
        cur.execute("SELECT * FROM usuarios WHERE id = %s", (usuario_id,))
        return cur.fetchone()


# ---------------------------------------------------------------- clientes --

def listar_clientes(limit=20, offset=0):
    with transaction() as cur:
        cur.execute(
            "SELECT * FROM clientes ORDER BY id DESC LIMIT %s OFFSET %s",
            (limit, offset),
        )
        return cur.fetchall()


def obtener_cliente(cliente_id):
    with transaction() as cur:
        cur.execute("SELECT * FROM clientes WHERE id = %s", (cliente_id,))
        return cur.fetchone()


def crear_cliente(nombre, email, telefono, direccion):
    with transaction() as cur:
        cur.execute(
            "INSERT INTO clientes (nombre, email, telefono, direccion) VALUES (%s, %s, %s, %s)",
            (nombre, email, telefono, direccion),
        )
        return cur.lastrowid


def actualizar_cliente(cliente_id, nombre, email, telefono, direccion):
    with transaction() as cur:
        cur.execute(
            """UPDATE clientes SET nombre = %s, email = %s, telefono = %s, direccion = %s
               WHERE id = %s""",
            (nombre, email, telefono, direccion, cliente_id),
        )
        return cur.rowcount


def eliminar_cliente(cliente_id):
    with transaction() as cur:
        cur.execute("DELETE FROM clientes WHERE id = %s", (cliente_id,))
        return cur.rowcount


# ---------------------------------------------------------------- pedidos ---

def listar_pedidos(limit=20, offset=0):
    with transaction() as cur:
        cur.execute(
            """SELECT p.*, c.nombre AS cliente_nombre
               FROM pedidos p JOIN clientes c ON c.id = p.cliente_id
               ORDER BY p.id DESC LIMIT %s OFFSET %s""",
            (limit, offset),
        )
        return cur.fetchall()


def obtener_pedido(pedido_id):
    with transaction() as cur:
        cur.execute(
            """SELECT p.*, c.nombre AS cliente_nombre
               FROM pedidos p JOIN clientes c ON c.id = p.cliente_id
               WHERE p.id = %s""",
            (pedido_id,),
        )
        pedido = cur.fetchone()
        if pedido is None:
            return None
        cur.execute("SELECT * FROM pedido_items WHERE pedido_id = %s", (pedido_id,))
        pedido["items"] = cur.fetchall()
        return pedido


def crear_pedido(cliente_id, estado, items):
    """Inserta el pedido y sus items en una única transacción atómica."""
    total = sum(item["cantidad"] * item["precio_unitario"] for item in items)
    with transaction() as cur:
        cur.execute(
            "INSERT INTO pedidos (cliente_id, estado, total) VALUES (%s, %s, %s)",
            (cliente_id, estado, total),
        )
        pedido_id = cur.lastrowid
        for item in items:
            cur.execute(
                """INSERT INTO pedido_items (pedido_id, producto, cantidad, precio_unitario)
                   VALUES (%s, %s, %s, %s)""",
                (pedido_id, item["producto"], item["cantidad"], item["precio_unitario"]),
            )
        return pedido_id


def actualizar_pedido(pedido_id, estado, items):
    """Reemplaza estado + items del pedido de forma atómica (borra items previos)."""
    total = sum(item["cantidad"] * item["precio_unitario"] for item in items)
    with transaction() as cur:
        cur.execute(
            "UPDATE pedidos SET estado = %s, total = %s WHERE id = %s",
            (estado, total, pedido_id),
        )
        if cur.rowcount == 0:
            return 0
        cur.execute("DELETE FROM pedido_items WHERE pedido_id = %s", (pedido_id,))
        for item in items:
            cur.execute(
                """INSERT INTO pedido_items (pedido_id, producto, cantidad, precio_unitario)
                   VALUES (%s, %s, %s, %s)""",
                (pedido_id, item["producto"], item["cantidad"], item["precio_unitario"]),
            )
        return 1


def eliminar_pedido(pedido_id):
    """Borra ítems y luego el pedido en una sola transacción con rollback
    automático si cualquiera de los dos pasos falla."""
    with transaction() as cur:
        cur.execute("DELETE FROM pedido_items WHERE pedido_id = %s", (pedido_id,))
        cur.execute("DELETE FROM pedidos WHERE id = %s", (pedido_id,))
        return cur.rowcount
