import sys
from pathlib import Path
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

from database.secop_db import cargar_licitaciones, registrar_auditoria_ia
from services.ai_service import (
    analizar_licitacion_con_gesstionando,
    extraer_texto_de_archivo,
    verificar_conexion_ollama,
)
from components.ollama_selector import render_selector_ollama


def render_tab_analisis_licitacion():
    st.subheader("🏛️ Auditoría y Viabilidad de Licitaciones - GESSTIONANDO CONSULTING S.A.S.")
    st.markdown(
        "Sube los documentos del proceso (CDP, Estudios Previos, Pliegos, Anexos en PDF, Word o Excel) "
        "para ejecutar el análisis financiero, tributario y jurídico bajo normativa colombiana."
    )

    ollama_activo = verificar_conexion_ollama()
    if not ollama_activo:
        st.error("🔴 Servicio de Ollama desconectado. Inicie Ollama para realizar el análisis.")

    df_lics = cargar_licitaciones()
    opciones_proceso = ["Crear / Proceso Nuevo"] + (df_lics["numero_proceso"].tolist() if not df_lics.empty else [])

    col1, col2 = st.columns([2, 1])
    with col1:
        proceso_sel = st.selectbox("Asociar a Proceso Existente (Opcional)", opciones_proceso)
    with col2:
        ollama_activo, modelo_llm = render_selector_ollama(
            key_prefix="analisis_licitacion"
        )

    archivos_cargados = st.file_uploader(
        "Adjuntar Documentos de la Licitación (PDF, DOCX, XLSX, TXT)",
        type=["pdf", "docx", "xlsx", "xls", "txt"],
        accept_multiple_files=True,
    )

    if st.button("🔍 Ejecutar Auditoría Exhaustiva", type="primary", use_container_width=True, disabled=not ollama_activo):
        if not archivos_cargados:
            st.warning("Debe adjuntar al menos un documento para analizar.")
            return

        num_proc = proceso_sel if proceso_sel != "Crear / Proceso Nuevo" else "PROCESO_NUEVO"

        with st.spinner("Extrayendo documentos y generando dictamen con Ollama..."):
            try:
                # Extraer y consolidar el contenido de todos los documentos.
                documentos_extraidos = []

                for archivo in archivos_cargados:
                    texto = extraer_texto_de_archivo(
                        file_bytes=archivo.getvalue(),
                        filename=archivo.name
                    )

                    documentos_extraidos.append(texto)

                texto_consolidado = "\n\n".join(documentos_extraidos)

                if not texto_consolidado.strip():
                    st.error("No fue posible extraer texto de los documentos adjuntos.")
                    return

                # Ejecutar auditoría usando la interfaz compatible con ai_service.py.
                informe_resultado = analizar_licitacion_con_gesstionando(
                    texto_consolidado=texto_consolidado,
                    numero_proceso=num_proc,
                    model=modelo_llm
                )

                # Guardar auditoría si el proceso existe en la base de datos.
                if proceso_sel != "Crear / Proceso Nuevo":
                    registrar_auditoria_ia(
                        numero_proceso=proceso_sel,
                        dictamen_completo=informe_resultado
                    )

                    st.toast(
                        f"✅ Proceso {proceso_sel} actualizado a 'AUDITADO POR IA'.",
                        icon="💾"
                    )

                st.success("✅ Auditoría completada con éxito.")
                st.markdown("---")
                st.markdown(informe_resultado)

                st.download_button(
                    label="📥 Descargar Informe de Evaluación (.md)",
                    data=informe_resultado,
                    file_name=f"Informe_Viabilidad_{num_proc}.md",
                    mime="text/markdown",
                    use_container_width=True
                )

            except Exception as e:
                st.error(f"Error durante el procesamiento del análisis: {str(e)}")