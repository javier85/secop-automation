import re
import unicodedata
from pathlib import Path

ESTADOS_EVIDENCIA = {
    "VERIFICADO",
    "NO ENCONTRADO",
    "PENDIENTE",
    "REFERENCIA NO VALIDADA",
}

def normalizar_texto(texto: str) -> str:
    """
    Normaliza texto para facilitar búsquedas sin alterar
    el texto original que se conserva como evidencia.
    """

    if not texto:
        return ""

    texto = str(texto).lower()

    texto = unicodedata.normalize("NFD", texto)

    texto = "".join(
        caracter
        for caracter in texto
        if unicodedata.category(caracter) != "Mn"
    )

    texto = re.sub(r"\s+", " ", texto)

    return texto.strip()

def extraer_referencias_documentales(texto: str) -> list:
    """
    Identifica referencias explícitas a páginas y numerales.
    No interpreta estas referencias como evidencia verificada.
    """
    referencias = []

    patrones = [
        (
            "pagina",
            r"\b(?:pagina|pag\.?)\s*[:.]?\s*(\d+)\b",
        ),
        (
            "numeral",
            r"\b(?:numeral|apartado|seccion)\s*"
            r"[:.]?\s*(\d+(?:\.\d+)*)\b",
        ),
    ]

    for tipo, patron in patrones:
        for coincidencia in re.finditer(
            patron,
            texto or "",
            flags=re.IGNORECASE,
        ):
            referencias.append({
                "tipo": tipo,
                "valor": coincidencia.group(1),
                "texto": coincidencia.group(0),
            })

    return referencias

def buscar_fragmentos(
    texto: str,
    terminos: list,
    ventana: int = 350,
    max_resultados: int = 5,
) -> list:
    """
    Busca coincidencias textuales y devuelve fragmentos
    del texto original, conservando la correspondencia
    entre posiciones normalizadas y originales.

    La coincidencia permite localizar posibles evidencias,
    pero no determina cumplimiento contractual.
    """

    if not texto or not terminos:
        return []

    mapa_posiciones = []
    caracteres_normalizados = []
    espacio_pendiente = None

    for indice, caracter in enumerate(texto):

        if caracter.isspace():
            if caracteres_normalizados and espacio_pendiente is None:
                espacio_pendiente = indice
            continue

        if espacio_pendiente is not None:
            caracteres_normalizados.append(" ")
            mapa_posiciones.append(espacio_pendiente)
            espacio_pendiente = None

        caracter_normalizado = unicodedata.normalize(
            "NFD",
            caracter.lower(),
        )

        for caracter_resultante in caracter_normalizado:

            if unicodedata.category(caracter_resultante) == "Mn":
                continue

            caracteres_normalizados.append(
                caracter_resultante
            )
            mapa_posiciones.append(indice)

    texto_normalizado_mapeado = "".join(
        caracteres_normalizados
    )

    resultados = []
    posiciones_vistas = set()

    for termino in terminos:

        termino_normalizado = normalizar_texto(termino)

        if len(termino_normalizado) < 3:
            continue

        inicio_busqueda = 0

        while len(resultados) < max_resultados:

            posicion = texto_normalizado_mapeado.find(
                termino_normalizado,
                inicio_busqueda,
            )

            if posicion == -1:
                break

            inicio_busqueda = (
                posicion + len(termino_normalizado)
            )

            posicion_original = mapa_posiciones[posicion]

            if posicion_original in posiciones_vistas:
                continue

            posiciones_vistas.add(posicion_original)

            posicion_final_normalizada = (
                posicion + len(termino_normalizado) - 1
            )

            posicion_final_original = mapa_posiciones[
                posicion_final_normalizada
            ]

            inicio = max(
                0,
                posicion_original - ventana,
            )

            fin = min(
                len(texto),
                posicion_final_original + ventana + 1,
            )

            resultados.append({
                "termino": termino,
                "posicion": posicion_original,
                "fragmento": texto[inicio:fin].strip(),
            })

        if len(resultados) >= max_resultados:
            break

    return resultados

