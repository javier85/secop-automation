from typing import Any, Dict, List, Optional

ESTADOS = {
    "CUMPLE",
    "NO CUMPLE",
    "PENDIENTE DE INFORMACION",
    "NO APLICA",
    "REQUIERE REVISION",
}

def _lista(valor: Any) -> List:
    if isinstance(valor, list):
        return valor
    if valor is None:
        return []
    return [valor]

def _estado(valor: Any) -> str:
    estado = str(valor or "").strip().upper()

    equivalencias = {
        "SIN DOCUMENTACION": "PENDIENTE DE INFORMACION",
        "SIN DOCUMENTACIÓN": "PENDIENTE DE INFORMACION",
        "NO ENCONTRADO": "PENDIENTE DE INFORMACION",
        "PENDIENTE": "PENDIENTE DE INFORMACION",
        "ERROR": "REQUIERE REVISION",
        "EVALUACION COMPLETADA": "PENDIENTE DE INFORMACION",
        "TRAZABILIDAD PENDIENTE": "PENDIENTE DE INFORMACION",
        "PROCESADO CON OBSERVACIONES": "REQUIERE REVISION",
        "ANALIZADO": "PENDIENTE DE INFORMACION",
    }

    if estado in ESTADOS:
        return estado

    return equivalencias.get(
        estado,
        "PENDIENTE DE INFORMACION",
    )

def _agregar_hallazgo(
    hallazgos: List[Dict],
    categoria: str,
    estado: str,
    descripcion: str,
    soporte: str = "",
    criticidad: str = "MEDIA",
) -> None:
    hallazgos.append({
        "categoria": categoria,
        "estado": _estado(estado),
        "descripcion": descripcion,
        "soporte": soporte,
        "criticidad": criticidad,
    })

def _revisar_validaciones(
    hallazgos: List[Dict],
    resultado: Optional[Dict],
    categoria: str,
) -> None:
    if not isinstance(resultado, dict):
        _agregar_hallazgo(
            hallazgos,
            categoria,
            "PENDIENTE DE INFORMACION",
            f"No se recibió el resultado de {categoria.lower()}.",
            criticidad="ALTA",
        )
        return

    # El motor de requisitos entrega "evaluaciones".
    # Otros módulos pueden entregar "validaciones".
    registros = resultado.get("evaluaciones")

    if not registros:
        registros = resultado.get("validaciones")

    registros = _lista(registros)

    if categoria == "REQUISITOS" and not registros:
        _agregar_hallazgo(
            hallazgos,
            categoria,
            "PENDIENTE DE INFORMACION",
            "El módulo no entregó evaluaciones individuales de los requisitos.",
            criticidad="ALTA",
        )

    for item in registros:
        if not isinstance(item, dict):
            continue

        estado = _estado(item.get("estado"))

        if estado in ("CUMPLE", "NO APLICA"):
            continue

        descripcion = (
            item.get("descripcion")
            or item.get("concepto")
            or item.get("nombre")
            or item.get("requisito_nombre")
            or item.get("requisito_id")
            or "Validación sin descripción."
        )

        soporte = (
            item.get("soporte")
            or item.get("documento_soporte")
            or ""
        )

        texto_evidencia = item.get("texto_evidencia")

        if texto_evidencia:
            soporte = f"{soporte} | {texto_evidencia}".strip(" |")

        _agregar_hallazgo(
            hallazgos,
            categoria,
            estado,
            str(descripcion),
            str(soporte),
            "ALTA" if estado == "NO CUMPLE" else "MEDIA",
        )

    for campo in ("inconsistencias", "riesgos"):
        for item in _lista(resultado.get(campo)):
            if isinstance(item, dict):
                descripcion = (
                    item.get("descripcion")
                    or item.get("hallazgo")
                    or str(item)
                )
            else:
                descripcion = str(item)

            _agregar_hallazgo(
                hallazgos,
                categoria,
                "REQUIERE REVISION",
                descripcion,
                criticidad="ALTA" if campo == "inconsistencias" else "MEDIA",
            )

    for item in _lista(resultado.get("informacion_faltante")):
        _agregar_hallazgo(
            hallazgos,
            categoria,
            "PENDIENTE DE INFORMACION",
            str(item),
            criticidad="MEDIA",
        )

def _revisar_documentos(
    hallazgos: List[Dict],
    inventario: List[Dict],
    documentos_exigidos: List[Dict],
) -> None:
    nombres_inventariados = {
        str(item.get("nombre", "")).strip().lower()
        for item in inventario
        if isinstance(item, dict)
    }

    for documento in documentos_exigidos:
        if not isinstance(documento, dict):
            continue

        nombre = str(
            documento.get("nombre")
            or documento.get("documento")
            or ""
        ).strip()

        if not nombre:
            continue

        obligatorio = documento.get("obligatorio", True)

        if not obligatorio:
            continue

        presente = any(
            nombre.lower() in archivo
            for archivo in nombres_inventariados
        )

        if not presente:
            _agregar_hallazgo(
                hallazgos,
                "DOCUMENTOS",
                "PENDIENTE DE INFORMACION",
                f"No se identificó en el inventario el documento exigido: {nombre}.",
                criticidad="ALTA",
            )

