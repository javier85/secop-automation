import re
import unicodedata

from services.perfiles_service import listar_perfiles
from services.perfil_linea_unspsc_service import listar_asociaciones_aprobadas
from services.unspsc_service import consultar_codigo, normalizar_codigo

# Umbrales de clasificación
UMBRAL_ALTO = 65
UMBRAL_MEDIO = 30

# Pesos predeterminados
PESO_PALABRA_CLAVE = 30
PESO_SINONIMO = 18
PESO_TERMINO_GENERICO = 8

PENALIZACION_EXCLUSION = 20

def crear_contexto_matching(perfiles=None):
    """
    Prepara los datos reutilizables para evaluar un lote de procesos.
    """
    if perfiles is None:
        perfiles = listar_perfiles()

    asociaciones_por_perfil = {}
    catalogo_por_codigo = {}

    for perfil in perfiles:
        if not perfil.get("activo", True):
            continue

        perfil_id = perfil.get("id")

        if perfil_id not in asociaciones_por_perfil:
            asociaciones_por_perfil[perfil_id] = (
                listar_asociaciones_aprobadas(perfil_id)
            )

    return {
        "perfiles": perfiles,
        "asociaciones_por_perfil": asociaciones_por_perfil,
        "catalogo_por_codigo": catalogo_por_codigo,
    }


def _obtener_coincidencias_unspsc(
    proceso,
    asociaciones,
    catalogo_por_codigo=None,
):
    """
    Compara la categoría principal SECOP contra las asociaciones
    UNSPSC aprobadas de una línea de negocio.
    """
    campos_codigo = (
        "codigo_principal_de_categoria",
        "codigo_categoria_principal",
    )

    codigos = []

    for campo in campos_codigo:
        codigo = normalizar_codigo(proceso.get(campo))

        if codigo and codigo not in codigos:
            codigos.append(codigo)

    if not codigos or not asociaciones:
        return []

    if catalogo_por_codigo is None:
        catalogo_por_codigo = {}

    columnas_por_tipo = {
        "producto": "codigo_producto",
        "clase": "codigo_clase",
        "familia": "codigo_familia",
        "segmento": "codigo_segmento",
    }

    coincidencias = []

    for codigo_secop in codigos:
        if codigo_secop not in catalogo_por_codigo:
            catalogo_por_codigo[codigo_secop] = consultar_codigo(
                codigo_secop
            )

        catalogo = catalogo_por_codigo[codigo_secop]

        if not catalogo:
            continue

        for asociacion in asociaciones:
            tipo = asociacion.get("tipo_asociacion")
            columna = columnas_por_tipo.get(tipo)

            if not columna:
                continue

            codigo_catalogo = str(
                catalogo.get(columna) or ""
            ).strip()

            codigo_asociado = normalizar_codigo(
                asociacion.get("codigo_asociado")
            )

            if not codigo_catalogo or codigo_catalogo != codigo_asociado:
                continue

            coincidencias.append({
                "codigo_secop": codigo_secop,
                "codigo_asociado": codigo_asociado,
                "tipo_asociacion": tipo,
                "nombre_asociado": asociacion.get(
                    "nombre_asociado"
                ),
                "tipo_coincidencia": tipo,
            })

    return coincidencias

def normalizar_texto(texto):
    if texto is None:
        return ""

    texto = str(texto).lower().strip()
    texto = unicodedata.normalize("NFD", texto)

    texto = "".join(
        caracter
        for caracter in texto
        if unicodedata.category(caracter) != "Mn"
    )

    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)

    return texto.strip()

def _contiene_expresion(texto, expresion):
    expresion = normalizar_texto(expresion)

    if not expresion:
        return False

    patron = (
        r"(?<![a-z0-9])"
        + re.escape(expresion)
        + r"(?![a-z0-9])"
    )

    return re.search(patron, texto) is not None

def _obtener_texto_proceso(proceso):
    campos = [
        "objeto",
        "descripcion",
        "descripción",
        "nombre",
        "titulo",
        "título",
        "categorias_adicionales",
        "categoria_principal",
        "codigo_categoria",
        "descripci_n_del_procedimiento",
        "nombre_del_procedimiento",
        "codigo_principal_de_categoria",
    ]

    textos = []

    for campo in campos:
        valor = proceso.get(campo)

        if valor is not None:
            if isinstance(valor, list):
                textos.extend(str(item) for item in valor)
            else:
                textos.append(str(valor))

    return normalizar_texto(" ".join(textos))

