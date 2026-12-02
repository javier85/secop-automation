
from datetime import datetime
from pathlib import Path

from config import DEFAULT_LLM_MODEL


def _ejecutar_etapa(nombre, funcion, *args, errores, **kwargs):
    """Ejecuta una etapa sin detener las demÃ¡s si ocurre un error."""
    try:
        return funcion(*args, **kwargs)
    except Exception as exc:
        errores.append(
            f"Error en {nombre}: {type(exc).__name__}: {exc}"
        )
        return None

def _obtener_requisitos(analisis_pliego):
    if not isinstance(analisis_pliego, dict):
        return []

    matriz = analisis_pliego.get("matriz_requisitos", [])

    if isinstance(matriz, list):
        return matriz

    if isinstance(matriz, dict):
        for clave in (
            "elementos",
            "requisitos",
            "resultados",
            "items",
        ):
            valor = matriz.get(clave)

            if isinstance(valor, list):
                return valor

    return []

def _construir_texto_categoria(textos_por_categoria, categorias):
    """Construye texto Ãºnicamente con las categorÃ­as solicitadas."""
    if not isinstance(textos_por_categoria, dict):
        return ""

    bloques = []

    for categoria in categorias:
        documentos = textos_por_categoria.get(categoria, [])

        if not isinstance(documentos, list):
            continue

        for documento in documentos:
            if not isinstance(documento, dict):
                continue

            texto = documento.get("texto", "")

            if texto and texto.strip():
                bloques.append(
                    f"\nDOCUMENTO: {documento.get('ruta', documento.get('nombre', ''))}\n"
                    f"CATEGORIA: {categoria}\n"
                    f"{texto}"
                )

    return "\n\n".join(bloques)