def _obtener_terminos(requisito: dict) -> list:
    """
    Obtiene términos específicos para localizar evidencias documentales.
    Prioriza expresiones completas y combinaciones de palabras.
    Conserva expresiones documentales conocidas aunque contengan
    palabras que individualmente sean genéricas.
    """

    terminos = []

    palabras_excluidas = {
        "estudio",
        "previo",
        "documento",
        "proceso",
        "contratacion",
        "municipio",
        "entidad",
        "publica",
        "requisito",
        "requisitos",
        "debe",
        "deberan",
        "debera",
        "deben",
        "presentar",
        "presentacion",
        "cumplimiento",
        "informacion",
        "condiciones",
        "general",
        "objeto",
        "servicio",
        "servicios",
        "contratista",
        "proponente",
        "oferente",
    }

    expresiones_conocidas = {
        ("estudio", "previo"): "estudio previo",
    }

    for campo in (
        "nombre",
        "descripcion",
        "condicion",
        "texto_soporte",
    ):
        valor = requisito.get(campo)

        if not valor:
            continue

        texto = str(valor).strip()

        if not texto:
            continue

        palabras = re.findall(
            r"[a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]{3,}",
            texto,
        )

        palabras_normalizadas = [
            normalizar_texto(palabra)
            for palabra in palabras
        ]

        # Reconocer expresiones documentales específicas.
        for expresion, termino in expresiones_conocidas.items():
            longitud = len(expresion)

            for indice in range(
                len(palabras_normalizadas) - longitud + 1
            ):
                if tuple(
                    palabras_normalizadas[
                        indice:indice + longitud
                    ]
                ) == expresion:
                    terminos.append(termino)

        palabras_validas = [
            palabra
            for palabra in palabras
            if normalizar_texto(palabra) not in palabras_excluidas
        ]

        if len(palabras_validas) >= 2:
            terminos.append(" ".join(palabras_validas))

        for cantidad in (3, 2):
            for indice in range(
                len(palabras_validas) - cantidad + 1
            ):
                expresion = " ".join(
                    palabras_validas[indice:indice + cantidad]
                )
                terminos.append(expresion)

        for palabra in palabras_validas:
            if len(normalizar_texto(palabra)) >= 5:
                terminos.append(palabra)

    unicos = []
    vistos = set()

    for termino in terminos:
        clave = normalizar_texto(termino)

        if clave and clave not in vistos:
            vistos.add(clave)
            unicos.append(termino)

    return unicos

def _crear_evidencia_base(
    requisito: dict,
    estado: str,
    observacion: str,
) -> dict:

    return {
        "requisito_id": requisito.get("id"),
        "categoria": requisito.get("categoria"),
        "requisito": requisito.get("nombre"),
        "documento": None,
        "pagina": None,
        "numeral": None,
        "texto_evidencia": None,
        "termino_coincidente": None,
        "posicion_texto": None,
        "estado": estado,
        "observacion": observacion,
        "cumplimiento": "NO EVALUADO",
    }

