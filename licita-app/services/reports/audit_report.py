from datetime import datetime
from typing import Any, Dict, List, Optional
import json

def _lista(valor: Any) -> List:
    if isinstance(valor, list):
        return valor
    if valor is None:
        return []
    return [valor]

def _formatear_valor(valor: Any) -> str:
    if isinstance(valor, (dict, list)):
        return json.dumps(
            valor,
            ensure_ascii=False,
            default=str,
        )
    return str(valor)

def _agregar_registros(
    lineas: List[str],
    titulo: str,
    registros: Any,
    campos: tuple,
) -> None:
    if isinstance(registros, dict):
        registros = (
            registros.get("elementos")
            or registros.get("evaluaciones")
            or registros.get("evidencias")
            or registros.get("items")
            or []
        )

    registros = _lista(registros)

    if not registros:
        return

    lineas.extend([
        "",
        titulo.upper(),
        "-" * 65,
    ])

    for indice, registro in enumerate(registros, start=1):
        if not isinstance(registro, dict):
            lineas.append(f"{indice}. {_formatear_valor(registro)}")
            continue

        lineas.append(f"{indice}.")

        encontrados = False

        for campo in campos:
            valor = registro.get(campo)

            if valor is None or valor == "":
                continue

            encontrados = True
            lineas.append(
                f"   {campo.replace('_', ' ').capitalize()}: "
                f"{_formatear_valor(valor)}"
            )

        if not encontrados:
            lineas.append(f"   {_formatear_valor(registro)}")

def _agregar_observaciones(
    lineas: List[str],
    resultado: Dict,
) -> None:
    campos = (
        ("observaciones_generales", "Observaciones"),
        ("informacion_faltante", "Información faltante"),
        ("inconsistencias", "Inconsistencias"),
        ("riesgos", "Riesgos"),
        ("errores", "Errores"),
        ("limitaciones", "Limitaciones"),
    )

    for campo, titulo in campos:
        valores = _lista(resultado.get(campo))

        if not valores:
            continue

        lineas.extend([
            "",
            titulo.upper(),
            "-" * 65,
        ])

        for valor in valores:
            if isinstance(valor, dict):
                lineas.append(_formatear_valor(valor))
            else:
                lineas.append(f"- {valor}")

