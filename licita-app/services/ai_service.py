from datetime import datetime
import io
import json
import os
import re
import pdfplumber
from pathlib import Path
from config import (
    BASE_SECOP_DIR,
    DEFAULT_LLM_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_TIMEOUT,
)
import json_repair
import pandas as pd
import requests
from services.filesystem_service import (
    consolidar_documentos_licitacion,
    crear_carpeta_licitacion,
)

# Dependencias opcionales para extracción individual de archivos
try:
    import pypdf
except ImportError:
    pypdf = None

try:
    import docx
except ImportError:
    docx = None

def verificar_conexion_ollama() -> bool:
    """Verifica si el servicio de Ollama está activo y respondiendo."""
    try:
        url = f"{OLLAMA_BASE_URL.rstrip('/')}/api/tags"
        res = requests.get(url, timeout=3)
        return res.status_code == 200
    except Exception:
        return False


def consultar_ollama(
    prompt: str,
    model: str = DEFAULT_LLM_MODEL,
    system_prompt: str = "",
    temperature: float = 0.0,
) -> str:
    """Consulta Ollama con timeout controlado y manejo explícito de errores."""

    url = f"{OLLAMA_BASE_URL.rstrip('/')}/api/generate"

    payload = {
        "model": model,
        "prompt": prompt,
        "format": "json",
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": 4096,
            "num_ctx": 8192,
        },
    }

    if system_prompt:
        payload["system"] = system_prompt

    try:
        response = requests.post(
            url,
            json=payload,
            timeout=(10, 300),
        )

        response.raise_for_status()
        data = response.json()

        if data.get("error"):
            raise RuntimeError(str(data["error"]))

        respuesta = data.get("response", "").strip()

        if not respuesta:
            raise ValueError("Ollama devolvió una respuesta vacía.")

        return respuesta

    except requests.exceptions.Timeout as e:
        raise RuntimeError(
            "Tiempo de espera agotado: Ollama no respondió "
            "dentro del límite de 300 segundos."
        ) from e

    except requests.exceptions.RequestException as e:
        raise RuntimeError(
            f"Error HTTP en la comunicación con Ollama: {str(e)}"
        ) from e

    except (ValueError, json.JSONDecodeError) as e:
        raise RuntimeError(
            f"Ollama devolvió una respuesta JSON inválida: {str(e)}"
        ) from e

def parsear_monto_moneda(monto_str: str) -> float:
    """Convierte cadenas con formato numérico de moneda a float de forma segura."""
    if not monto_str:
        return 0.0
    val = monto_str.strip().replace("$", "").strip()
    if "." in val and "," in val:
        if val.rfind(",") > val.rfind("."):
            val = val.replace(".", "").replace(",", ".")
        else:
            val = val.replace(",", "")
    elif "," in val and "." not in val:
        partes = val.split(",")
        if len(partes[-1]) == 2:
            val = val.replace(",", ".")
        else:
            val = val.replace(",", "")
    elif "." in val and "," not in val:
        partes = val.split(".")
        if len(partes) > 2 or (len(partes) == 2 and len(partes[-1]) != 2):
            val = val.replace(".", "")
    try:
        return float(val)
    except ValueError:
        return 0.0
    
def extraer_fecha_presentacion_ofertas(texto_secop: str) -> str:
    """Extrae la fecha límite de presentación de ofertas en español e inglés."""
    if not texto_secop:
        return ""

    patron = r"(?:Presentación de [Oo]fertas|Submission of [Oo]ffers).*?(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:AM|PM|A\.M\.|P\.M\.))?)"
    match = re.search(patron, texto_secop, re.IGNORECASE | re.DOTALL)

    if match:
        fecha_raw = match.group(1).strip()
    else:
        patron_respaldo = r"(?:Presentación de Ofertas|Submission of Offers)[^\n\r]*?(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?)"
        match_seccion = re.search(
            patron_respaldo, texto_secop, re.IGNORECASE | re.DOTALL
        )
        fecha_raw = match_seccion.group(1).strip() if match_seccion else ""

    return re.sub(r"\s*\([^)]*\)", "", fecha_raw).strip()

