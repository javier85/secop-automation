import json
import re
import json_repair

from config import DEFAULT_LLM_MODEL

ESTADOS_VALIDACION = [
    "CUMPLE",
    "NO CUMPLE",
    "NO ENCONTRADO",
    "NO APLICA",
    "PENDIENTE DE VERIFICACION",
]

PROMPT_EVALUACION_REQUISITOS = """
Actúa como auditor experto en contratación estatal colombiana,
evaluación de requisitos habilitantes y análisis documental.

Debes evaluar los requisitos de un proceso de contratación
frente a la información y soportes disponibles del proponente.

REGLAS OBLIGATORIAS:

1. Evalúa exclusivamente los requisitos suministrados.
2. No inventes documentos, contratos, valores, indicadores,
   certificaciones, fechas ni condiciones.
3. No confundas la ausencia de información con incumplimiento.
4. No declares CUMPLE sin evidencia suficiente.
5. No declares NO CUMPLE cuando simplemente falta un documento
   o no se encontró información.
6. Utiliza NO ENCONTRADO cuando no exista información suficiente
   para localizar o evaluar el soporte.
7. Utiliza PENDIENTE DE VERIFICACION cuando exista información
   parcial, ambigua, contradictoria o sin respaldo suficiente.
8. Utiliza NO APLICA únicamente cuando el requisito no corresponda
   al tipo de proponente o a las condiciones del proceso, y
   explica la razón.
9. Evalúa las condiciones de consorcios y uniones temporales
   conforme a lo que realmente exige el pliego.
10. No inventes equivalencias de SMMLV ni valores financieros.
11. No infieras sanciones, inhabilidades o incumplimientos legales
    sin soporte documental.
12. Distingue requisitos habilitantes de criterios puntuables.
13. No conviertas una recomendación en una decisión jurídica.
14. Cita el documento y el fragmento que respaldan cada conclusión.
15. Si la evidencia no permite una conclusión, deja el requisito
    pendiente.

ESTADOS PERMITIDOS:
CUMPLE
NO CUMPLE
NO ENCONTRADO
NO APLICA
PENDIENTE DE VERIFICACION

Devuelve exclusivamente JSON válido con esta estructura:

{
  "evaluaciones": [
    {
      "requisito_id": null,
      "requisito": null,
      "categoria": null,
      "estado": "PENDIENTE DE VERIFICACION",
      "justificacion": null,
      "documento_soporte": null,
      "texto_evidencia": null,
      "valor_exigido": null,
      "valor_encontrado": null,
      "brecha": null,
      "observaciones": []
    }
  ],
  "observaciones_generales": []
}

No incluyas explicaciones fuera del JSON.
"""
def _limpiar_respuesta(respuesta: str) -> str:
    texto = str(respuesta).strip()

    texto = re.sub(
        r"^```(?:json)?\s*",
        "",
        texto,
        flags=re.IGNORECASE,
    )

    texto = re.sub(
        r"\s*```$",
        "",
        texto,
    )

    return texto

def _normalizar_lista(valor):
    if isinstance(valor, list):
        return valor

    if valor is None:
        return []

    return [valor]

def _normalizar_estado(estado: str) -> str:
    """
    Evita que el modelo devuelva estados no permitidos.
    """

    if not estado:
        return "PENDIENTE DE VERIFICACION"

    estado = str(estado).strip().upper()

    if estado in ESTADOS_VALIDACION:
        return estado

    return "PENDIENTE DE VERIFICACION"

def _preparar_evidencias(evidencias) -> list:
    """
    Extrae y valida las evidencias localizadas para entregarlas
    al motor de evaluación.
    """

    if isinstance(evidencias, dict):
        evidencias = evidencias.get("evidencias", [])

    if not isinstance(evidencias, list):
        return []

    return [
        evidencia
        for evidencia in evidencias
        if isinstance(evidencia, dict)
    ]