def construir_informe_auditoria(
    resultados_auditoria: Dict,
    revision_final: Optional[Dict] = None,
    ficha_proceso: Optional[Dict] = None,
    numero_proceso: str = "",
    nombre_proponente: str = "GESSTIONANDO",
) -> Dict:
    resultados_auditoria = resultados_auditoria or {}
    revision_final = revision_final or {}
    ficha_proceso = ficha_proceso or {}

    numero_proceso = (
        numero_proceso or ficha_proceso.get("numero_proceso") or ""
    )

    modulos = [
        ("Ficha general", ficha_proceso),
        ("Pliego", resultados_auditoria.get("pliego")),
        ("Evidencias", resultados_auditoria.get("evidencias")),
        ("Requisitos habilitantes", resultados_auditoria.get("requisitos")),
        ("Proponente", resultados_auditoria.get("proponente")),
        ("Evaluación económica", resultados_auditoria.get("economico")),
    ]

    secciones = []

    lineas = [
        "INFORME INTEGRAL DE AUDITORÍA",
        "=" * 65,
        f"Proceso: {numero_proceso or 'No informado'}",
        f"Proponente: {nombre_proponente}",
        f"Fecha: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
    ]

    for titulo, resultado in modulos:
        if not isinstance(resultado, dict):
            resultado = {}

        estado = resultado.get(
            "estado",
            "PENDIENTE DE INFORMACION",
        )

        resumen = (
            resultado.get("resumen")
            or resultado.get("concepto_final")
            or resultado.get("mensaje")
            or "Sin resumen disponible."
        )

        seccion = {
            "titulo": titulo,
            "estado": estado,
            "resumen": resumen,
            "datos": resultado,
        }

        secciones.append(seccion)

        lineas.extend([
            titulo.upper(),
            "-" * 65,
            f"Estado: {estado}",
            str(resumen),
        ])

        if titulo == "Ficha general":
            campos_ficha = (
                "entidad",
                "objeto",
                "modalidad",
                "presupuesto_oficial",
                "fecha_publicacion",
                "fecha_cierre",
                "plazo",
                "numero_proceso",
            )

            for campo in campos_ficha:
                valor = resultado.get(campo)

                if valor is not None and valor != "":
                    lineas.append(
                        f"{campo.replace('_', ' ').capitalize()}: "
                        f"{_formatear_valor(valor)}"
                    )

        if titulo == "Requisitos habilitantes":
            _agregar_registros(
                lineas,
                "Evaluaciones individuales",
                resultado.get("evaluaciones")
                or resultado.get("validaciones"),
                (
                    "requisito_id",
                    "nombre",
                    "descripcion",
                    "estado",
                    "documento_soporte",
                    "texto_evidencia",
                    "observaciones",
                ),
            )

        elif titulo == "Evidencias":
            _agregar_registros(
                lineas,
                "Matriz de evidencias",
                resultado.get("evidencias"),
                (
                    "requisito_id",
                    "estado",
                    "documento",
                    "ruta",
                    "termino",
                    "fragmento",
                    "texto_evidencia",
                    "observacion",
                ),
            )

        elif titulo in ("Proponente", "Evaluación económica"):
            _agregar_registros(
                lineas,
                "Validaciones individuales",
                resultado.get("validaciones")
                or resultado.get("evaluaciones"),
                (
                    "requisito_id",
                    "nombre",
                    "descripcion",
                    "estado",
                    "documento_soporte",
                    "texto_evidencia",
                    "observaciones",
                ),
            )

        elif titulo == "Pliego":
            matriz = resultado.get("matriz_requisitos")

            if isinstance(matriz, dict):
                elementos = matriz.get("elementos", [])

                lineas.extend([
                    "",
                    "REQUISITOS IDENTIFICADOS EN EL PLIEGO",
                    "-" * 65,
                    f"Total: {matriz.get('total', len(elementos))}",
                ])

                _agregar_registros(
                    lineas,
                    "Detalle de requisitos",
                    elementos,
                    (
                        "id",
                        "nombre",
                        "descripcion",
                        "tipo",
                        "valor_exigido",
                        "documento_fuente",
                        "pagina",
                        "numeral",
                    ),
                )

        _agregar_observaciones(lineas, resultado)

        lineas.append("")

    hallazgos = [
        item
        for item in _lista(revision_final.get("hallazgos"))
        if isinstance(item, dict)
    ]

    lineas.extend([
        "RESULTADO DE LA REVISION FINAL",
        "-" * 65,
        f"Estado: {revision_final.get('estado', 'PENDIENTE DE INFORMACION')}",
        str(
            revision_final.get(
                "concepto_final",
                "Sin concepto final.",
            )
        ),
        f"Total de hallazgos: {len(hallazgos)}",
    ])

    conteo = revision_final.get("conteo_estados", {})

    if isinstance(conteo, dict):
        lineas.append("Conteo por estado:")

        for estado, cantidad in conteo.items():
            lineas.append(f"   {estado}: {cantidad}")

    lineas.extend([
        "",
        "HALLAZGOS",
        "-" * 65,
    ])

    for indice, hallazgo in enumerate(hallazgos, start=1):
        linea = (
            f"{indice}. [{hallazgo.get('estado', 'SIN ESTADO')}] "
            f"{hallazgo.get('categoria', 'GENERAL')}: "
            f"{hallazgo.get('descripcion', '')}"
        )

        lineas.append(linea)

        if hallazgo.get("soporte"):
            lineas.append(f"   Soporte: {hallazgo['soporte']}")

        if hallazgo.get("criticidad"):
            lineas.append(f"   Criticidad: {hallazgo['criticidad']}")

    if not hallazgos:
        lineas.append("No se registraron hallazgos.")

    lineas.extend([
        "",
        "CONTROL DOCUMENTAL",
        "-" * 65,
        f"Documentos inventariados: "
        f"{revision_final.get('documentos_inventariados', 0)}",
        f"Documentos exigidos: "
        f"{revision_final.get('documentos_exigidos', 0)}",
    ])

    limitaciones_finales = _lista(
        revision_final.get("limitaciones")
    )

    if limitaciones_finales:
        lineas.extend([
            "",
            "LIMITACIONES DE LA REVISION FINAL",
            "-" * 65,
        ])

        for limitacion in limitaciones_finales:
            lineas.append(f"- {limitacion}")

    lineas.extend([
        "",
        "ADVERTENCIA",
        "-" * 65,
        "Este informe depende de la información suministrada por "
        "los módulos de auditoría. La presencia de documentos no "
        "certifica su autenticidad, vigencia ni validez jurídica.",
        "Las coincidencias textuales y referencias documentales "
        "no constituyen por sí mismas prueba de cumplimiento.",
        "",
        "FIN DEL INFORME",
    ])

    estado_final = str(
        revision_final.get(
            "estado",
            "PENDIENTE DE INFORMACION",
        )
    ).strip().upper()

    informe_texto = "\n".join(lineas)

    return {
        "tipo": "INFORME_INTEGRAL_AUDITORIA",
        "version": "1.1",
        "numero_proceso": numero_proceso,
        "nombre_proponente": nombre_proponente,
        "estado_final": estado_final,
        "secciones": secciones,
        "hallazgos": hallazgos,
        "conteo_hallazgos": conteo,
        "revision_final": revision_final,
        "informe_texto": informe_texto,
    }

def generar_informe_auditoria(
    resultados_auditoria: Dict,
    revision_final: Optional[Dict] = None,
    ficha_proceso: Optional[Dict] = None,
    numero_proceso: str = "",
    nombre_proponente: str = "GESSTIONANDO",
) -> str:
    informe = construir_informe_auditoria(
        resultados_auditoria=resultados_auditoria,
        revision_final=revision_final,
        ficha_proceso=ficha_proceso,
        numero_proceso=numero_proceso,
        nombre_proponente=nombre_proponente,
    )

    return informe["informe_texto"]