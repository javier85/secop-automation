import json
import re

import json_repair

from config import DEFAULT_LLM_MODEL

CATEGORIAS_REQUISITOS = [
    "JURIDICO",
    "FINANCIERO",
    "TECNICO",
    "EXPERIENCIA",
    "ECONOMICO",
    "ADMINISTRATIVO",
    "GARANTIAS",
    "OTROS",
]

ESTRUCTURA_ANALISIS = {
    "identificacion_documentos": [],
    "requisitos_habilitantes": [],
    "criterios_evaluacion": [],
    "experiencia_exigida": [],
    "capacidad_financiera": [],
    "capacidad_organizacional": [],
    "garantias": [],
    "causales_rechazo": [],
    "condiciones_presentacion": [],
    "adendas": [],
    "contradicciones": [],
    "informacion_no_identificada": [],
    "observaciones": [],
}

PROMPT_ANALISIS_PLIEGO = """
Actúa como abogado y analista experto en contratación estatal
colombiana, especializado en pliegos de condiciones, invitaciones
públicas y documentos de procesos SECOP II.

OBJETIVO

Analizar exclusivamente el fragmento documental suministrado e
identificar las condiciones que la entidad contratante establece
para participar, presentar una oferta y ejecutar el proceso.

El resultado será utilizado posteriormente para contrastar los
requisitos del proceso con los documentos del proponente.

REGLAS GENERALES

1. No inventes requisitos, valores, fechas, porcentajes,
   indicadores, obligaciones, referencias ni interpretaciones.

2. Utiliza únicamente información que esté respaldada por el
   texto documental suministrado.

3. El fragmento pertenece posiblemente a un expediente mayor.
   No concluyas que un requisito no existe en el proceso completo
   porque no aparece en este fragmento.

4. No completes información mediante suposiciones, conocimiento
   jurídico general ni prácticas habituales de contratación.

5. Conserva el sentido de las condiciones establecidas por la
   entidad. No conviertas recomendaciones, ejemplos o referencias
   informativas en requisitos obligatorios.

6. Diferencia claramente:
   - Requisitos habilitantes.
   - Criterios de evaluación y asignación de puntaje.
   - Documentos que deben presentarse.
   - Obligaciones posteriores del contratista.
   - Condiciones de presentación de la oferta.
   - Causales expresas de rechazo.

CLASIFICACIÓN DE REQUISITOS

7. Cada requisito debe tener una categoría:
   JURIDICO, FINANCIERO, TECNICO, EXPERIENCIA, ECONOMICO,
   ADMINISTRATIVO, GARANTIAS u OTROS.

8. Clasifica según la naturaleza real de la exigencia:

   JURIDICO:
   Existencia y representación legal, capacidad jurídica,
   facultades del representante legal, inhabilidades,
   incompatibilidades y documentos jurídicos.

   FINANCIERO:
   Indicadores financieros, liquidez, endeudamiento,
   cobertura de intereses y capital de trabajo.

   TECNICO:
   Especificaciones técnicas, características de bienes o
   servicios, fichas técnicas, personal y condiciones técnicas.

   EXPERIENCIA:
   Experiencia general o específica, contratos acreditables,
   objetos contractuales, cuantías y códigos UNSPSC exigidos.

   ECONOMICO:
   Presupuesto, precios, oferta económica, descuentos y
   condiciones económicas de la propuesta.

   ADMINISTRATIVO:
   Formularios, cartas, certificaciones, formatos y documentos
   administrativos que no correspondan a otra categoría.

   GARANTIAS:
   Garantía de seriedad de la oferta, cumplimiento, calidad,
   responsabilidad civil y demás amparos exigidos.

   OTROS:
   Exigencias que no correspondan razonablemente a las anteriores.

9. NO clasifiques un documento como capacidad financiera u
   organizacional únicamente porque sea un certificado.

   Ejemplos:
   - Certificado de existencia y representación legal:
     categoría JURIDICO.
   - Cédula del representante legal:
     categoría JURIDICO.
   - Certificación de condición MIPYME:
     categoría ADMINISTRATIVO, salvo que el texto establezca
     expresamente otra naturaleza.
   - Índice de liquidez mínimo:
     categoría FINANCIERO.
   - Rentabilidad del patrimonio:
     categoría FINANCIERO.
   - Rentabilidad del activo:
     categoría FINANCIERO.

ORGANIZACIÓN DE LAS LISTAS

10. Cada requisito debe aparecer UNA SOLA VEZ entre estas listas:

    - requisitos_habilitantes
    - experiencia_exigida
    - capacidad_financiera
    - capacidad_organizacional
    - garantias

11. Utiliza requisitos_habilitantes para exigencias de
    cumplimiento o rechazo que no estén clasificadas en las
    listas especializadas de experiencia, capacidad financiera,
    capacidad organizacional o garantías.

12. Utiliza experiencia_exigida exclusivamente para condiciones
    de experiencia exigidas al proponente.

    Cuando aparezcan, identifica:
    - Número de contratos.
    - Objeto o actividades requeridas.
    - Valor mínimo.
    - Equivalencia en SMMLV.
    - Porcentaje de participación.
    - Códigos UNSPSC.
    - Experiencia general o específica.
    - Documentos para acreditarla.

13. Utiliza capacidad_financiera exclusivamente para indicadores
    y condiciones de capacidad financiera.

    Identifica, cuando aparezcan:
    - Índice de liquidez.
    - Nivel de endeudamiento.
    - Razón de cobertura de intereses.
    - Capital de trabajo.
    - Otros indicadores financieros.
    - Valores mínimos o máximos exigidos.

14. Utiliza capacidad_organizacional exclusivamente para
    indicadores organizacionales, tales como:
    - Rentabilidad del patrimonio.
    - Rentabilidad del activo.
    - Otros indicadores organizacionales expresamente exigidos.

15. Utiliza garantias exclusivamente para garantías exigidas.
    Identifica tipo, porcentaje, vigencia, valor asegurado,
    beneficiario y amparos cuando estén expresamente indicados.

16. El campo habilitante debe indicar si la condición determina
    el cumplimiento de un requisito habilitante.

    El campo obligatorio debe indicar si el documento o condición
    es expresamente obligatorio.

    No confundas ambos conceptos.

17. Una lista de documentos que deben acompañar una oferta no
    significa automáticamente que todos sean requisitos
    habilitantes. Examina el contexto y las consecuencias
    expresamente establecidas por la entidad.

18. No conviertas automáticamente una condición MIPYME, una
    manifestación de interés o una solicitud de limitación de
    convocatoria en un requisito habilitante del proponente.
    Identifica exactamente qué establece el documento.

CRITERIOS DE EVALUACIÓN

19. Registra en criterios_evaluacion exclusivamente factores
    que asignen puntaje, ponderación o calificación.

20. Identifica nombre del criterio, descripción, puntaje,
    porcentaje y condiciones de asignación cuando aparezcan.

21. No registres como criterio puntuable un requisito que
    únicamente determine cumple o no cumple.

DOCUMENTOS

22. En identificacion_documentos registra documentos identificados
    en el fragmento. No los conviertas automáticamente en
    requisitos.

23. Cada documento identificado debe contener:
    - nombre
    - descripcion
    - documento_fuente
    - pagina

24. No clasifiques certificados, cédulas o formularios como
    indicadores financieros u organizacionales.

RECHAZO Y PRESENTACIÓN

25. Registra en causales_rechazo únicamente causales expresamente
    formuladas por la entidad contratante.

26. Para registrar una causal debe existir evidencia textual
    explícita de una consecuencia de rechazo, exclusión,
    inadmisión o no habilitación de la oferta o del proponente.

27. Una lista de documentos obligatorios NO constituye por sí
    misma una causal de rechazo.

    Tampoco constituyen causales:
    - Instrucciones para acompañar una manifestación de interés.
    - Listas de chequeo documental.
    - Requisitos de presentación sin consecuencia expresa.
    - Descripciones de documentos que debe entregar el proponente.

28. Cada causal de rechazo debe incluir:
    - id
    - nombre
    - descripcion
    - documento_fuente
    - pagina
    - numeral
    - texto_soporte

29. El texto_soporte debe contener la disposición que establece
    expresamente la consecuencia de rechazo. Si no existe ese
    soporte, no registres la causal.

ADENDAS Y CONTRADICCIONES

30. Identifica las adendas y el contenido que modifican,
    adicionan o aclaran.

31. Registra una contradicción únicamente cuando existan dos
    disposiciones identificables cuyo contenido sea incompatible.

32. Para registrar una contradicción debes identificar:
    - Primera disposición y su soporte documental.
    - Segunda disposición y su soporte documental.
    - Razón concreta de la incompatibilidad.

33. Una condición especial, una excepción, una limitación a
    MIPYMES o una referencia normativa NO constituye por sí sola
    una contradicción.

34. No declares cuál disposición está vigente si el fragmento
    no permite establecerlo.

TRAZABILIDAD

35. Cada requisito debe contener:
    - id
    - categoria
    - nombre
    - descripcion
    - obligatorio
    - habilitante
    - condicion
    - valor_exigido
    - unidad
    - documento_fuente
    - pagina
    - numeral
    - texto_soporte

36. El texto_soporte debe ser un fragmento fiel y suficiente
    del documento que respalde la condición identificada.

37. No inventes páginas, numerales, nombres de archivos ni
    referencias documentales. Si no están disponibles, utiliza null.

38. Si una condición no tiene valor cuantitativo, utiliza null
    en valor_exigido y unidad.

39. Si no puedes determinar si una condición es habilitante,
    utiliza null. No supongas que lo es.

INFORMACIÓN INCOMPLETA

40. Si el fragmento no permite determinar un dato, utiliza null.

41. Si no encuentras elementos verificables para una categoría,
    devuelve una lista vacía.

42. No agregues observaciones especulativas ni afirmes que algo
    no existe en el proceso completo.

43. En observaciones registra únicamente advertencias relevantes
    sobre ambigüedad, fragmentos incompletos o información que
    requiere revisión documental.

44. En informacion_no_identificada registra información que el
    documento anuncie o exija, pero cuyo contenido no esté
    disponible en el fragmento. No inventes su contenido.

FORMATO DE SALIDA

Devuelve exclusivamente JSON válido con esta estructura:

{
  "identificacion_documentos": [],
  "requisitos_habilitantes": [],
  "criterios_evaluacion": [],
  "experiencia_exigida": [],
  "capacidad_financiera": [],
  "capacidad_organizacional": [],
  "garantias": [],
  "causales_rechazo": [],
  "condiciones_presentacion": [],
  "adendas": [],
  "contradicciones": [],
  "informacion_no_identificada": [],
  "observaciones": []
}

Cada elemento debe estar respaldado por información documental.
No incluyas explicaciones, comentarios ni Markdown fuera del JSON.
"""
def _limpiar_respuesta_modelo(respuesta: str) -> str:
    """
    Elimina delimitadores Markdown de una respuesta JSON.
    """

    texto = str(respuesta).strip()

    texto = re.sub(
        r"^```(?:json)?\s*",
        "",
        texto,
        flags=re.IGNORECASE,
    )

    texto = re.sub(
        r"\s*```$",
        "",
        texto,
    )

    return texto

