
import re
import unicodedata

from psycopg2.extras import RealDictCursor

from database.connection import get_db_connection
from services.perfiles_service import obtener_perfil
from services.unspsc_service import VERSION_CATALOGO


TIPOS_ASOCIACION = {
    "producto": ("codigo_producto", 8),
    "clase": ("codigo_clase", 6),
    "familia": ("codigo_familia", 4),
    "segmento": ("codigo_segmento", 2),
}

ORIGENES = ("manual", "sugerencia")
ESTADOS = ("pendiente", "aprobado", "rechazado")


def normalizar_codigo(codigo):
    """Normaliza códigos UNSPSC recibidos desde SECOP o la interfaz."""
    if codigo is None:
        return ""

    codigo = str(codigo).strip().upper()
    codigo = re.sub(r"^V\d+\.", "", codigo)

    return codigo.strip()


def normalizar_texto(texto):
    """Elimina tildes y normaliza texto para comparar términos."""
    texto = str(texto or "").lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(
        caracter for caracter in texto
        if not unicodedata.combining(caracter)
    )

    return re.sub(r"[^a-z0-9\s]", " ", texto).strip()


def inicializar_esquema():
    """
    Agrega las columnas necesarias para administrar
    asociaciones manuales y sugerencias pendientes.

    Ejecutar una vez antes de utilizar el servicio.
    """
    sql = """
        ALTER TABLE public.perfil_linea_unspsc
            ADD COLUMN IF NOT EXISTS origen VARCHAR(20)
                NOT NULL DEFAULT 'manual',
            ADD COLUMN IF NOT EXISTS estado VARCHAR(20)
                NOT NULL DEFAULT 'aprobado',
            ADD COLUMN IF NOT EXISTS puntuacion_sugerencia
                NUMERIC(5,2),
            ADD COLUMN IF NOT EXISTS revisado_en TIMESTAMP;

        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'chk_unspsc_origen'
                  AND conrelid =
                    'public.perfil_linea_unspsc'::regclass
            ) THEN
                ALTER TABLE public.perfil_linea_unspsc
                ADD CONSTRAINT chk_unspsc_origen
                CHECK (origen IN ('manual', 'sugerencia'));
            END IF;

            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'chk_unspsc_estado'
                  AND conrelid =
                    'public.perfil_linea_unspsc'::regclass
            ) THEN
                ALTER TABLE public.perfil_linea_unspsc
                ADD CONSTRAINT chk_unspsc_estado
                CHECK (
                    estado IN (
                        'pendiente',
                        'aprobado',
                        'rechazado'
                    )
                );
            END IF;

            IF NOT EXISTS (
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'chk_unspsc_puntuacion'
                  AND conrelid =
                    'public.perfil_linea_unspsc'::regclass
            ) THEN
                ALTER TABLE public.perfil_linea_unspsc
                ADD CONSTRAINT chk_unspsc_puntuacion
                CHECK (
                    puntuacion_sugerencia IS NULL
                    OR puntuacion_sugerencia BETWEEN 0 AND 100
                );
            END IF;
        END $$;

        CREATE INDEX IF NOT EXISTS
            idx_perfil_linea_unspsc_estado
        ON public.perfil_linea_unspsc (
            perfil_id,
            linea_id,
            estado,
            activo
        );
    """

    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql)
        conn.commit()


def _validar_perfil_linea(perfil_id, linea_id):
    """Comprueba que el perfil y la línea existan en sus JSON."""
    perfil = obtener_perfil(perfil_id)

    if not perfil:
        raise ValueError(
            f"No existe el perfil empresarial: {perfil_id}"
        )

    if str(perfil.get("id")) != str(perfil_id):
        raise ValueError("El identificador del perfil no coincide.")

    lineas = perfil.get("lineas_negocio", [])

    linea = next(
        (
            item for item in lineas
            if str(item.get("id")) == str(linea_id)
        ),
        None
    )

    if not linea:
        raise ValueError(
            f"La línea {linea_id} no existe en el perfil {perfil_id}."
        )

    return perfil, linea


