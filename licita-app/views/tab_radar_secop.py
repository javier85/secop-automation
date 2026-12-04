import json
import streamlit as st
import pandas as pd

from datetime import datetime
from services.matching_service import (
    crear_contexto_matching,
    evaluar_proceso,
)
from services.secop_api import (
    consultar_oportunidades,
    consultar_opciones_filtro,
)
from database.secop_db import (
    existe_licitacion_secop,
    guardar_licitacion_secop,
)
from services.filesystem_service import crear_carpeta_licitacion

@st.cache_data(ttl=900)
def obtener_opciones_radar(campo, departamento=None):
    """Consulta y almacena temporalmente las opciones de los filtros."""
    resultado = consultar_opciones_filtro(
        campo,
        departamento=departamento,
    )
    if resultado["exito"]:
        return resultado["opciones"]
    return []

def _escanear_oportunidades_identificadas(filtros):
    """
    Recorre las oportunidades SECOP por lotes de 50
    y conserva únicamente las que coinciden con los perfiles.
    """
    contexto = crear_contexto_matching()
    identificadas = []
    offset = 0
    total_escaneado = 0
    total_general = None

    while True:
        resultado = consultar_oportunidades(
            limite=50,
            offset=offset,
            orden="fecha_limite",
            direccion="ASC",
            filtros=filtros,
            incluir_total=(offset == 0),
        )

        if not resultado.get("exito"):
            return {
                "exito": False,
                "error": resultado.get("error") or "Error consultando SECOP II.",
                "resultados": [],
                "total_escaneado": total_escaneado,
            }

        if offset == 0:
            total_general = resultado.get("total_general")

        registros = resultado.get("registros", [])

        if not registros:
            break

        for registro in registros:
            datos = registro.get("datos_originales") or {}
            proceso = dict(datos)
            proceso.update(registro)

            matching = evaluar_proceso(
                proceso,
                contexto=contexto,
            )

            if matching.get("coincide"):
                identificadas.append({
                    "registro": registro,
                    "matching": matching,
                })

        total_escaneado += len(registros)
        offset += len(registros)

        if not resultado.get("hay_mas"):
            break
        
    identificadas.sort(
        key=lambda item: (
            -max(
                (
                    perfil.get("puntuacion", 0)
                    for perfil in item["matching"].get(
                        "perfiles_coincidentes", []
                    )
                ),
                default=0,
            ),
            (
                item["registro"].get("fecha_limite")
                or "9999-12-31"
            ),
        )
    )

    return {
        "exito": True,
        "error": None,
        "resultados": identificadas,
        "total_escaneado": total_escaneado,
        "total_general": total_general,
    }

def _ordenar_identificadas(resultados, campo, direccion):
    """Ordena las oportunidades identificadas por el campo seleccionado."""

    def clave(item):
        registro = item.get("registro", {})
        matching = item.get("matching", {})

        if campo == "relevancia":
            return max(
                (
                    perfil.get("puntuacion", 0)
                    for perfil in matching.get(
                        "perfiles_coincidentes", []
                    )
                ),
                default=0,
            )

        if campo == "presupuesto":
            try:
                return float(registro.get("presupuesto") or 0)
            except (ValueError, TypeError):
                return 0

        if campo == "fecha_limite":
            return registro.get("fecha_limite") or "9999-12-31"

        if campo == "fecha_publicacion":
            return registro.get("fecha_publicacion") or ""

        campos = {
            "entidad": "entidad",
            "departamento": "departamento",
            "municipio": "ciudad",
            "modalidad": "modalidad",
            "fase": "fase",
        }

        return str(
            registro.get(campos.get(campo, ""), "") or ""
        ).strip().lower()

    return sorted(
        resultados,
        key=clave,
        reverse=(direccion == "DESC"),
    )

def _cambiar_departamento_radar():
    """Limpia el municipio cuando cambia el departamento."""
    st.session_state["radar_filtro_municipio"] = ""


def obtener_url_secop(registro):
    """Obtiene la URL oficial del registro original o normalizado."""
    datos_originales = registro.get("datos_originales") or {}
    url = datos_originales.get("urlproceso") or registro.get("url")
    if isinstance(url, dict):
        url = url.get("url")
    return url if isinstance(url, str) and url.startswith("https://") else None


def etiqueta_campo_secop(campo):
    """Traduce nombres técnicos de SECOP a etiquetas legibles."""
    etiquetas = {
        "entidad": "Entidad",
        "nit_entidad": "NIT de la entidad",
        "departamento_entidad": "Departamento",
        "ciudad_entidad": "Ciudad",
        "ordenentidad": "Orden de la entidad",
        "entidad_centralizada": "Entidad centralizada",
        "id_del_portafolio": "ID del portafolio",
        "referencia_del_proceso": "Referencia del proceso",
        "descripci_n_del_procedimiento": "Descripción del procedimiento",
        "nombre_del_procedimiento": "Nombre del procedimiento",
        "precio_base": "Presupuesto oficial",
        "modalidad_de_contratacion": "Modalidad de contratación",
        "justificaci_n_modalidad_de": "Justificación de la modalidad",
        "tipo_de_contrato": "Tipo de contrato",
        "subtipo_de_contrato": "Subtipo de contrato",
        "duracion": "Duración",
        "unidad_de_duracion": "Unidad de duración",
        "fecha_de_publicacion_del": "Fecha de publicación",
        "fecha_de_publicacion_fase_3": "Fecha de publicación de fase 3",
        "fecha_de_ultima_publicaci": "Última publicación",
        "fecha_de_recepcion_de": "Fecha límite de presentación",
        "fase": "Fase del proceso",
        "estado_del_procedimiento": "Estado del procedimiento",
        "estado_resumen": "Estado resumido",
        "estado_de_apertura_del_proceso": "Estado de apertura",
        "adjudicado": "Adjudicado",
        "id_estado_del_procedimiento": "ID del estado",
        "id_adjudicacion": "ID de adjudicación",
        "nombre_del_proveedor": "Proveedor adjudicado",
        "nit_del_proveedor_adjudicado": "NIT del proveedor adjudicado",
        "departamento_proveedor": "Departamento del proveedor",
        "ciudad_proveedor": "Ciudad del proveedor",
        "valor_total_adjudicacion": "Valor total de adjudicación",
        "nombre_del_adjudicador": "Nombre del adjudicador",
        "codigo_proveedor": "Código del proveedor",
        "codigo_principal_de_categoria": "Código principal de categoría",
        "categorias_adicionales": "Categorías adicionales",
        "proveedores_con_invitacion": "Proveedores con invitación",
        "proveedores_invitados": "Proveedores invitados",
        "proveedores_que_manifestaron": "Proveedores que manifestaron interés",
        "proveedores_unicos_con": "Proveedores únicos",
        "respuestas_externas": "Respuestas externas",
        "respuestas_al_procedimiento": "Respuestas al procedimiento",
        "conteo_de_respuestas_a_ofertas": "Respuestas a ofertas",
        "numero_de_lotes": "Número de lotes",
        "visualizaciones_del": "Visualizaciones",
        "id_contrato": "ID del contrato",
        "codigo_entidad": "Código de la entidad",
        "ppi": "PPI",
        "nombre_de_la_unidad_de": "Nombre de la unidad",
        "ciudad_de_la_unidad_de": "Ciudad de la unidad",
    }
    if campo in etiquetas:
        return etiquetas[campo]
    return campo.replace("_", " ").capitalize()