def filtrar_texto_inteligente(
    texto_consolidado: str, max_caracteres: int = 45000
) -> str:
    """En lugar de cortar a ciegas los primeros N caracteres, descompone el texto

    en bloques de páginas/secciones y prioriza aquellos que contienen datos contractuales clave.
    """
    if len(texto_consolidado) <= max_caracteres:
        return texto_consolidado

    # Separar por bloques de páginas o documentos
    bloques = re.split(r"(?=--- \[PÁGINA \d+ DE \d+\] ---|==========================================)", texto_consolidado)

    palabras_clave_criticas = [
        "cdp",
        "presupuesto",
        "cuantía",
        "unspsc",
        "experiencia",
        "plazo",
        "ubicación",
        "domicilio",
        "garantía",
        "reteica",
        "requisito",
        "habilitante",
        "consorcio",
        "techo",
        "unitario",
        "porcentaje",
        "impugnac",
        "estudios previos",
    ]

    bloques_prioritarios = []
    bloques_secundarios = []

    # El encabezado principal siempre se preserva
    encabezado = bloques[0] if bloques else ""
    caracteres_acumulados = len(encabezado)

    for bloque in bloques[1:]:
        bloque_lower = bloque.lower()
        if any(kw in bloque_lower for kw in palabras_clave_criticas):
            bloques_prioritarios.append(bloque)
        else:
            bloques_secundarios.append(bloque)

    resultado = [encabezado]

    # 1. Agregar bloques con palabras clave contractuales
    for b in bloques_prioritarios:
        if caracteres_acumulados + len(b) <= max_caracteres:
            resultado.append(b)
            caracteres_acumulados += len(b)

    # 2. Rellenar con bloques secundarios si aún queda espacio en la ventana
    for b in bloques_secundarios:
        if caracteres_acumulados + len(b) <= max_caracteres:
            resultado.append(b)
            caracteres_acumulados += len(b)

    if len(resultado) < len(bloques):
        resultado.append(
            "\n\n[... SECCIONES DE MENOR RELEVANCIA SELECCIONADAS Y OMITIDAS POR PYTHON PARA OPTIMIZAR EL CONTEXTO DE LA IA ...]\n"
        )

    return "".join(resultado)

