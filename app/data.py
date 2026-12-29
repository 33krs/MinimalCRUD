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
    operaciones dependientes (p. ej. descontar stock y registrar una venta)
    se ejecuten todas o ninguna.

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


class StockInsuficiente(Exception):
    """Se levanta dentro de una transacción de venta cuando un producto no
    tiene stock suficiente. La capa REST la traduce a 409."""

    def __init__(self, producto_id, nombre, disponible, solicitado):
        self.producto_id = producto_id
        self.nombre = nombre
        self.disponible = disponible
        self.solicitado = solicitado
        super().__init__(
            f"Stock insuficiente para '{nombre}': disponible {disponible}, solicitado {solicitado}"
        )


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


def crear_cliente(nombre, rut, email, telefono, direccion):
    with transaction() as cur:
        cur.execute(
            """INSERT INTO clientes (nombre, rut, email, telefono, direccion)
               VALUES (%s, %s, %s, %s, %s)""",
            (nombre, rut, email, telefono, direccion),
        )
        return cur.lastrowid


def actualizar_cliente(cliente_id, nombre, rut, email, telefono, direccion):
    with transaction() as cur:
        cur.execute(
            """UPDATE clientes SET nombre = %s, rut = %s, email = %s, telefono = %s, direccion = %s
               WHERE id = %s""",
            (nombre, rut, email, telefono, direccion, cliente_id),
        )
        return cur.rowcount


def eliminar_cliente(cliente_id):
    with transaction() as cur:
        cur.execute("DELETE FROM clientes WHERE id = %s", (cliente_id,))
        return cur.rowcount


def obtener_historial_cliente(cliente_id, limit=50):
    with transaction() as cur:
        cur.execute(
            "SELECT * FROM ventas WHERE cliente_id = %s ORDER BY fecha DESC, id DESC LIMIT %s",
            (cliente_id, limit),
        )
        return cur.fetchall()


# --------------------------------------------------------------- etiquetas --

def _obtener_o_crear_etiqueta(cur, nombre):
    cur.execute("INSERT IGNORE INTO etiquetas (nombre) VALUES (%s)", (nombre,))
    cur.execute("SELECT id FROM etiquetas WHERE nombre = %s", (nombre,))
    return cur.fetchone()["id"]


def _reemplazar_etiquetas(cur, producto_id, nombres):
    """Mismo patrón 'borrar e insertar' que ya usaba actualizar_pedido con
    los items: opera sobre el cursor de una transacción ya abierta por
    quien llama (crear_producto / actualizar_producto), no abre la suya."""
    cur.execute("DELETE FROM producto_etiquetas WHERE producto_id = %s", (producto_id,))
    for nombre in dict.fromkeys(n.strip().lower() for n in nombres if n.strip()):
        etiqueta_id = _obtener_o_crear_etiqueta(cur, nombre)
        cur.execute(
            "INSERT IGNORE INTO producto_etiquetas (producto_id, etiqueta_id) VALUES (%s, %s)",
            (producto_id, etiqueta_id),
        )


def _con_lista_etiquetas(producto):
    if producto is not None:
        producto["etiquetas"] = producto["etiquetas"].split(",") if producto["etiquetas"] else []
    return producto


# --------------------------------------------------------------- productos --

_SELECT_PRODUCTOS = """
    SELECT p.*, GROUP_CONCAT(e.nombre ORDER BY e.nombre SEPARATOR ',') AS etiquetas
    FROM productos p
    LEFT JOIN producto_etiquetas pe ON pe.producto_id = p.id
    LEFT JOIN etiquetas e ON e.id = pe.etiqueta_id
"""


def listar_productos(limit=20, offset=0, etiqueta=None, busqueda=None):
    with transaction() as cur:
        query = _SELECT_PRODUCTOS
        condiciones = []
        params = []
        if etiqueta:
            condiciones.append(
                """p.id IN (
                    SELECT pe2.producto_id FROM producto_etiquetas pe2
                    JOIN etiquetas e2 ON e2.id = pe2.etiqueta_id
                    WHERE e2.nombre = %s
                )"""
            )
            params.append(etiqueta)
        if busqueda:
            condiciones.append("(p.nombre LIKE %s OR p.codigo LIKE %s)")
            comodin = f"%{busqueda}%"
            params += [comodin, comodin]
        if condiciones:
            query += " WHERE " + " AND ".join(condiciones)
        query += " GROUP BY p.id ORDER BY p.id DESC LIMIT %s OFFSET %s"
        params += [limit, offset]
        cur.execute(query, tuple(params))
        return [_con_lista_etiquetas(p) for p in cur.fetchall()]


def listar_etiquetas():
    with transaction() as cur:
        cur.execute("SELECT nombre FROM etiquetas ORDER BY nombre")
        return [fila["nombre"] for fila in cur.fetchall()]


def obtener_producto(producto_id):
    with transaction() as cur:
        cur.execute(_SELECT_PRODUCTOS + " WHERE p.id = %s GROUP BY p.id", (producto_id,))
        return _con_lista_etiquetas(cur.fetchone())