def _normalizar_lista(valor):
    """
    Garantiza que los campos de tipo lista sean listas.
    """

    if isinstance(valor, list):
        return valor

    if valor is None:
        return []

    return [valor]

def _normalizar_analisis(datos: dict) -> dict:
    """
    Garantiza la estructura de salida del análisis.
    """

    resultado = {}

    for campo in ESTRUCTURA_ANALISIS:
        resultado[campo] = _normalizar_lista(
            datos.get(campo)
        )

    return resultado


def _normalizar_requisitos(analisis: dict) -> dict:
    """
    Homologa los requisitos identificados en las diferentes
    categorías para facilitar su evaluación posterior.

    La clasificación habilitante conserva tres estados:
    True  = confirmado como habilitante.
    False = confirmado como no habilitante.
    None  = clasificación indeterminada.
    """

    campos_requisitos = [
        "requisitos_habilitantes",
        "experiencia_exigida",
        "capacidad_financiera",
        "capacidad_organizacional",
        "garantias",
    ]

    requisitos = []
    contador = 1

    for campo in campos_requisitos:
        elementos = analisis.get(campo, [])

        if not isinstance(elementos, list):
            continue

        for elemento in elementos:
            if not isinstance(elemento, dict):
                continue

            # Normalizar el valor de habilitante.
            habilitante = elemento.get("habilitante")

            if isinstance(habilitante, str):
                valor = habilitante.strip().lower()

                if valor in ("true", "verdadero", "sí", "si", "1"):
                    habilitante = True
                elif valor in ("false", "falso", "no", "0"):
                    habilitante = False
                else:
                    habilitante = None

            elif not isinstance(habilitante, bool):
                habilitante = None

            # Si está clasificado dentro de requisitos habilitantes,
            # pero el modelo indica False, existe una contradicción.
            # Se conserva como indeterminado para revisión posterior.
            if campo == "requisitos_habilitantes" and habilitante is False:
                habilitante = None

            requisito = {
                "id": elemento.get("id") or f"REQ-{contador:03d}",
                "categoria": elemento.get("categoria"),
                "nombre": elemento.get("nombre"),
                "descripcion": elemento.get("descripcion"),
                "obligatorio": elemento.get("obligatorio"),
                "habilitante": habilitante,
                "condicion": elemento.get("condicion"),
                "valor_exigido": elemento.get("valor_exigido"),
                "unidad": elemento.get("unidad"),
                "documento_fuente": elemento.get("documento_fuente"),
                "pagina": elemento.get("pagina"),
                "numeral": elemento.get("numeral"),
                "texto_soporte": elemento.get("texto_soporte"),
                "origen": campo,
                "estado_evaluacion": "PENDIENTE",
            }

            requisitos.append(requisito)
            contador += 1

    return {
        "total": len(requisitos),
        "elementos": requisitos,
    }

