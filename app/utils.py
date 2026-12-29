"""Parseo de configuración externa, filtros Jinja2 personalizados y
validación ligera de payloads. Sin frameworks de validación pesados
(pydantic/marshmallow): esquemas simples tipo {"campo": {"type": str, "required": True}}
en línea con la filosofía anti-abstracción del proyecto.
"""
import os
import re

import yaml

_RUT_FORMATO = re.compile(r"^(\d{7,8})-([0-9kK])$")


def load_settings(path=None):
    """Carga config/settings.yaml (valores NO sensibles)."""
    path = path or os.environ.get("SETTINGS_PATH", "config/settings.yaml")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def validate_payload(data, schema):
    """Valida un dict contra un esquema simple.

    schema: {"campo": {"type": <tipo o tupla de tipos>, "required": bool}}
    Devuelve una lista de mensajes de error (vacía si es válido).
    Rechaza explícitamente bool cuando se espera int (bool es subclase de int en Python).
    """
    if not isinstance(data, dict):
        return ["El cuerpo de la petición debe ser un objeto JSON"]

    errors = []
    for field, rules in schema.items():
        required = rules.get("required", False)
        expected_type = rules.get("type")
        value = data.get(field)

        if value is None or value == "":
            if required:
                errors.append(f"'{field}' es requerido")
            continue

        if expected_type and not isinstance(value, expected_type):
            errors.append(f"'{field}' tiene un tipo inválido")
            continue

        if expected_type in (int, (int, float)) and isinstance(value, bool):
            errors.append(f"'{field}' tiene un tipo inválido")
            continue

        min_val = rules.get("min")
        if min_val is not None and value < min_val:
            errors.append(f"'{field}' debe ser mayor o igual a {min_val}")

        max_len = rules.get("max_len")
        if max_len is not None and isinstance(value, str) and len(value) > max_len:
            errors.append(f"'{field}' excede la longitud máxima de {max_len}")

    return errors


def normalizar_rut(rut):
    """Quita puntos/espacios y deja el guión + dígito verificador en mayúscula."""
    return re.sub(r"[.\s]", "", (rut or "")).upper()


def validar_rut(rut):
    """Valida el formato Y el dígito verificador (algoritmo módulo 11) de un
    RUT chileno. No basta con el formato: un RUT bien formado pero con
    dígito verificador incorrecto sigue siendo inválido."""
    rut = normalizar_rut(rut)
    match = _RUT_FORMATO.match(rut)
    if not match:
        return False

    numero, dv_dado = match.groups()
    suma = 0
    multiplicador = 2
    for digito in reversed(numero):
        suma += int(digito) * multiplicador
        multiplicador = multiplicador + 1 if multiplicador < 7 else 2

    resto = 11 - (suma % 11)
    dv_esperado = {11: "0", 10: "K"}.get(resto, str(resto))
    return dv_dado.upper() == dv_esperado


def register_jinja_filters(app):
    app.jinja_env.filters["moneda"] = _format_moneda


def _format_moneda(value):
    """Formato de peso chileno: sin decimales, punto como separador de miles."""
    try:
        return "$" + f"{float(value):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return value
