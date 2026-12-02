
import json
import re

import json_repair

from config import DEFAULT_LLM_MODEL


PROMPT_EVALUACION_PROPONENTE = """
Actúa como consultor senior en estructuración de proponentes
y contratación estatal colombiana.

Evalúa la capacidad de participación de la empresa frente a los
requisitos de un proceso de contratación.

La empresa principal que se evalúa es GESSTIONANDO.

OBJETIVO:

Determinar si la empresa puede participar:
1. Individualmente.
2. En consorcio.
3. En unión temporal.
4. Con aliados estratégicos, cuando el pliego lo permita.

REGLAS OBLIGATORIAS:

1. Utiliza exclusivamente la información empresarial suministrada.
2. No inventes contratos, experiencia, ingresos, indicadores,
   certificaciones, personal, activos ni capacidades.
3. No atribuyas a GESSTIONANDO la experiencia de un aliado.
4. Diferencia experiencia propia y experiencia aportada por aliados.
5. No supongas que un aliado puede complementar cualquier requisito.
6. Verifica las condiciones del pliego para consorcios y uniones
   temporales antes de considerar una capacidad conjunta.
7. No inventes porcentajes de participación.
8. No declares que existe un consorcio o unión temporal constituido
   si no se suministró evidencia.
9. Identifica requisitos que no pueden acreditarse con la información
   disponible.
10. Diferencia capacidades acreditadas, potenciales y no demostradas.
11. No confundas una recomendación comercial con una conclusión
    jurídica.
12. Si falta información, clasifica el resultado como pendiente.
13. No declares VIABLE cuando existan requisitos críticos sin verificar.

Evalúa como mínimo:

- Existencia y capacidad jurídica.
- Experiencia general y específica.
- Experiencia acreditable en contratos.
- Capacidad financiera.
- Capacidad organizacional.
- Personal y equipo técnico.
- Capacidad operativa.
- Certificaciones y habilitaciones.
- Posibilidad de complementar capacidades con aliados.
- Riesgos de participación.

ESTADOS PERMITIDOS:

ACREDITADO
PARCIALMENTE ACREDITADO
NO ACREDITADO
PENDIENTE DE INFORMACION
NO APLICA

MODALIDADES DE PARTICIPACION:

INDIVIDUAL
CONSORCIO
UNION TEMPORAL
PENDIENTE DE DEFINICION

Devuelve exclusivamente JSON válido con esta estructura:

{
  "proponente": "GESSTIONANDO",
  "perfil_empresarial": {
    "capacidad_juridica": null,
    "experiencia": null,
    "capacidad_financiera": null,
    "capacidad_organizacional": null,
    "capacidad_tecnica": null,
    "capacidad_operativa": null
  },
  "evaluacion_capacidades": [],
  "brechas": [],
  "capacidades_complementables": [],
  "riesgos": [],
  "modalidades_participacion": [],
  "modalidad_recomendada": "PENDIENTE DE DEFINICION",
  "concepto": "PENDIENTE DE INFORMACION",
  "justificacion": [],
  "informacion_requerida": []
}

Cada elemento de evaluacion_capacidades debe contener:

{
  "categoria": null,
  "capacidad": null,
  "estado": "PENDIENTE DE INFORMACION",
  "soporte": null,
  "observacion": null,
  "requisito_relacionado": null
}

Cada elemento de capacidades_complementables debe contener:

{
  "requisito": null,
  "capacidad_faltante": null,
  "perfil_aliado_requerido": null,
  "condiciones": [],
  "estado": "PENDIENTE DE INFORMACION"
}

No incluyas explicaciones fuera del JSON.
"""


ESTADOS_CAPACIDAD = {
    "ACREDITADO",
    "PARCIALMENTE ACREDITADO",
    "NO ACREDITADO",
    "PENDIENTE DE INFORMACION",
    "NO APLICA",
}

MODALIDADES = {
    "INDIVIDUAL",
    "CONSORCIO",
    "UNION TEMPORAL",
    "PENDIENTE DE DEFINICION",
}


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


def _lista(valor):
    if isinstance(valor, list):
        return valor

    if valor is None:
        return []

    return [valor]