def _normalizar_evaluacion(
    evaluacion: dict,
    requisitos: list,
) -> dict:
    """
    Garantiza que las evaluaciones correspondan a requisitos
    originales, sin identificadores desconocidos ni duplicados.
    """

    evaluaciones = []

    requisitos_por_id = {
        str(r.get("id")): r
        for r in requisitos
        if isinstance(r, dict) and r.get("id") is not None
    }

    datos_modelo = evaluacion.get("evaluaciones", [])

    if not isinstance(datos_modelo, list):
        datos_modelo = []

    ids_procesados = set()

    for item in datos_modelo:

        if not isinstance(item, dict):
            continue

        requisito_id = item.get("requisito_id")

        if requisito_id is None:
            continue

        requisito_id_str = str(requisito_id)

        # Ignorar requisitos que no existen en el pliego.
        if requisito_id_str not in requisitos_por_id:
            continue

        # Evitar que un mismo requisito se contabilice varias veces.
        if requisito_id_str in ids_procesados:
            continue

        ids_procesados.add(requisito_id_str)

        requisito_original = requisitos_por_id[requisito_id_str]

        evaluaciones.append({
            "requisito_id": requisito_id,
            "requisito": (
                item.get("requisito")
                or requisito_original.get("nombre")
            ),
            "categoria": (
                item.get("categoria")
                or requisito_original.get("categoria")
            ),
            "estado": _normalizar_estado(
                item.get("estado")
            ),
            "justificacion": item.get("justificacion"),
            "documento_soporte": item.get("documento_soporte"),
            "texto_evidencia": item.get("texto_evidencia"),
            "valor_exigido": (
                item.get("valor_exigido")
                or requisito_original.get("valor_exigido")
            ),
            "valor_encontrado": item.get("valor_encontrado"),
            "brecha": item.get("brecha"),
            "observaciones": _normalizar_lista(
                item.get("observaciones")
            ),
        })

    observaciones = evaluacion.get("observaciones_generales")

    return {
        "evaluaciones": evaluaciones,
        "observaciones_generales": _normalizar_lista(
            observaciones
        ),
    }

def _validar_trazabilidad_evaluaciones(
    evaluaciones: list,
    evidencias: list,
) -> list:
    """
    Contrasta las referencias documentales de cada evaluación
    con las evidencias previamente localizadas.

    No verifica cumplimiento jurídico ni contractual.
    """

    evidencias_por_requisito = {}

    for evidencia in evidencias:

        requisito_id = evidencia.get("requisito_id")

        if requisito_id is None:
            continue

        evidencias_por_requisito.setdefault(
            str(requisito_id),
            [],
        ).append(evidencia)

    for evaluacion in evaluaciones:

        requisito_id = evaluacion.get("requisito_id")

        disponibles = evidencias_por_requisito.get(
            str(requisito_id),
            [],
        )

        documentos_validos = {
            str(e.get("documento")).strip()
            for e in disponibles
            if e.get("documento")
        }

        fragmentos_validos = {
            str(e.get("texto_evidencia")).strip()
            for e in disponibles
            if e.get("texto_evidencia")
        }

        documento = evaluacion.get("documento_soporte")
        fragmento = evaluacion.get("texto_evidencia")

        documento_valido = (
            documento is None
            or str(documento).strip() in documentos_validos
        )

        fragmento_valido = (
            fragmento is None
            or str(fragmento).strip() in fragmentos_validos
        )

        if not documento_valido or not fragmento_valido:

            evaluacion["documento_soporte"] = None
            evaluacion["texto_evidencia"] = None

            evaluacion["estado"] = "PENDIENTE DE VERIFICACION"

            evaluacion["observaciones"] = _normalizar_lista(
                evaluacion.get("observaciones")
            )

            evaluacion["observaciones"].append(
                "La referencia documental devuelta por el modelo "
                "no coincide con la matriz de evidencias localizada. "
                "Se requiere verificación documental."
            )

    return evaluaciones

