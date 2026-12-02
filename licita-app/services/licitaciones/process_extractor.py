
import json
import re

import json_repair

from config import DEFAULT_LLM_MODEL


CAMPOS_FICHA = [
    "numero_proceso",
    "entidad",
    "objeto",
    "modalidad",
    "tipo_contrato",
    "presupuesto_oficial",
    "moneda",
    "plazo_ejecucion",
    "fecha_publicacion",
    "fecha_cierre",
    "fecha_presentacion_ofertas",
    "lugar_ejecucion",
    "departamento",
    "municipio",
    "requisitos_generales",
    "observaciones",
]


PROMPT_FICHA_PROCESO = """
Actúa como analista experto en contratación pública colombiana
y en documentos de procesos SECOP II.

Tu tarea es extraer la información general de un proceso de
contratación exclusivamente a partir del texto documental recibido.

REGLAS OBLIGATORIAS:

1. No inventes información ni completes datos por inferencia.
2. Si un dato no aparece, utiliza null.
3. Conserva nombres, números, fechas y valores tal como aparecen
   en los documentos.
4. No confundas el presupuesto oficial con el valor de una oferta.
5. No confundas fecha de publicación, fecha de cierre y fecha
   de presentación de ofertas.
6. Si existen fechas contradictorias, registra la contradicción
   en observaciones.
7. Si existen adendas que modifican información del proceso,
   prioriza la información vigente y registra el cambio.
8. Distingue la entidad contratante del contratista o proponente.
9. No inventes requisitos generales.
10. No declares viable o no viable al proponente. Esta función
    únicamente construye la ficha del proceso.

Devuelve exclusivamente un objeto JSON válido con esta estructura:

{
    "numero_proceso": null,
    "entidad": null,
    "objeto": null,
    "modalidad": null,
    "tipo_contrato": null,
    "presupuesto_oficial": null,
    "moneda": null,
    "plazo_ejecucion": null,
    "fecha_publicacion": null,
    "fecha_cierre": null,
    "fecha_presentacion_ofertas": null,
    "lugar_ejecucion": null,
    "departamento": null,
    "municipio": null,
    "requisitos_generales": [],
    "observaciones": []
}

No incluyas explicaciones fuera del JSON.
"""


def _normalizar_ficha(datos: dict, numero_proceso: str) -> dict:
    """
    Garantiza que la respuesta tenga todos los campos esperados.
    """

    ficha = {
        campo: None
        for campo in CAMPOS_FICHA
    }

    ficha["requisitos_generales"] = []
    ficha["observaciones"] = []

    if isinstance(datos, dict):
        for campo in CAMPOS_FICHA:
            if campo in datos:
                ficha[campo] = datos[campo]

    if not ficha["numero_proceso"]:
        ficha["numero_proceso"] = numero_proceso

    if not isinstance(ficha["requisitos_generales"], list):
        ficha["requisitos_generales"] = [
            ficha["requisitos_generales"]
        ] if ficha["requisitos_generales"] else []

    if not isinstance(ficha["observaciones"], list):
        ficha["observaciones"] = [
            ficha["observaciones"]
        ] if ficha["observaciones"] else []

    return ficha


def extraer_ficha_proceso(
    texto_consolidado: str,
    numero_proceso: str = "",
    model: str = DEFAULT_LLM_MODEL,
) -> dict:
    """
    Extrae los datos generales de un proceso SECOP II.

    Entrada:
        texto_consolidado: texto obtenido del expediente.
        numero_proceso: identificador del proceso.
        model: modelo Ollama que realizará la extracción.

    Salida:
        {
            "estado": "EXTRAIDO",
            "ficha": {...},
            "errores": []
        }
    """

    resultado = {
        "estado": "PENDIENTE",
        "ficha": _normalizar_ficha({}, numero_proceso),
        "errores": [],
    }

    if not texto_consolidado or not texto_consolidado.strip():
        resultado["estado"] = "SIN CONTENIDO"
        resultado["errores"].append(
            "No existe texto consolidado para extraer la ficha."
        )
        return resultado

    try:
        # Importación local para evitar dependencias circulares.
        from services.ai_service import consultar_ollama

        prompt = (
            PROMPT_FICHA_PROCESO
            + "\n\nIDENTIFICADOR DEL PROCESO:\n"
            + str(numero_proceso)
            + "\n\nDOCUMENTACIÓN DEL EXPEDIENTE:\n"
            + texto_consolidado[:45000]
        )

        respuesta = consultar_ollama(
            prompt=prompt,
            model=model,
            system_prompt=(
                "Eres un extractor de datos contractuales. "
                "Responde únicamente con JSON válido."
            ),
            temperature=0.1,
        )

        if not respuesta or not str(respuesta).strip():
            raise ValueError(
                "El modelo no devolvió contenido."
            )

        # Recuperar JSON incluso si el modelo agrega formato Markdown.
        texto_json = str(respuesta).strip()

        texto_json = re.sub(
            r"^```(?:json)?\s*",
            "",
            texto_json,
            flags=re.IGNORECASE,
        )

        texto_json = re.sub(
            r"\s*```$",
            "",
            texto_json,
        )

        datos = json_repair.loads(texto_json)

        if not isinstance(datos, dict):
            raise ValueError(
                "La respuesta del modelo no contiene un objeto JSON."
            )

        ficha = _normalizar_ficha(
            datos,
            numero_proceso,
        )

        resultado["ficha"] = ficha
        resultado["estado"] = "EXTRAIDO"

    except Exception as e:
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            f"Error al extraer ficha del proceso: {str(e)}"
        )

    return resultado
