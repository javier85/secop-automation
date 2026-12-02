import re
from pathlib import Path

from services.filesystem_service import consolidar_documentos_licitacion


FORMATOS_SOPORTADOS = {
    ".pdf", ".docx", ".xlsx", ".xls", ".txt", ".csv"
}

ARCHIVOS_SISTEMA = {"resumen_para_ia.txt"}


REGLAS_CLASIFICACION = {
    "PRESUPUESTAL": [
          "comprobante pptal", "comprobante presupuestal",
          "certificado de disponibilidad presupuestal",
          "disponibilidad presupuestal", "presupuesto oficial",
          "cdp",
      ],
      "ESTUDIO_MERCADO": [
          "cotizacion", "cotizaciones", "cotización", "estudio de mercado",
          "sondeo de mercado", "analisis de precios de mercado",
      ],
      "OFERTA_ECONOMICA": [
        "oferta economica", "oferta_economica",
        "propuesta economica", "formulario economico",
        "anexo economico", "presupuesto ofertado",
        "aiu", "analisis de precios unitarios", "apu",
    ],
    "EXPERIENCIA": [
        "experiencia", "certificacion de contrato",
        "contrato ejecutado", "acta de recibo",
        "acta de liquidacion", "relacion de contratos",
    ],
    "FINANCIERO": [
        "estado financiero", "estados financieros",
        "balance general", "estado de resultados",
        "indicadores financieros", "capacidad financiera",
        "capacidad organizacional", "declaracion de renta",
    ],
    "JURIDICO_PROPONENTE": [
        "rut", "camara de comercio",
        "existencia y representacion",
        "representacion legal", "cedula",
        "documento de identidad", "antecedentes",
        "procuraduria", "contraloria",
        "certificado bancario", "registro unico tributario",
    ],
    "PLIEGO_Y_ADENDAS": [
        "pliego", "adenda", "adendo",
        "condiciones definitivas", "condiciones del proceso", "matriz de riesgos",
        "invitacion publica", "terminos de referencia",
    ],
    "ESTUDIOS_PREVIOS": [
        "estudio previo", "estudios previos",
        "estudio del sector", "analisis del sector", "sector epp",
        "justificacion de la contratacion",
    ],
    "TECNICO": [
        "ficha tecnica", "especificaciones tecnicas",
        "anexo tecnico", "requisitos tecnicos",
        "especificacion del bien",
    ],
}


def _normalizar(texto: str) -> str:
    texto = str(texto or "").lower()
    texto = texto.replace("_", " ").replace("-", " ")
    texto = re.sub(r"\s+", " ", texto)
    return texto.strip()


def clasificar_documento(nombre: str, ruta: str) -> dict:
    """
    Clasificación preliminar:
    1. Prioriza coincidencias en el nombre del archivo.
    2. Utiliza la ruta solo si el nombre no permite clasificar.
    3. No utiliza el contenido para declarar cumplimiento.
    """

    nombre_normalizado = _normalizar(nombre)
    ruta_normalizada = _normalizar(ruta)

    def buscar_coincidencias(referencia):
        resultados = []

        for categoria, palabras in REGLAS_CLASIFICACION.items():
            coincidencias = [
                palabra
                for palabra in palabras
                if _normalizar(palabra) in referencia
            ]

            if coincidencias:
                resultados.append({
                    "categoria": categoria,
                    "coincidencias": coincidencias,
                })

        return resultados

    # Primera prioridad: nombre del archivo.
    coincidencias_nombre = buscar_coincidencias(nombre_normalizado)

    if coincidencias_nombre:
        coincidencias_nombre.sort(
            key=lambda item: max(
                len(_normalizar(p))
                for p in item["coincidencias"]
            ),
            reverse=True,
        )

        seleccion = coincidencias_nombre[0]

        return {
            "categoria": seleccion["categoria"],
            "clasificacion": "SUGERIDA",
            "base_clasificacion": seleccion["coincidencias"],
            "criterio": "NOMBRE_ARCHIVO",
        }

    # Segunda prioridad: ruta, excluyendo el nombre del archivo.
    coincidencias_ruta = [item for item in buscar_coincidencias(ruta_normalizada) if item["categoria"] != "PLIEGO_Y_ADENDAS"]

    if coincidencias_ruta:
        coincidencias_ruta.sort(
            key=lambda item: max(
                len(_normalizar(p))
                for p in item["coincidencias"]
            ),
            reverse=True,
        )

        seleccion = coincidencias_ruta[0]

        return {
            "categoria": seleccion["categoria"],
            "clasificacion": "SUGERIDA",
            "base_clasificacion": seleccion["coincidencias"],
            "criterio": "RUTA",
        }

    return {
        "categoria": "OTROS",
        "clasificacion": "NO CLASIFICADO",
        "base_clasificacion": [],
        "criterio": "SIN_COINCIDENCIA",
    }
