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
    StockInsuficiente,
    actualizar_cliente,
    actualizar_producto,
    crear_cliente,
    crear_compra,
    crear_producto,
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
    obtener_resumen_dashboard,
    obtener_usuario_por_email,
    obtener_venta,
)
from .uploads import eliminar_imagen_producto, guardar_imagen_producto
from .utils import normalizar_rut, validar_rut

web_bp = Blueprint("web", __name__)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("web.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required_web(view):
    """Equivalente a admin_required de api.py, pero mirando la sesión de
    servidor en vez de un JWT. Usar SIEMPRE junto a @login_required."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("rol") != "admin":
            flash("Esa acción requiere permisos de administrador", "danger")
            return redirect(url_for("web.index"))
        return view(*args, **kwargs)

    return wrapped


# -------------------------------------------------------------------- auth --

@web_bp.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("web.inicio_view"))
    return redirect(url_for("web.login"))


@web_bp.route("/inicio")
@login_required
def inicio_view():
    settings = current_app.config["SETTINGS"]["productos"]
    return render_template("inicio.html", resumen=obtener_resumen_dashboard(settings["stock_bajo_umbral"]))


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
        destino = request.args.get("next") or url_for("web.inicio_view")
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


@web_bp.route("/clientes/<int:cliente_id>")
@login_required
def cliente_detalle_view(cliente_id):
    cliente = obtener_cliente(cliente_id)
    if cliente is None:
        flash("Cliente no encontrado", "danger")
        return redirect(url_for("web.listar_clientes_view"))
    return render_template(
        "cliente_detalle.html", cliente=cliente, historial=obtener_historial_cliente(cliente_id)
    )


@web_bp.route("/clientes/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_cliente_view():
    if request.method == "POST":
        rut = normalizar_rut(request.form.get("rut", ""))
        if not validar_rut(rut):
            flash("El RUT ingresado no es válido", "danger")
            return render_template("cliente_form.html", cliente=None)
        try:
            crear_cliente(
                request.form.get("nombre", "").strip(),
                rut,
                request.form.get("email", "").strip(),
                request.form.get("telefono", "").strip() or None,
                request.form.get("direccion", "").strip() or None,
            )
        except pymysql.err.IntegrityError:
            flash("Ya existe un cliente con ese RUT", "danger")
            return render_template("cliente_form.html", cliente=None)
        flash("Cliente creado correctamente", "success")
        return redirect(url_for("web.listar_clientes_view"))
    return render_template("cliente_form.html", cliente=None)


@web_bp.route("/clientes/<int:cliente_id>/editar", methods=["GET", "POST"])
@login_required
def editar_cliente_view(cliente_id):
    if request.method == "POST":
        rut = normalizar_rut(request.form.get("rut", ""))
        if not validar_rut(rut):
            flash("El RUT ingresado no es válido", "danger")
            return render_template("cliente_form.html", cliente=obtener_cliente(cliente_id))
        try:
            actualizar_cliente(
                cliente_id,
                request.form.get("nombre", "").strip(),
                rut,
                request.form.get("email", "").strip(),
                request.form.get("telefono", "").strip() or None,
                request.form.get("direccion", "").strip() or None,
            )
        except pymysql.err.IntegrityError:
            flash("Ya existe un cliente con ese RUT", "danger")
            return render_template("cliente_form.html", cliente=obtener_cliente(cliente_id))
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
        flash("No se puede eliminar: el cliente tiene ventas asociadas", "danger")
    return redirect(url_for("web.listar_clientes_view"))


# --------------------------------------------------------------- productos --

def _leer_producto_form(form):
    """Mismo criterio que _leer_producto_form de api.py, adaptado a
    flash+redirect en vez de errores JSON. `nombre` es obligatorio (título
    del producto); `descripcion` y `etiquetas` son ambas opcionales."""
    errors = []
    codigo = form.get("codigo", "").strip()
    nombre = form.get("nombre", "").strip()
    descripcion = form.get("descripcion", "").strip() or None

    if not codigo or len(codigo) > 50:
        errors.append("El código es requerido (máximo 50 caracteres)")
    if not nombre or len(nombre) > 255:
        errors.append("El nombre es requerido (máximo 255 caracteres)")

    precio = None
    try:
        precio = float(form.get("precio", ""))
        if precio < 0:
            errors.append("El precio debe ser mayor o igual a 0")
    except ValueError:
        errors.append("El precio debe ser numérico")

    etiquetas = [e for e in form.get("etiquetas", "").split(",") if e.strip()]
    if any(len(e.strip().lower()) > 50 for e in etiquetas):
        errors.append("Máximo 50 caracteres por etiqueta (sepáralas con comas)")

    return (
        {"codigo": codigo, "nombre": nombre, "descripcion": descripcion, "precio": precio, "etiquetas": etiquetas},
        errors,
    )


@web_bp.route("/productos")
@login_required
def listar_productos_view():
    settings = current_app.config["SETTINGS"]["productos"]
    etiqueta = request.args.get("etiqueta")
    buscar = request.args.get("buscar")
    return render_template(
        "productos_list.html",
        productos=listar_productos(limit=100, etiqueta=etiqueta, busqueda=buscar),
        etiqueta_activa=etiqueta,
        busqueda_activa=buscar or "",
        etiquetas_disponibles=listar_etiquetas(),
        stock_bajo_umbral=settings["stock_bajo_umbral"],
    )


@web_bp.route("/productos/nuevo", methods=["GET", "POST"])
@login_required
def nuevo_producto_view():
    if request.method == "POST":
        valores, errors = _leer_producto_form(request.form)
        try:
            stock = int(request.form.get("stock", "0") or "0")
            if stock < 0:
                errors.append("El stock inicial debe ser mayor o igual a 0")
        except ValueError:
            errors.append("El stock inicial debe ser un entero")
            stock = 0

        if errors:
            for error in errors:
                flash(error, "danger")
        else:
            try:
                imagen_filename = guardar_imagen_producto(request.files.get("imagen"))
            except ValueError as e:
                flash(str(e), "danger")
                return render_template("producto_form.html", producto=None)

            try:
                crear_producto(
                    valores["codigo"], valores["nombre"], valores["descripcion"], valores["precio"],
                    stock, imagen_filename, valores["etiquetas"],
                )
            except pymysql.err.IntegrityError:
                eliminar_imagen_producto(imagen_filename)
                flash("Ya existe un producto con ese código", "danger")
            else:
                flash("Producto creado correctamente", "success")
                return redirect(url_for("web.listar_productos_view"))

    return render_template("producto_form.html", producto=None)


@web_bp.route("/productos/<int:producto_id>/editar", methods=["GET", "POST"])
@login_required
def editar_producto_view(producto_id):
    producto = obtener_producto(producto_id)
    if producto is None:
        flash("Producto no encontrado", "danger")
        return redirect(url_for("web.listar_productos_view"))

    if request.method == "POST":
        valores, errors = _leer_producto_form(request.form)
        if errors:
            for error in errors:
                flash(error, "danger")
        else:
            nueva_imagen = None
            archivo = request.files.get("imagen")
            imagen_filename = producto["imagen_filename"]
            if archivo and archivo.filename:
                try:
                    nueva_imagen = guardar_imagen_producto(archivo)
                except ValueError as e:
                    flash(str(e), "danger")
                    return render_template("producto_form.html", producto=producto)
                imagen_filename = nueva_imagen

            try:
                actualizar_producto(
                    producto_id, valores["codigo"], valores["nombre"], valores["descripcion"],
                    valores["precio"], imagen_filename, valores["etiquetas"],
                )
            except pymysql.err.IntegrityError:
                if nueva_imagen:
                    eliminar_imagen_producto(nueva_imagen)
                flash("Ya existe un producto con ese código", "danger")
            else:
                if nueva_imagen and producto["imagen_filename"]:
                    eliminar_imagen_producto(producto["imagen_filename"])
                flash("Producto actualizado correctamente", "success")
                return redirect(url_for("web.listar_productos_view"))

    return render_template("producto_form.html", producto=producto)


@web_bp.route("/productos/<int:producto_id>/eliminar", methods=["POST"])
@login_required
def eliminar_producto_view(producto_id):
    producto = obtener_producto(producto_id)
    if producto is None:
        flash("Producto no encontrado", "danger")
        return redirect(url_for("web.listar_productos_view"))
    try:
        eliminar_producto(producto_id)
    except pymysql.err.IntegrityError:
        flash("No se puede eliminar: el producto tiene ventas o movimientos asociados", "danger")
    else:
        eliminar_imagen_producto(producto["imagen_filename"])
        flash("Producto eliminado", "success")
    return redirect(url_for("web.listar_productos_view"))


@web_bp.route("/productos/<int:producto_id>/historial")
@login_required
def historial_producto_view(producto_id):
    producto = obtener_producto(producto_id)
    if producto is None:
        flash("Producto no encontrado", "danger")
        return redirect(url_for("web.listar_productos_view"))
    return render_template(
        "producto_historial.html", producto=producto, movimientos=listar_movimientos_producto(producto_id)
    )


@web_bp.route("/productos/<int:producto_id>/comprar", methods=["GET", "POST"])
@login_required
@admin_required_web
def registrar_compra_view(producto_id):
    producto = obtener_producto(producto_id)
    if producto is None:
        flash("Producto no encontrado", "danger")
        return redirect(url_for("web.listar_productos_view"))

    if request.method == "POST":
        try:
            cantidad = int(request.form.get("cantidad", ""))
            if cantidad < 1:
                raise ValueError
        except ValueError:
            flash("La cantidad debe ser un entero positivo", "danger")
        else:
            crear_compra(producto_id, cantidad, request.form.get("motivo", "").strip() or None)
            flash("Compra registrada, stock actualizado", "success")
            return redirect(url_for("web.historial_producto_view", producto_id=producto_id))

    return render_template("producto_comprar.html", producto=producto)


# ------------------------------------------------------------------ ventas --

def _venta_items_desde_form(form):
    """Ignora las filas sin producto. Devuelve None si una fila con producto
    no trae una cantidad entera positiva: descartarla registraría una venta
    incompleta."""
    producto_ids = form.getlist("producto_id[]")
    cantidades = form.getlist("cantidad[]")
    items = []
    for producto_id, cantidad in zip(producto_ids, cantidades):
        if not producto_id:
            continue
        try:
            item = {"producto_id": int(producto_id), "cantidad": int(cantidad)}
        except ValueError:
            return None
        if item["cantidad"] < 1:
            return None
        items.append(item)
    return items


@web_bp.route("/ventas")
@login_required
def listar_ventas_view():
    return render_template("ventas_list.html", ventas=listar_ventas(limit=100))


@web_bp.route("/ventas/<int:venta_id>")
@login_required
def venta_detalle_view(venta_id):
    venta = obtener_venta(venta_id)
    if venta is None:
        flash("Venta no encontrada", "danger")
        return redirect(url_for("web.listar_ventas_view"))
    return render_template("venta_detalle.html", venta=venta)


@web_bp.route("/ventas/nueva", methods=["GET", "POST"])
@login_required
def nueva_venta_view():
    if request.method == "POST":
        items = _venta_items_desde_form(request.form)
        cliente_id = request.form.get("cliente_id")
        if items is None:
            flash("Cada producto seleccionado necesita una cantidad entera positiva", "danger")
        elif not cliente_id or not items:
            flash("La venta debe tener un cliente y al menos un ítem", "danger")
        else:
            try:
                venta_id = crear_venta(int(cliente_id), items)
            except StockInsuficiente as e:
                flash(
                    f"Stock insuficiente para \"{e.nombre}\": disponible {e.disponible}, "
                    f"solicitado {e.solicitado}",
                    "danger",
                )
            else:
                flash("Venta registrada correctamente", "success")
                return redirect(url_for("web.venta_detalle_view", venta_id=venta_id))

    return render_template(
        "venta_form.html", clientes=listar_clientes(limit=100), productos=listar_productos(limit=200)
    )


@web_bp.route("/ventas/<int:venta_id>/eliminar", methods=["POST"])
@login_required
@admin_required_web
def eliminar_venta_view(venta_id):
    eliminar_venta(venta_id)
    flash("Venta eliminada y stock restaurado", "success")
    return redirect(url_for("web.listar_ventas_view"))
