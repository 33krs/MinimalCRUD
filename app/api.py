"""REST Layer: endpoints JSON protegidos con JWT (Flask-JWT-Extended).

Cada función delega directamente en el Data Layer; los diccionarios que
devuelve MySQL fluyen tal cual hacia jsonify(), sin DTOs intermedios.
Excepción: los endpoints de escritura de productos aceptan
multipart/form-data (no JSON) porque llevan un archivo de imagen.
"""
from functools import wraps

import pymysql
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt, jwt_required

from . import limiter
from .auth import hash_password, verify_password
from .data import (
    StockInsuficiente,
    actualizar_cliente,
    actualizar_producto,
    crear_cliente,
    crear_compra,
    crear_producto,
    crear_usuario,
    crear_venta,
    eliminar_cliente,
    eliminar_producto,
    eliminar_venta,
    listar_clientes,
    listar_etiquetas,
    listar_movimientos_producto,
    listar_productos,
    listar_ventas,
    obtener_cliente,
    obtener_historial_cliente,
    obtener_producto,
    obtener_usuario_por_email,
    obtener_venta,
)
from .uploads import eliminar_imagen_producto, guardar_imagen_producto
from .utils import normalizar_rut, validar_rut, validate_payload

api_bp = Blueprint("api", __name__)

ROLES_VALIDOS = ("user", "admin")