def _validar_codigo(codigo, tipo_asociacion, version):
    """Comprueba formato y existencia del código en el catálogo."""
    if tipo_asociacion not in TIPOS_ASOCIACION:
        raise ValueError(
            f"Tipo de asociación no válido: {tipo_asociacion}"
        )

    codigo = normalizar_codigo(codigo)

    columna, longitud = TIPOS_ASOCIACION[tipo_asociacion]

    if not codigo.isdigit() or len(codigo) != longitud:
        raise ValueError(
            f"El código {codigo} no tiene el formato "
            f"esperado para {tipo_asociacion}."
        )

    sql = f"""
        SELECT 1
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND {columna} = %s
        LIMIT 1;
    """

    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(sql, (version, codigo))
            existe = cursor.fetchone()

    if not existe:
        raise ValueError(
            f"El código {codigo} no existe en el catálogo {version}."
        )

    return codigo


def registrar_asociacion(
    perfil_id,
    linea_id,
    codigo,
    tipo_asociacion="producto",
    observaciones=None,
    origen="manual",
    puntuacion_sugerencia=None,
    version=VERSION_CATALOGO,
):
    """
    Registra una asociación.

    Manual:
        Se registra aprobada.

    Sugerencia:
        Se registra pendiente de aprobación.
    """
    if origen not in ORIGENES:
        raise ValueError("El origen debe ser manual o sugerencia.")

    _validar_perfil_linea(perfil_id, linea_id)

    codigo = _validar_codigo(
        codigo,
        tipo_asociacion,
        version
    )

    estado = "aprobado" if origen == "manual" else "pendiente"

    if puntuacion_sugerencia is not None:
        puntuacion_sugerencia = float(puntuacion_sugerencia)

        if not 0 <= puntuacion_sugerencia <= 100:
            raise ValueError(
                "La puntuación debe estar entre 0 y 100."
            )

    sql = """
        INSERT INTO public.perfil_linea_unspsc (
            perfil_id,
            linea_id,
            version_catalogo,
            tipo_asociacion,
            codigo_asociado,
            origen,
            estado,
            puntuacion_sugerencia,
            activo,
            observaciones
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, %s)

        ON CONFLICT (
            perfil_id,
            linea_id,
            version_catalogo,
            tipo_asociacion,
            codigo_asociado
        )
        DO UPDATE SET
            origen = EXCLUDED.origen,
            estado = EXCLUDED.estado,
            puntuacion_sugerencia =
                EXCLUDED.puntuacion_sugerencia,
            activo = TRUE,
            observaciones = EXCLUDED.observaciones,
            revisado_en = NULL

        RETURNING *;
    """

    parametros = (
        perfil_id,
        linea_id,
        version,
        tipo_asociacion,
        codigo,
        origen,
        estado,
        puntuacion_sugerencia,
        observaciones,
    )

    with get_db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, parametros)
            resultado = dict(cursor.fetchone())
        conn.commit()

    return resultado


def listar_asociaciones(
    perfil_id,
    linea_id=None,
    estado=None,
    solo_activas=True,
    version=VERSION_CATALOGO,
):
    """Consulta asociaciones de un perfil o de una línea específica."""
    sql = """
        SELECT
            a.*,
            CASE a.tipo_asociacion
                WHEN 'producto' THEN c.nombre_producto
                WHEN 'clase' THEN c.nombre_clase
                WHEN 'familia' THEN c.nombre_familia
                WHEN 'segmento' THEN c.nombre_segmento
            END AS nombre_asociado
        FROM public.perfil_linea_unspsc a
        LEFT JOIN public.unspsc_catalogo c
            ON c.version_catalogo = a.version_catalogo
            AND (
                (a.tipo_asociacion = 'producto'
                    AND c.codigo_producto = a.codigo_asociado)
                OR
                (a.tipo_asociacion = 'clase'
                    AND c.codigo_clase = a.codigo_asociado)
                OR
                (a.tipo_asociacion = 'familia'
                    AND c.codigo_familia = a.codigo_asociado)
                OR
                (a.tipo_asociacion = 'segmento'
                    AND c.codigo_segmento = a.codigo_asociado)
            )
        WHERE a.perfil_id = %s
          AND a.version_catalogo = %s
    """

    parametros = [perfil_id, version]

    if linea_id is not None:
        sql += " AND a.linea_id = %s"
        parametros.append(linea_id)

    if estado is not None:
        if estado not in ESTADOS:
            raise ValueError("Estado de asociación no válido.")

        sql += " AND a.estado = %s"
        parametros.append(estado)

    if solo_activas:
        sql += " AND a.activo = TRUE"

    sql += """
        ORDER BY
            a.linea_id,
            a.estado,
            a.tipo_asociacion,
            a.codigo_asociado;
    """

    with get_db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, parametros)
            return [dict(fila) for fila in cursor.fetchall()]