def valor_visible_secop(campo, valor):
    """Prepara valores para visualización sin alterar los datos originales."""
    if valor is None or valor == "":
        return "No informado"

    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False, indent=2)

    if campo.startswith("fecha_") and isinstance(valor, str):
        try:
            fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
            return fecha.strftime("%d/%m/%Y %H:%M")
        except (ValueError, TypeError):
            pass

    return str(valor)


def _inyectar_estilos_radar():
    """Aplica estilos sobrios coherentes con el tema oscuro de la app."""
    st.markdown(
        """
        <style>
        .radar-header-card {
            background: linear-gradient(135deg, rgba(30, 41, 59, 0.55), rgba(15, 23, 42, 0.75));
            border: 1px solid rgba(148, 163, 184, 0.18);
            border-radius: 10px;
            padding: 14px 18px;
            margin-bottom: 12px;
        }
        .radar-title {
            font-size: 1.35rem;
            font-weight: 700;
            color: #f8fafc;
            margin: 0 0 4px 0;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .radar-subtitle {
            font-size: 0.86rem;
            color: #94a3b8;
            margin: 0;
        }
        .radar-badge-source {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 0.78rem;
            font-weight: 600;
            color: #38bdf8;
            background: rgba(56, 189, 248, 0.10);
            border: 1px solid rgba(56, 189, 248, 0.28);
            padding: 4px 10px;
            border-radius: 999px;
        }
        .radar-pill-id {
            display: inline-block;
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            font-size: 0.82rem;
            font-weight: 600;
            color: #e2e8f0;
            background: #262c3a;
            border: 1px solid rgba(148, 163, 184, 0.25);
            padding: 2px 8px;
            border-radius: 6px;
        }
        .radar-modal-surface {
            background: rgba(20, 24, 33, 0.9);
            border: 1px solid rgba(148, 163, 184, 0.18);
            border-radius: 10px;
            padding: 10px 12px;
            margin-bottom: 10px;
        }
        .radar-field-label {
            display: inline-block;
            font-size: 0.68rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            padding: 1px 6px;
            border-radius: 4px;
            margin-bottom: 3px;
        }
        .radar-field-label-key {
            color: #fbbf24;
            background: rgba(251, 191, 36, 0.12);
            border: 1px solid rgba(251, 191, 36, 0.22);
        }
        .radar-field-label-normal {
            color: #7dd3fc;
            background: rgba(56, 189, 248, 0.09);
            border: 1px solid rgba(56, 189, 248, 0.16);
        }
        .radar-field-value {
            font-size: 0.85rem;
            color: #f1f5f9;
            line-height: 1.35;
            overflow-wrap: anywhere;
            max-width: 540px;
        }
        .radar-section-title {
            font-size: 0.80rem;
            font-weight: 700;
            color: #cbd5e1;
            margin: 8px 0 4px 2px;
            letter-spacing: 0.01em;
        }
        .radar-match-box {
            background: rgba(15, 23, 42, 0.55);
            border: 1px solid rgba(148, 163, 184, 0.16);
            border-radius: 8px;
            padding: 8px 10px;
            margin: 6px 0 10px 0;
        }
        .radar-match-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 6px;
            margin-bottom: 6px;
        }
        .radar-match-badge {
            font-size: 0.72rem;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 999px;
            border: 1px solid transparent;
        }
        .radar-match-alta {
            color: #4ade80;
            background: rgba(34, 197, 94, 0.14);
            border-color: rgba(34, 197, 94, 0.35);
        }
        .radar-match-media {
            color: #38bdf8;
            background: rgba(56, 189, 248, 0.14);
            border-color: rgba(56, 189, 248, 0.35);
        }
        .radar-match-baja {
            color: #cbd5e1;
            background: rgba(148, 163, 184, 0.14);
            border-color: rgba(148, 163, 184, 0.30);
        }
        .radar-match-revision {
            color: #fbbf24;
            background: rgba(251, 191, 36, 0.14);
            border-color: rgba(251, 191, 36, 0.35);
        }
        .radar-chip {
            display: inline-block;
            font-size: 0.74rem;
            color: #e2e8f0;
            background: rgba(30, 41, 59, 0.9);
            border: 1px solid rgba(148, 163, 184, 0.22);
            border-radius: 5px;
            padding: 1px 7px;
            margin: 2px 4px 2px 0;
        }
        .radar-chip-unspsc {
            font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
            color: #7dd3fc;
            background: rgba(14, 116, 144, 0.22);
            border-color: rgba(56, 189, 248, 0.30);
        }
        .radar-match-compact {
            background: rgba(15, 23, 42, 0.65);
            border: 1px solid rgba(148, 163, 184, 0.14);
            border-radius: 7px;
            padding: 5px 9px;
            margin-bottom: 6px;
            font-size: 0.78rem;
        }
        .radar-match-line {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 5px;
            margin-top: 3px;
        }
        .radar-card-meta {
            display: flex;
            flex-wrap: wrap;
            gap: 14px;
            font-size: 0.77rem;
            color: #cbd5e1;
            margin-bottom: 4px;
        }
        .radar-card-meta span strong {
            color: #94a3b8;
            font-weight: 600;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

@st.dialog("Detalle de oportunidad SECOP II", width="large")
def mostrar_modal_oportunidad_radar(registro):
    """Modal de detalle con estética limpia y lectura compacta."""
    datos = registro.get("datos_originales") or {}

    numero = (
        datos.get("id_del_proceso")
        or registro.get("numero_proceso")
        or "Proceso sin identificador"
    )
    referencia = (
        datos.get("referencia_del_proceso")
        or registro.get("referencia")
        or "Sin referencia"
    )

    st.markdown(
        f"<div style='margin-bottom:8px;'>"
        f"<span class='radar-pill-id'>{numero}</span> "
        f"<span style='font-size:0.84rem;color:#94a3b8;margin-left:6px;'>· {referencia}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )

    objeto = (
        datos.get("descripci_n_del_procedimiento")
        or datos.get("nombre_del_procedimiento")
    )
    presupuesto = datos.get("precio_base")
    try:
        presupuesto_txt = f"$ {float(presupuesto):,.0f}".replace(",", ".")
    except (ValueError, TypeError):
        presupuesto_txt = valor_visible_secop("precio_base", presupuesto)

    ubicacion = (
        " · ".join(
            str(v)
            for v in [datos.get("ciudad_entidad"), datos.get("departamento_entidad")]
            if v
        )
        or "No informada"
    )
    fecha_limite_txt = valor_visible_secop(
        "fecha_de_recepcion_de",
        datos.get("fecha_de_recepcion_de") or registro.get("fecha_limite"),
    )
    estado_txt = valor_visible_secop(
        "estado_del_procedimiento",
        datos.get("estado_del_procedimiento") or datos.get("estado_resumen"),
    )

    def _item(titulo, valor, clave=False):
        val = "No definido" if valor in (None, "") else str(valor).strip()
        badge_cls = "radar-field-label-key" if clave else "radar-field-label-normal"
        peso_v = "600" if clave else "400"
        return (
            f"<div style='padding:5px 6px;border-bottom:1px solid rgba(148,163,184,0.12);'>"
            f"<span class='radar-field-label {badge_cls}'>{titulo}</span>"
            f"<div class='radar-field-value' style='font-weight:{peso_v};'>{val}</div>"
            f"</div>"
        )

    st.markdown(
        "<div class='radar-modal-surface' style='display:grid;grid-template-columns:1fr 1fr;gap:4px 14px;'>"
        + _item("Entidad contratante", valor_visible_secop("entidad", datos.get("entidad")), clave=True)
        + _item("Ubicación", ubicacion, clave=True)
        + _item("Presupuesto oficial", presupuesto_txt, clave=True)
        + _item("Fecha límite ofertas", fecha_limite_txt, clave=True)
        + _item("Estado del proceso", estado_txt, clave=True)
        + _item("Modalidad", valor_visible_secop("modalidad_de_contratacion", datos.get("modalidad_de_contratacion")))
        + _item("Tipo de contrato", valor_visible_secop("tipo_de_contrato", datos.get("tipo_de_contrato")))
        + _item("Fase", valor_visible_secop("fase", datos.get("fase")))
        + (
            _item(
                "Objeto contractual",
                valor_visible_secop("descripci_n_del_procedimiento", objeto),
                clave=True,
            )
            if objeto
            else ""
        )
        + (
            _item(
                "Referencia",
                referencia,
            )
            if objeto
            else ""
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    secciones = {
        "Identificación y entidad": [
            "nit_entidad", "codigo_entidad", "ordenentidad", "entidad_centralizada",
            "ppi", "id_del_portafolio", "nombre_de_la_unidad_de", "ciudad_de_la_unidad_de",
        ],
        "Condiciones contractuales": [
            "justificaci_n_modalidad_de", "subtipo_de_contrato", "duracion",
            "unidad_de_duracion", "codigo_principal_de_categoria", "categorias_adicionales",
        ],
        "Fechas y estado del proceso": [
            "fecha_de_publicacion_del", "fecha_de_publicacion_fase_3", "fecha_de_ultima_publicaci",
            "fecha_de_recepcion_de", "fase", "estado_del_procedimiento", "estado_resumen",
            "estado_de_apertura_del_proceso", "id_estado_del_procedimiento",
        ],
        "Participación y competencia": [
            "proveedores_con_invitacion", "proveedores_invitados", "proveedores_que_manifestaron",
            "proveedores_unicos_con", "respuestas_externas", "respuestas_al_procedimiento",
            "conteo_de_respuestas_a_ofertas", "numero_de_lotes", "visualizaciones_del",
        ],
        "Adjudicación y proveedor": [
            "adjudicado", "id_adjudicacion", "id_contrato", "nombre_del_proveedor",
            "nit_del_proveedor_adjudicado", "codigo_proveedor", "departamento_proveedor",
            "ciudad_proveedor", "nombre_del_adjudicador", "valor_total_adjudicacion",
        ],
    }

    campos_destacados = {
        "id_del_proceso", "referencia_del_proceso", "urlproceso", "entidad",
        "departamento_entidad", "ciudad_entidad", "precio_base", "fecha_de_recepcion_de",
        "descripci_n_del_procedimiento", "nombre_del_procedimiento",
        "modalidad_de_contratacion", "tipo_de_contrato", "fase",
        "estado_del_procedimiento", "estado_resumen",
    }
    campos_mostrados = set(campos_destacados)

    for titulo, campos_seccion in secciones.items():
        disponibles = [c for c in campos_seccion if c in datos and c not in campos_mostrados]
        if not disponibles:
            continue

        celdas = "".join(
            _item(etiqueta_campo_secop(c), valor_visible_secop(c, datos[c]))
            for c in disponibles
        )
        for c in disponibles:
            campos_mostrados.add(c)

        st.markdown(
            f"<div class='radar-section-title'>{titulo}</div>"
            f"<div class='radar-modal-surface' style='display:grid;grid-template-columns:1fr 1fr;gap:2px 12px;padding:6px 10px;'>"
            f"{celdas}</div>",
            unsafe_allow_html=True,
        )

    adicionales = [(c, v) for c, v in datos.items() if c not in campos_mostrados]
    if adicionales:
        celdas_extra = "".join(
            _item(etiqueta_campo_secop(c), valor_visible_secop(c, v))
            for c, v in adicionales
        )
        st.markdown(
            "<div class='radar-section-title'>Otros datos SECOP II</div>"
            "<div class='radar-modal-surface' style='display:grid;grid-template-columns:1fr 1fr;gap:2px 12px;padding:6px 10px;'>"
            f"{celdas_extra}</div>",
            unsafe_allow_html=True,
        )

    url = obtener_url_secop(registro)
    if url:
        st.link_button("🌐 Abrir proceso oficial en SECOP II", url, use_container_width=True)
    else:
        st.warning("Este registro no contiene un enlace oficial disponible.")

def _reiniciar_pagina_radar():
    st.session_state["radar_pagina_actual"] = 0

def _reiniciar_pagina_identificadas():
    st.session_state["radar_identificadas_pagina"] = 0

def _limpiar_filtros_radar():
    """Restablece los filtros y la consulta del Radar."""
    claves = [
        "radar_filtro_departamento",
        "radar_filtro_municipio",
        "radar_filtro_modalidad",
        "radar_filtro_tipo_contrato",
        "radar_filtro_fase",
        "radar_filtro_presupuesto_minimo",
        "radar_filtro_presupuesto_maximo",
        "radar_filtro_fecha_publicacion_desde",
    ]

    for clave in claves:
        st.session_state[clave] = (
            None if "presupuesto" in clave or "fecha_" in clave else ""
        )

    st.session_state["radar_filtros_aplicados"] = {}
    st.session_state["radar_total_resultados"] = None
    st.session_state["radar_oportunidades_identificadas"] = []
    st.session_state["radar_identificadas_version"] = None
    st.session_state["radar_identificadas_filtros"] = None
    st.session_state["radar_escaneo_identificadas_completo"] = False

    if st.session_state["radar_consulta_activa"]:
        st.session_state["radar_paginas"] = {}
        st.session_state["radar_pagina_actual"] = 0
        st.session_state["radar_version"] += 1


def render_tab_radar_secop():
    _inyectar_estilos_radar()

    st.markdown(
        """
        <div class="radar-header-card">
            <div class="radar-title">🔎 Radar Nacional SECOP</div>
            <p class="radar-subtitle">
                Exploración de oportunidades de contratación pública en SECOP II · Datos Abiertos Colombia.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---------------------------------------------------------
    # 1. Estado temporal de la sesión
    # ---------------------------------------------------------
    estado_inicial = {
        "radar_paginas": {},
        "radar_total_resultados": None,
        "radar_pagina_actual": 0,
        "radar_consulta_activa": False,
        "radar_version": 0,
        "radar_oportunidades_identificadas": [],
        "radar_identificadas_version": None,
        "radar_identificadas_filtros": None,
        "radar_escaneo_identificadas_completo": False,
        "radar_identificadas_pagina": 0,
        "radar_identificadas_tamano_pagina": 10,
        "radar_tamano_pagina": 10,
        "radar_orden": "fecha_limite",
        "radar_direccion": "ASC",
        "radar_identificadas_orden": "relevancia",
        "radar_identificadas_direccion": "DESC",
        "radar_filtros_aplicados": {},
        "radar_filtro_departamento": "",
        "radar_filtro_municipio": "",
        "radar_filtro_modalidad": "",
        "radar_filtro_tipo_contrato": "",
        "radar_filtro_fase": "",
        "radar_filtro_presupuesto_minimo": None,
        "radar_filtro_presupuesto_maximo": None,
        "radar_filtro_fecha_publicacion_desde": None,
    }

    for clave, valor in estado_inicial.items():
        if clave not in st.session_state:
            st.session_state[clave] = valor

    # ---------------------------------------------------------
    # 2. Barra superior compacta: consulta + resumen de filtros
    # ---------------------------------------------------------
    col_consultar, col_resumen = st.columns([1.3, 3.7], vertical_alignment="center")

    with col_consultar:
        consultar = st.button(
            "🔄 Consultar SECOP II",
            type="primary",
            use_container_width=True,
            key="btn_consultar_radar",
        )

    with col_resumen:
        filtros_activos = st.session_state.get("radar_filtros_aplicados", {})
        if filtros_activos:
            etiquetas = [
                f"<span class='radar-pill-id'>{k.replace('_', ' ').capitalize()}: {v}</span>"
                for k, v in filtros_activos.items()
            ]
            st.markdown(
                "<div style='display:flex;flex-wrap:wrap;gap:6px;align-items:center;'>"
                "<span style='font-size:0.8rem;color:#94a3b8;'>Filtros activos:</span> "
                + "".join(etiquetas)
                + "</div>",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                "<span class='radar-badge-source'>● SECOP II · Colombia Compra Eficiente</span>",
                unsafe_allow_html=True,
            )

    if consultar:
        st.session_state["radar_paginas"] = {}
        st.session_state["radar_total_resultados"] = None
        st.session_state["radar_pagina_actual"] = 0
        st.session_state["radar_consulta_activa"] = True
        st.session_state["radar_version"] += 1

        st.session_state["radar_oportunidades_identificadas"] = []
        st.session_state["radar_identificadas_version"] = None
        st.session_state["radar_identificadas_filtros"] = None
        st.session_state["radar_escaneo_identificadas_completo"] = False

    # ---------------------------------------------------------
    # 3. Filtros plegables (cuadrícula compacta en 4 columnas)
    # ---------------------------------------------------------
    departamentos = ["", *obtener_opciones_radar("departamento")]
    departamento = st.session_state["radar_filtro_departamento"]
    municipios = (
        ["", *obtener_opciones_radar("municipio", departamento)]
        if departamento
        else [""]
    )
    modalidades = ["", *obtener_opciones_radar("modalidad")]
    tipos_contrato = ["", *obtener_opciones_radar("tipo_contrato")]
    fases = ["", *obtener_opciones_radar("fase")]

    with st.expander("🎛️ Filtros de búsqueda", expanded=False):
        f1_c1, f1_c2, f1_c3, f1_c4 = st.columns(4)
        with f1_c1:
            st.selectbox(
                "Departamento",
                options=departamentos,
                format_func=lambda x: x or "Todos",
                key="radar_filtro_departamento",
                on_change=_cambiar_departamento_radar,
            )
        with f1_c2:
            st.selectbox(
                "Municipio",
                options=municipios,
                format_func=lambda x: x or "Todos",
                key="radar_filtro_municipio",
                disabled=not departamento,
            )
        with f1_c3:
            st.selectbox(
                "Modalidad",
                options=modalidades,
                format_func=lambda x: x or "Todas",
                key="radar_filtro_modalidad",
            )
        with f1_c4:
            st.selectbox(
                "Tipo de contrato",
                options=tipos_contrato,
                format_func=lambda x: x or "Todos",
                key="radar_filtro_tipo_contrato",
            )

        f2_c1, f2_c2, f2_c3, f2_c4 = st.columns(4)
        with f2_c1:
            st.selectbox(
                "Fase del proceso",
                options=fases,
                format_func=lambda x: x or "Todas",
                key="radar_filtro_fase",
            )
        with f2_c2:
            st.number_input(
                "Presupuesto mín.",
                min_value=0.0,
                value=None,
                step=1000000.0,
                format="%.0f",
                key="radar_filtro_presupuesto_minimo",
            )
        with f2_c3:
            st.number_input(
                "Presupuesto máx.",
                min_value=0.0,
                value=None,
                step=1000000.0,
                format="%.0f",
                key="radar_filtro_presupuesto_maximo",
            )
        with f2_c4:
            st.date_input(
                "Publicado desde",
                value=None,
                format="DD/MM/YYYY",
                key="radar_filtro_fecha_publicacion_desde",
            )

        _, _, col_ap, col_li = st.columns([2.2, 1.8, 1, 1], vertical_alignment="center")
        with col_ap:
            aplicar = st.button(
                "Aplicar",
                type="primary",
                use_container_width=True,
                key="btn_aplicar_filtros_radar",
            )
        with col_li:
            st.button(
                "Limpiar",
                use_container_width=True,
                on_click=_limpiar_filtros_radar,
                key="btn_limpiar_filtros_radar",
            )

    if aplicar:
        presupuesto_minimo = st.session_state["radar_filtro_presupuesto_minimo"]
        presupuesto_maximo = st.session_state["radar_filtro_presupuesto_maximo"]
        fecha_publicacion_desde = st.session_state["radar_filtro_fecha_publicacion_desde"]

        if (
            presupuesto_minimo is not None
            and presupuesto_maximo is not None
            and presupuesto_minimo > presupuesto_maximo
        ):
            st.error("El presupuesto mínimo no puede superar el máximo.")
        else:
            filtros = {
                "departamento": st.session_state["radar_filtro_departamento"],
                "municipio": st.session_state["radar_filtro_municipio"],
                "modalidad": st.session_state["radar_filtro_modalidad"],
                "tipo_contrato": st.session_state["radar_filtro_tipo_contrato"],
                "fase": st.session_state["radar_filtro_fase"],
                "presupuesto_minimo": presupuesto_minimo,
                "presupuesto_maximo": presupuesto_maximo,
                "fecha_publicacion_desde": fecha_publicacion_desde,
            }

            st.session_state["radar_filtros_aplicados"] = {
                clave: valor
                for clave, valor in filtros.items()
                if valor not in (None, "")
            }
            st.session_state["radar_total_resultados"] = None
            st.session_state["radar_paginas"] = {}
            st.session_state["radar_pagina_actual"] = 0
            st.session_state["radar_consulta_activa"] = True
            st.session_state["radar_version"] += 1
            st.session_state["radar_oportunidades_identificadas"] = []
            st.session_state["radar_identificadas_version"] = None
            st.session_state["radar_identificadas_filtros"] = None
            st.session_state["radar_escaneo_identificadas_completo"] = False
        
    st.divider()

    vista_radar = st.radio(
        "Vista de oportunidades",
        options=["Todas las oportunidades", "Oportunidades identificadas"],
        horizontal=True,
        key="radar_vista",
    )
    
    if vista_radar == "Oportunidades identificadas":

        filtros_escaneo = st.session_state["radar_filtros_aplicados"]
        clave_filtros = tuple(sorted(filtros_escaneo.items()))
        version_actual = st.session_state["radar_version"]

        escaneo_vigente = (
            st.session_state["radar_escaneo_identificadas_completo"]
            and st.session_state["radar_identificadas_version"] == version_actual
            and st.session_state["radar_identificadas_filtros"] == clave_filtros
        )

        if st.button(
            "Analizar oportunidades",
            type="primary",
            key="btn_escanear_identificadas",
        ):
            with st.spinner(
                "Analizando oportunidades de SECOP II contra los perfiles empresariales..."
            ):
                escaneo = _escanear_oportunidades_identificadas(
                    filtros_escaneo
                )

            if escaneo.get("exito"):
                st.session_state["radar_oportunidades_identificadas"] = (
                    escaneo["resultados"]
                )
                st.session_state["radar_identificadas_version"] = version_actual
                st.session_state["radar_identificadas_filtros"] = clave_filtros
                st.session_state["radar_escaneo_identificadas_completo"] = True
                st.session_state["radar_identificadas_pagina"] = 0
                st.session_state["radar_identificadas_total_escaneado"] = (
                    escaneo["total_escaneado"]
                )
                st.session_state["radar_identificadas_total_general"] = (
                    escaneo.get("total_general")
                )
                escaneo_vigente = True
            else:
                st.error(
                    f"No fue posible completar el análisis: {escaneo.get('error')}"
                )

        if not escaneo_vigente:
            st.info(
                "Pulsa «Analizar oportunidades» para recorrer SECOP II "
                "y encontrar procesos relacionados con tus perfiles empresariales."
            )
            return

        st.caption(
            f"Procesos analizados: "
            f"{st.session_state.get('radar_identificadas_total_escaneado', 0):,}"
            .replace(",", ".")
        )
    
    # ---------------------------------------------------------
    # 4. Recuperar configuración y consultar página si no está en sesión
    # ---------------------------------------------------------
    filtros_aplicados = st.session_state["radar_filtros_aplicados"]

    if vista_radar == "Todas las oportunidades":
        tamano_pagina = st.session_state["radar_tamano_pagina"]
        pagina_actual = st.session_state["radar_pagina_actual"]
        orden = st.session_state["radar_orden"]
        direccion = st.session_state["radar_direccion"]
        offset = pagina_actual * tamano_pagina

        clave_pagina = (
            pagina_actual,
            tamano_pagina,
            orden,
            direccion,
            tuple(sorted(filtros_aplicados.items())),
        )

        paginas = st.session_state["radar_paginas"]

        if (
            clave_pagina not in paginas
            or st.session_state["radar_total_resultados"] is None
        ):
            incluir_total = (
                st.session_state["radar_total_resultados"] is None
            )

            with st.spinner("Consultando oportunidades en SECOP II..."):
                resultado = consultar_oportunidades(
                    limite=tamano_pagina,
                    offset=offset,
                    orden=orden,
                    direccion=direccion,
                    filtros=filtros_aplicados,
                    incluir_total=incluir_total,
                )

            if not resultado["exito"]:
                st.error(
                    f"No fue posible consultar SECOP II: {resultado['error']}"
                )
                return

            if resultado.get("total_general") is not None:
                st.session_state["radar_total_resultados"] = int(
                    resultado["total_general"]
                )

            paginas[clave_pagina] = resultado
            st.session_state["radar_paginas"] = paginas

            if st.session_state["radar_total_resultados"] is None:
                total_guardado = paginas[clave_pagina].get("total_general")
                if total_guardado is not None:
                    st.session_state["radar_total_resultados"] = int(
                        total_guardado
                    )

        resultado = paginas[clave_pagina]
        registros = resultado["registros"]
        hay_mas = resultado.get("hay_mas", False)

    else:
        resultado = None
        registros = []
        hay_mas = False

    pagina_identificadas = []

    if vista_radar == "Oportunidades identificadas":
        todas_identificadas = st.session_state[
            "radar_oportunidades_identificadas"
        ]
        
        todas_identificadas = _ordenar_identificadas(
            todas_identificadas,
            st.session_state["radar_identificadas_orden"],
            st.session_state["radar_identificadas_direccion"],
        )

        total_identificadas = len(todas_identificadas)

        tamano_pagina = st.session_state[
            "radar_identificadas_tamano_pagina"
        ]
        pagina_actual = st.session_state[
            "radar_identificadas_pagina"
        ]

        inicio_indice = pagina_actual * tamano_pagina
        fin_indice = inicio_indice + tamano_pagina

        pagina_identificadas = todas_identificadas[
            inicio_indice:fin_indice
        ]

        registros = [
            item["registro"]
            for item in pagina_identificadas
        ]

        hay_mas = fin_indice < total_identificadas
        total_general = total_identificadas

    else:
        tamano_pagina = st.session_state["radar_tamano_pagina"]
        pagina_actual = st.session_state["radar_pagina_actual"]
    
    # ---------------------------------------------------------
    # 5. Preparar oportunidades para presentación vertical
    # ---------------------------------------------------------
    if not registros:
        if vista_radar == "Oportunidades identificadas":
            total_escaneado = st.session_state.get(
                "radar_identificadas_total_escaneado", 0
            )

            st.markdown("#### Oportunidades identificadas")
            st.info(
                "No se encontraron coincidencias con los perfiles "
                f"empresariales en los {total_escaneado:,} procesos analizados."
                .replace(",", ".")
            )
        else:
            st.markdown("#### Oportunidades detectadas")
            st.info(
                "No se encontraron oportunidades en esta página. "
                "Prueba modificando los criterios de búsqueda."
            )

        return

    # ---------------------------------------------------------
    # 6. Listado vertical: fichas ejecutivas de oportunidades
    # ---------------------------------------------------------
    if vista_radar == "Todas las oportunidades":
        total_general = st.session_state.get("radar_total_resultados")

    col_titulo, col_total = st.columns(
        [4, 1],
        vertical_alignment="center",
    )

    with col_titulo:
        st.markdown(
            "#### Oportunidades identificadas"
            if vista_radar == "Oportunidades identificadas"
            else "#### Oportunidades detectadas"
        )

    with col_total:
        if total_general is not None:
            st.markdown(
                f"<div style='text-align:right;'>"
                f"<span class='radar-pill-id'>"
                f"{total_general:,} registros"
                f"</span></div>".replace(",", "."),
                unsafe_allow_html=True,
            )

    st.caption(
        "Selecciona una oportunidad para consultar sus condiciones "
        "y la información completa del proceso."
    )

    # ---------------------------------------------------------
    # 7. Tarjetas individuales y apertura del modal
    # ---------------------------------------------------------
    contexto_matching = (
        crear_contexto_matching()
        if vista_radar == "Todas las oportunidades"
        else None
    )

    for indice, registro in enumerate(registros):

        datos = registro.get("datos_originales") or {}

        if vista_radar == "Oportunidades identificadas":
            resultado_matching = pagina_identificadas[indice]["matching"]

        else:
            # Evaluación contra los perfiles empresariales configurados.
            proceso_para_matching = dict(datos)
            proceso_para_matching.update(registro)

            resultado_matching = evaluar_proceso(
                proceso_para_matching,
                contexto=contexto_matching,
            )

        numero = (
            registro.get("numero_proceso")
            or datos.get("id_del_proceso")
            or f"Proceso {indice + 1}"
        )

        entidad = (
            registro.get("entidad")
            or datos.get("entidad")
            or "Entidad no informada"
        )

        objeto = (
            registro.get("objeto")
            or datos.get("descripci_n_del_procedimiento")
            or datos.get("nombre_del_procedimiento")
            or "Objeto contractual no informado"
        )

        presupuesto = registro.get("presupuesto")
        try:
            presupuesto_txt = (
                f"$ {float(presupuesto):,.0f}".replace(",", ".")
            )
        except (ValueError, TypeError):
            presupuesto_txt = "No informado"

        fecha_limite = valor_visible_secop(
            "fecha_de_recepcion_de",
            registro.get("fecha_limite")
            or datos.get("fecha_de_recepcion_de"),
        )

        municipio = (
            registro.get("ciudad")
            or datos.get("ciudad_entidad")
            or ""
        )

        departamento = (
            registro.get("departamento")
            or datos.get("departamento_entidad")
            or ""
        )

        if municipio.strip().lower() in ("no definido", "no informada", "none", ""):
            municipio_visible = "Municipio no especificado"
        else:
            municipio_visible = municipio

        ubicacion = " · ".join(
            valor for valor in [municipio_visible, departamento] if valor
        ) or "Ubicación no informada"

        modalidad = (
            registro.get("modalidad")
            or datos.get("modalidad_de_contratacion")
            or "No informada"
        )

        fase = (
            registro.get("fase")
            or datos.get("fase")
            or "No informada"
        )

        # Ficha visual
        with st.container(border=True):
            col_identificacion, col_presupuesto = st.columns(
                [3.8, 1.4],
                vertical_alignment="center",
            )

            with col_identificacion:
                st.markdown(
                    f"<div style='display:flex;align-items:center;gap:8px;flex-wrap:wrap;'>"
                    f"<span class='radar-pill-id'>{numero}</span>"
                    f"<span style='font-size:0.84rem;font-weight:600;color:#cbd5e1;'>{entidad}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

            with col_presupuesto:
                st.markdown(
                    f"<div style='text-align:right;line-height:1.15;'>"
                    f"<div style='font-size:0.70rem;color:#94a3b8;'>Presupuesto oficial</div>"
                    f"<div style='font-size:0.95rem;font-weight:700;color:#f8fafc;'>{presupuesto_txt}</div>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

            st.markdown(
                f"<div style='font-size:0.90rem;color:#f1f5f9;line-height:1.35;margin:4px 0 6px 0;'>"
                f"{objeto}</div>",
                unsafe_allow_html=True,
            )

            motivos_revision = []

            if resultado_matching["coincide"]:
                clases_nivel = {
                    "alta": "radar-match-alta",
                    "media": "radar-match-media",
                    "baja": "radar-match-baja",
                    "revision_manual": "radar-match-revision",
                }
                partes_perfiles = []

                for perfil in resultado_matching["perfiles_coincidentes"]:
                    nivel_raw = perfil.get("nivel", "baja")
                    nivel = nivel_raw.replace("_", " ").title()
                    clase_badge = clases_nivel.get(nivel_raw, "radar-match-baja")
                    puntuacion_perfil = perfil.get("puntuacion", 0)

                    lineas_html = []
                    for linea in perfil.get("lineas_coincidentes", []):
                        chips = [
                            f"<span class='radar-chip'>{t}</span>"
                            for t in linea.get("coincidencias", [])
                        ] + [
                            f"<span class='radar-chip radar-chip-unspsc'>UNSPSC {ev['codigo_secop']}</span>"
                            for ev in linea.get("coincidencias_unspsc", [])
                        ]
                        lineas_html.append(
                            f"<div class='radar-match-line'>"
                            f"<span style='color:#e2e8f0;font-weight:600;'>{linea['linea_nombre']} ({linea['puntuacion']}/100)</span>"
                            f"{''.join(chips)}"
                            f"</div>"
                        )
                        if linea.get("motivo_revision"):
                            motivos_revision.append(linea["motivo_revision"])

                    partes_perfiles.append(
                        f"<div class='radar-match-compact'>"
                        f"<div style='display:flex;justify-content:space-between;align-items:center;gap:8px;'>"
                        f"<span style='font-weight:700;color:#f8fafc;'>🏢 {perfil['perfil_nombre']}</span>"
                        f"<span class='radar-match-badge {clase_badge}'>Afinidad {nivel} · {puntuacion_perfil}/100</span>"
                        f"</div>"
                        f"{''.join(lineas_html)}"
                        f"</div>"
                    )

                st.markdown("".join(partes_perfiles), unsafe_allow_html=True)
            else:
                st.markdown(
                    "<div style='font-size:0.75rem;color:#94a3b8;margin-bottom:4px;'>"
                    "Sin coincidencias con los perfiles empresariales configurados</div>",
                    unsafe_allow_html=True,
                )

            for motivo in motivos_revision:
                st.warning(motivo)

            st.markdown(
                f"<div class='radar-card-meta'>"
                f"<span><strong>Ubicación:</strong> {ubicacion}</span>"
                f"<span><strong>Fecha límite:</strong> {fecha_limite}</span>"
                f"<span><strong>Modalidad · Fase:</strong> {modalidad} · {fase}</span>"
                f"</div>",
                unsafe_allow_html=True,
            )

            _, col_detalle, col_incorporar = st.columns([4.4, 1.2, 1.5])

            with col_detalle:
                abrir_detalle = st.button(
                    "Ver detalle →",
                    use_container_width=True,
                    key=f"radar_detalle_{st.session_state['radar_version']}_{indice}_{numero}",
                )

            with col_incorporar:
                incorporar = st.button(
                    "📌 Incorporar al Tablero",
                    use_container_width=True,
                    key=f"radar_incorporar_{st.session_state['radar_version']}_{indice}_{numero}",
                )

            if abrir_detalle:
                mostrar_modal_oportunidad_radar(registro)

            if incorporar:
                try:
                    numero_guardar = str(
                        registro.get("numero_proceso")
                        or datos.get("id_del_proceso")
                        or ""
                    ).strip()

                    if not numero_guardar:
                        st.error("No se puede incorporar: falta el número del proceso.")

                    elif existe_licitacion_secop(numero_guardar):
                        st.info(
                            f"El proceso {numero_guardar} ya está registrado "
                            "en el Tablero. No se modificó su información."
                        )

                    else:
                        entidad_guardar = (
                            registro.get("entidad")
                            or datos.get("entidad")
                            or ""
                        )

                        objeto_guardar = (
                            registro.get("objeto")
                            or datos.get("descripci_n_del_procedimiento")
                            or datos.get("nombre_del_procedimiento")
                            or ""
                        )

                        presupuesto_raw = (
                            registro.get("presupuesto")
                            or datos.get("precio_base")
                            or 0
                        )

                        presupuesto_guardar = float(presupuesto_raw)

                        fecha_raw = (
                            registro.get("fecha_limite")
                            or datos.get("fecha_de_recepcion_de")
                            or ""
                        )

                        plazo_guardar = ""

                        if fecha_raw:
                            try:
                                fecha_dt = datetime.fromisoformat(
                                    str(fecha_raw).strip().replace(
                                        "Z", "+00:00"
                                    )
                                )

                                if fecha_dt.tzinfo is not None:
                                    fecha_dt = fecha_dt.replace(tzinfo=None)

                                plazo_guardar = fecha_dt.strftime(
                                    "%Y-%m-%d %H:%M:%S"
                                )

                            except ValueError:
                                plazo_guardar = (
                                    str(fecha_raw)
                                    .strip()
                                    .replace("T", " ")
                                    .split(".")[0]
                                )

                        carpeta_guardar = crear_carpeta_licitacion(
                            numero_guardar
                        )

                        guardar_licitacion_secop(
                            numero_proceso=numero_guardar,
                            entidad=entidad_guardar,
                            objeto=objeto_guardar,
                            presupuesto=presupuesto_guardar,
                            plazo_presentacion=plazo_guardar,
                            estado="EN EVALUACIÓN",
                            carpeta=carpeta_guardar,
                            enlace_secop=obtener_url_secop(registro) or "",
                            observaciones="Incorporado desde Radar Nacional SECOP",
                        )

                        st.success(
                            f"Proceso {numero_guardar} incorporado "
                            "correctamente al Tablero."
                        )

                except Exception as e:
                    st.error(
                        f"No fue posible incorporar el proceso: {e}"
                    )

    # ---------------------------------------------------------   
    # 8. Paginador y controles de presentación
    # ---------------------------------------------------------  
    st.divider()

    inicio = (pagina_actual * tamano_pagina) + 1 if registros else 0
    fin = (pagina_actual * tamano_pagina) + len(registros)

    etiquetas_orden = {
        "fecha_limite": "Fecha límite",
        "fecha_publicacion": "Fecha de publicación",
        "presupuesto": "Presupuesto",
        "entidad": "Entidad",
        "departamento": "Departamento",
        "municipio": "Municipio",
        "modalidad": "Modalidad",
        "fase": "Fase",
    }

    clave_pagina_activa = (
        "radar_identificadas_pagina"
        if vista_radar == "Oportunidades identificadas"
        else "radar_pagina_actual"
    )

    clave_tamano_activo = (
        "radar_identificadas_tamano_pagina"
        if vista_radar == "Oportunidades identificadas"
        else "radar_tamano_pagina"
    )

    if vista_radar == "Oportunidades identificadas":
        col_ant, col_estado, col_sig, col_filas, col_orden, col_direccion = st.columns(
            [1, 1.8, 1, 0.8, 1.5, 1.3],
            vertical_alignment="center",
        )
    else:
        col_ant, col_estado, col_sig, col_filas, col_orden, col_direccion = st.columns(
            [1, 2.2, 1, 1, 1.7, 1.3],
            vertical_alignment="center",
        )

    with col_ant:
        if st.button(
            "‹ Anterior",
            disabled=pagina_actual == 0,
            use_container_width=True,
            key=(
                "radar_anterior_identificadas"
                if vista_radar == "Oportunidades identificadas"
                else "radar_anterior"
            ),
        ):
            st.session_state[clave_pagina_activa] -= 1
            st.rerun()

    with col_estado:
        if total_general is not None:
            st.caption(
                f"**Página {pagina_actual + 1}** · "
                f"{inicio}–{fin} de "
                f"{total_general:,} oportunidades".replace(",", ".")
            )
        else:
            st.caption(
                f"**Página {pagina_actual + 1}** · "
                f"{inicio}–{fin} registros"
            )

    with col_sig:
        if st.button(
            "Siguiente ›",
            disabled=not hay_mas,
            use_container_width=True,
            key=(
                "radar_siguiente_identificadas"
                if vista_radar == "Oportunidades identificadas"
                else "radar_siguiente"
            ),
        ):
            st.session_state[clave_pagina_activa] += 1
            st.rerun()

    with col_filas:
        st.selectbox(
            "Filas",
            options=[10, 20, 30, 50],
            key=clave_tamano_activo,
            label_visibility="collapsed",
            on_change=(
                _reiniciar_pagina_identificadas
                if vista_radar == "Oportunidades identificadas"
                else _reiniciar_pagina_radar
            ),
        )

    if vista_radar == "Todas las oportunidades":
        with col_orden:
            st.selectbox(
                "Ordenar",
                options=list(etiquetas_orden.keys()),
                format_func=lambda x: etiquetas_orden[x],
                key="radar_orden",
                label_visibility="collapsed",
                on_change=_reiniciar_pagina_radar,
            )

        with col_direccion:
            st.selectbox(
                "Dirección",
                options=["ASC", "DESC"],
                format_func=lambda x: "Ascendente" if x == "ASC" else "Descendente",
                key="radar_direccion",
                label_visibility="collapsed",
                on_change=_reiniciar_pagina_radar,
            )
    else:
        with col_orden:
            opciones_orden_identificadas = {
                "relevancia": "Relevancia",
                "fecha_limite": "Fecha límite",
                "fecha_publicacion": "Fecha de publicación",
                "presupuesto": "Presupuesto",
                "entidad": "Entidad",
                "departamento": "Departamento",
                "municipio": "Municipio",
                "modalidad": "Modalidad",
                "fase": "Fase",
            }

            st.selectbox(
                "Ordenar",
                options=list(opciones_orden_identificadas.keys()),
                format_func=lambda x: opciones_orden_identificadas[x],
                key="radar_identificadas_orden",
                label_visibility="collapsed",
                on_change=_reiniciar_pagina_identificadas,
            )

        with col_direccion:
            st.selectbox(
                "Dirección",
                options=["ASC", "DESC"],
                format_func=lambda x: "Ascendente" if x == "ASC" else "Descendente",
                key="radar_identificadas_direccion",
                label_visibility="collapsed",
                on_change=_reiniciar_pagina_identificadas,
            )