# Vectorización de dos fotografías A4 — Desarrollo no oficial

## Referencias

- **Versión oficial intacta:** V2.6, rama `main`.
- **Base de este desarrollo:** `fix/diagnostico-stl-geometria` (incluye la corrección STL probada anteriormente).
- **Nueva rama:** `feat/vectorizacion-multiparte-a4`.
- **Tipo:** modificación de desarrollo, no actualización oficial ni integración en Suite de Programas.

## Función implementada

La opción **Unir 2 fotos** acepta exactamente dos JPG/PNG (hasta 20 MB cada uno). Cada toma debe mostrar al menos tres marcadores A4 V2 o V2.1 coherentes; ambas deben utilizar la misma plantilla. Se admite que la pieza sobresalga del encuadre y que cambie de posición o esté girada.

Algoritmo:

1. Calibración proyectiva independiente por marcadores ArUco.
2. Segmentación de la mayor silueta oscura, incluso si toca el borde.
3. Detección SIFT sobre la pieza y coincidencias filtradas.
4. Ajuste afín métrico robusto por RANSAC; umbral 1 mm.
5. Validación de coincidencias, dispersión, discrepancia de escala (máximo 3 %) y error interno (máximo 0,7 mm).
6. Unión en una cuadrícula rectificada de 5 píxeles por mm, filtrado óptico mínimo y extracción CAD de contorno exterior y vacíos.
7. Vista 2D compuesta (silueta), Editor CAD, DXF, STL, mediciones y guardado `.vect` a través de los contratos de V2.6.

No se sustituyen los métodos de una sola fotografía. Los originales JPG no se guardan automáticamente; el archivo `.vect` conserva la imagen unificada y la geometría, **no las dos fotografías originales**. Conserva los JPG por separado.

## Condiciones de seguridad geométrica

- Si no hay suficiente solape o no se puede alinear de forma estable, **se rechaza la unión**.
- El error numérico de alineación **no es una certificación de precisión física**.
- Las zonas claras, letras, adhesivos, reflejos y textura pueden confundirse con huecos.
- Se debe inspeccionar y corregir el contorno exterior, agujeros, ranuras y cotas en **Editar CAD** antes de exportar o fabricar.
- No se añaden redondeos geométricos intencionados ni se alteran automáticamente archivos de proyecto antiguos.
- Las fotografías deberán pertenecer a la misma cara de una pieza plana, con suficiente coincidencia visual.

## Pruebas

- `tests/test_multiparte.py`: dos fotos sintéticas con marcadores, giro 180°, solape, creación de geometría CAD y exportaciones DXF/STL de 2,5 mm.
- `tests/test_interfaz_multiparte.py`: ruta API y comprobación con Node.js de sintaxis de JavaScript embebido.
- Regresiones existentes de STL y humo de V2.6: se mantienen.
- Las dos fotografías reales aportadas por el propietario se usaron solo para **diagnóstico geométrico local**, sin publicarlas. Se identificaron coincidencias de la pieza y una silueta unificada geométricamente válida.
- **Pendiente:** validación visual y dimensional en Windows del propietario, con foto y pieza real; no equiparar pruebas CI a una aprobación oficial.

## Herramientas

Python, OpenCV/SIFT, NumPy, Shapely y el motor DXF/STL existente. Se utilizan las dependencias ya declaradas en `requirements.txt`; no se añaden otras. REA/MCP no está accesible desde esta sesión; Godot, Rust y ArtCraft no son necesarios para una corrección focalizada de visión 2D.

## Recuperación

La rama `main` y la base de desarrollo no se han sobrescrito. Para descartar este trabajo basta con utilizar la rama o versión previa. No alterar los datos de `Archivos/` ni `%LOCALAPPDATA%\\Vectorizador\\Archivos`.