def admin_required(view):
    """Requiere que el JWT ya validado (usar SIEMPRE junto a @jwt_required(),
    aplicado por encima) pertenezca a un usuario con rol 'admin'."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_jwt().get("rol") != "admin":
            return jsonify({"error": "Requiere rol de administrador"}), 403
        return view(*args, **kwargs)

    return wrapped


def _paginacion():
    settings = current_app.config["SETTINGS"]["app"]["paginacion"]
    try:
        limit = min(int(request.args.get("limit", settings["limite_defecto"])), settings["limite_maximo"])
        offset = max(int(request.args.get("offset", 0)), 0)
    except (TypeError, ValueError):
        limit, offset = settings["limite_defecto"], 0
    return max(limit, 1), offset


# ------------------------------------------------------------------- auth --

@api_bp.route("/auth/register", methods=["POST"])
@limiter.limit("5 per minute")
@jwt_required()
@admin_required
def register():
    """Solo un admin autenticado puede dar de alta usuarios nuevos.

    Para crear el primer admin (cuando todavía no existe ninguno que pueda
    llamar a este endpoint), usa el comando de arranque:
    `flask --app run create-admin`.
    """
    data = request.get_json(silent=True) or {}
    errors = validate_payload(
        data,
        {
            "nombre": {"type": str, "required": True, "max_len": 255},
            "email": {"type": str, "required": True, "max_len": 255},
            "password": {"type": str, "required": True},
        },
    )
    if len(data.get("password", "")) < 8:
        errors.append("'password' debe tener al menos 8 caracteres")
    rol = data.get("rol", "user")
    if rol not in ROLES_VALIDOS:
        errors.append(f"'rol' debe ser uno de {ROLES_VALIDOS}")
    if errors:
        return jsonify({"errors": errors}), 400

    email = data["email"].strip().lower()
    try:
        usuario_id = crear_usuario(data["nombre"].strip(), email, hash_password(data["password"]), rol)
    except pymysql.err.IntegrityError:
        return jsonify({"error": "Ese email ya está registrado"}), 409

    return jsonify({"id": usuario_id, "email": email, "rol": rol}), 201


@api_bp.route("/auth/login", methods=["POST"])
@limiter.limit("5 per minute")
def login():
    data = request.get_json(silent=True) or {}
    errors = validate_payload(
        data,
        {"email": {"type": str, "required": True}, "password": {"type": str, "required": True}},
    )
    if errors:
        return jsonify({"errors": errors}), 400

    usuario = obtener_usuario_por_email(data["email"].strip().lower())
    if not verify_password(data["password"], usuario["password_hash"] if usuario else None):
        return jsonify({"error": "Credenciales inválidas"}), 401

    token = create_access_token(identity=str(usuario["id"]), additional_claims={"rol": usuario["rol"]})
    return jsonify({"access_token": token, "expires_in_minutes": current_app.config["JWT_ACCESS_TOKEN_EXPIRES"].seconds // 60})


# -------------------------------------------------------------- clientes ---

CLIENTE_SCHEMA = {
    "nombre": {"type": str, "required": True, "max_len": 255},
    "rut": {"type": str, "required": True, "max_len": 12},
    "email": {"type": str, "required": True, "max_len": 255},
    "telefono": {"type": str, "required": False, "max_len": 50},
    "direccion": {"type": str, "required": False, "max_len": 255},
}


def _validar_cliente_payload(data):
    errors = validate_payload(data, CLIENTE_SCHEMA)
    if data.get("rut") and not validar_rut(data["rut"]):
        errors.append("'rut' no es válido")
    return errors


@api_bp.route("/clientes", methods=["GET"])
@jwt_required()
def listar_clientes_api():
    limit, offset = _paginacion()
    return jsonify(listar_clientes(limit, offset))


@api_bp.route("/clientes/<int:cliente_id>", methods=["GET"])
@jwt_required()
def obtener_cliente_api(cliente_id):
    cliente = obtener_cliente(cliente_id)
    if cliente is None:
        return jsonify({"error": "Cliente no encontrado"}), 404
    return jsonify(cliente)


@api_bp.route("/clientes/<int:cliente_id>/historial", methods=["GET"])
@jwt_required()
def historial_cliente_api(cliente_id):
    if obtener_cliente(cliente_id) is None:
        return jsonify({"error": "Cliente no encontrado"}), 404
    return jsonify(obtener_historial_cliente(cliente_id))


@api_bp.route("/clientes", methods=["POST"])
@jwt_required()
def crear_cliente_api():
    data = request.get_json(silent=True) or {}
    errors = _validar_cliente_payload(data)
    if errors:
        return jsonify({"errors": errors}), 400
    try:
        cliente_id = crear_cliente(
            data["nombre"].strip(),
            normalizar_rut(data["rut"]),
            data["email"].strip(),
            data.get("telefono"),
            data.get("direccion"),
        )
    except pymysql.err.IntegrityError:
        return jsonify({"error": "Ya existe un cliente con ese RUT"}), 409
    return jsonify(obtener_cliente(cliente_id)), 201


@api_bp.route("/clientes/<int:cliente_id>", methods=["PUT"])
@jwt_required()
def actualizar_cliente_api(cliente_id):
    data = request.get_json(silent=True) or {}
    errors = _validar_cliente_payload(data)
    if errors:
        return jsonify({"errors": errors}), 400
    try:
        filas = actualizar_cliente(
            cliente_id,
            data["nombre"].strip(),
            normalizar_rut(data["rut"]),
            data["email"].strip(),
            data.get("telefono"),
            data.get("direccion"),
        )
    except pymysql.err.IntegrityError:
        return jsonify({"error": "Ya existe un cliente con ese RUT"}), 409
    if filas == 0:
        return jsonify({"error": "Cliente no encontrado"}), 404
    return jsonify(obtener_cliente(cliente_id))


@api_bp.route("/clientes/<int:cliente_id>", methods=["DELETE"])
@jwt_required()
def eliminar_cliente_api(cliente_id):
    try:
        filas = eliminar_cliente(cliente_id)
    except pymysql.err.IntegrityError:
        return jsonify({"error": "El cliente tiene ventas asociadas y no puede eliminarse"}), 409
    if filas == 0:
        return jsonify({"error": "Cliente no encontrado"}), 404
    return "", 204


# -------------------------------------------------------------- productos --

def _leer_producto_form(form):
    """Valida y convierte los campos de un multipart/form-data de producto.
    Devuelve (valores, errores) — valores solo es fiable si errores está vacío.
    `nombre` es obligatorio (es el título del producto); `descripcion` y
    `etiquetas` son ambas opcionales."""
    errors = []
    codigo = form.get("codigo", "").strip()
    nombre = form.get("nombre", "").strip()
    descripcion = form.get("descripcion", "").strip() or None

    if not codigo or len(codigo) > 50:
        errors.append("'codigo' es requerido (máximo 50 caracteres)")
    if not nombre or len(nombre) > 255:
        errors.append("'nombre' es requerido (máximo 255 caracteres)")

    precio = None
    try:
        precio = float(form.get("precio", ""))
        if precio < 0:
            errors.append("'precio' debe ser mayor o igual a 0")
    except ValueError:
        errors.append("'precio' debe ser numérico")

    etiquetas = [e for e in form.get("etiquetas", "").split(",") if e.strip()]
    if any(len(e.strip().lower()) > 50 for e in etiquetas):
        errors.append("'etiquetas' admite máximo 50 caracteres por etiqueta")

    return (
        {"codigo": codigo, "nombre": nombre, "descripcion": descripcion, "precio": precio, "etiquetas": etiquetas},
        errors,
    )


@api_bp.route("/productos", methods=["GET"])
@jwt_required()
def listar_productos_api():
    limit, offset = _paginacion()
    return jsonify(
        listar_productos(limit, offset, request.args.get("etiqueta"), request.args.get("buscar"))
    )


@api_bp.route("/etiquetas", methods=["GET"])
@jwt_required()
def listar_etiquetas_api():
    return jsonify(listar_etiquetas())


@api_bp.route("/productos/<int:producto_id>", methods=["GET"])
@jwt_required()
def obtener_producto_api(producto_id):
    producto = obtener_producto(producto_id)
    if producto is None:
        return jsonify({"error": "Producto no encontrado"}), 404
    return jsonify(producto)


@api_bp.route("/productos", methods=["POST"])
@jwt_required()
def crear_producto_api():
    valores, errors = _leer_producto_form(request.form)
    try:
        stock = int(request.form.get("stock", "0") or "0")
        if stock < 0:
            errors.append("'stock' debe ser mayor o igual a 0")
    except ValueError:
        errors.append("'stock' debe ser un entero")
        stock = 0
    if errors:
        return jsonify({"errors": errors}), 400

    try:
        imagen_filename = guardar_imagen_producto(request.files.get("imagen"))
    except ValueError as e:
        return jsonify({"errors": [str(e)]}), 400

    try:
        producto_id = crear_producto(
            valores["codigo"], valores["nombre"], valores["descripcion"], valores["precio"], stock,
            imagen_filename, valores["etiquetas"],
        )
    except pymysql.err.IntegrityError:
        eliminar_imagen_producto(imagen_filename)
        return jsonify({"error": "Ya existe un producto con ese código"}), 409

    return jsonify(obtener_producto(producto_id)), 201


@api_bp.route("/productos/<int:producto_id>", methods=["PUT"])
@jwt_required()
def actualizar_producto_api(producto_id):
    producto_actual = obtener_producto(producto_id)
    if producto_actual is None:
        return jsonify({"error": "Producto no encontrado"}), 404

    valores, errors = _leer_producto_form(request.form)
    if errors:
        return jsonify({"errors": errors}), 400

    nueva_imagen = None
    archivo = request.files.get("imagen")
    imagen_filename = producto_actual["imagen_filename"]
    if archivo and archivo.filename:
        try:
            nueva_imagen = guardar_imagen_producto(archivo)
        except ValueError as e:
            return jsonify({"errors": [str(e)]}), 400
        imagen_filename = nueva_imagen

    try:
        actualizar_producto(
            producto_id, valores["codigo"], valores["nombre"], valores["descripcion"], valores["precio"],
            imagen_filename, valores["etiquetas"],
        )
    except pymysql.err.IntegrityError:
        if nueva_imagen:
            eliminar_imagen_producto(nueva_imagen)
        return jsonify({"error": "Ya existe un producto con ese código"}), 409

    if nueva_imagen and producto_actual["imagen_filename"]:
        eliminar_imagen_producto(producto_actual["imagen_filename"])

    return jsonify(obtener_producto(producto_id))


@api_bp.route("/productos/<int:producto_id>", methods=["DELETE"])
@jwt_required()
def eliminar_producto_api(producto_id):
    producto = obtener_producto(producto_id)
    if producto is None:
        return jsonify({"error": "Producto no encontrado"}), 404
    try:
        eliminar_producto(producto_id)
    except pymysql.err.IntegrityError:
        return jsonify({"error": "El producto tiene ventas o movimientos asociados y no puede eliminarse"}), 409
    eliminar_imagen_producto(producto["imagen_filename"])
    return "", 204


@api_bp.route("/productos/<int:producto_id>/compras", methods=["POST"])
@jwt_required()
@admin_required
def crear_compra_api(producto_id):
    data = request.get_json(silent=True) or {}
    errors = validate_payload(
        data,
        {
            "cantidad": {"type": int, "required": True, "min": 1},
            "motivo": {"type": str, "required": False, "max_len": 255},
        },
    )
    if errors:
        return jsonify({"errors": errors}), 400

    movimiento_id = crear_compra(producto_id, data["cantidad"], data.get("motivo"))
    if movimiento_id is None:
        return jsonify({"error": "Producto no encontrado"}), 404
    return jsonify(obtener_producto(producto_id)), 201


@api_bp.route("/productos/<int:producto_id>/movimientos", methods=["GET"])
@jwt_required()
def listar_movimientos_api(producto_id):
    if obtener_producto(producto_id) is None:
        return jsonify({"error": "Producto no encontrado"}), 404
    return jsonify(listar_movimientos_producto(producto_id))


# ----------------------------------------------------------------- ventas --

def _validar_items_venta(items, max_items):
    if not isinstance(items, list) or len(items) == 0:
        return ["'items' debe ser una lista no vacía"]
    if len(items) > max_items:
        return [f"'items' excede el máximo de {max_items} elementos"]
    errores = []
    schema = {
        "producto_id": {"type": int, "required": True},
        "cantidad": {"type": int, "required": True, "min": 1},
    }
    for i, item in enumerate(items):
        for err in validate_payload(item, schema):
            errores.append(f"item[{i}]: {err}")
    return errores


@api_bp.route("/ventas", methods=["GET"])
@jwt_required()
def listar_ventas_api():
    limit, offset = _paginacion()
    return jsonify(listar_ventas(limit, offset))


@api_bp.route("/ventas/<int:venta_id>", methods=["GET"])
@jwt_required()
def obtener_venta_api(venta_id):
    venta = obtener_venta(venta_id)
    if venta is None:
        return jsonify({"error": "Venta no encontrada"}), 404
    return jsonify(venta)


@api_bp.route("/ventas", methods=["POST"])
@jwt_required()
def crear_venta_api():
    data = request.get_json(silent=True) or {}
    settings = current_app.config["SETTINGS"]["ventas"]
    errors = validate_payload(data, {"cliente_id": {"type": int, "required": True}})
    errors += _validar_items_venta(data.get("items"), settings["max_items_por_venta"])
    if errors:
        return jsonify({"errors": errors}), 400

    if obtener_cliente(data["cliente_id"]) is None:
        return jsonify({"error": "El cliente indicado no existe"}), 400

    try:
        venta_id = crear_venta(data["cliente_id"], data["items"])
    except StockInsuficiente as e:
        return (
            jsonify(
                {
                    "error": "Stock insuficiente",
                    "producto_id": e.producto_id,
                    "nombre": e.nombre,
                    "disponible": e.disponible,
                    "solicitado": e.solicitado,
                }
            ),
            409,
        )

    return jsonify(obtener_venta(venta_id)), 201


@api_bp.route("/ventas/<int:venta_id>", methods=["DELETE"])
@jwt_required()
@admin_required
def eliminar_venta_api(venta_id):
    filas = eliminar_venta(venta_id)
    if filas == 0:
        return jsonify({"error": "Venta no encontrada"}), 404
    return "", 204
