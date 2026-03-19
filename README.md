# 🖋️ Sistema de Automatización de Firmas en PDFs

## 📖 Descripción General
Este sistema automatiza la inserción de una firma digital (imagen PNG) en un lote de documentos PDF (como facturas, órdenes o recibos). Utiliza técnicas avanzadas de procesamiento de documentos para posicionar inteligentemente la firma en el lugar óptimo, evitando sobreescribir texto o datos importantes de la factura.

El sistema cuenta con una interfaz gráfica (GUI) fácil de usar y se encuentra listo para ser empaquetado como un ejecutable (`.exe`) completo para usuarios finales.

---

## ✨ Características Principales
*   **Procesamiento por Lotes**: Firma de manera automática múltiples PDFs contenidos en un directorio de entrada.
*   **Posicionamiento Inteligente**: Emplea heurísticas y expresiones regulares para detectar la ubicación ideal. Busca patrones clave de texto (ej. "banco", "cta cte", "importe total") para anclar la firma al final del documento.
*   **Detección de Área Libre (Auto-Scan)**: Analiza el área de destino calculando umbrales de tinta en la página para confirmar que la firma no tape texto fundamental.
*   **Fallback Automático**: Si el algoritmo principal no encuentra las frases de anclaje de pagos o totales, busca palabras clave secundarias (ej. "descripcion") aplicando un desplazamiento definido (offset).
*   **Interfaz Gráfica Integrada:** Creada en Tkinter, permite interactuar y definir origen/destino cómodamente y facilita la observación de eventos e incidentes (Logs).

---

## 🛠️ Estructura del Proyecto

*   `gui_firmas.py`: Punto de entrada de la Interfaz Gráfica (GUI) para usuarios finales, enlazada a las funciones centrales del escáner.
*   `firma_optimizada.py`: Corazón lógico del procesamiento. Contiene los regex para localizar componentes de la factura, cálculo de posiciones (puntos / milímetros), mapeo y superposición de capas mediante PyMuPDF.
*   `Firmar Facturas.spec`: Archivo de configuración de PyInstaller para construir el ejecutable instalable en sistema operativo Windows.
*   `COMANDOFINAL.txt`: Bitácora y archivo de referencia con los parámetros finos exactos para calibrar el algoritmo si se invocase por CLI nativo (thresholds, stroke, ink ratio, etc.).
*   `build/` / `dist/`: Carpetas del sistema de dependencias resultantes luego de la compilación o build del software.

---

## 🚀 Requisitos y Dependencias

Si deseas ejecutar o modificar el código fuente (Python) de forma directa:
Es indispensable tener **Python 3.8 o superior**. Instala las dependencias principales con:

```bash
pip install pymupdf numpy opencv-python Pillow
```
*(Nota: `tkinter` se distribuye comúnmente con la instalación oficial de Python en Windows).*

---

## �💻 ¿Cómo se usa?

### 1. Ejecución con Interfaz Gráfica (La forma más sencilla)
No es necesario tener Python instalado ni usar la consola ya que el programa ya está empaquetado.

### Pasos a seguir:
1. Dirígete a la carpeta dist/ y haz doble clic sobre el archivo .exe.
2. **Seleccionar Firma**: Elige el archivo de la firma (Preferentemente `.png` con fondo transparente).
2.  **Carpeta de Entrada**: Señala la carpeta madre desde dónde se buscarán todos los PDFs que deban ser procesados.
3.  **Carpeta de Salida**: Designa el destino de los nuevos PDFs.
4.  Clica en **Iniciar**. Visualiza en el cuadro gris todos los logs que arroja el proceso al ubicar el texto y confirmar la impresión virtual.

### 2. Los Parámetros detrás de escena
Al pulsar "Iniciar", la interfaz envía silenciosamente una serie optimizada de parámetros analizados exhaustivamente (reflejados en `COMANDOFINAL.txt`):
*   `--width-mm 40`: Dimensiona todo PNG de firma para que abarque sistemáticamente 4 centímetros en el PDF final.
*   `--pad-obs 10`: Genera en su derredor un área o padding estricto para no acoplarse incómodamente con sellos que ya haya en el PDF.
*   `--white-thresh 235 / --white-ratio 0.96`: Reclama que un 96% de la nueva zona definida como ancla se halle en escalas blancas absolutas antes de insertar la imagen ahí.

---

## ⚙️ Flujo Técnico del Algoritmo
1. **Lectura por lotes**: `process_input_tree` carga en RAM directorio a directorio.
2. **Evaluación de Anclas (`find_anchor_by_patterns`)**: Usando `fitz`, se escanea en texto bruto ("dict" de la hoja). Si un String califica dentro de `RE_ACCOUNT_LINE`, se obtienen y unifican todos sus rectángulos coordenados (`bbox`).
3. **Conversión Pt vs Mm**: El sistema garantiza el traslado de medida física (mm) a medida nativa de PDF (points - 72 pts/inch).
4. **Inserción de Imagen**: En `calc_dest_rect`, se sitúa inmediatamente debajo del área "ancla", inyectando la imagen definitiva.
5. **Guardado en disco**: Conserva el estado original exportando las rutinas resultantes de las facturas intactas hacia el directorio `Output`.