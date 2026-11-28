import streamlit as st

from services.ai_service import verificar_conexion_ollama

MODELOS_OLLAMA = [
    "qwen2.5:7b-instruct-q4_K_M",
    "llama3.2",
    "llama3.1",
    "mistral",
    "gemma2",
]

def render_selector_ollama(key_prefix: str = "global"):
    """Renderiza el estado de Ollama y el selector unificado de modelos IA."""

    ollama_activo = verificar_conexion_ollama()

    if not ollama_activo:
        st.error(
            "🔴 Servicio de Ollama desconectado. "
            "Verifique que el servicio esté funcionando."
        )

    modelo_llm = st.selectbox(
        "Modelo IA",
        MODELOS_OLLAMA,
        index=0,
        disabled=not ollama_activo,
        key=f"sel_ollama_model_{key_prefix}",
    )

    return ollama_activo, modelo_llm