def crear_producto(codigo, nombre, descripcion, precio, stock, imagen_filename, etiquetas):
    with transaction() as cur:
        cur.execute(
            """INSERT INTO productos (codigo, nombre, descripcion, precio, stock, imagen_filename)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (codigo, nombre, descripcion, precio, stock, imagen_filename),
        )
        producto_id = cur.lastrowid
        if stock > 0:
            cur.execute(
                """INSERT INTO movimientos_stock (producto_id, tipo, cantidad, motivo)
                   VALUES (%s, 'compra', %s, %s)""",
                (producto_id, stock, "Stock inicial al crear el producto"),
            )
        _reemplazar_etiquetas(cur, producto_id, etiquetas)
        return producto_id


def actualizar_producto(producto_id, codigo, nombre, descripcion, precio, imagen_filename, etiquetas):
    """No toca `stock` a propósito: el stock solo cambia vía crear_compra /
    crear_venta / eliminar_venta, para que movimientos_stock sea SIEMPRE la
    explicación completa de cómo llegó el inventario a su número actual."""
    with transaction() as cur:
        cur.execute(
            """UPDATE productos SET codigo = %s, nombre = %s, descripcion = %s, precio = %s,
               imagen_filename = %s WHERE id = %s""",
            (codigo, nombre, descripcion, precio, imagen_filename, producto_id),
        )
        if cur.rowcount == 0:
            return 0
        _reemplazar_etiquetas(cur, producto_id, etiquetas)
        return 1


def eliminar_producto(producto_id):
    with transaction() as cur:
        cur.execute("DELETE FROM productos WHERE id = %s", (producto_id,))
        return cur.rowcount


# ---------------------------------------------------------- movimientos_stock --

def crear_compra(producto_id, cantidad, motivo, fecha=None):
    with transaction() as cur:
        cur.execute("UPDATE productos SET stock = stock + %s WHERE id = %s", (cantidad, producto_id))
        if cur.rowcount == 0:
            return None
        cur.execute(
            """INSERT INTO movimientos_stock (producto_id, tipo, cantidad, motivo, fecha)
               VALUES (%s, 'compra', %s, %s, COALESCE(%s, CURDATE()))""",
            (producto_id, cantidad, motivo, fecha),
        )
        return cur.lastrowid


def listar_movimientos_producto(producto_id, limit=50):
    with transaction() as cur:
        cur.execute(
            """SELECT * FROM movimientos_stock WHERE producto_id = %s
               ORDER BY creado_en DESC LIMIT %s""",
            (producto_id, limit),
        )
        return cur.fetchall()


# ------------------------------------------------------------------- ventas --

def listar_ventas(limit=20, offset=0):
    with transaction() as cur:
        cur.execute(
            """SELECT v.*, c.nombre AS cliente_nombre
               FROM ventas v JOIN clientes c ON c.id = v.cliente_id
               ORDER BY v.id DESC LIMIT %s OFFSET %s""",
            (limit, offset),
        )
        return cur.fetchall()


def obtener_venta(venta_id):
    with transaction() as cur:
        cur.execute(
            """SELECT v.*, c.nombre AS cliente_nombre, c.rut AS cliente_rut
               FROM ventas v JOIN clientes c ON c.id = v.cliente_id
               WHERE v.id = %s""",
            (venta_id,),
        )
        venta = cur.fetchone()
        if venta is None:
            return None
        cur.execute(
            """SELECT vi.*, p.nombre AS producto_nombre, p.codigo AS producto_codigo
               FROM venta_items vi JOIN productos p ON p.id = vi.producto_id
               WHERE vi.venta_id = %s""",
            (venta_id,),
        )
        venta["items"] = cur.fetchall()
        return venta


def crear_venta(cliente_id, items, fecha=None):
    """items: [{"producto_id": int, "cantidad": int}, ...]. El precio SIEMPRE
    se toma del producto en este momento (nunca de lo que mande el cliente).

    `SELECT ... FOR UPDATE` bloquea la fila del producto hasta el commit,
    para que dos ventas concurrentes del mismo producto no lean ambas
    "stock disponible: 1" y las dos lo descuenten (condición de carrera
    clásica de inventario). Si cualquier item no tiene stock suficiente,
    se levanta StockInsuficiente y TODA la venta (incluida la fila ya
    insertada en `ventas`) se revierte — no queda nada a medias.
    """
    with transaction() as cur:
        cur.execute(
            "INSERT INTO ventas (cliente_id, fecha, total) VALUES (%s, COALESCE(%s, CURDATE()), 0)",
            (cliente_id, fecha),
        )
        venta_id = cur.lastrowid

        total = 0
        for item in items:
            cur.execute(
                "SELECT nombre, precio, stock FROM productos WHERE id = %s FOR UPDATE",
                (item["producto_id"],),
            )
            producto = cur.fetchone()
            if producto is None:
                raise StockInsuficiente(item["producto_id"], "producto desconocido", 0, item["cantidad"])
            if producto["stock"] < item["cantidad"]:
                raise StockInsuficiente(
                    item["producto_id"], producto["nombre"], producto["stock"], item["cantidad"]
                )

            cur.execute(
                "UPDATE productos SET stock = stock - %s WHERE id = %s",
                (item["cantidad"], item["producto_id"]),
            )
            cur.execute(
                """INSERT INTO venta_items (venta_id, producto_id, cantidad, precio_unitario)
                   VALUES (%s, %s, %s, %s)""",
                (venta_id, item["producto_id"], item["cantidad"], producto["precio"]),
            )
            cur.execute(
                """INSERT INTO movimientos_stock (producto_id, tipo, cantidad, motivo, venta_id, fecha)
                   VALUES (%s, 'venta', %s, %s, %s, COALESCE(%s, CURDATE()))""",
                (item["producto_id"], item["cantidad"], f"Venta #{venta_id}", venta_id, fecha),
            )
            total += item["cantidad"] * float(producto["precio"])

        cur.execute("UPDATE ventas SET total = %s WHERE id = %s", (total, venta_id))
        return venta_id


def eliminar_venta(venta_id):
    """Revierte el stock de cada item (con su propio movimiento de
    auditoría) y borra la venta, todo en una sola transacción."""
    with transaction() as cur:
        cur.execute("SELECT id FROM ventas WHERE id = %s FOR UPDATE", (venta_id,))
        if cur.fetchone() is None:
            return 0

        cur.execute("SELECT producto_id, cantidad FROM venta_items WHERE venta_id = %s", (venta_id,))
        for item in cur.fetchall():
            cur.execute(
                "UPDATE productos SET stock = stock + %s WHERE id = %s",
                (item["cantidad"], item["producto_id"]),
            )
            cur.execute(
                """INSERT INTO movimientos_stock (producto_id, tipo, cantidad, motivo)
                   VALUES (%s, 'compra', %s, %s)""",
                (item["producto_id"], item["cantidad"], f"Reversión de venta #{venta_id}"),
            )

        cur.execute("DELETE FROM venta_items WHERE venta_id = %s", (venta_id,))
        cur.execute("DELETE FROM ventas WHERE id = %s", (venta_id,))
        return cur.rowcount


# ---------------------------------------------------------------- dashboard --

def obtener_resumen_dashboard(stock_bajo_umbral):
    with transaction() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM productos")
        total_productos = cur.fetchone()["n"]

        cur.execute("SELECT COUNT(*) AS n FROM productos WHERE stock <= %s", (stock_bajo_umbral,))
        stock_bajo = cur.fetchone()["n"]

        cur.execute("SELECT COUNT(*) AS n FROM clientes")
        total_clientes = cur.fetchone()["n"]

        cur.execute(
            """SELECT COUNT(*) AS cantidad, COALESCE(SUM(total), 0) AS total
               FROM ventas WHERE fecha >= DATE_FORMAT(CURDATE(), '%Y-%m-01')"""
        )
        ventas_mes = cur.fetchone()

        cur.execute(
            """SELECT COUNT(*) AS cantidad, COALESCE(SUM(total), 0) AS total
               FROM ventas WHERE fecha >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)"""
        )
        ventas_semana = cur.fetchone()

        cur.execute("SELECT COALESCE(SUM(precio * stock), 0) AS valor FROM productos")
        valor_inventario = cur.fetchone()["valor"]

        cur.execute(
            """SELECT id, codigo, nombre, stock FROM productos
               WHERE stock <= %s ORDER BY stock ASC, nombre ASC LIMIT 6""",
            (stock_bajo_umbral,),
        )
        productos_stock_bajo = cur.fetchall()

        cur.execute(
            """SELECT v.id, v.fecha, v.total, c.nombre AS cliente_nombre
               FROM ventas v JOIN clientes c ON c.id = v.cliente_id
               ORDER BY v.id DESC LIMIT 6"""
        )
        ventas_recientes = cur.fetchall()

        cur.execute(
            """SELECT p.id, p.codigo, p.nombre, SUM(vi.cantidad) AS unidades_vendidas
               FROM venta_items vi JOIN productos p ON p.id = vi.producto_id
               GROUP BY p.id, p.codigo, p.nombre
               ORDER BY unidades_vendidas DESC LIMIT 5"""
        )
        top_productos = cur.fetchall()

        return {
            "total_productos": total_productos,
            "stock_bajo": stock_bajo,
            "total_clientes": total_clientes,
            "ventas_mes_cantidad": ventas_mes["cantidad"],
            "ventas_mes_total": ventas_mes["total"],
            "ventas_semana_cantidad": ventas_semana["cantidad"],
            "ventas_semana_total": ventas_semana["total"],
            "valor_inventario": valor_inventario,
            "productos_stock_bajo": productos_stock_bajo,
            "ventas_recientes": ventas_recientes,
            "top_productos": top_productos,
        }
