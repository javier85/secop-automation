
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

import json_repair

from config import DEFAULT_LLM_MODEL


PROMPT_EVALUACION_ECONOMICA = """
Actúa como auditor económico especializado en contratación pública colombiana.

Tu tarea es evaluar la información económica de un proceso de contratación
y contrastarla con las condiciones establecidas en el pliego y sus adendas.

REGLAS OBLIGATORIAS:

1. No inventes precios, cantidades, porcentajes, presupuestos ni valores.
2. No supongas tarifas de IVA, AIU, estampillas, retenciones o impuestos.
3. Diferencia los valores expresamente encontrados de los valores calculados.
4. No declares cumplimiento si falta información necesaria para comprobarlo.
5. No confundas el presupuesto oficial con el valor de la oferta.
6. Comprueba las operaciones aritméticas cuando existan datos suficientes.
7. Identifica diferencias entre formularios económicos y condiciones del pliego.
8. Revisa cantidades, unidades, precios unitarios, subtotales y totales.
9. Revisa AIU, IVA y demás componentes únicamente cuando el proceso los contemple.
10. Identifica precios artificialmente bajos solo cuando existan criterios
    o información suficiente para sustentarlo. No inventes umbrales.
11. Identifica ofertas que superen el presupuesto o los topes establecidos.
12. Si existen documentos contradictorios, registra la contradicción.
13. Toda conclusión debe tener soporte en la información suministrada.
14. Si no existe formulario económico o información suficiente, declara
    PENDIENTE DE INFORMACION.
15. Diferencia el presupuesto oficial de la disponibilidad presupuestal
    certificada mediante CDP.
16. Un CDP acredita disponibilidad presupuestal, pero su valor no debe
    asumirse automáticamente como presupuesto oficial del proceso.
17. Utiliza los documentos presupuestales como evidencia de respaldo
    de la disponibilidad presupuestal y registra contradicciones.
18. Utiliza el estudio de mercado como referencia para analizar precios,
    cantidades y razonabilidad económica.
19. Las cotizaciones del estudio de mercado no son ofertas económicas
    presentadas por los proponentes.
20. No calcules el cumplimiento económico de un proponente utilizando
    cotizaciones del estudio de mercado como si fueran su oferta.
21. Identifica expresamente la fuente documental de cada valor utilizado.

ESTADOS PERMITIDOS:

- CUMPLE
- NO CUMPLE
- PENDIENTE DE INFORMACION
- NO APLICA
- REQUIERE REVISION

Devuelve exclusivamente un objeto JSON válido con esta estructura:

{
    "estado": "CUMPLE | NO CUMPLE | PENDIENTE DE INFORMACION | REQUIERE REVISION",
    "resumen": "",
    "moneda": "",
    "presupuesto_oficial": null,
    "valor_oferta": null,
    "diferencia_presupuesto": null,
    "porcentaje_presupuesto_utilizado": null,
    "componentes_economicos": [
        {
            "concepto": "",
            "valor": null,
            "porcentaje": null,
            "origen": "DOCUMENTO | CALCULO | NO DETERMINADO",
            "soporte": ""
        }
    ],
    "validaciones": [
        {
            "concepto": "",
            "estado": "CUMPLE | NO CUMPLE | PENDIENTE DE INFORMACION | NO APLICA | REQUIERE REVISION",
            "descripcion": "",
            "valor_encontrado": null,
            "valor_exigido": null,
            "soporte": ""
        }
    ],
    "inconsistencias": [],
    "riesgos": [],
    "informacion_faltante": [],
    "documentos_revisados": [],
    "limitaciones": [],
    "concepto_final": ""
}

No conviertas una ausencia de información en incumplimiento.
No declares una oferta viable económicamente si hay validaciones críticas pendientes.
"""


def _normalizar_numero(valor: Any) -> Optional[Decimal]:
    """
    Convierte valores numéricos habituales en Colombia a Decimal.

    Admite:
    - 1500000
    - 1.500.000
    - 1.500.000,50
    - 1500000.50

    No interpreta textos ambiguos como cifras.
    """
    if valor is None or isinstance(valor, bool):
        return None

    if isinstance(valor, Decimal):
        return valor

    if isinstance(valor, (int, float)):
        try:
            return Decimal(str(valor))
        except InvalidOperation:
            return None

    texto = str(valor).strip()
    if not texto:
        return None

    texto = texto.replace("$", "").replace("COP", "")
    texto = texto.replace(" ", "").replace("%", "")

    if not re.fullmatch(r"-?[\d.,]+", texto):
        return None

    if "," in texto and "." in texto:
        # Formato colombiano: 1.500.000,50
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            # Formato internacional: 1,500,000.50
            texto = texto.replace(",", "")

    elif "," in texto:
        partes = texto.split(",")
        if len(partes) == 2 and len(partes[1]) <= 2:
            texto = texto.replace(",", ".")
        else:
            texto = texto.replace(",", "")

    elif "." in texto:
        partes = texto.split(".")
        if len(partes) > 1 and all(len(p) == 3 for p in partes[1:]):
            texto = texto.replace(".", "")

    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def _a_numero_json(valor: Any) -> Optional[float]:
    numero = _normalizar_numero(valor)
    return float(numero) if numero is not None else None


