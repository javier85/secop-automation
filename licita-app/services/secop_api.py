from datetime import datetime
from zoneinfo import ZoneInfo

import requests

SECOP_API_URL = "https://www.datos.gov.co/resource/p6dx-8zbt.json"
ZONA_COLOMBIA = ZoneInfo("America/Bogota")
TIMEOUT_API = 30

def obtener_hora_colombia():
    """Obtiene la fecha y hora actual de Colombia."""
    return datetime.now(ZONA_COLOMBIA)


def consultar_opciones_filtro(campo, departamento=None):
    """
    Obtiene valores únicos para los filtros del Radar
    directamente desde SECOP II.

    Solo considera procesos que cumplen los criterios
    obligatorios de elegibilidad.
    """

    campos_permitidos = {
        "departamento": "departamento_entidad",
        "municipio": "ciudad_entidad",
        "modalidad": "modalidad_de_contratacion",
        "tipo_contrato": "tipo_de_contrato",
        "fase": "fase",
    }

    if campo not in campos_permitidos:
        return {
            "exito": False,
            "error": "Campo de filtro no permitido.",
            "opciones": [],
        }

    campo_api = campos_permitidos[campo]

    fecha_actual = obtener_hora_colombia().strftime(
        "%Y-%m-%dT%H:%M:%S"
    )

    condiciones = [
        "estado_de_apertura_del_proceso = 'Abierto'",
        "adjudicado = 'No'",
        "fecha_de_recepcion_de IS NOT NULL",
        f"fecha_de_recepcion_de > '{fecha_actual}'",
        "estado_del_procedimiento NOT IN ('Cancelado', 'Suspendido')",
        f"{campo_api} IS NOT NULL",
    ]

    if campo == "municipio" and departamento:
        departamento_seguro = departamento.replace("'", "''")
        condiciones.append(
            f"departamento_entidad = '{departamento_seguro}'"
        )

    parametros = {
        "$select": campo_api,
        "$where": " AND ".join(condiciones),
        "$group": campo_api,
        "$order": f"{campo_api} ASC",
        "$limit": 5000,
    }

    try:
        respuesta = requests.get(
            SECOP_API_URL,
            params=parametros,
            timeout=TIMEOUT_API,
            headers={"Accept": "application/json"},
        )

        respuesta.raise_for_status()
        registros = respuesta.json()

        if not isinstance(registros, list):
            raise ValueError("La API no devolvió una lista.")

        opciones = sorted({
            str(registro[campo_api]).strip()
            for registro in registros
            if registro.get(campo_api)
            and str(registro[campo_api]).strip()
        })

        return {
            "exito": True,
            "error": None,
            "opciones": opciones,
        }

    except requests.exceptions.Timeout:
        error = "La consulta de opciones superó el tiempo de espera."

    except requests.exceptions.RequestException as exc:
        error = f"Error consultando opciones SECOP II: {exc}"

    except (ValueError, TypeError, KeyError) as exc:
        error = f"Respuesta inválida de SECOP II: {exc}"

    return {
        "exito": False,
        "error": error,
        "opciones": [],
    }


def construir_condiciones_oportunidades(filtros=None):
    """Construye los criterios comunes de búsqueda del Radar SECOP."""

    fecha_actual = obtener_hora_colombia().strftime(
        "%Y-%m-%dT%H:%M:%S"
    )

    condiciones = [
        "fecha_de_publicacion_del IS NOT NULL",
        "estado_de_apertura_del_proceso = 'Abierto'",
        "adjudicado = 'No'",
        "fecha_de_recepcion_de IS NOT NULL",
        f"fecha_de_recepcion_de > '{fecha_actual}'",
        "estado_del_procedimiento NOT IN ('Cancelado', 'Suspendido')",
    ]

    filtros = filtros or {}

    campos_filtro = {
        "departamento": "departamento_entidad",
        "municipio": "ciudad_entidad",
        "modalidad": "modalidad_de_contratacion",
        "tipo_contrato": "tipo_de_contrato",
        "fase": "fase",
    }

    # Filtros de selección
    for clave, campo_api in campos_filtro.items():
        valor = filtros.get(clave)

        if valor:
            valor_seguro = str(valor).strip().replace("'", "''")
            condiciones.append(
                f"{campo_api} = '{valor_seguro}'"
            )

    # Presupuesto mínimo y máximo
    presupuesto_minimo = filtros.get("presupuesto_minimo")
    presupuesto_maximo = filtros.get("presupuesto_maximo")

    if presupuesto_minimo not in (None, ""):
        minimo = float(presupuesto_minimo)

        if minimo < 0:
            raise ValueError(
                "El presupuesto mínimo no puede ser negativo."
            )

        condiciones.append(f"precio_base >= {minimo}")

    if presupuesto_maximo not in (None, ""):
        maximo = float(presupuesto_maximo)

        if maximo < 0:
            raise ValueError(
                "El presupuesto máximo no puede ser negativo."
            )

        condiciones.append(f"precio_base <= {maximo}")

    if (
        presupuesto_minimo not in (None, "")
        and presupuesto_maximo not in (None, "")
        and float(presupuesto_minimo) > float(presupuesto_maximo)
    ):
        raise ValueError(
            "El presupuesto mínimo no puede superar el máximo."
        )

    # Fecha de publicación desde
    fecha_publicacion_desde = filtros.get(
        "fecha_publicacion_desde"
    )

    if fecha_publicacion_desde:
        fecha_publicacion_desde = str(fecha_publicacion_desde)

        condiciones.append(
            "fecha_de_publicacion_del >= "
            f"'{fecha_publicacion_desde}T00:00:00'"
        )

    return " AND ".join(condiciones)


