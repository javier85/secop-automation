import json
import streamlit as st
import pandas as pd
from datetime import datetime
from services.secop_api import (
    consultar_oportunidades,
    consultar_opciones_filtro,
)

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

def _cambiar_departamento_radar():
    """Limpia el municipio cuando cambia el departamento."""

    st.session_state["radar_filtro_municipio"] = ""

def obtener_url_secop(registro):
    """Obtiene la URL oficial del registro original o normalizado."""

    datos_originales = registro.get("datos_originales") or {}

    url = (
        datos_originales.get("urlproceso")
        or registro.get("url")
    )

    if isinstance(url, dict):
        url = url.get("url")

    return (
        url
        if isinstance(url, str) and url.startswith("https://")
        else None
    )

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

    # Presentar las fechas en formato colombiano.
    if campo.startswith("fecha_") and isinstance(valor, str):
        try:
            fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
            return fecha.strftime("%d/%m/%Y %H:%M")
        except (ValueError, TypeError):
            pass

    return str(valor)

@st.dialog("Detalle de oportunidad SECOP II", width="large")
def mostrar_modal_oportunidad_radar(registro):
    """Presenta la oportunidad de forma visual y conserva todos los campos originales."""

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

    st.subheader(numero)
    st.caption(referencia)
    st.divider()

    # Campos destacados: se presentan aquí y no se repiten en las secciones.
    entidad = datos.get("entidad")
    departamento = datos.get("departamento_entidad")
    ciudad = datos.get("ciudad_entidad")
    presupuesto = datos.get("precio_base")
    objeto = datos.get("descripci_n_del_procedimiento")
    if not objeto:
        objeto = datos.get("nombre_del_procedimiento")
    fecha_limite = (
        datos.get("fecha_de_recepcion_de")
        or registro.get("fecha_limite")
    )

    col_entidad, col_ubicacion = st.columns(2)

    with col_entidad:
        st.caption("Entidad contratante")
        st.markdown(f"**{valor_visible_secop('entidad', entidad)}**")

    with col_ubicacion:
        st.caption("Ubicación")
        ubicacion = " · ".join(
            str(v) for v in [ciudad, departamento] if v
        )
        st.markdown(f"**{ubicacion or 'No informada'}**")

    col_presupuesto, col_modalidad, col_tipo = st.columns(3)

    with col_presupuesto:
        st.caption("Presupuesto oficial")
        try:
            presupuesto_num = float(presupuesto)
            presupuesto_texto = (
                f"$ {presupuesto_num:,.0f}".replace(",", ".")
            )
        except (ValueError, TypeError):
            presupuesto_texto = valor_visible_secop(
                "precio_base", presupuesto
            )
        st.markdown(f"**{presupuesto_texto}**")

    st.divider()

    fecha_texto = valor_visible_secop(
        "fecha_de_recepcion_de",
        fecha_limite,
    )

    st.metric(
        "🗓️ FECHA LÍMITE DE PRESENTACIÓN DE OFERTAS",
        fecha_texto,
        border=True,
    )

    with col_modalidad:
        st.caption("Modalidad")
        st.markdown(
            f"**{valor_visible_secop('modalidad_de_contratacion', datos.get('modalidad_de_contratacion'))}**"
        )

    with col_tipo:
        st.caption("Tipo de contrato")
        st.markdown(
            f"**{valor_visible_secop('tipo_de_contrato', datos.get('tipo_de_contrato'))}**"
        )

    if objeto:
        st.divider()
        st.markdown("**Objeto contractual**")
        st.write(valor_visible_secop("descripci_n_del_procedimiento", objeto))

    st.divider()

    # Organización de los campos originales.
    secciones = {
        "Identificación y entidad": [
            "nit_entidad",
            "codigo_entidad",
            "ordenentidad",
            "entidad_centralizada",
            "ppi",
            "id_del_portafolio",
            "nombre_de_la_unidad_de",
            "ciudad_de_la_unidad_de",
        ],
        "Condiciones contractuales": [
            "justificaci_n_modalidad_de",
            "subtipo_de_contrato",
            "duracion",
            "unidad_de_duracion",
            "codigo_principal_de_categoria",
            "categorias_adicionales",
        ],
        "Fechas y estado del proceso": [
            "fecha_de_publicacion_del",
            "fecha_de_publicacion_fase_3",
            "fecha_de_ultima_publicaci",
            "fecha_de_recepcion_de",
            "fase",
            "estado_del_procedimiento",
            "estado_resumen",
            "estado_de_apertura_del_proceso",
            "id_estado_del_procedimiento",
        ],
        "Participación y competencia": [
            "proveedores_con_invitacion",
            "proveedores_invitados",
            "proveedores_que_manifestaron",
            "proveedores_unicos_con",
            "respuestas_externas",
            "respuestas_al_procedimiento",
            "conteo_de_respuestas_a_ofertas",
            "numero_de_lotes",
            "visualizaciones_del",
        ],
        "Adjudicación y proveedor": [
            "adjudicado",
            "id_adjudicacion",
            "id_contrato",
            "nombre_del_proveedor",
            "nit_del_proveedor_adjudicado",
            "codigo_proveedor",
            "departamento_proveedor",
            "ciudad_proveedor",
            "nombre_del_adjudicador",
            "valor_total_adjudicacion",
        ],
    }

    # Estos campos ya se presentaron en la cabecera o en el bloque destacado.
    campos_destacados = {
        "id_del_proceso",
        "referencia_del_proceso",
        "urlproceso",
        "entidad",
        "departamento_entidad",
        "ciudad_entidad",
        "precio_base",
        "fecha_de_recepcion_de",
        "descripci_n_del_procedimiento",
        "nombre_del_procedimiento",
        "modalidad_de_contratacion",
        "tipo_de_contrato",
    }

    campos_mostrados = set(campos_destacados)

    for titulo, campos_seccion in secciones.items():
        campos_disponibles = [
            campo for campo in campos_seccion
            if campo in datos and campo not in campos_mostrados
        ]

        if not campos_disponibles:
            continue

        st.markdown(f"#### {titulo}")

        col1, col2 = st.columns(2)

        for indice, campo in enumerate(campos_disponibles):
            columna = col1 if indice % 2 == 0 else col2

            with columna:
                st.caption(etiqueta_campo_secop(campo))
                st.write(valor_visible_secop(campo, datos[campo]))

            campos_mostrados.add(campo)

    # Cualquier campo nuevo o no contemplado en las secciones anteriores.
    campos_adicionales = [
        (campo, valor)
        for campo, valor in datos.items()
        if campo not in campos_mostrados
    ]

    if campos_adicionales:
        st.markdown("#### Otros datos SECOP II")

        col1, col2 = st.columns(2)

        for indice, (campo, valor) in enumerate(campos_adicionales):
            columna = col1 if indice % 2 == 0 else col2

            with columna:
                st.caption(etiqueta_campo_secop(campo))
                st.write(valor_visible_secop(campo, valor))

    # Enlace oficial SECOP II.
    st.divider()

    url = obtener_url_secop(registro)

    if url:
        st.link_button(
            "🌐 Abrir proceso oficial en SECOP II",
            url,
            use_container_width=True,
        )
    else:
        st.warning(
            "Este registro no contiene un enlace oficial disponible."
        )