def ejecutar_auditoria_proceso(
    numero_proceso: str,
    ruta_expediente: str,
    model: str = DEFAULT_LLM_MODEL,
) -> dict:
    """
    Orquesta la auditorÃ­a documental y contractual SECOP II.
    No registra resultados en base de datos ni modifica documentos.
    """

    resultado = {
        "numero_proceso": numero_proceso,
        "estado": "INICIADO",
        "fecha_auditoria": datetime.now().isoformat(timespec="seconds"),
        "modelo_ia": model,
        "documentos": [],
        "ficha_proceso": {},
        "analisis_pliego": {},
        "requisitos": [],
        "evidencias": {},
        "evaluacion_habilitantes": {},
        "evaluacion_proponente": {},
        "evaluacion_economica": {},
        "consolidacion": {},
        "revision_final": {},
        "informe": "",
        "riesgos": [],
        "faltantes": [],
        "dictamen": {
            "resultado": "PENDIENTE DE INFORMACION",
            "justificacion": (
                "La auditorÃ­a todavÃ­a no cuenta con resultados "
                "documentales y contractuales suficientes."
            ),
        },
        "errores": [],
        "limitaciones": [],
    }

    errores = resultado["errores"]
    limitaciones = resultado["limitaciones"]

    # 1. Validar expediente
    if not numero_proceso or not numero_proceso.strip():
        resultado["estado"] = "ERROR"
        errores.append("No se indicÃ³ el nÃºmero del proceso.")
        return resultado

    carpeta = Path(ruta_expediente)

    if not carpeta.exists() or not carpeta.is_dir():
        resultado["estado"] = "ERROR"
        errores.append(f"Expediente invÃ¡lido: {ruta_expediente}")
        return resultado

    # 2. Procesamiento documental
    from services.licitaciones.document_processor import procesar_expediente

    procesamiento = _ejecutar_etapa(
        "procesamiento documental",
        procesar_expediente,
        numero_proceso=numero_proceso,
        ruta_expediente=str(carpeta),
        errores=errores,
    )

    if not isinstance(procesamiento, dict):
        resultado["estado"] = "ERROR"
        limitaciones.append("No se obtuvo inventario documental.")
        return resultado

    inventario = procesamiento.get(
        "inventario",
        procesamiento.get("documentos", []),
    ) or []

    texto = procesamiento.get("texto_consolidado", "") or ""
    textos_categoria = procesamiento.get("texto_por_categoria", {})

    resultado["documentos"] = inventario
    resultado["inventario_documental"] = inventario
    resultado["total_documentos"] = procesamiento.get(
        "total_documentos", len(inventario)
    )

    errores.extend(procesamiento.get("errores", []))
    limitaciones.extend(procesamiento.get("limitaciones", []))

    if not texto.strip():
        resultado["estado"] = "PENDIENTE"
        limitaciones.append("No se obtuvo texto para el anÃ¡lisis.")
        return resultado

        # 3. Preparar documentos separados

    texto_pliego = _construir_texto_categoria(
        textos_categoria,
        ["PLIEGO_Y_ADENDAS", "ESTUDIOS_PREVIOS"],
    )

    texto_proponente = _construir_texto_categoria(
        textos_categoria,
        [
            "JURIDICO_PROPONENTE",
            "EXPERIENCIA",
            "FINANCIERO",
            "TECNICO",
        ],
    )

    texto_economico = _construir_texto_categoria(
        textos_categoria,
        ["OFERTA_ECONOMICA"],
    )

    texto_presupuestal = _construir_texto_categoria(
        textos_categoria,
        ["PRESUPUESTAL"],
    )

    texto_estudio_mercado = _construir_texto_categoria(
        textos_categoria,
        ["ESTUDIO_MERCADO"],
    )

    if not texto_pliego.strip():
        limitaciones.append(
            "No se identificaron documentos clasificados como pliego, "
            "adendas o estudios previos. Se utiliza el expediente completo "
            "para extraer la ficha, pero no para sustituir el anÃ¡lisis "
            "especÃ­fico del pliego."
        )

    if not texto_proponente.strip():
        limitaciones.append(
            "No se identificaron documentos clasificados como soportes "
            "del proponente. La evaluaciÃ³n de capacidad queda limitada."
        )

    if not texto_economico.strip():
        limitaciones.append(
            "No se identificaron documentos clasificados como oferta "
            "econÃ³mica. No se sustituye por el texto general del expediente."
        )

    if not texto_presupuestal.strip():
        limitaciones.append(
            "No se identificaron documentos presupuestales clasificados. "
            "La disponibilidad presupuestal queda pendiente de verificaciÃ³n."
        )

    if not texto_estudio_mercado.strip():
        limitaciones.append(
            "No se identificaron documentos clasificados como estudio "
            "de mercado. No se dispone de referencias documentales "
            "de precios para contrastar."
        )

    # 4. Ficha general
    from services.licitaciones.process_extractor import extraer_ficha_proceso

    ficha = _ejecutar_etapa(
        "extracciÃ³n de ficha",
        extraer_ficha_proceso,
        texto_consolidado=texto,
        numero_proceso=numero_proceso,
        model=model,
        errores=errores,
    )

    ficha_datos = {}

    if isinstance(ficha, dict):
        ficha_datos = ficha.get("ficha", {})

    if not isinstance(ficha_datos, dict):
        ficha_datos = {}

    resultado["ficha_proceso"] = ficha_datos
    datos_presupuesto = ficha_datos

    # 5. AnÃ¡lisis del pliego
    from services.licitaciones.pliego_analyzer import analizar_pliego

    pliego = None

    if texto_pliego.strip():
        pliego = _ejecutar_etapa(
            "anÃ¡lisis del pliego",
            analizar_pliego,
            texto_consolidado=texto_pliego,
            numero_proceso=numero_proceso,
            model=model,
            errores=errores,
        )
    else:
        limitaciones.append(
            "AnÃ¡lisis del pliego omitido por ausencia de texto clasificado."
        )

    if isinstance(pliego, dict):
        resultado["analisis_pliego"] = pliego

    requisitos = _obtener_requisitos(pliego)
    resultado["requisitos"] = requisitos

    if not requisitos:
        limitaciones.append("No se obtuvo una matriz estructurada de requisitos.")

    # 6. Evidencias
    from services.licitaciones.evidence_manager import construir_matriz_evidencias

    evidencias = None

    if requisitos:
        evidencias = _ejecutar_etapa(
            "matriz de evidencias",
            construir_matriz_evidencias,
            requisitos=requisitos,
            texto_consolidado=texto,
            documentos=inventario,
            errores=errores,
        )

    if isinstance(evidencias, dict):
        resultado["evidencias"] = evidencias
    elif evidencias is not None:
        resultado["evidencias"] = {"resultado": evidencias}

    # 7. Requisitos habilitantes
    from services.licitaciones.requirements_engine import evaluar_requisitos_habilitantes

    evaluacion_requisitos = None

    if requisitos and texto_proponente.strip():
        evaluacion_requisitos = _ejecutar_etapa(
            "evaluación de requisitos",
            evaluar_requisitos_habilitantes,
            requisitos=requisitos,
            texto_proponente=texto_proponente,
            evidencias=evidencias,
            numero_proceso=numero_proceso,
            nombre_proponente="GESSTIONANDO",
            model=model,
            errores=errores,
        )
    elif requisitos:
        limitaciones.append(
            "EvaluaciÃ³n habilitante no ejecutada: faltan documentos "
            "clasificados del proponente."
        )

    if isinstance(evaluacion_requisitos, dict):
        resultado["evaluacion_habilitantes"] = evaluacion_requisitos

    # 8. Capacidad del proponente
    from services.licitaciones.proponent_engine import evaluar_proponente

    evaluacion_proponente = None

    if texto_proponente.strip():
        evaluacion_proponente = _ejecutar_etapa(
            "evaluaciÃ³n del proponente",
            evaluar_proponente,
            texto_empresarial=texto_proponente,
            requisitos=requisitos,
            evaluacion_requisitos=evaluacion_requisitos,
            reglas_pliego=pliego,
            numero_proceso=numero_proceso,
            nombre_proponente="GESSTIONANDO",
            model=model,
            errores=errores,
        )
    else:
        limitaciones.append(
            "EvaluaciÃ³n de capacidad del proponente omitida por falta "
            "de documentaciÃ³n clasificada."
        )

    if isinstance(evaluacion_proponente, dict):
        resultado["evaluacion_proponente"] = evaluacion_proponente

    # 9. EvaluaciÃ³n econÃ³mica
    from services.licitaciones.economic_engine import evaluar_oferta_economica

    evaluacion_economica = None

    if texto_economico.strip():
        evaluacion_economica = _ejecutar_etapa(
            "evaluaciÃ³n econÃ³mica",
            evaluar_oferta_economica,
            texto_economico=texto_economico,
            reglas_pliego=pliego,
            datos_presupuesto=datos_presupuesto,
            texto_presupuestal=texto_presupuestal,
            texto_estudio_mercado=texto_estudio_mercado,
            numero_proceso=numero_proceso,
            model=model,
            errores=errores,
        )
    else:
        limitaciones.append(
            "EvaluaciÃ³n econÃ³mica omitida por ausencia de oferta econÃ³mica "
            "clasificada."
        )

    if isinstance(evaluacion_economica, dict):
        resultado["evaluacion_economica"] = evaluacion_economica

    # 10. ConsolidaciÃ³n
    from services.licitaciones.audit_engine import consolidar_resultados_auditoria

    consolidacion = _ejecutar_etapa(
        "consolidaciÃ³n",
        consolidar_resultados_auditoria,
        ficha_proceso=ficha_datos,
        analisis_pliego=pliego,
        matriz_evidencias=evidencias,
        evaluacion_requisitos=evaluacion_requisitos,
        evaluacion_proponente=evaluacion_proponente,
        evaluacion_economica=evaluacion_economica,
        numero_proceso=numero_proceso,
        errores=errores,
    )

    if isinstance(consolidacion, dict):
        resultado["consolidacion"] = consolidacion
        resultado["riesgos"] = consolidacion.get("riesgos", [])
        resultado["faltantes"] = consolidacion.get("informacion_faltante", [])
        resultado["dictamen"] = {
            "resultado": consolidacion.get(
                "estado", "PENDIENTE DE INFORMACION"
            ),
            "justificacion": consolidacion.get(
                "concepto_general",
                "No se obtuvo una justificaciÃ³n consolidada.",
            ),
        }

    # 11. RevisiÃ³n final
    from services.licitaciones.final_review import revisar_oferta_final

    resultados_motores = {
        "ficha_proceso": ficha_datos,
        "pliego": pliego,
        "evidencias": evidencias,
        "requisitos": evaluacion_requisitos,
        "proponente": evaluacion_proponente,
        "economico": evaluacion_economica,
        "consolidacion": consolidacion,
    }

    revision = _ejecutar_etapa(
        "revisiÃ³n final",
        revisar_oferta_final,
        resultados_auditoria=resultados_motores,
        inventario_documental=inventario,
        numero_proceso=numero_proceso,
        nombre_proponente="GESSTIONANDO",
        errores=errores,
    )

    if isinstance(revision, dict):
        resultado["revision_final"] = revision
        resultado["dictamen"]["revision_final"] = revision.get(
            "concepto_final", revision.get("estado", "")
        )

    # 12. Informe
    from services.reports.audit_report import generar_informe_auditoria

    informe = _ejecutar_etapa(
        "generaciÃ³n del informe",
        generar_informe_auditoria,
        resultados_auditoria=resultados_motores,
        revision_final=revision,
        ficha_proceso=ficha_datos,
        numero_proceso=numero_proceso,
        nombre_proponente="GESSTIONANDO",
        errores=errores,
    )

    if isinstance(informe, str):
        resultado["informe"] = informe

    if errores:
        resultado["estado"] = "COMPLETADA CON ERRORES"
    elif consolidacion and revision and informe:
        resultado["estado"] = "COMPLETADA"
    else:
        resultado["estado"] = "COMPLETADA CON OBSERVACIONES"

    return resultado