def consultar_oportunidades(
    limite=10,
    offset=0,
    orden="fecha_publicacion",
    direccion="DESC",
    filtros=None,
    incluir_total=False,
):
    """
    Consulta oportunidades SECOP II con filtros, paginación
    y ordenamiento aplicados directamente en el servidor.
    El conteo total es opcional para evitar consultas repetidas.
    """

    campos_orden = {
        "fecha_publicacion": "fecha_de_publicacion_del",
        "fecha_limite": "fecha_de_recepcion_de",
        "presupuesto": "precio_base",
        "entidad": "entidad",
        "departamento": "departamento_entidad",
        "municipio": "ciudad_entidad",
        "modalidad": "modalidad_de_contratacion",
        "fase": "fase",
    }

    campo_orden = campos_orden.get(
        orden,
        "fecha_de_publicacion_del",
    )

    direccion = (
        direccion.upper()
        if direccion and direccion.upper() in ("ASC", "DESC")
        else "DESC"
    )

    try:
        limite = max(1, min(int(limite), 50))
        offset = max(0, int(offset))

        where = construir_condiciones_oportunidades(filtros)

        total_general = None

        # Consultar el total de oportunidades que cumplen los filtros.
        if incluir_total:
            parametros_conteo = {
                "$select": "count(*) as total",
                "$where": where,
            }

            respuesta_conteo = requests.get(
                SECOP_API_URL,
                params=parametros_conteo,
                timeout=TIMEOUT_API,
                headers={"Accept": "application/json"},
            )

            respuesta_conteo.raise_for_status()
            datos_conteo = respuesta_conteo.json()

            if not isinstance(datos_conteo, list) or not datos_conteo:
                raise ValueError(
                    "SECOP II no devolvió el conteo de oportunidades."
                )

            total_general = int(datos_conteo[0]["total"])

        parametros = {
            "$limit": limite + 1,
            "$offset": offset,
            "$order": (
                f"{campo_orden} {direccion}, "
                "id_del_proceso ASC"
            ),
            "$where": where,
        }

        respuesta = requests.get(
            SECOP_API_URL,
            params=parametros,
            timeout=TIMEOUT_API,
            headers={"Accept": "application/json"},
        )

        respuesta.raise_for_status()
        registros = respuesta.json()

        if not isinstance(registros, list):
            return {
                "exito": False,
                "error": "La API no devolvió una lista de registros.",
                "registros": [],
                "total": 0,
                "total_general": total_general,
                "hay_mas": False,
                "limite": limite,
                "offset": offset,
            }

        hay_mas = len(registros) > limite
        registros = registros[:limite]

        return {
            "exito": True,
            "error": None,
            "registros": [
                normalizar_registro(registro)
                for registro in registros
            ],
            "total": len(registros),
            "total_general": total_general,
            "hay_mas": hay_mas,
            "limite": limite,
            "offset": offset,
        }

    except requests.exceptions.Timeout:
        error = "La API SECOP II superó el tiempo de espera."

    except requests.exceptions.HTTPError as exc:
        error = f"Error HTTP consultando SECOP II: {exc}"

    except requests.exceptions.RequestException as exc:
        error = f"Error de conexión con SECOP II: {exc}"

    except (ValueError, TypeError, KeyError) as exc:
        error = f"Parámetros o filtros inválidos: {exc}"

    return {
        "exito": False,
        "error": error,
        "registros": [],
        "total": 0,
        "total_general": None,
        "hay_mas": False,
        "limite": limite,
        "offset": offset,
    }