# Términos que por sí solos son demasiado amplios para sugerir códigos.
_TERMINOS_CONTEXTUALES = {
    "seguridad social",
    "servicios administrativos",
    "apoyo a la gestion administrativa",
    "servicios de apoyo administrativo",
    "tercerizacion administrativa",
    "externalizacion de servicios",
    "operacion de procesos administrativos",
}

# Conceptos que permiten identificar una relación real con recursos humanos.
_ANCLAS_RRHH = {
    "personal",
    "nomina",
    "empleo",
    "laboral",
    "seleccion",
    "reclutamiento",
    "afiliacion",
    "trabajador",
    "trabajadores",
    "talento humano",
    "recursos humanos",
    "bienestar",
    "competencias",
    "contratacion",
    "desarrollo organizacional",
}

_PALABRAS_VACIAS = {
    "de", "del", "la", "el", "los", "las",
    "y", "a", "en", "para", "por", "con",
    "un", "una", "al", "o", "u",
}


def _tiene_ancla_rrhh(nombre):
    """Comprueba si la descripción contiene contexto de recursos humanos."""
    texto = normalizar_texto(nombre)

    return any(
        ancla in texto
        for ancla in _ANCLAS_RRHH
    )


def _calcular_puntuacion_sugerencia(termino, nombre):
    """
    Calcula una puntuación basada en cobertura de conceptos.

    Los términos genéricos necesitan contexto adicional
    y nunca reciben una puntuación máxima.
    """
    termino_normalizado = normalizar_texto(termino)
    nombre_normalizado = normalizar_texto(nombre)

    if not termino_normalizado or not nombre_normalizado:
        return 0

    palabras_termino = {
        palabra
        for palabra in termino_normalizado.split()
        if palabra not in _PALABRAS_VACIAS
    }

    palabras_nombre = set(nombre_normalizado.split())

    if not palabras_termino:
        return 0

    coincidencias = palabras_termino.intersection(palabras_nombre)

    cobertura = len(coincidencias) / len(palabras_termino)

    puntuacion = min(
        100,
        55 + (15 * len(palabras_termino))
    ) * cobertura

    es_contextual = (
        termino_normalizado in _TERMINOS_CONTEXTUALES
    )

    # Los términos ambiguos necesitan una referencia explícita
    # a recursos humanos en la descripción UNSPSC.
    if es_contextual:
        if not _tiene_ancla_rrhh(nombre_normalizado):
            return 0

        puntuacion = min(puntuacion, 65)

    # Una coincidencia de una sola palabra no es suficiente.
    if len(palabras_termino) == 1:
        return 0

    return round(puntuacion, 2)



