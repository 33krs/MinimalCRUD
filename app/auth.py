"""Helpers de seguridad compartidos por la capa REST (JWT) y la capa web (sesión).

Centraliza hashing de contraseñas (bcrypt) y verificación resistente a
ataques de temporización, para no duplicar esta lógica sensible en dos sitios.
"""
import bcrypt

# Hash "señuelo" precalculado una sola vez al importar el módulo. Se usa para
# comparar contra él cuando el email no existe, de forma que bcrypt.checkpw
# tarde lo mismo tanto si el usuario existe como si no (mitiga enumeración
# de usuarios por temporización).
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-for-timing-safety", bcrypt.gensalt()).decode("utf-8")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash) -> bool:
    hash_a_comparar = password_hash or _DUMMY_HASH
    coincide = bcrypt.checkpw(password.encode("utf-8"), hash_a_comparar.encode("utf-8"))
    return coincide and password_hash is not None
