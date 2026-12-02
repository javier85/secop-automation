
from typing import Any, Dict, List, Optional


ESTADOS_CRITICOS = {
    "NO CUMPLE",
    "NO VIABLE",
}

ESTADOS_PENDIENTES = {
    "PENDIENTE",
    "PENDIENTE DE INFORMACION",
    "PENDIENTE DE VERIFICACION",
    "NO ENCONTRADO",
    "REQUIERE REVISION",
    "SIN INFORMACION",
}

ESTADOS_VALIDOS = {
    "CUMPLE",
    "NO CUMPLE",
    "PENDIENTE",
    "PENDIENTE DE INFORMACION",
    "PENDIENTE DE VERIFICACION",
    "NO ENCONTRADO",
    "NO APLICA",
    "REQUIERE REVISION",
    "VERIFICADO",
    "NO VIABLE",
    "VIABLE",
    "VIABLE CON CONDICIONES",
}


def _lista(valor: Any) -> List:
    if valor is None:
        return []

    if isinstance(valor, list):
        return valor

    return [valor]


def _texto(valor: Any) -> str:
    if valor is None:
        return ""

    return str(valor).strip()


def _estado(valor: Any) -> str:
    estado = _texto(valor).upper()

    equivalencias = {
        "PENDIENTE DE INFORMACIÓN": "PENDIENTE DE INFORMACION",
        "PENDIENTE DE VERIFICACIÓN": "PENDIENTE DE VERIFICACION",
        "NO APLICA": "NO APLICA",
        "VIABLE CON CONDICIONES": "VIABLE CON CONDICIONES",
    }

    return equivalencias.get(estado, estado)


def _extraer_estado(resultado: Optional[Dict]) -> str:
    if not isinstance(resultado, dict):
        return "PENDIENTE DE INFORMACION"

    estado = _estado(resultado.get("estado"))

    if not estado:
        estado = _estado(resultado.get("concepto"))

    if not estado:
        estado = _estado(resultado.get("concepto_final"))

    return estado or "PENDIENTE DE INFORMACION"


def _extraer_hallazgos(
    resultado: Optional[Dict],
    motor: str,
    campos: List[str],
) -> List[Dict]:
    hallazgos = []

    if not isinstance(resultado, dict):
        return hallazgos

    for campo in campos:
        for elemento in _lista(resultado.get(campo)):
            if isinstance(elemento, dict):
                hallazgo = dict(elemento)
                hallazgo.setdefault("motor", motor)
                hallazgo.setdefault("categoria", campo)
            else:
                hallazgo = {
                    "motor": motor,
                    "categoria": campo,
                    "descripcion": _texto(elemento),
                }

            if hallazgo.get("descripcion") or hallazgo.get("concepto"):
                hallazgos.append(hallazgo)

    return hallazgos


def _contar_estados_requisitos(
    evaluacion: Optional[Dict],
) -> Dict[str, int]:
    conteo = {
        "CUMPLE": 0,
        "NO CUMPLE": 0,
        "NO ENCONTRADO": 0,
        "PENDIENTE DE VERIFICACION": 0,
        "PENDIENTE DE INFORMACION": 0,
        "NO APLICA": 0,
    }

    if not isinstance(evaluacion, dict):
        return conteo

    requisitos = _lista(evaluacion.get("requisitos"))

    if not requisitos:
        requisitos = _lista(evaluacion.get("resultados"))

    if not requisitos:
        return conteo

    for requisito in requisitos:
        if not isinstance(requisito, dict):
            continue

        estado = _estado(requisito.get("estado"))

        if estado in conteo:
            conteo[estado] += 1
        elif estado in {
            "PENDIENTE",
            "REQUIERE REVISION",
        }:
            conteo["PENDIENTE DE VERIFICACION"] += 1

    return conteo


def _resumir_motor(
    nombre: str,
    resultado: Optional[Dict],
) -> Dict:
    if not isinstance(resultado, dict):
        return {
            "motor": nombre,
            "estado": "PENDIENTE DE INFORMACION",
            "disponible": False,
            "resumen": "No se recibió resultado de este motor.",
        }

    return {
        "motor": nombre,
        "estado": _extraer_estado(resultado),
        "disponible": True,
        "resumen": _texto(
            resultado.get("resumen")
            or resultado.get("concepto_final")
            or resultado.get("concepto")
        ),
    }