def evaluar_requisitos_habilitantes(
    requisitos: list,
    texto_proponente: str,
    evidencias: dict = None,
    numero_proceso: str = "",
    nombre_proponente: str = "GESSTIONANDO",
    model: str = DEFAULT_LLM_MODEL,
) -> dict:
    """
    Evalúa requisitos habilitantes frente a la documentación
    disponible del proponente.

    Entradas:
        requisitos:
            Lista de requisitos extraídos del pliego.

        texto_proponente:
            Información documental del proponente.

        evidencias:
            Resultado de construir_matriz_evidencias().

        numero_proceso:
            Identificador SECOP II.

        nombre_proponente:
            Nombre del proponente evaluado.

        model:
            Modelo Ollama.

    Salida:
        Evaluaciones por requisito, indicadores y limitaciones.
    """

    resultado = {
        "estado": "PENDIENTE",
        "numero_proceso": numero_proceso,
        "proponente": nombre_proponente,
        "total_requisitos": 0,
        "cumple": 0,
        "no_cumple": 0,
        "no_encontrado": 0,
        "no_aplica": 0,
        "pendiente_verificacion": 0,
        "evaluaciones": [],
        "observaciones_generales": [],
        "errores": [],
        "limitaciones": [],
    }

    if not isinstance(requisitos, list):
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            "Los requisitos deben recibirse como una lista."
        )
        return resultado

    if not requisitos:
        resultado["estado"] = "SIN REQUISITOS"
        resultado["limitaciones"].append(
            "No se recibieron requisitos habilitantes para evaluar."
        )
        return resultado

    if not texto_proponente or not texto_proponente.strip():
        resultado["estado"] = "SIN DOCUMENTACION"
        resultado["limitaciones"].append(
            "No se suministró documentación del proponente. "
            "No es posible emitir conclusiones de cumplimiento."
        )

        resultado["total_requisitos"] = len(requisitos)

        for requisito in requisitos:
            if not isinstance(requisito, dict):
                continue

            resultado["evaluaciones"].append({
                "requisito_id": requisito.get("id"),
                "requisito": requisito.get("nombre"),
                "categoria": requisito.get("categoria"),
                "estado": "NO ENCONTRADO",
                "justificacion": (
                    "No se suministró documentación del proponente "
                    "para evaluar este requisito."
                ),
                "documento_soporte": None,
                "texto_evidencia": None,
                "valor_exigido": requisito.get("valor_exigido"),
                "valor_encontrado": None,
                "brecha": None,
                "observaciones": [],
            })

        resultado["no_encontrado"] = len(
            resultado["evaluaciones"]
        )

        return resultado

    try:
        from services.ai_service import consultar_ollama

        evidencias_localizadas = _preparar_evidencias(
            evidencias or {}
        )

        contexto = {
            "numero_proceso": numero_proceso,
            "proponente": nombre_proponente,
            "requisitos": requisitos,
            "evidencias_localizadas": evidencias_localizadas,
            "documentacion_proponente": texto_proponente[:45000],
        }

        prompt = (
            PROMPT_EVALUACION_REQUISITOS
            + "\n\nINFORMACIÓN PARA EVALUAR:\n"
            + json.dumps(
                contexto,
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )

        respuesta = consultar_ollama(
            prompt=prompt,
            model=model,
            system_prompt=(
                "Eres un auditor de requisitos habilitantes. "
                "Evalúa únicamente con evidencia documental. "
                "No inventes información y responde exclusivamente "
                "con JSON válido."
            ),
            temperature=0.1,
        )

        if not respuesta or not str(respuesta).strip():
            raise ValueError(
                "El modelo no devolvió resultados de evaluación."
            )

        datos = json_repair.loads(
            _limpiar_respuesta(respuesta)
        )

        if not isinstance(datos, dict):
            raise ValueError(
                "La respuesta no contiene un objeto JSON."
            )

        evaluacion = _normalizar_evaluacion(
            datos,
            requisitos,
        )

        resultado["evaluaciones"] = _validar_trazabilidad_evaluaciones(
            evaluacion["evaluaciones"],
            evidencias_localizadas,
        )

        resultado["observaciones_generales"] = (
            evaluacion["observaciones_generales"]
        )

        # No aceptar requisitos omitidos por el modelo.
        evaluados = {
            str(item.get("requisito_id"))
            for item in resultado["evaluaciones"]
            if item.get("requisito_id") is not None
        }

        for requisito in requisitos:
            if not isinstance(requisito, dict):
                continue

            requisito_id = requisito.get("id")

            if (
                requisito_id is None
                or str(requisito_id) not in evaluados
            ):
                resultado["evaluaciones"].append({
                    "requisito_id": requisito_id,
                    "requisito": requisito.get("nombre"),
                    "categoria": requisito.get("categoria"),
                    "estado": "PENDIENTE DE VERIFICACION",
                    "justificacion": (
                        "El modelo no devolvió una evaluación "
                        "para este requisito."
                    ),
                    "documento_soporte": None,
                    "texto_evidencia": None,
                    "valor_exigido": requisito.get("valor_exigido"),
                    "valor_encontrado": None,
                    "brecha": None,
                    "observaciones": [],
                })

        # 3. Calcular indicadores.
        for item in resultado["evaluaciones"]:

            estado = item["estado"]

            if estado == "CUMPLE":
                resultado["cumple"] += 1

            elif estado == "NO CUMPLE":
                resultado["no_cumple"] += 1

            elif estado == "NO ENCONTRADO":
                resultado["no_encontrado"] += 1

            elif estado == "NO APLICA":
                resultado["no_aplica"] += 1

            else:
                resultado["pendiente_verificacion"] += 1

        resultado["total_requisitos"] = len(
            resultado["evaluaciones"]
        )

        resultado["estado"] = "EVALUACION COMPLETADA"

        resultado["limitaciones"].append(
            "La evaluación depende de la calidad y completitud "
            "de la documentación suministrada. Las conclusiones "
            "requieren revisión documental y jurídica antes de "
            "tomar decisiones de participación."
        )

    except Exception as e:
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            f"Error en evaluación de requisitos: {str(e)}"
        )

    return resultado