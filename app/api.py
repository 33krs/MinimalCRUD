"""REST Layer: endpoints JSON protegidos con JWT (Flask-JWT-Extended).

Cada función delega directamente en el Data Layer; los diccionarios que
devuelve MySQL fluyen tal cual hacia jsonify(), sin DTOs intermedios.
"""
from functools import wraps

import pymysql
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token, get_jwt, jwt_required

from . import limiter
from .auth import hash_password, verify_password
from .data import (
    actualizar_cliente,
    actualizar_pedido,
    crear_cliente,
    crear_pedido,
    crear_usuario,
    eliminar_cliente,
    eliminar_pedido,
    listar_clientes,
    listar_pedidos,
    obtener_cliente,
    obtener_pedido,
    obtener_usuario_por_email,
)
from .utils import validate_payload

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
    "email": {"type": str, "required": True, "max_len": 255},
    "telefono": {"type": str, "required": False, "max_len": 50},
    "direccion": {"type": str, "required": False, "max_len": 255},
}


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


@api_bp.route("/clientes", methods=["POST"])
@jwt_required()
def crear_cliente_api():
    data = request.get_json(silent=True) or {}
    errors = validate_payload(data, CLIENTE_SCHEMA)
    if errors:
        return jsonify({"errors": errors}), 400
    cliente_id = crear_cliente(
        data["nombre"].strip(), data["email"].strip(), data.get("telefono"), data.get("direccion")
    )
    return jsonify(obtener_cliente(cliente_id)), 201


@api_bp.route("/clientes/<int:cliente_id>", methods=["PUT"])
@jwt_required()
def actualizar_cliente_api(cliente_id):
    data = request.get_json(silent=True) or {}
    errors = validate_payload(data, CLIENTE_SCHEMA)
    if errors:
        return jsonify({"errors": errors}), 400
    filas = actualizar_cliente(
        cliente_id, data["nombre"].strip(), data["email"].strip(), data.get("telefono"), data.get("direccion")
    )
    if filas == 0:
        return jsonify({"error": "Cliente no encontrado"}), 404
    return jsonify(obtener_cliente(cliente_id))


@api_bp.route("/clientes/<int:cliente_id>", methods=["DELETE"])
@jwt_required()
def eliminar_cliente_api(cliente_id):
    try:
        filas = eliminar_cliente(cliente_id)
    except pymysql.err.IntegrityError:
        return jsonify({"error": "El cliente tiene pedidos asociados y no puede eliminarse"}), 409
    if filas == 0:
        return jsonify({"error": "Cliente no encontrado"}), 404
    return "", 204


# --------------------------------------------------------------- pedidos ---

ITEM_SCHEMA = {
    "producto": {"type": str, "required": True, "max_len": 255},
    "cantidad": {"type": int, "required": True, "min": 1},
    "precio_unitario": {"type": (int, float), "required": True, "min": 0},
}


def _validar_items(items, max_items):
    if not isinstance(items, list) or len(items) == 0:
        return ["'items' debe ser una lista no vacía"]
    if len(items) > max_items:
        return [f"'items' excede el máximo de {max_items} elementos"]
    errores = []
    for i, item in enumerate(items):
        for err in validate_payload(item, ITEM_SCHEMA):
            errores.append(f"item[{i}]: {err}")
    return errores


@api_bp.route("/pedidos", methods=["GET"])
@jwt_required()
def listar_pedidos_api():
    limit, offset = _paginacion()
    return jsonify(listar_pedidos(limit, offset))


@api_bp.route("/pedidos/<int:pedido_id>", methods=["GET"])
@jwt_required()
def obtener_pedido_api(pedido_id):
    pedido = obtener_pedido(pedido_id)
    if pedido is None:
        return jsonify({"error": "Pedido no encontrado"}), 404
    return jsonify(pedido)


@api_bp.route("/pedidos", methods=["POST"])
@jwt_required()
def crear_pedido_api():
    data = request.get_json(silent=True) or {}
    settings = current_app.config["SETTINGS"]["pedidos"]
    errors = validate_payload(data, {"cliente_id": {"type": int, "required": True}})
    estado = data.get("estado", settings["estados_validos"][0])
    if estado not in settings["estados_validos"]:
        errors.append("'estado' inválido")
    errors += _validar_items(data.get("items"), settings["max_items_por_pedido"])
    if errors:
        return jsonify({"errors": errors}), 400

    if obtener_cliente(data["cliente_id"]) is None:
        return jsonify({"error": "El cliente indicado no existe"}), 400

    pedido_id = crear_pedido(data["cliente_id"], estado, data["items"])
    return jsonify(obtener_pedido(pedido_id)), 201


@api_bp.route("/pedidos/<int:pedido_id>", methods=["PUT"])
@jwt_required()
def actualizar_pedido_api(pedido_id):
    data = request.get_json(silent=True) or {}
    settings = current_app.config["SETTINGS"]["pedidos"]
    errors = []
    estado = data.get("estado")
    if estado not in settings["estados_validos"]:
        errors.append("'estado' inválido")
    errors += _validar_items(data.get("items"), settings["max_items_por_pedido"])
    if errors:
        return jsonify({"errors": errors}), 400

    filas = actualizar_pedido(pedido_id, estado, data["items"])
    if filas == 0:
        return jsonify({"error": "Pedido no encontrado"}), 404
    return jsonify(obtener_pedido(pedido_id))


@api_bp.route("/pedidos/<int:pedido_id>", methods=["DELETE"])
@jwt_required()
def eliminar_pedido_api(pedido_id):
    filas = eliminar_pedido(pedido_id)
    if filas == 0:
        return jsonify({"error": "Pedido no encontrado"}), 404
    return "", 204
