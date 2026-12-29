"""Subida de imágenes de producto: la pieza más sensible en seguridad de
todo el módulo de inventario, porque acepta un archivo binario arbitrario
de un usuario y lo deja en disco.

Reglas duras, sin excepciones:
- El nombre de archivo en disco SIEMPRE lo genera el servidor (uuid4 + la
  extensión del formato real detectado). El nombre que sube el usuario
  nunca toca el filesystem: elimina la path traversal de raíz, no la mitiga.
- Se valida que el archivo sea una imagen de verdad abriéndolo con Pillow
  (no basta con mirar la extensión ni el Content-Type que manda el cliente,
  ambos son controlados por quien ataca).
- Se RE-CODIFICA la imagen al guardarla, nunca se copia el archivo subido
  tal cual — esto limpia metadata EXIF y cualquier contenido incrustado
  que no sea la imagen en sí (protección contra polyglots).
"""
import os
import uuid

from flask import current_app
from PIL import Image

# Formatos que el código sabe guardar; settings.yaml decide cuáles se aceptan.
FORMATOS_VALIDOS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


def _uploads_dir():
    directorio = os.path.join(os.path.dirname(__file__), "static", "uploads")
    os.makedirs(directorio, exist_ok=True)
    return directorio


def guardar_imagen_producto(file_storage):
    """Valida y guarda la imagen de un producto. Devuelve el nombre de
    archivo generado, o None si no se envió ningún archivo.

    Lanza ValueError con un mensaje apto para mostrar al usuario si el
    archivo no es una imagen válida en un formato soportado. Atrapa
    Exception a propósito y no un conjunto fijo de errores de Pillow: un
    archivo corrupto o adversarial puede romper el parseo en cualquier
    punto (SyntaxError, struct.error, zlib.error, ValueError...) y nunca
    debe tumbar el proceso — cualquier fallo al parsear datos no confiables
    se trata como "no es una imagen válida", punto.
    """
    if file_storage is None or not file_storage.filename:
        return None

    config = current_app.config["SETTINGS"]["productos"]["imagen"]
    file_storage.stream.seek(0, os.SEEK_END)
    if file_storage.stream.tell() > config["max_bytes"]:
        raise ValueError("La imagen supera el tamaño máximo permitido")
    file_storage.stream.seek(0)

    try:
        imagen = Image.open(file_storage.stream)
        formato = imagen.format
        imagen.verify()  # detecta corrupción; invalida el objeto para más uso

        if formato not in FORMATOS_VALIDOS or formato not in config["formatos_validos"]:
            raise ValueError(f"Formato de imagen no soportado: {formato}")

        # Hay que reabrir: .verify() deja el objeto inutilizable para más operaciones.
        file_storage.stream.seek(0)
        imagen = Image.open(file_storage.stream)
        imagen.load()

        if formato == "JPEG" and imagen.mode != "RGB":
            imagen = imagen.convert("RGB")  # JPEG no soporta canal alfa
        imagen.thumbnail((config["max_dimension_px"], config["max_dimension_px"]))

        nombre_archivo = f"{uuid.uuid4().hex}{FORMATOS_VALIDOS[formato]}"
        ruta_destino = os.path.join(_uploads_dir(), nombre_archivo)
        imagen.save(ruta_destino, format=formato)
    except ValueError:
        raise
    except Exception:
        raise ValueError("El archivo no es una imagen válida")

    return nombre_archivo


def eliminar_imagen_producto(nombre_archivo):
    """Borrado best-effort: nunca lanza si el archivo ya no existe."""
    if not nombre_archivo:
        return
    ruta = os.path.join(_uploads_dir(), nombre_archivo)
    try:
        os.remove(ruta)
    except OSError:
        pass
