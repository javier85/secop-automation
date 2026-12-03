
import re

from psycopg2.extras import RealDictCursor

from database.connection import get_db_connection


VERSION_CATALOGO = "v14"


def normalizar_codigo(codigo):
    """
    Normaliza códigos UNSPSC recibidos desde SECOP.

    Ejemplo:
        V1.43211500 -> 43211500
        43211500    -> 43211500
    """
    if codigo is None:
        return ""

    codigo = str(codigo).strip().upper()
    codigo = re.sub(r"^V\d+\.", "", codigo)

    return codigo.strip()


def _consultar(sql, parametros=()):
    """
    Ejecuta una consulta de solo lectura
    y devuelve los resultados como diccionarios.
    """
    with get_db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, parametros)
            return [dict(fila) for fila in cursor.fetchall()]


def consultar_codigo(codigo, version=VERSION_CATALOGO):
    """
    Consulta un código UNSPSC de producto, clase, familia o segmento.
    Devuelve la jerarquía completa del catálogo.
    """
    codigo = normalizar_codigo(codigo)

    if not codigo or len(codigo) not in (2, 4, 6, 8):
        return None

    columnas = {
        2: "codigo_segmento",
        4: "codigo_familia",
        6: "codigo_clase",
        8: "codigo_producto",
    }

    columna = columnas[len(codigo)]

    sql = f"""
        SELECT
            version_catalogo,
            codigo_segmento,
            nombre_segmento,
            codigo_familia,
            nombre_familia,
            codigo_clase,
            nombre_clase,
            codigo_producto,
            nombre_producto
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND {columna} = %s
        ORDER BY codigo_producto
        LIMIT 1;
    """

    resultados = _consultar(sql, (version, codigo))

    return resultados[0] if resultados else None


def buscar_por_nombre(texto, limite=50, version=VERSION_CATALOGO):
    """
    Busca productos por coincidencia parcial en su descripción.
    """
    texto = str(texto or "").strip()

    if not texto:
        return []

    limite = max(1, min(int(limite), 500))

    sql = """
        SELECT
            codigo_segmento,
            nombre_segmento,
            codigo_familia,
            nombre_familia,
            codigo_clase,
            nombre_clase,
            codigo_producto,
            nombre_producto
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND nombre_producto ILIKE %s
        ORDER BY nombre_producto
        LIMIT %s;
    """

    return _consultar(
        sql,
        (version, f"%{texto}%", limite)
    )


def consultar_por_clase(codigo_clase, version=VERSION_CATALOGO):
    """
    Consulta todos los productos pertenecientes a una clase.
    """
    codigo_clase = normalizar_codigo(codigo_clase)

    if not codigo_clase:
        return []

    sql = """
        SELECT
            codigo_segmento,
            nombre_segmento,
            codigo_familia,
            nombre_familia,
            codigo_clase,
            nombre_clase,
            codigo_producto,
            nombre_producto
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND codigo_clase = %s
        ORDER BY codigo_producto;
    """

    return _consultar(sql, (version, codigo_clase))


def consultar_por_familia(codigo_familia, version=VERSION_CATALOGO):
    """
    Consulta todos los productos pertenecientes a una familia.
    """
    codigo_familia = normalizar_codigo(codigo_familia)

    if not codigo_familia:
        return []

    sql = """
        SELECT
            codigo_segmento,
            nombre_segmento,
            codigo_familia,
            nombre_familia,
            codigo_clase,
            nombre_clase,
            codigo_producto,
            nombre_producto
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND codigo_familia = %s
        ORDER BY codigo_producto;
    """

    return _consultar(sql, (version, codigo_familia))


def consultar_por_segmento(codigo_segmento, version=VERSION_CATALOGO):
    """
    Consulta todos los productos pertenecientes a un segmento.
    """
    codigo_segmento = normalizar_codigo(codigo_segmento)

    if not codigo_segmento:
        return []

    sql = """
        SELECT
            codigo_segmento,
            nombre_segmento,
            codigo_familia,
            nombre_familia,
            codigo_clase,
            nombre_clase,
            codigo_producto,
            nombre_producto
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND codigo_segmento = %s
        ORDER BY codigo_producto;
    """

    return _consultar(sql, (version, codigo_segmento))


def obtener_estadisticas(version=VERSION_CATALOGO):
    """
    Devuelve estadísticas del catálogo UNSPSC.
    """
    sql = """
        SELECT
            version_catalogo,
            COUNT(*) AS total_productos,
            COUNT(DISTINCT codigo_segmento) AS segmentos,
            COUNT(DISTINCT codigo_familia) AS familias,
            COUNT(DISTINCT codigo_clase) AS clases
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
        GROUP BY version_catalogo;
    """

    resultados = _consultar(sql, (version,))

    return resultados[0] if resultados else None
