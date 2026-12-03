
import streamlit as st

from services.perfiles_service import listar_perfiles, obtener_perfil, guardar_perfil


def render_tab_perfiles_empresariales():
    st.title("🏢 Perfiles empresariales")
    st.caption(
        "Administra las empresas y sus criterios de identificación "
        "de oportunidades en SECOP II."
    )

    try:
        perfiles = listar_perfiles()
    except Exception as error:
        st.error(f"No fue posible cargar los perfiles: {error}")
        return

    if not perfiles:
        st.info("Todavía no hay perfiles empresariales registrados.")
        return

    st.subheader("Perfiles registrados")

    opciones = {
        perfil["id"]: perfil["nombre"]
        for perfil in perfiles
    }

    perfil_id = st.selectbox(
        "Seleccionar perfil empresarial",
        options=list(opciones.keys()),
        format_func=lambda x: opciones[x],
        key="perfil_empresa_seleccionado",
    )

    perfil = obtener_perfil(perfil_id)

    if not perfil:
        st.error("No se encontró el perfil seleccionado.")
        return

    st.divider()

    with st.form(key=f"form_perfil_{perfil_id}"):
        st.subheader("Información general")

        nombre = st.text_input(
            "Nombre de la empresa",
            value=perfil.get("nombre", ""),
        )

        activo = st.checkbox(
            "Perfil activo",
            value=perfil.get("activo", True),
        )

        st.divider()
        st.subheader("Líneas de negocio")

        lineas_actualizadas = []

        for indice, linea in enumerate(
            perfil.get("lineas_negocio", [])
        ):
            with st.expander(
                linea.get("nombre", "Línea de negocio"),
                expanded=False,
            ):
                linea_activa = st.checkbox(
                    "Línea activa",
                    value=linea.get("activa", True),
                    key=f"{perfil_id}_{indice}_activa",
                )

                palabras = st.text_area(
                    "Palabras clave",
                    value="\n".join(
                        linea.get("palabras_clave", [])
                    ),
                    help="Una palabra o expresión por línea.",
                    key=f"{perfil_id}_{indice}_palabras",
                )

                sinonimos = st.text_area(
                    "Sinónimos",
                    value="\n".join(
                        linea.get("sinonimos", [])
                    ),
                    help="Una expresión por línea.",
                    key=f"{perfil_id}_{indice}_sinonimos",
                )

                exclusiones = st.text_area(
                    "Términos excluyentes",
                    value="\n".join(
                        linea.get("exclusiones", [])
                    ),
                    help="Una expresión por línea.",
                    key=f"{perfil_id}_{indice}_exclusiones",
                )

            linea_actualizada = linea.copy()
            linea_actualizada["activa"] = linea_activa
            linea_actualizada["palabras_clave"] = [
                x.strip() for x in palabras.splitlines() if x.strip()
            ]
            linea_actualizada["sinonimos"] = [
                x.strip() for x in sinonimos.splitlines() if x.strip()
            ]
            linea_actualizada["exclusiones"] = [
                x.strip() for x in exclusiones.splitlines() if x.strip()
            ]

            lineas_actualizadas.append(linea_actualizada)

        guardar = st.form_submit_button(
            "💾 Guardar configuración",
            type="primary",
            use_container_width=True,
        )

    if guardar:
        perfil_actualizado = perfil.copy()
        perfil_actualizado["nombre"] = nombre.strip()
        perfil_actualizado["activo"] = activo
        perfil_actualizado["lineas_negocio"] = lineas_actualizadas

        try:
            guardar_perfil(perfil_actualizado)
            st.success("Configuración guardada correctamente.")
            st.rerun()
        except Exception as error:
            st.error(f"No fue posible guardar el perfil: {error}")