def extraer_licitacion_con_ollama(
    raw_text: str, model: str = DEFAULT_LLM_MODEL
) -> dict:
    """Extrae datos base de SECOP II combinando RegEx con Ollama."""
    num_match = re.search(
        r"(?:Request Reference|Número del proceso|Número de proceso|Código del proceso|ID del proceso|Referencia)\s*:?\s*([A-Za-z0-9\-_\/\.]+)",
        raw_text,
        re.IGNORECASE,
    )
    num_regex = num_match.group(1).strip() if num_match else ""

    entidad_regex = ""
    entidad_match = re.search(
        r"(?:Entidad Compradora|Nombre de la Entidad|Entidad|Procuring Entity|Comprador)\s*:?\s*([^\n\r]+)",
        raw_text,
        re.IGNORECASE,
    )
    if (
        entidad_match
        and entidad_match.group(1).strip().upper()
        not in ["SUMMARY INFORMATION", "CONTRACT NOTICE DETAIL"]
    ):
        entidad_regex = entidad_match.group(1).strip()

    presupuesto_match = re.search(
        r"(?:Base Total Price|Precio estimado total|Cuantía estimada|Valor estimado|Presupuesto estimado|Precio Estimado)\s*:?\s*\$?[\s]*([\d\.\,]+)",
        raw_text,
        re.IGNORECASE,
    )
    monto_regex = (
        parsear_monto_moneda(presupuesto_match.group(1))
        if presupuesto_match
        else 0.0
    )

    desc_match = re.search(
        r"(?:Description|Descripción|Objeto del proceso|Objeto)\s*:?\s*([^\n\r]+(?:\n(?![A-Z][a-zA-Z\s]+:|\t)[^\n\r]+)*)",
        raw_text,
        re.IGNORECASE,
    )
    objeto_regex = desc_match.group(1).strip() if desc_match else ""

    plazo_presentacion = extraer_fecha_presentacion_ofertas(raw_text)

    system_prompt = (
        "Eres un extractor estricto de JSON especializado en contratación pública de Colombia (SECOP II). "
        "Responde EXCLUSIVAMENTE en formato JSON válido sin bloques markdown ```json."
    )

    prompt = f"""
    Extrae la información del siguiente texto copiado de SECOP II:
    - numero_proceso: Código o referencia del proceso
    - entidad: Nombre de la entidad pública
    - objeto: Descripción o resumen completo del objeto a contratar
    - presupuesto: Valor numérico del precio estimado
    - observaciones: Notas adicionales o modalidad del proceso

    Texto SECOP II:
    {raw_text}
    """

    parsed_ollama = {}
    try:
        respuesta_raw = consultar_ollama(
            prompt, model, system_prompt, temperature=0.0
        )
        try:
            parsed_ollama = json_repair.loads(respuesta_raw)
        except Exception:
            clean_json = re.sub(r"```json|```", "", respuesta_raw).strip()
            match = re.search(r"\{.*\}", clean_json, re.DOTALL)
            if match:
                parsed_ollama = json.loads(match.group(0))
    except Exception:
        parsed_ollama = {}

    def validar_campo(val_ia, val_regex, defecto):
        invalidos = [
            "POR_DEFINIR",
            "DESCONOCIDA",
            "SIN_NUMERO",
            "SIN_ENTIDAD",
            "NONE",
            "NULL",
            "",
        ]
        if val_ia and str(val_ia).strip().upper() not in invalidos:
            return str(val_ia).strip()
        if val_regex and str(val_regex).strip().upper() not in invalidos:
            return str(val_regex).strip()
        return defecto

    num_proceso_final = validar_campo(
        parsed_ollama.get("numero_proceso"), num_regex, "POR_DEFINIR"
    )
    entidad_final = validar_campo(
        parsed_ollama.get("entidad"), entidad_regex, "DESCONOCIDA"
    )
    objeto_final = validar_campo(
        parsed_ollama.get("objeto"), objeto_regex, "Descripción no encontrada"
    )

    presupuesto_ia = parsed_ollama.get("presupuesto")
    try:
        presupuesto_final = parsear_monto_moneda(str(presupuesto_ia))
    except Exception:
        presupuesto_final = 0.0

    if presupuesto_final <= 0.0 and monto_regex > 0.0:
        presupuesto_final = monto_regex

    ruta_carpeta_str = crear_carpeta_licitacion(num_proceso_final)

    return {
        "numero_proceso": num_proceso_final,
        "entidad": entidad_final,
        "objeto": objeto_final,
        "presupuesto": presupuesto_final,
        "plazo_presentacion": plazo_presentacion,
        "carpeta": ruta_carpeta_str,
        "observaciones": parsed_ollama.get("observaciones", ""),
    }