def _separar_textos_pdf(texto: str) -> dict:
    """
    Separa el texto consolidado por los encabezados DOCUMENTO:
    generados por filesystem_service.
    """

    resultado = {}

    patron = re.compile(
        r"(?m)^DOCUMENTO:\s*(.+?)\s*$"
    )

    coincidencias = list(patron.finditer(texto or ""))

    for indice, coincidencia in enumerate(coincidencias):
        inicio = coincidencia.end()
        fin = (
            coincidencias[indice + 1].start()
            if indice + 1 < len(coincidencias)
            else len(texto)
        )

        ruta_documento = coincidencia.group(1).strip()
        contenido = (texto[inicio:fin] or "").strip()

        resultado[ruta_documento.replace("\\", "/")] = contenido

    return resultado


def procesar_expediente(
    numero_proceso: str,
    ruta_expediente: str,
) -> dict:
    """
    Procesa el expediente y conserva texto individual,
    inventario, clasificación preliminar y trazabilidad.
    """

    carpeta = Path(ruta_expediente)

    resultado = {
        "numero_proceso": numero_proceso,
        "estado": "INICIADO",
        "ruta_expediente": str(carpeta),
        "documentos": [],
        "inventario": [],
        "texto_consolidado": "",
        "texto_por_categoria": {},
        "total_documentos": 0,
        "total_pdf": 0,
        "total_paginas_pdf": 0,
        "total_otros_documentos": 0,
        "errores": [],
        "limitaciones": [],
    }

    if not carpeta.exists() or not carpeta.is_dir():
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            f"No existe el expediente: {carpeta}"
        )
        return resultado

    archivos = sorted(
        archivo
        for archivo in carpeta.rglob("*")
        if (
            archivo.is_file()
            and archivo.suffix.lower() in FORMATOS_SOPORTADOS
            and archivo.name.lower() not in ARCHIVOS_SISTEMA
            and ".bak" not in archivo.name.lower()
        )
    )

    if not archivos:
        resultado["estado"] = "SIN DOCUMENTOS"
        resultado["limitaciones"].append(
            "No se encontraron documentos en formatos soportados."
        )
        return resultado

    archivos_pdf = []

    for archivo in archivos:
        extension = archivo.suffix.lower()
        ruta_relativa = archivo.relative_to(carpeta).as_posix()

        clasificacion = clasificar_documento(
            archivo.name,
            ruta_relativa,
        )

        documento = {
            "nombre": archivo.name,
            "ruta": ruta_relativa,
            "formato": extension,
            "tamano_bytes": archivo.stat().st_size,
            "categoria": clasificacion["categoria"],
            "clasificacion": clasificacion["clasificacion"],
            "base_clasificacion": clasificacion["base_clasificacion"],
            "estado": "IDENTIFICADO",
            "texto_extraido": "",
            "paginas": None,
            "unidades": None,
            "error": None,
        }

        resultado["documentos"].append(documento)

        if extension == ".pdf":
            archivos_pdf.append(archivo)
            resultado["total_pdf"] += 1
        else:
            resultado["total_otros_documentos"] += 1

    # Procesar todos los PDF en una sola ejecución.
    if archivos_pdf:
        try:
            texto_pdf = consolidar_documentos_licitacion(
                str(carpeta)
            )

            textos_pdf = _separar_textos_pdf(texto_pdf)

            for documento in resultado["documentos"]:
                if documento["formato"] != ".pdf":
                    continue

                texto_individual = textos_pdf.get(
                    documento["ruta"], ""
                )

                documento["texto_extraido"] = texto_individual
                reclasificar_por_contenido(documento)

                if (
                    texto_individual.strip()
                    and "[Error al extraer contenido" not in texto_individual
                ):
                    documento["estado"] = "PROCESADO"
                else:
                    documento["estado"] = "SIN CONTENIDO"
                    documento["error"] = (
                        "No fue posible recuperar el texto individual "
                        "del PDF consolidado."
                    )
                    resultado["limitaciones"].append(
                        f"Texto individual no recuperado: {documento['nombre']}"
                    )

            resultado["texto_consolidado"] = texto_pdf

        except Exception as error:
            resultado["errores"].append(
                f"Error en consolidación PDF: {str(error)}"
            )

            for documento in resultado["documentos"]:
                if documento["formato"] == ".pdf":
                    documento["estado"] = "ERROR"
                    documento["error"] = str(error)

    # Procesar formatos distintos de PDF individualmente.
    archivos_individuales = [
        archivo for archivo in archivos
        if archivo.suffix.lower() != ".pdf"
    ]

    if archivos_individuales:
        try:
            from services.ai_service import extraer_texto_de_archivo
        except Exception as error:
            extraer_texto_de_archivo = None
            resultado["errores"].append(
                f"No fue posible cargar el extractor: {str(error)}"
            )

        if extraer_texto_de_archivo is not None:
            for archivo in archivos_individuales:
                ruta_relativa = archivo.relative_to(carpeta).as_posix()

                documento = next(
                    (
                        item for item in resultado["documentos"]
                        if item["ruta"] == ruta_relativa
                    ),
                    None,
                )

                if documento is None:
                    continue

                try:
                    texto = extraer_texto_de_archivo(
                        file_bytes=archivo.read_bytes(),
                        filename=archivo.name,
                    )

                    if texto and texto.strip():
                        documento["texto_extraido"] = texto
                        reclasificar_por_contenido(documento)

                        if (
                            "[Error al extraer contenido" in texto
                            or "[Error:" in texto
                        ):
                            documento["estado"] = "ERROR DE EXTRACCIÓN"
                            documento["error"] = (
                                "El extractor reportó un error."
                            )
                            resultado["errores"].append(
                                f"Extracción incompleta: {archivo.name}"
                            )
                        else:
                            documento["estado"] = "PROCESADO"

                        resultado["texto_consolidado"] += (
                            "\n\n"
                            f"DOCUMENTO: {ruta_relativa}\n"
                            f"CATEGORIA: {documento['categoria']}\n"
                            f"{texto}"
                        )

                    else:
                        documento["estado"] = "SIN CONTENIDO"
                        resultado["limitaciones"].append(
                            f"Sin contenido extraído: {archivo.name}"
                        )

                except Exception as error:
                    documento["estado"] = "ERROR"
                    documento["error"] = str(error)
                    resultado["errores"].append(
                        f"{archivo.name}: {str(error)}"
                    )

    # Contar páginas sin volver a ejecutar OCR.
    try:
        import pypdf

        for documento in resultado["documentos"]:
            if documento["formato"] != ".pdf":
                continue

            archivo = carpeta / documento["ruta"]

            try:
                reader = pypdf.PdfReader(str(archivo))
                paginas = len(reader.pages)

                documento["paginas"] = paginas
                resultado["total_paginas_pdf"] += paginas

            except Exception as error:
                documento["error"] = (
                    f"No fue posible contar páginas: {str(error)}"
                )
                resultado["limitaciones"].append(
                    f"No se pudieron contar páginas: {documento['nombre']}"
                )

    except ImportError:
        resultado["limitaciones"].append(
            "pypdf no está disponible para contar páginas."
        )

    # Construir agrupación documental por categoría.
    for documento in resultado["documentos"]:
        categoria = documento["categoria"]

        resultado["texto_por_categoria"].setdefault(
            categoria, []
        )

        if documento["texto_extraido"].strip():
            resultado["texto_por_categoria"][categoria].append({
                "nombre": documento["nombre"],
                "ruta": documento["ruta"],
                "texto": documento["texto_extraido"],
            })

    resultado["total_documentos"] = len(
        resultado["documentos"]
    )

    # Inventario y documentos comparten la misma lista.
    resultado["inventario"] = resultado["documentos"]

    if resultado["errores"]:
        resultado["estado"] = "PROCESADO CON ERRORES"
    elif resultado["texto_consolidado"].strip():
        resultado["estado"] = "PROCESADO"
    else:
        resultado["estado"] = "SIN CONTENIDO"

    if not resultado["texto_consolidado"].strip():
        resultado["limitaciones"].append(
            "No se obtuvo texto para el análisis contractual."
        )

    return resultado


