import pandas as pd
import streamlit as st
from database.cotizaciones_db import (
    convertir_df_a_excel,
    guardar_cambios_bd,
    buscar_items_globales,
)

def render_tab_banco_items():
    st.subheader("🔍 Banco de Ítems e Insumos Históricos")
    st.markdown(
        "Explora y edita el histórico de precios y costos unitarios de los"
        " artículos cotizados."
    )

    # 1. Filtros y Búsqueda
    col_search, col_clean = st.columns([4, 1])
    with col_search:
        query = st.text_input(
            "🔎 Buscar por descripción o palabra clave",
            placeholder="Ej: Extintor, Guantes, Arnés...",
            key="search_banco_items",
        )
    with col_clean:
        st.markdown(
            "<div style='margin-top: 28px;'></div>", unsafe_allow_html=True
        )
        if st.button("🔄 Refrescar", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    # 2. Carga de datos desde PostgreSQL utilizando la nueva consulta global
    df_items = buscar_items_globales(query)

    if df_items.empty:
        st.warning(
            "⚠️ No se encontraron ítems que coincidan con el criterio de"
            " búsqueda."
        )
        return

    st.caption(f"Total de artículos encontrados: **{len(df_items)}**")

    # 3. Tabla de Resultados e Interfaz Visual con Link Clickeable ajustado a las nuevas columnas
    edited_df = st.data_editor(
        df_items,
        use_container_width=True,
        hide_index=True,
        num_rows="dynamic",
        key="editor_banco_items",
        # Deshabilitamos la edición de columnas que pertenecen a la tabla padre (cotizaciones) o claves primarias
        disabled=["id", "cotizacion_id", "numero_cotizacion", "fecha_emision"],
        column_config={
            "id": st.column_config.NumberColumn("ID", disabled=True),
            "numero_cotizacion": st.column_config.TextColumn(
                "N° Cotización", disabled=True, width="medium"
            ),
            "descripcion": st.column_config.TextColumn(
                "Descripción", width="large"
            ),
            "unidad_medida": st.column_config.TextColumn("Unidad", width="small"),
            "cantidad": st.column_config.NumberColumn(
                "Cantidad", format="%.2f", min_value=0.01
            ),
            "costo_unitario": st.column_config.NumberColumn(
                "Costo Unitario", format="$ %,.2f", min_value=0.0
            ),
            "margen_porcentaje": st.column_config.NumberColumn(
                "Margen (%)", format="%.2f %%", min_value=0.0
            ),
            "enlace_referencia": st.column_config.LinkColumn(
                "Enlace / Proveedor",
                display_text="🔗 Abrir Enlace",
                validate="^https?://.*",
                width="medium",
            ),
            "fecha_emision": st.column_config.DatetimeColumn(
                "Fecha de Emisión", format="DD/MM/YYYY", disabled=True
            ),
        },
    )

    # 4. Acciones y Persistencia
    cambios = st.session_state.get("editor_banco_items", {})
    st.markdown("---")
    col_btn1, col_btn2 = st.columns(2)

    with col_btn1:
        if st.button(
            "💾 Guardar Cambios en Base de Datos",
            type="primary",
            disabled=not (
                cambios.get("edited_rows") or cambios.get("deleted_rows")
            ),
            use_container_width=True,
        ):
            guardar_cambios_bd(df_items, cambios)
            st.cache_data.clear()
            st.success("✅ Cambios guardados correctamente.")
            st.rerun()

    with col_btn2:
        st.download_button(
            label="📥 Exportar Búsqueda a Excel",
            data=convertir_df_a_excel(edited_df),
            file_name="banco_items_historico.xlsx",
            mime=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
            use_container_width=True,
        )