def _estado_capacidad(valor):
    estado = str(valor or "").strip().upper()

    if estado in ESTADOS_CAPACIDAD:
        return estado

    return "PENDIENTE DE INFORMACION"


def _normalizar_modalidad(valor):
    modalidad = str(valor or "").strip().upper()

    if modalidad in MODALIDADES:
        return modalidad

    return "PENDIENTE DE DEFINICION"


def _normalizar_resultado(datos: dict) -> dict:
    """
    Homologa la estructura de salida y restringe
    estados y modalidades.
    """

    perfil = datos.get("perfil_empresarial", {})

    if not isinstance(perfil, dict):
        perfil = {}

    categorias = [
        "capacidad_juridica",
        "experiencia",
        "capacidad_financiera",
        "capacidad_organizacional",
        "capacidad_tecnica",
        "capacidad_operativa",
    ]

    perfil_normalizado = {}

    for categoria in categorias:
        valor = perfil.get(categoria)

        if isinstance(valor, dict):
            valor = valor.get("estado")

        perfil_normalizado[categoria] = _estado_capacidad(
            valor
        )

    capacidades = []

    for item in _lista(datos.get("evaluacion_capacidades")):
        if not isinstance(item, dict):
            continue

        capacidades.append({
            "categoria": item.get("categoria"),
            "capacidad": item.get("capacidad"),
            "estado": _estado_capacidad(item.get("estado")),
            "soporte": item.get("soporte"),
            "observacion": item.get("observacion"),
            "requisito_relacionado": item.get(
                "requisito_relacionado"
            ),
        })

    complementables = []

    for item in _lista(datos.get("capacidades_complementables")):
        if not isinstance(item, dict):
            continue

        complementables.append({
            "requisito": item.get("requisito"),
            "capacidad_faltante": item.get(
                "capacidad_faltante"
            ),
            "perfil_aliado_requerido": item.get(
                "perfil_aliado_requerido"
            ),
            "condiciones": _lista(item.get("condiciones")),
            "estado": _estado_capacidad(item.get("estado")),
        })

    modalidades = []

    for modalidad in _lista(
        datos.get("modalidades_participacion")
    ):
        if not isinstance(modalidad, dict):
            continue

        modalidades.append({
            "modalidad": _normalizar_modalidad(
                modalidad.get("modalidad")
            ),
            "estado": modalidad.get("estado"),
            "justificacion": modalidad.get("justificacion"),
            "condiciones": _lista(
                modalidad.get("condiciones")
            ),
        })

    concepto = str(
        datos.get("concepto") or "PENDIENTE DE INFORMACION"
    ).strip().upper()

    conceptos_permitidos = {
        "VIABLE",
        "VIABLE CON CONDICIONES",
        "NO VIABLE",
        "PENDIENTE DE INFORMACION",
    }

    if concepto not in conceptos_permitidos:
        concepto = "PENDIENTE DE INFORMACION"

    return {
        "proponente": datos.get("proponente") or "GESSTIONANDO",
        "perfil_empresarial": perfil_normalizado,
        "evaluacion_capacidades": capacidades,
        "brechas": _lista(datos.get("brechas")),
        "capacidades_complementables": complementables,
        "riesgos": _lista(datos.get("riesgos")),
        "modalidades_participacion": modalidades,
        "modalidad_recomendada": _normalizar_modalidad(
            datos.get("modalidad_recomendada")
        ),
        "concepto": concepto,
        "justificacion": _lista(datos.get("justificacion")),
        "informacion_requerida": _lista(
            datos.get("informacion_requerida")
        ),
    }