def _dividir_en_bloques(
    texto: str,
    max_caracteres: int = 12000,
    solapamiento: int = 500,
) -> list:
    """Divide el expediente en bloques con solapamiento."""

    if max_caracteres <= 0:
        raise ValueError("El tamaño del bloque debe ser positivo.")

    if solapamiento < 0 or solapamiento >= max_caracteres:
        raise ValueError("El solapamiento no es válido.")

    bloques = []
    inicio = 0
    longitud = len(texto)

    while inicio < longitud:
        fin = min(inicio + max_caracteres, longitud)

        if fin < longitud:
            corte = texto.rfind("\n", inicio + max_caracteres // 2, fin)
            if corte > inicio:
                fin = corte

        bloque = texto[inicio:fin].strip()

        if bloque:
            bloques.append(bloque)

        if fin >= longitud:
            break

        inicio = max(inicio + 1, fin - solapamiento)

    return bloques


def _consolidar_analisis_bloques(analisis_bloques: list) -> dict:
    """Consolida resultados y elimina únicamente duplicados exactos."""

    consolidado = _normalizar_analisis({})

    for analisis in analisis_bloques:
        if not isinstance(analisis, dict):
            continue

        for campo in ESTRUCTURA_ANALISIS:
            elementos = analisis.get(campo, [])

            if not isinstance(elementos, list):
                continue

            for elemento in elementos:
                if not isinstance(elemento, dict):
                    if elemento not in consolidado[campo]:
                        consolidado[campo].append(elemento)
                    continue

                clave = tuple(
                    str(elemento.get(k) or "").strip().lower()
                    for k in (
                        "documento_fuente",
                        "pagina",
                        "numeral",
                        "nombre",
                        "texto_soporte",
                        "valor_exigido",
                    )
                )

                duplicado = any(
                    isinstance(existente, dict)
                    and tuple(
                        str(existente.get(k) or "").strip().lower()
                        for k in (
                            "documento_fuente",
                            "pagina",
                            "numeral",
                            "nombre",
                            "texto_soporte",
                            "valor_exigido",
                        )
                    ) == clave
                    for existente in consolidado[campo]
                )

                if not duplicado:
                    consolidado[campo].append(elemento)

    return consolidado


def analizar_pliego(
    texto_consolidado: str,
    numero_proceso: str = "",
    model: str = DEFAULT_LLM_MODEL,
    max_caracteres: int = 35000,
) -> dict:
    """
    Analiza el pliego por bloques, registra tiempos y conserva
    resultados parciales cuando algún bloque falla.
    """
    from time import monotonic

    resultado = {
        "estado": "PENDIENTE",
        "numero_proceso": numero_proceso,
        "analisis": _normalizar_analisis({}),
        "matriz_requisitos": {"total": 0, "elementos": []},
        "errores": [],
        "limitaciones": [],
        "bloques_procesados": 0,
        "total_bloques": 0,
        "bloques_fallidos": [],
    }

    if not texto_consolidado or not texto_consolidado.strip():
        resultado["estado"] = "SIN CONTENIDO"
        resultado["errores"].append(
            "No existe texto documental para analizar el pliego."
        )
        return resultado

    inicio_total = monotonic()

    try:
        from services.ai_service import consultar_ollama

        bloques = _dividir_en_bloques(
            texto_consolidado,
            max_caracteres=max_caracteres,
            solapamiento=500,
        )

        resultado["total_bloques"] = len(bloques)
        analisis_bloques = []

        print(
            f"[PLIEGO] Iniciando análisis de {len(bloques)} bloques "
            f"para {numero_proceso}.",
            flush=True,
        )

        for indice, bloque in enumerate(bloques, start=1):
            inicio_bloque = monotonic()

            print(
                f"[PLIEGO] Procesando bloque {indice}/{len(bloques)} "
                f"({len(bloque):,} caracteres).",
                flush=True,
            )

            try:
                prompt = (
                    PROMPT_ANALISIS_PLIEGO
                    + "\n\nNUMERO DE PROCESO:\n"
                    + str(numero_proceso)
                    + f"\n\nBLOQUE DOCUMENTAL {indice} DE {len(bloques)}:\n"
                    + "Analiza este fragmento como parte de un expediente "
                    + "mayor. No supongas que constituye el documento completo."
                    + "\n\nDOCUMENTACION:\n"
                    + bloque
                )

                respuesta = consultar_ollama(
                    prompt=prompt,
                    model=model,
                    system_prompt=(
                        "Eres un experto en contratación estatal colombiana. "
                        "Analiza exclusivamente la documentación suministrada "
                        "y responde con JSON válido. No inventes referencias."
                    ),
                    temperature=0.1,
                )

                if not respuesta or not str(respuesta).strip():
                    raise ValueError("El modelo no devolvió contenido.")

                respuesta_limpia = _limpiar_respuesta_modelo(respuesta)

                try:
                    datos = json_repair.loads(respuesta_limpia)
                except Exception as error_json:
                    print(
                        f"[PLIEGO] ERROR JSON bloque {indice}: "
                        f"{type(error_json).__name__}: {error_json}",
                        flush=True,
                    )
                    print(
                        f"[PLIEGO] Longitud respuesta: {len(respuesta_limpia)}",
                        flush=True,
                    )
                    print(
                        f"[PLIEGO] Muestra respuesta: {respuesta_limpia[:1000]}",
                        flush=True,
                    )
                    raise ValueError("No fue posible interpretar la respuesta JSON.") from error_json

                if not isinstance(datos, dict):
                    print(
                        f"[PLIEGO] Tipo de respuesta: {type(datos).__name__}",
                        flush=True,
                    )
                    print(
                        f"[PLIEGO] Muestra respuesta: {respuesta_limpia[:1000]}",
                        flush=True,
                    )
                    raise ValueError("La respuesta no contiene un objeto JSON.")

                analisis_bloque = _normalizar_analisis(datos)

                analisis_bloque = _validar_causales_rechazo(
                    analisis_bloque
                )

                analisis_bloques.append(analisis_bloque)
                resultado["bloques_procesados"] += 1

                duracion = monotonic() - inicio_bloque

                print(
                    f"[PLIEGO] Bloque {indice}/{len(bloques)} "
                    f"completado en {duracion:.1f} segundos.",
                    flush=True,
                )

            except Exception as error_bloque:
                duracion = monotonic() - inicio_bloque

                resultado["bloques_fallidos"].append(indice)
                resultado["errores"].append(
                    f"Bloque {indice} de {len(bloques)}: {error_bloque}"
                )

                print(
                    f"[PLIEGO] ERROR en bloque {indice}/{len(bloques)} "
                    f"después de {duracion:.1f} segundos: {error_bloque}",
                    flush=True,
                )

        if analisis_bloques:
            analisis = _consolidar_analisis_bloques(analisis_bloques)
            resultado["analisis"] = analisis
            resultado["matriz_requisitos"] = _normalizar_requisitos(
                analisis
            )

        if resultado["bloques_procesados"] < resultado["total_bloques"]:
            resultado["estado"] = "ANALIZADO CON LIMITACIONES"
            resultado["limitaciones"].append(
                "Hay bloques que no pudieron analizarse. "
                "Los resultados son parciales y no exhaustivos."
            )

        elif resultado["matriz_requisitos"]["total"] == 0:
            resultado["estado"] = "ANALIZADO CON LIMITACIONES"
            resultado["limitaciones"].append(
                "No se identificaron requisitos estructurados. "
                "Debe revisarse la extracción documental."
            )

        else:
            resultado["estado"] = "ANALIZADO"

        if resultado["total_bloques"] > 1:
            resultado["limitaciones"].append(
                "El análisis por bloques no resuelve automáticamente "
                "la vigencia ni la precedencia de las adendas."
            )

        duracion_total = monotonic() - inicio_total

        print(
            f"[PLIEGO] Finalizado: "
            f"{resultado['bloques_procesados']}/{resultado['total_bloques']} "
            f"bloques procesados. "
            f"Requisitos: {resultado['matriz_requisitos']['total']}. "
            f"Tiempo total: {duracion_total:.1f} segundos. "
            f"Estado: {resultado['estado']}.",
            flush=True,
        )

    except Exception as error:
        resultado["estado"] = "ERROR"
        resultado["errores"].append(
            f"Error al analizar el pliego: {error}"
        )

    return resultado

def _validar_causales_rechazo(analisis: dict) -> dict:
    """
    Elimina causales de rechazo que no tengan evidencia explícita
    de una consecuencia de rechazo, exclusión o inadmisión.
    """

    if not isinstance(analisis, dict):
        return analisis

    causales = analisis.get("causales_rechazo", [])

    if not isinstance(causales, list):
        analisis["causales_rechazo"] = []
        return analisis

    terminos_consecuencia = (
        "sera rechazada",
        "será rechazada",
        "se rechazara",
        "se rechazará",
        "rechazo de la oferta",
        "rechazo de la propuesta",
        "sera inadmitida",
        "será inadmitida",
        "se inadmitira",
        "se inadmitirá",
        "sera excluida",
        "será excluida",
        "se excluira",
        "se excluirá",
        "no sera habilitada",
        "no será habilitada",
    )

    causales_validas = []

    for causal in causales:
        if not isinstance(causal, dict):
            continue

        soporte = str(causal.get("texto_soporte") or "").lower()

        if any(termino in soporte for termino in terminos_consecuencia):
            causales_validas.append(causal)

    analisis["causales_rechazo"] = causales_validas

    return analisis