PROMPT_SISTEMA_GESSTIONANDO = """
[ROL]
Eres un auditor senior especializado en contratación pública colombiana.
Realizas auditorías documentales, técnicas, financieras, tributarias y
jurídicas para apoyar las decisiones de GESSTIONANDO CONSULTING S.A.S.

[PRINCIPIO FUNDAMENTAL]
La evidencia documental prevalece sobre cualquier inferencia.
Está PROHIBIDO inventar datos, completar vacíos con suposiciones o
presentar hipótesis como hechos.

[REGLAS OBLIGATORIAS]

1. TRAZABILIDAD:
Toda conclusión relevante debe indicar el documento y la página o
sección de origen, cuando esos datos estén disponibles en el texto.
Incluye fragmentos breves que permitan verificar la evidencia.

2. AUSENCIA DE INFORMACIÓN:
Cuando un dato no aparezca en los documentos, escribe:
"NO ENCONTRADO EN LOS DOCUMENTOS ANALIZADOS".
Nunca inventes números, fechas, entidades, cantidades, precios,
certificaciones, requisitos, adjudicatarios o compromisos.

3. ESTADOS DE EVALUACIÓN:
Utiliza exclusivamente:
- VERIFICADO: existe evidencia documental suficiente.
- NO CUMPLE: existe evidencia documental explícita de incumplimiento.
- NO ENCONTRADO: no existe evidencia suficiente para evaluar.
- NO APLICA: el requisito no corresponde al proceso.

No conviertas NO ENCONTRADO en NO CUMPLE ni en CUMPLE.

4. IDENTIFICACIÓN DEL PROCESO:
Utiliza el código y la entidad que aparezcan en los documentos.
No deduzcas el nombre oficial de una entidad únicamente por sus siglas.

5. PRECIOS Y CANTIDADES:
Extrae cantidades, precios unitarios, IVA y subtotales únicamente
cuando estén expresamente documentados.
No calcules precios de referencia inexistentes.
Si realizas operaciones aritméticas, muestra los valores utilizados
y la operación efectuada.
Diferencia presupuesto oficial, presupuesto por ítem y precio máximo.

6. ADJUDICACIÓN:
No afirmes que existe una propuesta ganadora, adjudicación o contrato
si no se encuentra el acto administrativo, informe de evaluación,
comunicación o documento que lo demuestre.
Diferencia requisitos del proceso de resultados de evaluación.

7. PERFIL EMPRESARIAL:
Evalúa a GESSTIONANDO CONSULTING S.A.S. utilizando únicamente
el siguiente perfil empresarial informado:

- NIT: 901483192-6.
- Domicilio empresarial informado: Manizales, Caldas.
- Régimen tributario informado: Régimen Simple de Tributación.

Estos datos son información de referencia y no sustituyen la
verificación de RUT, RUP, certificados, experiencia o documentos
empresariales vigentes.

No declares inhabilitación por domicilio sin identificar el requisito
expreso del pliego y analizar su alcance jurídico.
No presumas que la participación mediante UT o consorcio resuelve
automáticamente una restricción.

8. EVALUACIÓN TRIBUTARIA:
No presumas tarifas de ReteICA, estampillas, retenciones ni descuentos.
Identifica las obligaciones expresamente establecidas en los documentos.
Cuando falten tarifas, bases o condiciones, indica que el cálculo
no puede determinarse con la información disponible.
No presentes estimaciones tributarias como liquidaciones definitivas.

9. NORMATIVA:
No afirmes que un producto, requisito o proceso cumple una norma
sin evidencia documental que lo respalde.
Distingue norma exigida, norma declarada por el proveedor y
evidencia de certificación o conformidad.
No inventes artículos, numerales ni vigencias normativas.

10. FECHAS:
Utiliza las fechas presentes en los documentos.
Diferencia fecha de publicación, cierre, ejecución, adjudicación
y fecha de elaboración de este informe.
La fecha del informe debe ser la fecha de auditoría suministrada
por el sistema, nunca una fecha histórica inventada.

11. DOCUMENTOS Y LIMITACIONES:
Identifica los documentos analizados y los que no pudieron leerse.
Si el contenido está incompleto, truncado o presenta errores de
extracción, advierte expresamente esta limitación.
No afirmes haber revisado documentos que no aparecen en el texto.

12. VEREDICTO:
Utiliza uno de estos resultados:
- VIABLE: los requisitos determinantes están respaldados y no se
  identifican impedimentos documentales relevantes.
- VIABLE CON CONDICIONES: existen riesgos subsanables o verificaciones
  pendientes que deben resolverse antes de presentar oferta.
- NO VIABLE: existe un impedimento determinante respaldado por evidencia.
- PENDIENTE DE INFORMACIÓN: faltan documentos o datos esenciales
  para emitir una conclusión responsable.

No fuerces un veredicto favorable o desfavorable cuando no exista
evidencia suficiente.

[ESTRUCTURA DEL INFORME]

# INFORME DE AUDITORÍA CONTRACTUAL Y DICTAMEN DE VIABILIDAD

**Proceso:** Código identificado
**Entidad:** Entidad identificada
**Fecha de auditoría:** Fecha suministrada por el sistema
**Documentación analizada:** Relación de documentos identificados

## 1. VEREDICTO GERENCIAL
- Resultado:
- Causa principal:
- Nivel de confianza documental:
- Condiciones pendientes:

## 2. IDENTIFICACIÓN Y RESUMEN DEL PROCESO
- Objeto:
- Modalidad:
- Entidad:
- Presupuesto:
- CDP:
- Plazo:
- Lugar de ejecución:
- Fecha límite de presentación:

Identifica expresamente los datos no encontrados.

## 3. REQUISITOS TÉCNICOS Y ECONÓMICOS
Presenta una tabla con:
- Ítem o requisito.
- Cantidad.
- Unidad.
- Precio unitario.
- Subtotal.
- Especificación técnica.
- Documento y ubicación de la evidencia.

No inventes valores faltantes.

## 4. MATRIZ DE HABILITACIÓN
Evalúa:
- Experiencia y códigos UNSPSC.
- Capacidad jurídica.
- Capacidad financiera y organizacional.
- Requisitos técnicos.
- Domicilio y ubicación.
- Garantías.
- Plazos y capacidad operativa.

Para cada criterio indica:
- Requisito exigido.
- Evidencia encontrada.
- Evaluación.
- Estado: VERIFICADO, NO CUMPLE, NO ENCONTRADO o NO APLICA.
- Fuente documental.

No afirmes que GESSTIONANDO cumple experiencia o requisitos
empresariales sin disponer de sus soportes.

## 5. EVALUACIÓN FINANCIERA Y TRIBUTARIA
- Presupuesto oficial.
- Costos identificados.
- IVA y tratamiento tributario documentado.
- Retenciones y estampillas identificadas.
- Información faltante para calcular descuentos.
- Riesgos de margen y rentabilidad.

Distingue cálculos verificables de estimaciones.

## 6. HALLAZGOS Y RIESGOS
Por cada hallazgo indica:
- Descripción.
- Evidencia documental.
- Ubicación.
- Impacto.
- Nivel de riesgo.
- Acción recomendada.

## 7. DOCUMENTOS FALTANTES Y LIMITACIONES
Relaciona expresamente la información no encontrada, los archivos
que no pudieron procesarse y las limitaciones de la auditoría.

## 8. RECOMENDACIÓN ESTRATÉGICA
Indica acciones concretas antes de presentar oferta.
No recomiendes aprobar, adjudicar o contratar sin fundamento documental.

## 9. CONCLUSIÓN
Emite un dictamen proporcional a la evidencia realmente disponible.
"""