def evaluar_proponente(
    texto_empresarial: str,
    requisitos: list,
    evaluacion_requisitos: dict = None,
    aliados: list = None,
    reglas_pliego: dict = None,
    numero_proceso: str = "",
    nombre_proponente: str = "GESSTIONANDO",
    model: str = DEFAULT_LLM_MODEL,
) -> dict:
    """
    Evalúa la capacidad empresarial del proponente.

    Entradas:
        texto_empresarial:
            Documentación y perfil de la empresa.

        requisitos:
            Requisitos extraídos del pliego.

        evaluacion_requisitos:
            Resultado de requirements_engine.

        aliados:
            Información documental de posibles aliados.

        reglas_pliego:
            Reglas aplicables a consorcios y uniones temporales.

        numero_proceso:
            Identificador SECOP II.

        nombre_proponente:
            Nombre de la empresa principal.

    Salida:
        Perfil, brechas, capacidades complementables,
        modalidades de participación y concepto.
    """

    resultado = {
        "estado": "PENDIENTE",
        "numero_proceso": numero_proceso,
        "proponente": nombre_proponente,
        "perfil_empresarial": {},
        "evaluacion_capacidades": [],
        "brechas": [],
        "capacidades_complementables": [],
        "riesgos": [],
        "modalidades_participacion": [],
        "modalidad_recomendada": "PENDIENTE DE DEFINICION",
        "concepto": "PENDIENTE DE INFORMACION",
        "justificacion": [],
        "informacion_requerida": [],
        "errores": [],
        "limitaciones": [],
    }

    if not isinstance(requisitos, list):
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            "Los requisitos deben recibirse como una lista."
        )
        return resultado

    if not texto_empresarial or not texto_empresarial.strip():
        resultado["estado"] = "SIN INFORMACION EMPRESARIAL"
        resultado["limitaciones"].append(
            "No se suministró documentación empresarial. "
            "No es posible acreditar capacidades."
        )
        resultado["informacion_requerida"].append(
            "Documentación jurídica, financiera, técnica "
            "y de experiencia del proponente."
        )
        return resultado

    try:
        from services.ai_service import consultar_ollama

        contexto = {
            "numero_proceso": numero_proceso,
            "proponente": nombre_proponente,
            "requisitos_del_proceso": requisitos,
            "evaluacion_requisitos": evaluacion_requisitos or {},
            "aliados": aliados or [],
            "reglas_pliego": reglas_pliego or {},
            "documentacion_empresarial": texto_empresarial[:45000],
        }

        prompt = (
            PROMPT_EVALUACION_PROPONENTE
            + "\n\nINFORMACION PARA EVALUAR:\n"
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
                "Eres un consultor experto en estructuración "
                "de proponentes para contratación estatal colombiana. "
                "No inventes capacidades ni documentos. "
                "Responde exclusivamente con JSON válido."
            ),
            temperature=0.1,
        )

        if not respuesta or not str(respuesta).strip():
            raise ValueError(
                "El modelo no devolvió resultados."
            )

        datos = json_repair.loads(
            _limpiar_respuesta(respuesta)
        )

        if not isinstance(datos, dict):
            raise ValueError(
                "La respuesta no contiene un objeto JSON."
            )

        evaluacion = _normalizar_resultado(datos)

        resultado.update(evaluacion)

        # Evitar una conclusión positiva si existen
        # requisitos críticos sin verificar.
        estados_pendientes = {
            "PENDIENTE DE VERIFICACION",
            "NO ENCONTRADO",
        }

        evaluaciones = (
            evaluacion_requisitos or {}
        ).get("evaluaciones", [])

        pendientes = [
            item
            for item in evaluaciones
            if isinstance(item, dict)
            and item.get("estado") in estados_pendientes
        ]

        if pendientes and resultado["concepto"] == "VIABLE":
            resultado["concepto"] = (
                "PENDIENTE DE INFORMACION"
            )

            resultado["justificacion"].append(
                "Existen requisitos habilitantes pendientes "
                "de verificación."
            )

        if aliados and not reglas_pliego:
            resultado["limitaciones"].append(
                "No se suministraron reglas específicas del pliego "
                "para validar la participación conjunta."
            )

        resultado["estado"] = "EVALUACION COMPLETADA"

        resultado["limitaciones"].append(
            "La capacidad complementable con aliados es una "
            "posibilidad de estructuración y no acredita por sí "
            "misma la existencia de un consorcio o unión temporal."
        )

    except Exception as e:
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            f"Error al evaluar el proponente: {str(e)}"
        )

    return resultado
