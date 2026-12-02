
# services/filesystem_service.py

import re
from pathlib import Path

import pdfplumber
import pypdf
import pypdfium2 as pdfium
import pytesseract

from config import BASE_SECOP_DIR


def crear_carpeta_licitacion(numero_proceso: str) -> str:
    """Crea la estructura física de carpetas del proceso."""
    num_limpio = re.sub(r'[\\/*?:"<>|]', "_", numero_proceso).strip()
    ruta_proceso = Path(BASE_SECOP_DIR) / num_limpio

    subcarpetas = [
        "01_Pliegos_y_Anexos",
        "02_Documentos_Juridicos_Financieros",
        "03_Propuesta_Tecnica",
        "04_Propuesta_Economica",
    ]

    for sub in subcarpetas:
        (ruta_proceso / sub).mkdir(parents=True, exist_ok=True)

    return str(ruta_proceso)


def pagina_requiere_ocr(texto: str) -> bool:
    """Detecta páginas vacías, con poco texto o indicios de codificación defectuosa."""

    if not texto or not texto.strip():
        return True

    texto_util = re.sub(r"\s+", "", texto)

    if len(texto_util) < 80:
        return True

    # Fuentes PDF que no pudieron decodificarse correctamente.
    if re.search(r"\(cid:\s*\d+\)|[\ufffd\ufffe]", texto, re.IGNORECASE):
        return True

    # Caracteres extendidos o griegos anómalos en documentos españoles.
    caracteres_sospechosos = re.findall(
        r"[\u0180-\u024F\u0370-\u03FF]",
        texto
    )

    if len(caracteres_sospechosos) >= 8:
        return True

    return False


def extraer_texto_ocr(archivo_pdf: Path, numero_pagina: int) -> str:
    """Aplica OCR a una página específica del PDF."""

    documento = None

    try:
        documento = pdfium.PdfDocument(str(archivo_pdf))

        pagina = documento[numero_pagina]

        # Renderizado a 216 DPI aproximadamente.
        imagen = pagina.render(scale=3).to_pil()

        texto = pytesseract.image_to_string(
            imagen,
            lang="spa+eng",
            config="--oem 3 --psm 3"
        )

        return texto.strip()

    finally:
        if documento is not None:
            documento.close()


def consolidar_documentos_licitacion(ruta_carpeta: str) -> str:
    """
    Extrae y consolida documentos PDF.

    Utiliza pdfplumber como motor principal y Tesseract
    como complemento selectivo para páginas deficientes.

    Conserva el texto original y la trazabilidad documental.
    """

    carpeta = Path(ruta_carpeta)

    if not carpeta.exists():
        raise FileNotFoundError(
            f"La ruta de la carpeta principal no existe: {ruta_carpeta}"
        )

    texto_consolidado = []

    archivos_pdf = sorted(
        f for f in carpeta.rglob("*.pdf")
        if f.name.lower() != "resumen_para_ia.txt"
    )

    if not archivos_pdf:
        raise ValueError(
            "No se encontraron archivos PDF en: "
            f"{ruta_carpeta}"
        )

    for archivo_pdf in archivos_pdf:

        nombre_relativo = archivo_pdf.relative_to(carpeta)

        categoria = (
            nombre_relativo.parts[0]
            if len(nombre_relativo.parts) > 1
            else "RAIZ"
        )

        texto_consolidado.append("\n" + "=" * 80)
        texto_consolidado.append(f"DOCUMENTO: {nombre_relativo}")
        texto_consolidado.append(f"CATEGORÍA / SUBCARPETA: {categoria}")
        texto_consolidado.append("=" * 80 + "\n")

        try:
            with pdfplumber.open(archivo_pdf) as pdf:

                total_paginas = len(pdf.pages)

                for i, page in enumerate(pdf.pages):

                    texto_pag = page.extract_text(
                        layout=True,
                        use_text_flow=True
                    ) or ""

                    texto_consolidado.append(
                        f"--- [PÁGINA {i + 1} DE {total_paginas}] ---"
                    )

                    if texto_pag.strip():

                        texto_limpio = limpiar_texto_con_contexto(
                            texto_pag
                        )

                        texto_consolidado.append(
                            "[EXTRACCIÓN ORIGINAL: PDFPLUMBER]"
                        )
                        texto_consolidado.append(texto_limpio)

                    # OCR únicamente cuando la página lo necesita.
                    if pagina_requiere_ocr(texto_pag):

                        try:
                            texto_ocr = extraer_texto_ocr(
                                archivo_pdf,
                                i
                            )

                            caracteres_ocr = len(
                                re.sub(r"\s+", "", texto_ocr)
                            )

                            if caracteres_ocr >= 30:

                                texto_ocr_limpio = (
                                    limpiar_texto_con_contexto(texto_ocr)
                                )

                                texto_consolidado.append(
                                    "[EXTRACCIÓN COMPLEMENTARIA: "
                                    "TESSERACT OCR spa+eng]"
                                )

                                texto_consolidado.append(
                                    texto_ocr_limpio
                                )

                            else:
                                texto_consolidado.append(
                                    "[OCR: RESULTADO INSUFICIENTE "
                                    "PARA ESTA PÁGINA]"
                                )

                        except Exception as error_ocr:

                            texto_consolidado.append(
                                f"[ERROR OCR PÁGINA {i + 1}: "
                                f"{str(error_ocr)}]"
                            )

                    texto_consolidado.append("")

        except Exception as error_pdf:

            texto_consolidado.append(
                f"[Error al extraer contenido de "
                f"{archivo_pdf.name}: {str(error_pdf)}]"
            )

    resultado_final = "\n".join(texto_consolidado)

    path_salida = carpeta / "resumen_para_ia.txt"

    path_salida.write_text(
        resultado_final,
        encoding="utf-8"
    )

    return resultado_final


def limpiar_texto_con_contexto(texto: str) -> str:
    """Limpia caracteres basura preservando estructura de tablas y listas."""

    texto = texto.replace("\x00", "").replace("\r", "")
    texto = re.sub(r"[ \t]{4,}", "    ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    return texto.strip()