def evaluar_linea_negocio(texto, linea):
    palabras = linea.get("palabras_clave", [])
    sinonimos = linea.get("sinonimos", [])
    genericos = linea.get("terminos_genericos", [])
    exclusiones = linea.get("exclusiones", [])

    # Normalizar los términos configurados
    genericos_normalizados = {
        normalizar_texto(termino)
        for termino in genericos
    }

    # Registrar cada coincidencia una sola vez,
    # conservando su peso más alto.
    coincidencias = {}

    for termino in palabras:
        termino_normalizado = normalizar_texto(termino)

        if _contiene_expresion(texto, termino):
            peso = (
                PESO_TERMINO_GENERICO
                if termino_normalizado in genericos_normalizados
                else PESO_PALABRA_CLAVE
            )

            coincidencias[termino_normalizado] = {
                "termino": termino,
                "tipo": (
                    "generico"
                    if peso == PESO_TERMINO_GENERICO
                    else "especifico"
                ),
                "peso": peso,
            }

    for termino in sinonimos:
        termino_normalizado = normalizar_texto(termino)

        if _contiene_expresion(texto, termino):
            peso = (
                PESO_TERMINO_GENERICO
                if termino_normalizado in genericos_normalizados
                else PESO_SINONIMO
            )

            coincidencia_actual = coincidencias.get(
                termino_normalizado
            )

            if (
                coincidencia_actual is None
                or peso > coincidencia_actual["peso"]
            ):
                coincidencias[termino_normalizado] = {
                    "termino": termino,
                    "tipo": (
                        "generico"
                        if peso == PESO_TERMINO_GENERICO
                        else "sinonimo"
                    ),
                    "peso": peso,
                }

    coincidencias_detalladas = list(coincidencias.values())

    coincidencias_positivas = [
        item["termino"]
        for item in coincidencias_detalladas
    ]

    coincidencias_genericas = [
        item["termino"]
        for item in coincidencias_detalladas
        if item["tipo"] == "generico"
    ]

    coincidencias_excluidas = [
        termino
        for termino in exclusiones
        if _contiene_expresion(texto, termino)
    ]

    puntuacion_base = min(
        100,
        sum(item["peso"] for item in coincidencias_detalladas)
    )

    penalizacion = min(
        60,
        len(coincidencias_excluidas) * PENALIZACION_EXCLUSION
    )

    puntuacion = max(0, puntuacion_base - penalizacion)

    # Clasificación de la línea
    if not texto:
        nivel = "revision_manual"

    elif coincidencias_positivas and coincidencias_excluidas:
        nivel = "revision_manual"

    elif not coincidencias_positivas:
        nivel = "sin_coincidencia"

    elif puntuacion >= UMBRAL_ALTO:
        nivel = "alta"

    elif puntuacion >= UMBRAL_MEDIO:
        nivel = "media"

    else:
        nivel = "baja"

    return {
        "linea_id": linea.get("id"),
        "linea_nombre": linea.get("nombre"),
        "puntuacion": puntuacion,
        "nivel": nivel,
        "coincidencias": coincidencias_positivas,
        "coincidencias_genericas": coincidencias_genericas,
        "detalle_puntuacion": coincidencias_detalladas,
        "exclusiones_detectadas": coincidencias_excluidas,
        "penalizacion": penalizacion,
    }

def evaluar_proceso(proceso, perfiles=None, contexto=None):
    if not isinstance(proceso, dict):
        raise ValueError("El proceso debe ser un diccionario.")

    if contexto is None:
        contexto = crear_contexto_matching(perfiles)

    perfiles = contexto["perfiles"]
    asociaciones_por_perfil = contexto["asociaciones_por_perfil"]
    catalogo_por_codigo = contexto["catalogo_por_codigo"]

    texto = _obtener_texto_proceso(proceso)

    resultados_perfiles = []

    for perfil in perfiles:
        if not perfil.get("activo", True):
            continue

        perfil_id = perfil.get("id")
        asociaciones_perfil = asociaciones_por_perfil.get(
            perfil_id, []
        )

        resultados_lineas = []

        for linea in perfil.get("lineas_negocio", []):
            if not linea.get("activa", True):
                continue

            resultado = evaluar_linea_negocio(texto, linea)

            asociaciones_linea = [
                asociacion
                for asociacion in asociaciones_perfil
                if asociacion.get("linea_id") == linea.get("id")
            ]

            coincidencias_unspsc = _obtener_coincidencias_unspsc(
                proceso,
                asociaciones_linea,
                catalogo_por_codigo,
            )

            resultado["coincidencias_unspsc"] = coincidencias_unspsc

            if (
                resultado["nivel"] == "sin_coincidencia"
                and coincidencias_unspsc
            ):
                resultado["nivel"] = "revision_manual"
                resultado["motivo_revision"] = (
                    "Coincidencia UNSPSC aprobada sin afinidad textual."
                )

            if resultado["nivel"] != "sin_coincidencia":
                resultados_lineas.append(resultado)

        if not resultados_lineas:
            continue

        resultados_lineas.sort(
            key=lambda resultado: resultado["puntuacion"],
            reverse=True,
        )

        puntuacion_perfil = max(
            resultado["puntuacion"]
            for resultado in resultados_lineas
        )

        niveles = {
            resultado["nivel"]
            for resultado in resultados_lineas
        }

        if "revision_manual" in niveles:
            nivel_perfil = "revision_manual"
        elif "alta" in niveles:
            nivel_perfil = "alta"
        elif "media" in niveles:
            nivel_perfil = "media"
        else:
            nivel_perfil = "baja"

        resultados_perfiles.append({
            "perfil_id": perfil.get("id"),
            "perfil_nombre": perfil.get("nombre"),
            "puntuacion": puntuacion_perfil,
            "nivel": nivel_perfil,
            "lineas_coincidentes": resultados_lineas,
        })

    resultados_perfiles.sort(
        key=lambda resultado: resultado["puntuacion"],
        reverse=True,
    )

    return {
        "proceso_id": (
            proceso.get("numero_proceso")
            or proceso.get("id_del_proceso")
            or proceso.get("id")
        ),
        "perfiles_coincidentes": resultados_perfiles,
        "cantidad_perfiles": len(resultados_perfiles),
        "coincide": len(resultados_perfiles) > 0,
    }