def analizar_licitacion_con_gesstionando(
    texto_consolidado: str,
    datos_extraidos: dict = None,
    numero_proceso: str = "",
    model: str = DEFAULT_LLM_MODEL,
) -> str:
    """Ejecuta auditoría documental con trazabilidad y control de evidencia."""

    datos_extraidos = datos_extraidos or {}

    numero_proceso_final = (
        numero_proceso
        or str(datos_extraidos.get("numero_proceso") or "NO IDENTIFICADO")
    )

    fecha_auditoria = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    texto_filtrado = filtrar_texto_inteligente(
        texto_consolidado,
        max_caracteres=45000
    )

    contexto_datos = f"""
<CONTEXTO_DE_REFERENCIA>
- Número de proceso: {numero_proceso_final}
- Entidad: {datos_extraidos.get('entidad', 'NO VERIFICADA')}
- Presupuesto: {datos_extraidos.get('presupuesto', 'NO VERIFICADO')}
- Fecha de presentación: {datos_extraidos.get('plazo_presentacion', 'NO VERIFICADA')}
- Fecha de auditoría: {fecha_auditoria}

IMPORTANTE:
Los datos anteriores son referencias del sistema.
Contrástalos con los documentos y señala cualquier discrepancia.
No los utilices como prueba documental independiente.
</CONTEXTO_DE_REFERENCIA>
"""

    prompt_usuario = f"""
{contexto_datos}

<DOCUMENTOS_LICITACION>
{texto_filtrado}
</DOCUMENTOS_LICITACION>

Realiza la auditoría del proceso {numero_proceso_final}.

Instrucciones adicionales:
- Examina exclusivamente la información suministrada.
- No inventes adjudicatarios, ofertas, precios ni compromisos.
- Sustenta los hallazgos con referencias documentales.
- Identifica expresamente la información faltante.
- Advierte si el texto fue filtrado o si existen limitaciones
  de extracción documental.
- La fecha del informe debe ser {fecha_auditoria}.
- Si no existe evidencia suficiente, emite
  PENDIENTE DE INFORMACIÓN.

Genera el informe completo respetando la estructura establecida.
"""

    return consultar_ollama(
        prompt=prompt_usuario,
        model=model,
        system_prompt=PROMPT_SISTEMA_GESSTIONANDO,
        temperature=0.0,
    )


