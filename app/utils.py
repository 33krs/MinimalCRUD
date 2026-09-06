"""Parseo de configuración externa, filtros Jinja2 personalizados y
validación ligera de payloads. Sin frameworks de validación pesados
(pydantic/marshmallow): esquemas simples tipo {"campo": {"type": str, "required": True}}
en línea con la filosofía anti-abstracción del proyecto.
"""
import os

import yaml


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


def register_jinja_filters(app):
    app.jinja_env.filters["moneda"] = _format_moneda


def _format_moneda(value):
    try:
        return f"{float(value):,.2f} €"
    except (TypeError, ValueError):
        return value
