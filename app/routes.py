"""View Layer: rutas que renderizan HTML vía Jinja2 y usan el patrón
Post/Redirect/Get para evitar reenvíos de formulario. Autenticadas por
sesión de servidor (independiente de los tokens JWT de la API).

Validación delegada al navegador vía HTML5 (type="email", required, etc.);
el servidor solo revalida lo mínimo indispensable antes de tocar la DB.
"""
from functools import wraps

import pymysql
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from . import limiter
from .auth import hash_password, verify_password
from .data import (
    actualizar_cliente,
    actualizar_pedido,
    crear_cliente,
    crear_pedido,
    eliminar_cliente,
    eliminar_pedido,
    listar_clientes,
    listar_pedidos,
    obtener_cliente,
    obtener_pedido,
    obtener_usuario_por_email,
)

web_bp = Blueprint("web", __name__)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("web.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


# -------------------------------------------------------------------- auth --

@web_bp.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("web.listar_clientes_view"))
    return redirect(url_for("web.login"))


@web_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        usuario = obtener_usuario_por_email(email)
        if not verify_password(password, usuario["password_hash"] if usuario else None):
            flash("Credenciales inválidas", "danger")
            return redirect(url_for("web.login"))

        session.clear()
        session["user_id"] = usuario["id"]
        session["nombre"] = usuario["nombre"]
        session["rol"] = usuario["rol"]
        destino = request.args.get("next") or url_for("web.listar_clientes_view")
        return redirect(destino)

    return render_template("login.html")


@web_bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("web.login"))


# ---------------------------------------------------------------- clientes --

@web_bp.route("/clientes")
@login_required
def listar_clientes_view():
    return render_template("clientes_list.html", clientes=listar_clientes(limit=100))


@web_bp.route("/clientes/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_cliente_view():
    if request.method == "POST":
        crear_cliente(
            request.form.get("nombre", "").strip(),
            request.form.get("email", "").strip(),
            request.form.get("telefono", "").strip() or None,
            request.form.get("direccion", "").strip() or None,
        )
        flash("Cliente creado correctamente", "success")
        return redirect(url_for("web.listar_clientes_view"))
    return render_template("cliente_form.html", cliente=None)


@web_bp.route("/clientes/<int:cliente_id>/editar", methods=["GET", "POST"])
@login_required
def editar_cliente_view(cliente_id):
    if request.method == "POST":
        actualizar_cliente(
            cliente_id,
            request.form.get("nombre", "").strip(),
            request.form.get("email", "").strip(),
            request.form.get("telefono", "").strip() or None,
            request.form.get("direccion", "").strip() or None,
        )
        flash("Cliente actualizado correctamente", "success")
        return redirect(url_for("web.listar_clientes_view"))

    cliente = obtener_cliente(cliente_id)
    if cliente is None:
        flash("Cliente no encontrado", "danger")
        return redirect(url_for("web.listar_clientes_view"))
    return render_template("cliente_form.html", cliente=cliente)


@web_bp.route("/clientes/<int:cliente_id>/eliminar", methods=["POST"])
@login_required
def eliminar_cliente_view(cliente_id):
    try:
        eliminar_cliente(cliente_id)
        flash("Cliente eliminado", "success")
    except pymysql.err.IntegrityError:
        flash("No se puede eliminar: el cliente tiene pedidos asociados", "danger")
    return redirect(url_for("web.listar_clientes_view"))


# ---------------------------------------------------------------- pedidos --

@web_bp.route("/pedidos")
@login_required
def listar_pedidos_view():
    return render_template("pedidos_list.html", pedidos=listar_pedidos(limit=100))


def _items_desde_form(form):
    productos = form.getlist("producto[]")
    cantidades = form.getlist("cantidad[]")
    precios = form.getlist("precio_unitario[]")
    items = []
    for producto, cantidad, precio in zip(productos, cantidades, precios):
        producto = producto.strip()
        if not producto:
            continue
        try:
            items.append(
                {"producto": producto, "cantidad": int(cantidad), "precio_unitario": float(precio)}
            )
        except ValueError:
            continue
    return items


@web_bp.route("/pedidos/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_pedido_view():
    settings = current_app.config["SETTINGS"]["pedidos"]
    if request.method == "POST":
        items = _items_desde_form(request.form)
        if not items:
            flash("El pedido debe tener al menos un ítem válido", "danger")
        else:
            crear_pedido(
                int(request.form["cliente_id"]),
                request.form.get("estado", settings["estados_validos"][0]),
                items,
            )
            flash("Pedido creado correctamente", "success")
            return redirect(url_for("web.listar_pedidos_view"))

    return render_template(
        "pedido_form.html", pedido=None, clientes=listar_clientes(limit=100), estados=settings["estados_validos"]
    )


@web_bp.route("/pedidos/<int:pedido_id>/editar", methods=["GET", "POST"])
@login_required
def editar_pedido_view(pedido_id):
    settings = current_app.config["SETTINGS"]["pedidos"]
    if request.method == "POST":
        items = _items_desde_form(request.form)
        if not items:
            flash("El pedido debe tener al menos un ítem válido", "danger")
        else:
            actualizar_pedido(pedido_id, request.form.get("estado"), items)
            flash("Pedido actualizado correctamente", "success")
            return redirect(url_for("web.listar_pedidos_view"))

    pedido = obtener_pedido(pedido_id)
    if pedido is None:
        flash("Pedido no encontrado", "danger")
        return redirect(url_for("web.listar_pedidos_view"))
    return render_template(
        "pedido_form.html", pedido=pedido, clientes=listar_clientes(limit=100), estados=settings["estados_validos"]
    )


@web_bp.route("/pedidos/<int:pedido_id>/eliminar", methods=["POST"])
@login_required
def eliminar_pedido_view(pedido_id):
    eliminar_pedido(pedido_id)
    flash("Pedido eliminado", "success")
    return redirect(url_for("web.listar_pedidos_view"))