def reclasificar_por_contenido(documento: dict) -> None:
    """
    Ajusta la categoría utilizando expresiones documentales
    encontradas en el texto extraído.
    La clasificación por contenido tiene prioridad sobre
    la clasificación preliminar por nombre y ruta.
    """

    texto = _normalizar(documento.get("texto_extraido", ""))

    reglas_contenido = [
        (
            "PRESUPUESTAL",
            [
                "certificado de disponibilidad presupuestal",
                "certificado de disponibilidad",
                "disponibilidad presupuestal no",
                "comprobante de disponibilidad presupuestal",
            ],
        ),
        (
            "ESTUDIOS_PREVIOS",
            [
                "estudio previo",
                "estudios previos",
                "estudio del sector",
                "analisis del sector",
            ],
        ),
        (
            "ESTUDIO_MERCADO",
            [
                "cotizacion",
                "cotizaciones",
                "sondeo de mercado",
            ],
        ),
    ]
    categoria_preliminar = documento.get("categoria", "OTROS")

    for categoria, expresiones in reglas_contenido:
        coincidencias = [
            expresion
            for expresion in expresiones
            if _normalizar(expresion) in texto
        ]

        if coincidencias:
            if (
                categoria_preliminar != "OTROS"
                and categoria_preliminar != categoria
            ):
                continue

            documento["categoria"] = categoria
            documento["clasificacion"] = "SUGERIDA"
            documento["base_clasificacion"] = coincidencias
            documento["criterio_clasificacion"] = "CONTENIDO"
            return