def _reiniciar_pagina_radar():
    st.session_state["radar_pagina_actual"] = 0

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
            None if "presupuesto" in clave or "fecha_" in clave
            else ""
        )

    st.session_state["radar_filtros_aplicados"] = {}
    st.session_state["radar_total_resultados"] = None

    if st.session_state["radar_consulta_activa"]:
        st.session_state["radar_paginas"] = {}
        st.session_state["radar_pagina_actual"] = 0
        st.session_state["radar_version"] += 1

def render_tab_radar_secop():

    st.title("🔎 Radar Nacional SECOP")

    st.caption(
        "Exploración de oportunidades de contratación pública "
        "en SECOP II · Datos Abiertos Colombia."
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
        "radar_tamano_pagina": 10,
        "radar_orden": "fecha_limite",
        "radar_direccion": "ASC",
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
    # 2. Encabezado y consulta
    # ---------------------------------------------------------

    col_consultar, col_fuente = st.columns([1, 3])

    with col_consultar:
        consultar = st.button(
            "🔄 Consultar SECOP II",
            type="primary",
            use_container_width=True,
        )

    with col_fuente:
        st.caption(
            "Fuente oficial · Colombia Compra Eficiente / Datos Abiertos"
        )

    if consultar:
        st.session_state["radar_paginas"] = {}
        st.session_state["radar_total_resultados"] = None
        st.session_state["radar_pagina_actual"] = 0
        st.session_state["radar_consulta_activa"] = True
        st.session_state["radar_version"] += 1

    # ---------------------------------------------------------
    # 3. Filtros de búsqueda
    # ---------------------------------------------------------

    departamentos = [
        "",
        *obtener_opciones_radar("departamento"),
    ]

    departamento = st.session_state["radar_filtro_departamento"]

    municipios = [
        "",
        *obtener_opciones_radar("municipio", departamento)
    ] if departamento else [""]

    modalidades = [
        "",
        *obtener_opciones_radar("modalidad"),
    ]

    tipos_contrato = [
        "",
        *obtener_opciones_radar("tipo_contrato"),
    ]

    fases = [
        "",
        *obtener_opciones_radar("fase"),
    ]

    with st.container(border=True):

        st.markdown("**Filtros de búsqueda**")

        st.markdown("**Ubicación**")

        col_departamento, col_municipio = st.columns(2)

        with col_departamento:
            st.selectbox(
                "Departamento",
                options=departamentos,
                format_func=lambda x: x or "Todos",
                key="radar_filtro_departamento",
                on_change=_cambiar_departamento_radar,
            )

        with col_municipio:
            st.selectbox(
                "Municipio",
                options=municipios,
                format_func=lambda x: x or "Todos",
                key="radar_filtro_municipio",
                disabled=not departamento,
            )

        st.markdown("**Características del proceso**")

        col_modalidad, col_tipo, col_fase = st.columns(3)

        with col_modalidad:
            st.selectbox(
                "Modalidad",
                options=modalidades,
                format_func=lambda x: x or "Todas",
                key="radar_filtro_modalidad",
            )

        with col_tipo:
            st.selectbox(
                "Tipo de contrato",
                options=tipos_contrato,
                format_func=lambda x: x or "Todos",
                key="radar_filtro_tipo_contrato",
            )

        with col_fase:
            st.selectbox(
                "Fase del proceso",
                options=fases,
                format_func=lambda x: x or "Todas",
                key="radar_filtro_fase",
            )

        st.markdown("**Presupuesto y publicación**")

        col_minimo, col_maximo, col_publicacion = st.columns(3)

        with col_minimo:
            st.number_input(
                "Presupuesto mínimo",
                min_value=0.0,
                value=None,
                step=1000000.0,
                format="%.0f",
                key="radar_filtro_presupuesto_minimo",
            )

        with col_maximo:
            st.number_input(
                "Presupuesto máximo",
                min_value=0.0,
                value=None,
                step=1000000.0,
                format="%.0f",
                key="radar_filtro_presupuesto_maximo",
            )

        with col_publicacion:
            st.date_input(
                "Publicado desde",
                value=None,
                format="DD/MM/YYYY",
                key="radar_filtro_fecha_publicacion_desde",
            )

        col_aplicar, col_limpiar = st.columns([1, 1])

        with col_aplicar:
            aplicar = st.button(
                "Aplicar filtros",
                type="primary",
                use_container_width=True,
            )

        with col_limpiar:
            st.button(
                "Limpiar",
                use_container_width=True,
                on_click=_limpiar_filtros_radar,
            )

    if aplicar:

        presupuesto_minimo = st.session_state[
            "radar_filtro_presupuesto_minimo"
        ]

        presupuesto_maximo = st.session_state[
            "radar_filtro_presupuesto_maximo"
        ]

        fecha_publicacion_desde = st.session_state[
            "radar_filtro_fecha_publicacion_desde"
        ]

        if (
            presupuesto_minimo is not None
            and presupuesto_maximo is not None
            and presupuesto_minimo > presupuesto_maximo
        ):
            st.error(
                "El presupuesto mínimo no puede superar el máximo."
            )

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

    # ---------------------------------------------------------
    # 3. Recuperar configuración de consulta
    # ---------------------------------------------------------

    tamano_pagina = st.session_state["radar_tamano_pagina"]
    pagina_actual = st.session_state["radar_pagina_actual"]
    orden = st.session_state["radar_orden"]
    direccion = st.session_state["radar_direccion"]

    offset = pagina_actual * tamano_pagina

    filtros_aplicados = st.session_state["radar_filtros_aplicados"]

    clave_pagina = (
        pagina_actual,
        tamano_pagina,
        orden,
        direccion,
        tuple(sorted(filtros_aplicados.items())),
    )

    paginas = st.session_state["radar_paginas"]

    # ---------------------------------------------------------
    # 4. Consultar únicamente si la página no está en sesión
    # ---------------------------------------------------------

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

    # ---------------------------------------------------------
    # 5. Preparar tabla con campos normalizados y originales
    # ---------------------------------------------------------

    df = pd.DataFrame(registros)

    if df.empty:
        st.subheader("Oportunidades detectadas")

        total_general = st.session_state["radar_total_resultados"]

        if total_general is not None:
            st.caption(f"{total_general:,} oportunidades encontradas".replace(",", "."))

        st.info(
            "No se encontraron oportunidades en esta página. "
            "Prueba modificando los criterios de búsqueda."
        )
        return

    df_normalizados = df.drop(
        columns=["datos_originales"],
        errors="ignore",
    ).copy()

    df_originales = pd.json_normalize(
        df["datos_originales"].tolist()
    )

    df_tabla = pd.concat(
        [df_normalizados, df_originales],
        axis=1,
    )

    # Evitar nombres duplicados y conservar primero los campos normalizados.
    df_tabla = df_tabla.loc[
        :, ~df_tabla.columns.duplicated()
    ].copy()

    # Conversión de valores complejos para visualización.
    for columna in df_tabla.columns:
        df_tabla[columna] = df_tabla[columna].map(
            lambda valor: json.dumps(
                valor,
                ensure_ascii=False,
            )
            if isinstance(valor, (dict, list))
            else valor
        )

    if "presupuesto" in df_tabla.columns:
        df_tabla["presupuesto"] = pd.to_numeric(
            df_tabla["presupuesto"],
            errors="coerce",
        )

    
    # ---------------------------------------------------------
    # 6. Tabla principal: vista ejecutiva de oportunidades
    # ---------------------------------------------------------

    total_general = st.session_state.get("radar_total_resultados")

    col_titulo, col_total = st.columns([4, 1], vertical_alignment="center")

    with col_titulo:
        st.subheader("Oportunidades detectadas")

    with col_total:
        if total_general is not None:
            st.caption(
                f"**{total_general:,} registros**".replace(",", ".")
            )

    st.caption(
        "Selecciona una fila para consultar el detalle completo "
        "del proceso en SECOP II."
    )

    columnas_visibles = [
        "numero_proceso",
        "entidad",
        "objeto",
        "presupuesto",
        "fecha_limite",
        "modalidad",
        "fase",
        "ciudad",
    ]

    # Eliminar duplicados antes de seleccionar las columnas visibles.
    df_vista = df_tabla.loc[
        :, ~df_tabla.columns.duplicated()
    ].copy()

    columnas_disponibles = [
        columna
        for columna in columnas_visibles
        if columna in df_vista.columns
    ]

    df_vista = df_vista.loc[:, columnas_disponibles].copy()

    df_vista = df_tabla[columnas_disponibles].copy()

    clave_tabla = (
        f"radar_tabla_{st.session_state['radar_version']}_"
        f"{pagina_actual}_{tamano_pagina}"
    )

    evento_tabla = st.dataframe(
        df_vista,
        use_container_width=True,
        hide_index=True,
        on_select="rerun",
        selection_mode="single-row",
        key=clave_tabla,
        column_config={
            "numero_proceso": st.column_config.TextColumn(
                "Número de proceso",
                width="large",
            ),
            "entidad": st.column_config.TextColumn(
                "Entidad contratante",
                width="large",
            ),
            "objeto": st.column_config.TextColumn(
                "Objeto contractual",
                width="large",
            ),
            "presupuesto": st.column_config.NumberColumn(
                "Presupuesto oficial",
                format="$ %,.0f",
                width="medium",
            ),
            "fecha_limite": st.column_config.TextColumn(
                "Fecha límite",
                width="medium",
            ),
            "modalidad": st.column_config.TextColumn(
                "Modalidad",
                width="medium",
            ),
            "fase": st.column_config.TextColumn(
                "Fase",
                width="medium",
            ),
            "ciudad": st.column_config.TextColumn(
                "Municipio",
                width="medium",
            ),
        },
    )


    # ---------------------------------------------------------
    # 7. Abrir detalle del proceso seleccionado
    # ---------------------------------------------------------

    filas_seleccionadas = (
        evento_tabla.selection.rows if evento_tabla else []
    )

    if filas_seleccionadas:
        indice = filas_seleccionadas[0]

        if 0 <= indice < len(registros):
            mostrar_modal_oportunidad_radar(registros[indice])

    # ---------------------------------------------------------
    # 8. Paginador compacto
    # ---------------------------------------------------------

    st.divider()

    inicio = (pagina_actual * tamano_pagina) + 1 if registros else 0
    fin = (pagina_actual * tamano_pagina) + len(registros)

    col_ant, col_estado, col_sig, col_filas, col_orden, col_direccion = st.columns(
        [1, 1.8, 1, 1.1, 2, 1.5],
        vertical_alignment="center"
    )

    with col_ant:
        if st.button(
            "‹ Anterior",
            disabled=pagina_actual == 0,
            use_container_width=True,
            key="radar_anterior",
        ):
            st.session_state["radar_pagina_actual"] -= 1
            st.rerun()

    with col_estado:
        total_general = st.session_state["radar_total_resultados"]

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
            key="radar_siguiente",
        ):
            st.session_state["radar_pagina_actual"] += 1
            st.rerun()

    with col_filas:
        st.selectbox(
            "Filas",
            options=[10, 20, 30, 50],
            key="radar_tamano_pagina",
            label_visibility="collapsed",
            on_change=_reiniciar_pagina_radar,
        )

    with col_orden:
        st.selectbox(
            "Ordenar",
            options=[
                "fecha_publicacion",
                "fecha_limite",
                "presupuesto",
            ],
            format_func=lambda x: {
                "fecha_publicacion": "Fecha de publicación",
                "fecha_limite": "Fecha límite",
                "presupuesto": "Presupuesto",
            }[x],
            key="radar_orden",
            label_visibility="collapsed",
            on_change=_reiniciar_pagina_radar,
        )

    with col_direccion:
        st.selectbox(
            "Dirección",
            options=["DESC", "ASC"],
            format_func=lambda x: "Descendente ↓" if x == "DESC" else "Ascendente ↑",
            key="radar_direccion",
            label_visibility="collapsed",
            on_change=_reiniciar_pagina_radar,
        )