def revisar_oferta_final(
    resultados_auditoria: Dict,
    inventario_documental: Optional[List[Dict]] = None,
    documentos_exigidos: Optional[List[Dict]] = None,
    numero_proceso: str = "",
    nombre_proponente: str = "GESSTIONANDO",
) -> Dict:
    """
    Ejecuta el control final de integridad de una oferta.

    Consolida resultados previos y detecta:
    - Requisitos habilitantes no cumplidos o pendientes.
    - Riesgos de capacidad del proponente.
    - Observaciones económicas.
    - Documentos obligatorios no identificados.
    - Errores y limitaciones del procesamiento documental.

    No certifica autenticidad, firmas, vigencias ni contenido jurídico
    de documentos que no hayan sido verificados previamente.
    """

    resultados_auditoria = resultados_auditoria or {}
    inventario_documental = inventario_documental or []
    documentos_exigidos = documentos_exigidos or []

    hallazgos = []

    modulos = [
        ("REQUISITOS", "requisitos"),
        ("PROPONENTE", "proponente"),
        ("ECONOMICO", "economico"),
        ("PLIEGO", "pliego"),
        ("EVIDENCIAS", "evidencias"),
    ]

    estados_operativos = {
        "EVALUACION COMPLETADA",
        "ANALIZADO",
        "EXTRAIDO",
    }

    estados_que_requieren_atencion = {
        "TRAZABILIDAD PENDIENTE",
        "SIN DOCUMENTACION",
        "SIN DOCUMENTACIÓN",
        "NO ENCONTRADO",
        "PENDIENTE",
        "ERROR",
        "PROCESADO CON OBSERVACIONES",
    }

    for categoria, clave in modulos:
        resultado = resultados_auditoria.get(clave)

        if resultado is None:
            _agregar_hallazgo(
                hallazgos,
                categoria,
                "PENDIENTE DE INFORMACION",
                f"No se recibió el resultado del módulo {clave}.",
                criticidad="ALTA",
            )
            continue

        if not isinstance(resultado, dict):
            _agregar_hallazgo(
                hallazgos,
                categoria,
                "REQUIERE REVISION",
                f"El resultado del módulo {clave} tiene un formato inválido.",
                criticidad="ALTA",
            )
            continue

        estado_original = str(
            resultado.get("estado") or ""
        ).strip().upper()

        # Los estados operativos indican que una etapa se ejecutó,
        # pero no demuestran cumplimiento contractual.
        if estado_original not in estados_operativos:
            if (
                estado_original in ESTADOS
                and estado_original not in ("CUMPLE", "NO APLICA")
            ) or estado_original in estados_que_requieren_atencion:

                estado_modulo = _estado(estado_original)

                _agregar_hallazgo(
                    hallazgos,
                    categoria,
                    estado_modulo,
                    str(
                        resultado.get("resumen")
                        or resultado.get("concepto_final")
                        or f"El módulo {clave} requiere atención."
                    ),
                    criticidad=(
                        "ALTA"
                        if estado_modulo == "NO CUMPLE"
                        else "MEDIA"
                    ),
                )

        _revisar_validaciones(
            hallazgos,
            resultado,
            categoria,
        )

    _revisar_documentos(
        hallazgos,
        inventario_documental,
        documentos_exigidos,
    )

    # Los errores de procesamiento documental no se consideran
    # automáticamente incumplimientos del proponente.
    for error in _lista(resultados_auditoria.get("errores_documentales")):
        _agregar_hallazgo(
            hallazgos,
            "DOCUMENTOS",
            "REQUIERE REVISION",
            str(error),
            criticidad="ALTA",
        )

    for limitacion in _lista(resultados_auditoria.get("limitaciones")):
        _agregar_hallazgo(
            hallazgos,
            "LIMITACIONES",
            "REQUIERE REVISION",
            str(limitacion),
            criticidad="MEDIA",
        )

    conteo = {
        estado: sum(
            1 for hallazgo in hallazgos
            if hallazgo["estado"] == estado
        )
        for estado in ESTADOS
    }

    estados_hallazgos = {
        hallazgo["estado"] for hallazgo in hallazgos
    }

    if "NO CUMPLE" in estados_hallazgos:
        estado_final = "NO CUMPLE"
        concepto = (
            "Se identificaron incumplimientos documentales o "
            "contractuales que deben revisarse antes de considerar "
            "la presentación de la oferta."
        )

    elif "PENDIENTE DE INFORMACION" in estados_hallazgos:
        estado_final = "PENDIENTE DE INFORMACION"
        concepto = (
            "La revisión final está incompleta. Se requiere aportar "
            "o verificar la información pendiente."
        )

    elif "REQUIERE REVISION" in estados_hallazgos:
        estado_final = "REQUIERE REVISION"
        concepto = (
            "Existen inconsistencias, errores o riesgos que requieren "
            "revisión antes de emitir un concepto definitivo."
        )

    else:
        estado_final = "PENDIENTE DE INFORMACION"
        concepto = (
            "No se identificaron hallazgos adversos, pero los resultados "
            "disponibles no permiten certificar el cumplimiento integral "
            "de los requisitos."
        )

    return {
        "numero_proceso": numero_proceso,
        "nombre_proponente": nombre_proponente,
        "estado": estado_final,
        "concepto_final": concepto,
        "total_hallazgos": len(hallazgos),
        "conteo_estados": conteo,
        "hallazgos": hallazgos,
        "documentos_inventariados": len(inventario_documental),
        "documentos_exigidos": len(documentos_exigidos),
        "controles_realizados": [
            "Revisión de requisitos",
            "Revisión del proponente",
            "Revisión económica",
            "Revisión de pliego",
            "Revisión de evidencias",
            "Control de inventario documental",
            "Control de errores y limitaciones",
        ],
        "limitaciones": [
            "La presencia de un archivo en el inventario no demuestra "
            "que su contenido sea correcto.",
            "No se certificaron firmas, autenticidad ni vigencias.",
            "La revisión depende de los resultados recibidos de los módulos.",
            "Los documentos exigidos deben suministrarse expresamente "
            "para comprobar su presencia.",
        ],
    }

# Alias para mantener compatibilidad con posibles llamadas anteriores.
def ejecutar_revision_final(*args, **kwargs) -> Dict:
    return revisar_oferta_final(*args, **kwargs)