def normalizar_registro(registro):
    """
    Conserva todos los campos originales de SECOP II
    y agrega nombres homologados para Orqidea.
    """

    datos_originales = dict(registro)

    normalizado = {
        # Identificación
        "numero_proceso": registro.get("id_del_proceso", ""),
        "referencia": registro.get("referencia_del_proceso", ""),
        "id_portafolio": registro.get("id_del_portafolio", ""),
        "ppi": registro.get("ppi", ""),
        "id_contrato": registro.get("id_contrato", ""),
        "id_adjudicacion": registro.get("id_adjudicacion", ""),

        # Entidad
        "entidad": registro.get("entidad", ""),
        "nit_entidad": registro.get("nit_entidad", ""),
        "codigo_entidad": registro.get("codigo_entidad", ""),
        "departamento": registro.get("departamento_entidad", ""),
        "ciudad": registro.get("ciudad_entidad", ""),
        "orden_entidad": registro.get("ordenentidad", ""),
        "entidad_centralizada": registro.get("entidad_centralizada", ""),

        # Objeto y clasificación
        "objeto": (
            registro.get("descripci_n_del_procedimiento")
            or registro.get("nombre_del_procedimiento")
            or ""
        ),
        "nombre_procedimiento": registro.get("nombre_del_procedimiento", ""),
        "descripcion_procedimiento": registro.get(
            "descripci_n_del_procedimiento", ""
        ),
        "codigo_categoria_principal": registro.get(
            "codigo_principal_de_categoria", ""
        ),
        "categorias_adicionales": registro.get(
            "categorias_adicionales", ""
        ),

        # Condiciones económicas
        "presupuesto": registro.get("precio_base"),
        "valor_adjudicacion": registro.get("valor_total_adjudicacion"),
        "duracion": registro.get("duracion"),
        "unidad_duracion": registro.get("unidad_de_duracion", ""),
        "tipo_contrato": registro.get("tipo_de_contrato", ""),
        "subtipo_contrato": registro.get("subtipo_de_contrato", ""),
        "modalidad": registro.get("modalidad_de_contratacion", ""),
        "justificacion_modalidad": registro.get(
            "justificaci_n_modalidad_de", ""
        ),

        # Estado y cronología
        "fase": registro.get("fase", ""),
        "estado": registro.get("estado_del_procedimiento", ""),
        "estado_resumen": registro.get("estado_resumen", ""),
        "id_estado_procedimiento": registro.get(
            "id_estado_del_procedimiento", ""
        ),
        "fecha_publicacion": registro.get("fecha_de_publicacion_del", ""),
        "fecha_publicacion_fase": registro.get(
            "fecha_de_publicacion_fase_3", ""
        ),
        "fecha_ultima_publicacion": registro.get(
            "fecha_de_ultima_publicaci", ""
        ),
        "fecha_limite": registro.get("fecha_de_recepcion_de", ""),
        "apertura": registro.get("estado_de_apertura_del_proceso", ""),
        "adjudicado": registro.get("adjudicado", ""),

        # Competencia y participación
        "numero_lotes": registro.get("numero_de_lotes"),
        "proveedores_con_invitacion": registro.get(
            "proveedores_con_invitacion"
        ),
        "proveedores_invitados": registro.get("proveedores_invitados"),
        "proveedores_que_manifestaron": registro.get(
            "proveedores_que_manifestaron"
        ),
        "proveedores_unicos": registro.get("proveedores_unicos_con"),
        "respuestas_procedimiento": registro.get(
            "respuestas_al_procedimiento"
        ),
        "respuestas_externas": registro.get("respuestas_externas"),
        "conteo_respuestas_ofertas": registro.get(
            "conteo_de_respuestas_a_ofertas"
        ),
        "visualizaciones": registro.get("visualizaciones_del"),

        # Información de adjudicación y proveedor
        "nombre_adjudicador": registro.get("nombre_del_adjudicador", ""),
        "nombre_proveedor": registro.get("nombre_del_proveedor", ""),
        "nit_proveedor_adjudicado": registro.get(
            "nit_del_proveedor_adjudicado", ""
        ),
        "codigo_proveedor": registro.get("codigoproveedor", ""),
        "departamento_proveedor": registro.get(
            "departamento_proveedor", ""
        ),
        "ciudad_proveedor": registro.get("ciudad_proveedor", ""),
        "nombre_unidad": registro.get("nombre_de_la_unidad_de", ""),
        "ciudad_unidad": registro.get("ciudad_de_la_unidad_de", ""),

        # Enlace
        "url": registro.get("urlproceso", ""),

        # Registro íntegro recibido de SECOP II
        "datos_originales": datos_originales,
    }

    return normalizado