def generar_sugerencias(
    perfil_id,
    linea_id,
    limite_por_termino=20,
    version=VERSION_CATALOGO,
):
    """
    Busca productos UNSPSC relacionados con una línea de negocio.

    Las sugerencias se registran como pendientes.
    Las asociaciones existentes nunca se sobrescriben
    durante la generación automática.
    """
    _, linea = _validar_perfil_linea(perfil_id, linea_id)

    terminos = (
        linea.get("palabras_clave", [])
        + linea.get("sinonimos", [])
    )

    terminos_unicos = {}

    for termino in terminos:
        termino = str(termino or "").strip()
        normalizado = normalizar_texto(termino)

        if len(normalizado) >= 4:
            terminos_unicos[normalizado] = termino

    sql_busqueda = """
        SELECT
            codigo_producto,
            nombre_producto
        FROM public.unspsc_catalogo
        WHERE version_catalogo = %s
          AND nombre_producto ILIKE %s
        ORDER BY nombre_producto
        LIMIT %s;
    """

    # Consultar previamente las asociaciones existentes.
    sql_existentes = """
        SELECT codigo_asociado
        FROM public.perfil_linea_unspsc
        WHERE perfil_id = %s
          AND linea_id = %s
          AND version_catalogo = %s
          AND tipo_asociacion = 'producto';
    """

    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                sql_existentes,
                (perfil_id, linea_id, version)
            )
            codigos_existentes = {
                fila[0] for fila in cursor.fetchall()
            }

    sugerencias = {}

    for termino_normalizado, termino in terminos_unicos.items():

        with get_db_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    sql_busqueda,
                    (
                        version,
                        f"%{termino}%",
                        max(1, min(int(limite_por_termino), 100)),
                    )
                )
                resultados = cursor.fetchall()

        for resultado in resultados:

            codigo = resultado["codigo_producto"]
            nombre = resultado["nombre_producto"]

            if codigo in codigos_existentes:
                continue

            puntuacion = _calcular_puntuacion_sugerencia(
                termino,
                nombre
            )

            # No registrar coincidencias débiles.
            if puntuacion < 60:
                continue

            if (
                codigo not in sugerencias
                or puntuacion > sugerencias[codigo]["puntuacion"]
            ):
                sugerencias[codigo] = {
                    "codigo": codigo,
                    "nombre": nombre,
                    "termino": termino,
                    "puntuacion": puntuacion,
                }

    registradas = []

    for sugerencia in sugerencias.values():

        resultado = registrar_asociacion(
            perfil_id=perfil_id,
            linea_id=linea_id,
            codigo=sugerencia["codigo"],
            tipo_asociacion="producto",
            observaciones=(
                "Sugerencia automática basada en: "
                + sugerencia["termino"]
            ),
            origen="sugerencia",
            puntuacion_sugerencia=sugerencia["puntuacion"],
            version=version,
        )

        registradas.append({
            **sugerencia,
            "id": resultado["id"],
            "estado": resultado["estado"],
        })

    return registradas

def resolver_sugerencia(asociacion_id, decision):
    """Aprueba o rechaza una sugerencia pendiente."""
    if decision not in ("aprobado", "rechazado"):
        raise ValueError(
            "La decisión debe ser aprobado o rechazado."
        )

    sql = """
        UPDATE public.perfil_linea_unspsc
        SET estado = %s,
            revisado_en = CURRENT_TIMESTAMP
        WHERE id = %s
          AND origen = 'sugerencia'
          AND estado = 'pendiente'
        RETURNING *;
    """

    with get_db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, (decision, asociacion_id))
            resultado = cursor.fetchone()

        if not resultado:
            conn.rollback()
            raise ValueError(
                "No existe una sugerencia pendiente con ese ID."
            )

        conn.commit()

    return dict(resultado)


def desactivar_asociacion(asociacion_id):
    """Desactiva una asociación sin eliminar su historial."""
    sql = """
        UPDATE public.perfil_linea_unspsc
        SET activo = FALSE
        WHERE id = %s
        RETURNING *;
    """

    with get_db_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, (asociacion_id,))
            resultado = cursor.fetchone()

        if not resultado:
            conn.rollback()
            raise ValueError("No se encontró la asociación.")

        conn.commit()

    return dict(resultado)


def listar_asociaciones_aprobadas(
    perfil_id,
    linea_id=None,
    version=VERSION_CATALOGO,
):
    """Devuelve únicamente asociaciones utilizables por el matching."""
    return listar_asociaciones(
        perfil_id=perfil_id,
        linea_id=linea_id,
        estado="aprobado",
        solo_activas=True,
        version=version,
    )