def _normalizar_lista(valor: Any) -> List:
    if isinstance(valor, list):
        return valor
    if valor is None:
        return []
    return [valor]


def _extraer_json(respuesta: str) -> Dict:
    """
    Recupera el objeto JSON generado por el modelo.
    """
    if not respuesta:
        raise ValueError("El modelo no devolvió contenido.")

    texto = respuesta.strip()

    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?\s*", "", texto, flags=re.IGNORECASE)
        texto = re.sub(r"\s*```$", "", texto)

    try:
        resultado = json.loads(texto)
    except (json.JSONDecodeError, TypeError):
        resultado = json_repair.loads(texto)

    if not isinstance(resultado, dict):
        raise ValueError("La respuesta de IA no contiene un objeto JSON.")

    return resultado


def _calcular_indicadores(
    resultado: Dict,
    datos_presupuesto: Optional[Dict] = None
) -> Dict:
    """
    Calcula indicadores únicamente cuando existen valores numéricos válidos.
    No sustituye los valores reportados por el modelo.
    """
    datos_presupuesto = datos_presupuesto or {}

    presupuesto = _normalizar_numero(
        datos_presupuesto.get("presupuesto_oficial")
    )

    oferta = _normalizar_numero(
        resultado.get("valor_oferta")
    )

    if presupuesto is None:
        presupuesto = _normalizar_numero(
            resultado.get("presupuesto_oficial")
        )

    if presupuesto is not None:
        resultado["presupuesto_oficial"] = float(presupuesto)

    if oferta is not None:
        resultado["valor_oferta"] = float(oferta)

    if presupuesto is not None and oferta is not None:
        diferencia = presupuesto - oferta

        resultado["diferencia_presupuesto"] = float(diferencia)

        if presupuesto > 0:
            porcentaje = (oferta / presupuesto) * Decimal("100")
            resultado["porcentaje_presupuesto_utilizado"] = float(
                porcentaje.quantize(Decimal("0.01"))
            )
        else:
            resultado.setdefault(
                "limitaciones", []
            ).append(
                "No se calculó el porcentaje de utilización porque "
                "el presupuesto oficial no es mayor que cero."
            )

    else:
        resultado["diferencia_presupuesto"] = None
        resultado["porcentaje_presupuesto_utilizado"] = None

    return resultado


def _normalizar_resultado(resultado: Dict) -> Dict:
    estados = {
        "CUMPLE",
        "NO CUMPLE",
        "PENDIENTE DE INFORMACION",
        "NO APLICA",
        "REQUIERE REVISION",
    }

    estado = str(resultado.get("estado", "")).strip().upper()

    if estado not in estados:
        estado = "PENDIENTE DE INFORMACION"

    resultado["estado"] = estado

    campos_lista = [
        "componentes_economicos",
        "validaciones",
        "inconsistencias",
        "riesgos",
        "informacion_faltante",
        "documentos_revisados",
        "limitaciones",
    ]

    for campo in campos_lista:
        resultado[campo] = _normalizar_lista(resultado.get(campo))

    for campo in [
        "presupuesto_oficial",
        "valor_oferta",
        "diferencia_presupuesto",
        "porcentaje_presupuesto_utilizado",
    ]:
        resultado[campo] = _a_numero_json(resultado.get(campo))

    for componente in resultado["componentes_economicos"]:
        if not isinstance(componente, dict):
            continue

        componente["valor"] = _a_numero_json(componente.get("valor"))
        componente["porcentaje"] = _a_numero_json(
            componente.get("porcentaje")
        )

    for validacion in resultado["validaciones"]:
        if not isinstance(validacion, dict):
            continue

        estado_validacion = str(
            validacion.get("estado", "PENDIENTE DE INFORMACION")
        ).strip().upper()

        if estado_validacion not in estados:
            estado_validacion = "PENDIENTE DE INFORMACION"

        validacion["estado"] = estado_validacion

        validacion["valor_encontrado"] = _a_numero_json(
            validacion.get("valor_encontrado")
        )

        validacion["valor_exigido"] = _a_numero_json(
            validacion.get("valor_exigido")
        )

    resultado.setdefault("resumen", "")
    resultado.setdefault("concepto_final", "")

    return resultado