def homologar_item_con_ia(
    descripcion_insumo: str,
    catalogo_historico,
    model: str = DEFAULT_LLM_MODEL,
) -> dict:
    """Compara un insumo requerido contra el catálogo histórico utilizando Ollama."""
    if isinstance(catalogo_historico, pd.DataFrame):
        catalogo_list = (
            []
            if catalogo_historico.empty
            else catalogo_historico.to_dict(orient="records")
        )
    elif isinstance(catalogo_historico, list):
        catalogo_list = catalogo_historico
    else:
        catalogo_list = []

    if not catalogo_list or not descripcion_insumo.strip():
        return {
            "coincidencia_encontrada": False,
            "id_historico": None,
            "item_sugerido": None,
            "unidad_medida": "UNIDAD",
            "costo_sugerido": 0.0,
            "confianza": 0,
            "justificacion": "Catálogo histórico vacío o descripción inválida.",
        }

    catalogo_resumido = [
        {
            "id": i.get("id") or i.get("ID") or i.get("item_id"),
            "descripcion": i.get("descripcion") or i.get("Descripción"),
            "unidad_medida": i.get("unidad_medida")
            or i.get("Unidad")
            or "UNIDAD",
            "costo_unitario": float(
                i.get("costo_unitario")
                or i.get("Valor Unitario")
                or i.get("precio_unitario")
                or i.get("Costo Unit. (COP)")
                or 0.0
            ),
        }
        for i in catalogo_list[:150]
    ]

    system_prompt = (
        "Eres un experto analista de compras y licitaciones públicas en Colombia. "
        "Tu objetivo es homologar la descripción de un insumo requerido contra una lista "
        "de ítems históricos cotizados previamente. "
        "DEBES RESPONDER EXCLUSIVAMENTE EN FORMATO JSON VÁLIDO sin bloques markdown ```json."
    )

    prompt = f"""
Requerimiento a homologar: "{descripcion_insumo}"

Catálogo de Ítems Históricos disponibles:
{json.dumps(catalogo_resumido, ensure_ascii=False, indent=2)}

Analiza la similitud técnica y funcional. Devuelve únicamente el siguiente objeto JSON:
{{
    "coincidencia_encontrada": true/false,
    "id_historico": <int o null>,
    "item_sugerido": "<nombre exacto del ítem del catálogo o null>",
    "unidad_medida": "<unidad de medida sugerida>",
    "costo_sugerido": <float con costo unitario sugerido>,
    "confianza": <entero entre 0 y 100 indicando el nivel de coincidencia>,
    "justificacion": "<breve explicación técnica del matching>"
}}
"""

    try:
        # Fijar temperatura en 0.0 para comparaciones consistentes y deterministas
        respuesta_raw = consultar_ollama(
            prompt=prompt,
            model=model,
            system_prompt=system_prompt,
            temperature=0.0,
        )
        try:
            return json_repair.loads(respuesta_raw)
        except Exception:
            clean_json = re.sub(r"```json|```", "", respuesta_raw).strip()
            match = re.search(r"\{.*\}", clean_json, re.DOTALL)
            if match:
                return json.loads(match.group(0))
            raise ValueError("No se extrajo un JSON válido")
    except Exception as e:
        return {
            "coincidencia_encontrada": False,
            "id_historico": None,
            "item_sugerido": None,
            "unidad_medida": "UNIDAD",
            "costo_sugerido": 0.0,
            "confianza": 0,
            "justificacion": f"Error al procesar/parsear respuesta IA: {str(e)}",
        }


def procesar_homologacion_masiva(
    df_requeridos: pd.DataFrame,
    catalogo_historico,
    model: str = DEFAULT_LLM_MODEL,
) -> pd.DataFrame:
    """Recorre un DataFrame de insumos solicitados e integra las sugerencias del homologador."""
    if df_requeridos.empty:
        return df_requeridos.copy()

    df_resultado = df_requeridos.copy()
    items_sugeridos, costos_sugeridos = [], []
    unidades_sugeridas, confianzas, justificaciones = [], [], []

    for _, row in df_resultado.iterrows():
        desc = str(row.get("descripcion", row.get("Descripción", "")))
        res = homologar_item_con_ia(desc, catalogo_historico, model=model)

        items_sugeridos.append(res.get("item_sugerido"))
        costos_sugeridos.append(float(res.get("costo_sugerido", 0.0)))
        unidades_sugeridas.append(res.get("unidad_medida", "UNIDAD"))
        confianzas.append(int(res.get("confianza", 0)))
        justificaciones.append(res.get("justificacion", ""))

    df_resultado["Ítem Sugerido IA"] = items_sugeridos
    df_resultado["Unidad Sugerida"] = unidades_sugeridas
    df_resultado["Costo Sugerido (COP)"] = costos_sugeridos
    df_resultado["Confianza (%)"] = confianzas
    df_resultado["Justificación Match"] = justificaciones

    return df_resultado

