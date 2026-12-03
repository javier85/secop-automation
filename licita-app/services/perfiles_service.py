
import json
import re
import os
from pathlib import Path


# Directorio de almacenamiento de perfiles empresariales
RUTA_PERFILES = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "perfiles"
)


def _validar_id(perfil_id):
    """Valida el identificador utilizado como nombre de archivo."""
    if not isinstance(perfil_id, str):
        raise ValueError("El identificador del perfil debe ser texto.")

    if not re.fullmatch(r"[a-z0-9_-]+", perfil_id):
        raise ValueError(
            "El identificador solo puede contener letras minúsculas, "
            "números, guiones y guiones bajos."
        )


def listar_perfiles():
    """
    Devuelve todos los perfiles empresariales registrados.
    Cada perfil se obtiene de su archivo JSON.
    """
    RUTA_PERFILES.mkdir(parents=True, exist_ok=True)

    perfiles = []

    for archivo in sorted(RUTA_PERFILES.glob("*.json")):
        try:
            with archivo.open("r", encoding="utf-8") as f:
                perfil = json.load(f)

            if isinstance(perfil, dict):
                perfiles.append(perfil)

        except (json.JSONDecodeError, OSError) as error:
            raise ValueError(
                f"No se pudo leer el perfil {archivo.name}: {error}"
            ) from error

    return perfiles


def obtener_perfil(perfil_id):
    """Obtiene un perfil por su identificador."""
    _validar_id(perfil_id)

    archivo = RUTA_PERFILES / f"{perfil_id}.json"

    if not archivo.exists():
        return None

    try:
        with archivo.open("r", encoding="utf-8") as f:
            perfil = json.load(f)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"El archivo del perfil {perfil_id} contiene JSON inválido."
        ) from error

    if not isinstance(perfil, dict):
        raise ValueError(
            f"La estructura del perfil {perfil_id} no es válida."
        )

    return perfil


def guardar_perfil(perfil):
    """
    Crea o actualiza un perfil empresarial.
    La escritura es atómica para evitar archivos incompletos.
    """
    if not isinstance(perfil, dict):
        raise ValueError("El perfil debe ser un diccionario.")

    perfil_id = perfil.get("id")
    _validar_id(perfil_id)

    nombre = perfil.get("nombre")

    if not isinstance(nombre, str) or not nombre.strip():
        raise ValueError("El perfil debe tener un nombre.")

    lineas = perfil.get("lineas_negocio", [])

    if not isinstance(lineas, list):
        raise ValueError("Las líneas de negocio deben ser una lista.")

    ids_lineas = set()

    for linea in lineas:
        if not isinstance(linea, dict):
            raise ValueError("Cada línea de negocio debe ser un objeto.")

        linea_id = linea.get("id")

        if not isinstance(linea_id, str) or not re.fullmatch(
            r"[a-z0-9_-]+", linea_id
        ):
            raise ValueError(
                "Cada línea de negocio debe tener un identificador válido."
            )

        if linea_id in ids_lineas:
            raise ValueError(
                f"El identificador de línea '{linea_id}' está duplicado."
            )

        ids_lineas.add(linea_id)

        for campo in ("palabras_clave", "sinonimos", "exclusiones"):
            valores = linea.get(campo, [])

            if not isinstance(valores, list) or not all(
                isinstance(valor, str) for valor in valores
            ):
                raise ValueError(
                    f"El campo '{campo}' de la línea '{linea_id}' "
                    "debe ser una lista de textos."
                )

    RUTA_PERFILES.mkdir(parents=True, exist_ok=True)

    archivo = RUTA_PERFILES / f"{perfil_id}.json"
    temporal = RUTA_PERFILES / f"{perfil_id}.tmp"

    try:
        with temporal.open("w", encoding="utf-8") as f:
            json.dump(
                perfil,
                f,
                ensure_ascii=False,
                indent=4,
            )
            f.write("\n")

        os.replace(temporal, archivo)

    except OSError as error:
        if temporal.exists():
            temporal.unlink()

        raise OSError(
            f"No se pudo guardar el perfil {perfil_id}: {error}"
        ) from error

    return perfil


def eliminar_perfil(perfil_id):
    """Elimina un perfil por su identificador."""
    _validar_id(perfil_id)

    archivo = RUTA_PERFILES / f"{perfil_id}.json"

    if not archivo.exists():
        return False

    archivo.unlink()
    return True