def evaluar_oferta_economica(
    texto_economico: str,
    reglas_pliego: Optional[Dict] = None,
    datos_presupuesto: Optional[Dict] = None,
    texto_presupuestal: str = "",
    texto_estudio_mercado: str = "",
    numero_proceso: str = "",
    model: str = DEFAULT_LLM_MODEL,
) -> Dict:
    """
    Evalúa la información económica de una licitación.

    Args:
        texto_economico:
            Texto extraído de formularios económicos, presupuestos,
            cotizaciones y demás documentos de la oferta.

        reglas_pliego:
            Reglas económicas extraídas del pliego y sus adendas.

        datos_presupuesto:
            Datos estructurados conocidos. Puede contener:
            presupuesto_oficial, moneda y otros valores confirmados.

        numero_proceso:
            Identificador del proceso SECOP II.

        model:
            Modelo Ollama que realizará la evaluación.

    Returns:
        Diccionario con evaluación económica, indicadores,
        validaciones, inconsistencias y riesgos.
    """

    if not texto_economico or not texto_economico.strip():
        return {
            "estado": "PENDIENTE DE INFORMACION",
            "resumen": "No se recibió información económica para evaluar.",
            "numero_proceso": numero_proceso,
            "presupuesto_oficial": None,
            "valor_oferta": None,
            "diferencia_presupuesto": None,
            "porcentaje_presupuesto_utilizado": None,
            "componentes_economicos": [],
            "validaciones": [],
            "inconsistencias": [],
            "riesgos": [],
            "informacion_faltante": [
                "Formulario o propuesta económica.",
                "Valores de la oferta.",
                "Cantidades y precios unitarios, cuando apliquen.",
            ],
            "documentos_revisados": [],
            "limitaciones": [
                "No es posible emitir un concepto económico sin documentos."
            ],
            "concepto_final": "Evaluación económica pendiente.",
        }

    # Importación local para evitar dependencias circulares.
    from services.ai_service import consultar_ollama

    reglas_json = json.dumps(
        reglas_pliego or {},
        ensure_ascii=False,
        default=str,
    )

    presupuesto_json = json.dumps(
        datos_presupuesto or {},
        ensure_ascii=False,
        default=str,
    )

    limite_texto = 50000
    texto_recortado = texto_economico[:limite_texto]

    prompt = f"""
{PROMPT_EVALUACION_ECONOMICA}

DATOS DEL PROCESO:
{numero_proceso or "No informado"}

DATOS ESTRUCTURADOS DEL PRESUPUESTO:
{presupuesto_json}

REGLAS ECONÓMICAS EXTRAÍDAS DEL PLIEGO:
{reglas_json}

DOCUMENTACIÓN ECONÓMICA Y OFERTA:
<documentacion>
{texto_recortado}
</documentacion>

Realiza la evaluación económica y devuelve exclusivamente el JSON solicitado.
"""

    respuesta = consultar_ollama(
        prompt=prompt,
        model=model,
        system_prompt=(
            "Eres un auditor económico de contratación pública colombiana. "
            "Trabaja exclusivamente con evidencia suministrada. "
            "No inventes cifras ni condiciones."
        ),
        temperature=0.1,
    )

    resultado = _extraer_json(respuesta)
    resultado = _normalizar_resultado(resultado)

    resultado["numero_proceso"] = numero_proceso

    resultado = _calcular_indicadores(
        resultado,
        datos_presupuesto=datos_presupuesto,
    )

    if len(texto_economico) > limite_texto:
        resultado["limitaciones"].append(
            f"La documentación fue limitada a {limite_texto} caracteres. "
            "Puede existir información económica adicional no evaluada."
        )

    # Evita un concepto de cumplimiento cuando existen validaciones
    # críticas pendientes de información.
    estados_validacion = {
        str(item.get("estado", "")).upper()
        for item in resultado["validaciones"]
        if isinstance(item, dict)
    }

    if (
        resultado["estado"] == "CUMPLE"
        and "PENDIENTE DE INFORMACION" in estados_validacion
    ):
        resultado["estado"] = "PENDIENTE DE INFORMACION"
        resultado["concepto_final"] = (
            "No es posible confirmar el cumplimiento económico "
            "hasta resolver las validaciones pendientes."
        )

    if (
        resultado["estado"] == "CUMPLE"
        and "REQUIERE REVISION" in estados_validacion
    ):
        resultado["estado"] = "REQUIERE REVISION"

    return resultado