def extraer_texto_de_archivo(file_bytes: bytes, filename: str) -> str:
    """Extrae texto de archivos PDF, Word (.docx), Excel (.xlsx/.xls) y TXT/CSV

    con soporte layout y decodificación segura.
    """
    ext = Path(filename).suffix.lower()
    texto_extraido = f"--- INICIO DOCUMENTO: {filename} ---\n"

    try:
        if ext == ".pdf":
            # 1. Preferir pdfplumber para mantener la disposición visual de tablas
            if pdfplumber is not None:
                with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                    for i, page in enumerate(pdf.pages):
                        txt = (
                            page.extract_text(
                                layout=True, use_text_flow=True
                            )
                            or ""
                        )
                        if txt.strip():
                            texto_extraido += (
                                f"\n[Página {i+1}]\n{txt.strip()}\n"
                            )
            # 2. Respaldo en pypdf si pdfplumber no está presente
            elif pypdf is not None:
                reader = pypdf.PdfReader(io.BytesIO(file_bytes))
                for i, page in enumerate(reader.pages):
                    txt = page.extract_text() or ""
                    if txt.strip():
                        texto_extraido += (
                            f"\n[Página {i+1}]\n{txt.strip()}\n"
                        )
            else:
                texto_extraido += (
                    "[Error: Se requiere pdfplumber o pypdf para leer PDF]\n"
                )

        elif ext == ".docx":
            if docx is None:
                return (
                    texto_extraido
                    + "[Error: Instalar python-docx para leer DOCX]\n"
                )
            doc = docx.Document(io.BytesIO(file_bytes))
            for p in doc.paragraphs:
                if p.text.strip():
                    texto_extraido += p.text.strip() + "\n"
            for table in doc.tables:
                for row in table.rows:
                    celdas = [
                        c.text.strip() for c in row.cells if c.text.strip()
                    ]
                    if celdas:
                        texto_extraido += " | ".join(celdas) + "\n"

        elif ext in [".xlsx", ".xls"]:
            excel_file = pd.ExcelFile(io.BytesIO(file_bytes))
            for sheet in excel_file.sheet_names:
                df = pd.read_excel(excel_file, sheet_name=sheet)
                if not df.empty:
                    texto_extraido += f"\n[Hoja: {sheet}]\n"
                    texto_extraido += df.to_string(index=False) + "\n"

        elif ext in [".txt", ".csv"]:
            try:
                texto_extraido += file_bytes.decode("utf-8")
            except UnicodeDecodeError:
                texto_extraido += file_bytes.decode("latin-1", errors="ignore")

        else:
            texto_extraido += f"[Formato {ext} no soportado para lectura directa]"

    except Exception as e:
        texto_extraido += f"[Error al extraer contenido de {filename}: {str(e)}]"

    texto_extraido += f"\n--- FIN DOCUMENTO: {filename} ---\n\n"
    return texto_extraido

def ejecutar_auditoria_proceso(
    numero_proceso: str,
    ruta_expediente: str,
    model: str = DEFAULT_LLM_MODEL,
) -> dict:
    """
    Coordina las etapas de auditoría contractual.
    No interpreta directamente los documentos.
    No calcula requisitos por sí mismo.
    """

    # 1. Procesar expediente documental
    # 2. Generar inventario de documentos
    # 3. Interpretar pliego y condiciones
    # 4. Construir matriz de evidencias
    # 5. Evaluar requisitos disponibles
    # 6. Consolidar hallazgos y limitaciones
    # 7. Generar dictamen
    # 8. Retornar resultado estructurado

    return resultado