def consolidar_resultados_auditoria(
    ficha_proceso: Optional[Dict] = None,
    analisis_pliego: Optional[Dict] = None,
    matriz_evidencias: Optional[Dict] = None,
    evaluacion_requisitos: Optional[Dict] = None,
    evaluacion_proponente: Optional[Dict] = None,
    evaluacion_economica: Optional[Dict] = None,
    numero_proceso: str = "",
) -> Dict:
    """
    Consolida los resultados de los motores de auditoría SECOP II.

    No ejecuta modelos de IA ni modifica los resultados originales.

    Recibe:
        ficha_proceso:
            Resultado de extraer_ficha_proceso.

        analisis_pliego:
            Resultado de analizar_pliego.

        matriz_evidencias:
            Resultado de construir_matriz_evidencias.

        evaluacion_requisitos:
            Resultado de evaluar_requisitos_habilitantes.

        evaluacion_proponente:
            Resultado de evaluar_proponente.

        evaluacion_economica:
            Resultado de evaluar_oferta_economica.

        numero_proceso:
            Identificador del proceso SECOP II.

    Devuelve:
        Diagnóstico integral, estados por motor, hallazgos,
        riesgos, faltantes y concepto general.
    """

    motores = {
        "ficha_proceso": ficha_proceso,
        "pliego": analisis_pliego,
        "evidencias": matriz_evidencias,
        "requisitos": evaluacion_requisitos,
        "proponente": evaluacion_proponente,
        "economico": evaluacion_economica,
    }

    resumen_motores = [
        _resumir_motor(nombre, resultado)
        for nombre, resultado in motores.items()
    ]

    estados = {
        nombre: _extraer_estado(resultado)
        for nombre, resultado in motores.items()
    }

    hallazgos = []
    riesgos = []
    informacion_faltante = []
    limitaciones = []

    configuracion_hallazgos = {
        "pliego": [
            "inconsistencias",
            "observaciones",
            "hallazgos",
            "riesgos",
        ],
        "evidencias": [
            "hallazgos",
            "inconsistencias",
            "evidencias",
        ],
        "requisitos": [
            "hallazgos",
            "inconsistencias",
            "observaciones",
        ],
        "proponente": [
            "hallazgos",
            "brechas",
            "inconsistencias",
        ],
        "economico": [
            "inconsistencias",
            "validaciones",
            "hallazgos",
        ],
    }

    for nombre, resultado in motores.items():
        if not isinstance(resultado, dict):
            informacion_faltante.append(
                f"No se recibió resultado del motor: {nombre}."
            )
            continue

        campos = configuracion_hallazgos.get(nombre, [])

        hallazgos.extend(
            _extraer_hallazgos(resultado, nombre, campos)
        )

        riesgos.extend(
            _extraer_hallazgos(
                resultado,
                nombre,
                ["riesgos"],
            )
        )

        informacion_faltante.extend(
            _texto(item)
            for item in _lista(
                resultado.get("informacion_faltante")
            )
            if _texto(item)
        )

        limitaciones.extend(
            _texto(item)
            for item in _lista(
                resultado.get("limitaciones")
            )
            if _texto(item)
        )

    conteo_requisitos = _contar_estados_requisitos(
        evaluacion_requisitos
    )

    estados_criticos = [
        nombre
        for nombre, estado in estados.items()
        if estado in ESTADOS_CRITICOS
    ]

    estados_pendientes = [
        nombre
        for nombre, estado in estados.items()
        if estado in ESTADOS_PENDIENTES
        or estado not in ESTADOS_VALIDOS
    ]

    if estados_criticos:
        concepto = "NO VIABLE"
        descripcion = (
            "Se identificaron resultados críticos de incumplimiento "
            "o inviabilidad en uno o más motores."
        )

    elif estados_pendientes:
        concepto = "PENDIENTE DE INFORMACION"
        descripcion = (
            "La auditoría requiere información adicional o validaciones "
            "antes de emitir un concepto definitivo."
        )

    elif estados.get("proponente") == "VIABLE CON CONDICIONES":
        concepto = "VIABLE CON CONDICIONES"
        descripcion = (
            "El análisis identifica condiciones que deben resolverse "
            "antes de presentar la oferta."
        )

    elif all(
        estado in {"CUMPLE", "VERIFICADO", "NO APLICA", "VIABLE"}
        for estado in estados.values()
    ):
        concepto = "VIABLE"
        descripcion = (
            "Los motores disponibles no reportan incumplimientos "
            "ni pendientes de información."
        )

    else:
        concepto = "PENDIENTE DE INFORMACION"
        descripcion = (
            "No hay información suficiente para emitir un concepto "
            "integral definitivo."
        )

    if conteo_requisitos.get("NO CUMPLE", 0) > 0:
        if concepto != "NO VIABLE":
            concepto = "NO VIABLE"

        descripcion += (
            " Existen requisitos habilitantes evaluados como NO CUMPLE."
        )

    elif (
        conteo_requisitos.get("PENDIENTE DE VERIFICACION", 0) > 0
        or conteo_requisitos.get("PENDIENTE DE INFORMACION", 0) > 0
        or conteo_requisitos.get("NO ENCONTRADO", 0) > 0
    ):
        if concepto == "VIABLE":
            concepto = "PENDIENTE DE INFORMACION"

    return {
        "numero_proceso": numero_proceso,
        "estado": concepto,
        "concepto_general": descripcion,
        "resumen_motores": resumen_motores,
        "estados_motores": estados,
        "conteo_requisitos": conteo_requisitos,
        "hallazgos": hallazgos,
        "riesgos": riesgos,
        "informacion_faltante": sorted(
            set(informacion_faltante)
        ),
        "limitaciones": sorted(
            set(limitaciones)
        ),
        "motores_ejecutados": sum(
            1
            for resultado in motores.values()
            if isinstance(resultado, dict)
        ),
        "motores_totales": len(motores),
        "dictamen": {
            "resultado": concepto,
            "requiere_revision_humana": concepto != "VIABLE",
            "estados_criticos": estados_criticos,
            "estados_pendientes": estados_pendientes,
        },
    }