def construir_matriz_evidencias(
    requisitos: list,
    texto_consolidado: str,
    documentos: list = None,
) -> dict:
    """
    Construye una matriz de posibles evidencias documentales.
    Exige coincidencias suficientemente específicas para evitar
    asociaciones basadas en palabras genéricas o aisladas.
    Una coincidencia textual nunca equivale a cumplimiento.
    """

    resultado = {
        "estado": "PENDIENTE",
        "total_requisitos": 0,
        "total_con_evidencia": 0,
        "total_localizadas": 0,
        "total_sin_evidencia": 0,
        "total_pendientes": 0,
        "evidencias": [],
        "errores": [],
        "limitaciones": [],
    }

    if not isinstance(requisitos, list):
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            "Los requisitos deben recibirse como una lista."
        )
        return resultado

    inventario = documentos if isinstance(documentos, list) else []

    documentos_busqueda = []

    for documento in inventario:
        if not isinstance(documento, dict):
            continue

        texto_documento = documento.get("texto_extraido", "")

        if not isinstance(texto_documento, str):
            continue

        if not texto_documento.strip():
            continue

        documentos_busqueda.append({
            "nombre": documento.get("nombre"),
            "ruta": documento.get("ruta"),
            "categoria": documento.get("categoria"),
            "estado_documento": documento.get("estado"),
            "texto": texto_documento,
        })

    resultado["total_requisitos"] = len(requisitos)

    for requisito in requisitos:

        if not isinstance(requisito, dict):
            resultado["errores"].append(
                "Se omitió un requisito con estructura inválida."
            )
            continue

        evidencia = _crear_evidencia_base(
            requisito,
            "PENDIENTE",
            "Requisito recibido. Pendiente de localización documental.",
        )

        documento_declarado = requisito.get("documento_fuente")
        pagina_declarada = requisito.get("pagina")
        numeral_declarado = requisito.get("numeral")

        evidencia["documento_declarado"] = documento_declarado
        evidencia["pagina"] = pagina_declarada
        evidencia["numeral"] = numeral_declarado
        evidencia["ruta_documento"] = None

        nombre_declarado = (
            Path(str(documento_declarado)).name
            if documento_declarado
            else None
        )

        documento_referenciado = None

        if nombre_declarado:
            documento_referenciado = next(
                (
                    documento
                    for documento in documentos_busqueda
                    if documento.get("nombre")
                    and normalizar_texto(
                        documento["nombre"]
                    ) == normalizar_texto(nombre_declarado)
                ),
                None,
            )

        documentos_priorizados = []

        if documento_referenciado:
            documentos_priorizados.append(documento_referenciado)

        documentos_priorizados.extend(
            documento
            for documento in documentos_busqueda
            if documento is not documento_referenciado
        )

        terminos = _obtener_terminos(requisito)

        palabras_excluidas = {
            "documento",
            "proceso",
            "contratacion",
            "municipio",
            "entidad",
            "publica",
            "requisito",
            "requisitos",
            "debe",
            "deben",
            "debera",
            "deberan",
            "presentar",
            "presentacion",
            "cumplimiento",
            "informacion",
            "condiciones",
            "general",
            "objeto",
            "servicio",
            "servicios",
            "contratista",
            "proponente",
            "oferente",
        }

        terminos_validos = []

        for termino in terminos:
            palabras = [
                normalizar_texto(p)
                for p in re.findall(
                    r"[a-zA-ZáéíóúÁÉÍÓÚñÑ0-9]{3,}",
                    str(termino),
                )
            ]

            palabras = [
                palabra
                for palabra in palabras
                if palabra not in palabras_excluidas
            ]

            if len(palabras) >= 2:
                terminos_validos.append({
                    "termino": termino,
                    "palabras": palabras,
                    "tipo": "EXPRESION",
                })

            elif len(palabras) == 1 and len(palabras[0]) >= 5:
                terminos_validos.append({
                    "termino": termino,
                    "palabras": palabras,
                    "tipo": "INDIVIDUAL",
                })

        mejor_coincidencia = None

        for documento in documentos_priorizados:

            fragmentos = buscar_fragmentos(
                texto=documento["texto"],
                terminos=[
                    item["termino"]
                    for item in terminos_validos
                ],
                ventana=350,
                max_resultados=10,
            )

            if not fragmentos:
                continue

            for fragmento in fragmentos:

                texto_fragmento = normalizar_texto(
                    fragmento.get("fragmento", "")
                )

                termino_coincidente = normalizar_texto(
                    fragmento.get("termino", "")
                )

                palabras_coincidentes = set()

                for item in terminos_validos:
                    if item["tipo"] == "EXPRESION":
                        if normalizar_texto(
                            item["termino"]
                        ) in texto_fragmento:
                            palabras_coincidentes.update(
                                item["palabras"]
                            )

                    elif (
                        item["tipo"] == "INDIVIDUAL"
                        and item["termino"]
                        and normalizar_texto(
                            item["termino"]
                        ) in texto_fragmento
                    ):
                        palabras_coincidentes.update(
                            item["palabras"]
                        )

                # Una expresión específica de dos palabras
                # o dos palabras significativas distintas.
                expresion_especifica = any(
                    item["tipo"] == "EXPRESION"
                    and normalizar_texto(item["termino"])
                    in texto_fragmento
                    for item in terminos_validos
                )

                coincidencia_suficiente = (
                    expresion_especifica
                    or len(palabras_coincidentes) >= 2
                )

                if not coincidencia_suficiente:
                    continue

                mejor_coincidencia = {
                    "documento": documento,
                    "fragmento": fragmento,
                }

                break

            if mejor_coincidencia:
                break

        if mejor_coincidencia:

            documento_origen = mejor_coincidencia["documento"]
            fragmento = mejor_coincidencia["fragmento"]

            evidencia["documento"] = documento_origen.get("nombre")
            evidencia["ruta_documento"] = documento_origen.get("ruta")
            evidencia["categoria_documento"] = documento_origen.get(
                "categoria"
            )

            evidencia["texto_evidencia"] = fragmento["fragmento"]
            evidencia["termino_coincidente"] = fragmento["termino"]
            evidencia["posicion_texto"] = fragmento["posicion"]

            if documento_declarado and not documento_referenciado:
                evidencia["estado"] = "REFERENCIA NO VALIDADA"

                evidencia["observacion"] = (
                    "El documento declarado no aparece en el inventario. "
                    "Se localizó una coincidencia suficientemente "
                    "específica en otro documento. Debe revisarse "
                    "la referencia original."
                )

            elif (
                documento_referenciado
                and documento_origen is not documento_referenciado
            ):
                evidencia["estado"] = "REFERENCIA NO VALIDADA"

                evidencia["observacion"] = (
                    "La referencia documental declarada no contiene "
                    "la coincidencia localizada. El fragmento se encontró "
                    "en otro documento del expediente."
                )

            else:
                evidencia["estado"] = "PENDIENTE"

                evidencia["observacion"] = (
                    "Se localizó una coincidencia textual con "
                    "suficiente especificidad. Falta verificar "
                    "su correspondencia jurídica y documental, "
                    "incluyendo página y numeral."
                )

        else:

            if not documentos_busqueda and texto_consolidado:

                fragmentos = buscar_fragmentos(
                    texto=texto_consolidado,
                    terminos=[
                        item["termino"]
                        for item in terminos_validos
                    ],
                    ventana=350,
                    max_resultados=10,
                )

                for fragmento in fragmentos:

                    texto_fragmento = normalizar_texto(
                        fragmento.get("fragmento", "")
                    )

                    palabras_coincidentes = set()

                    for item in terminos_validos:
                        if (
                            item["tipo"] == "EXPRESION"
                            and normalizar_texto(
                                item["termino"]
                            ) in texto_fragmento
                        ):
                            palabras_coincidentes.update(
                                item["palabras"]
                            )

                        elif (
                            item["tipo"] == "INDIVIDUAL"
                            and normalizar_texto(
                                item["termino"]
                            ) in texto_fragmento
                        ):
                            palabras_coincidentes.update(
                                item["palabras"]
                            )

                    expresion_especifica = any(
                        item["tipo"] == "EXPRESION"
                        and normalizar_texto(item["termino"])
                        in texto_fragmento
                        for item in terminos_validos
                    )

                    if (
                        expresion_especifica
                        or len(palabras_coincidentes) >= 2
                    ):
                        evidencia["texto_evidencia"] = (
                            fragmento["fragmento"]
                        )
                        evidencia["termino_coincidente"] = (
                            fragmento["termino"]
                        )
                        evidencia["posicion_texto"] = (
                            fragmento["posicion"]
                        )
                        evidencia["estado"] = "PENDIENTE"

                        evidencia["observacion"] = (
                            "Se encontró una coincidencia específica "
                            "en el texto consolidado, pero no fue posible "
                            "identificar el documento individual de origen."
                        )
                        break

            if not evidencia["texto_evidencia"]:

                documentos_incompletos = any(
                    documento.get("estado_documento") != "PROCESADO"
                    for documento in inventario
                    if isinstance(documento, dict)
                    and not str(
                        documento.get("texto_extraido", "")
                    ).strip()
                )

                if documento_declarado:
                    evidencia["estado"] = "REFERENCIA NO VALIDADA"

                    evidencia["observacion"] = (
                        "No se encontró una coincidencia suficientemente "
                        "específica en el documento declarado ni en los "
                        "demás documentos disponibles. La referencia "
                        "requiere revisión."
                    )

                elif documentos_incompletos:
                    evidencia["estado"] = "PENDIENTE"

                    evidencia["observacion"] = (
                        "No se encontraron coincidencias suficientemente "
                        "específicas. Existen documentos sin extracción "
                        "completa, por lo que no puede descartarse "
                        "que la evidencia esté en ellos."
                    )

                else:
                    evidencia["estado"] = "NO ENCONTRADO"

                    evidencia["observacion"] = (
                        "No se localizaron coincidencias suficientemente "
                        "específicas en los documentos procesados. "
                        "Esto no demuestra por sí solo que el soporte "
                        "no exista."
                    )

        resultado["evidencias"].append(evidencia)

    for evidencia in resultado["evidencias"]:

        if evidencia["texto_evidencia"]:
            resultado["total_localizadas"] += 1

        if evidencia["estado"] == "VERIFICADO":
            resultado["total_con_evidencia"] += 1

        elif evidencia["estado"] == "NO ENCONTRADO":
            resultado["total_sin_evidencia"] += 1

        else:
            resultado["total_pendientes"] += 1

    if resultado["errores"]:
        resultado["estado"] = "PROCESADO CON OBSERVACIONES"

    elif resultado["total_pendientes"] > 0:
        resultado["estado"] = "TRAZABILIDAD PENDIENTE"

    else:
        resultado["estado"] = "LOCALIZACIÓN COMPLETADA"

    resultado["limitaciones"].extend([
        "La búsqueda exige coincidencias específicas y descarta "
        "asociaciones basadas exclusivamente en términos genéricos.",
        "Las coincidencias se buscan por documento individual cuando "
        "el texto extraído está disponible.",
        "La posición de una coincidencia corresponde al texto del "
        "documento y no constituye un número de página.",
        "Las páginas y numerales declarados por el análisis no se "
        "consideran verificados automáticamente.",
        "La localización textual no determina el cumplimiento "
        "jurídico, técnico, financiero ni contractual del requisito.",
    ])

    return resultado
