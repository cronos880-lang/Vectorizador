# Vectorizador — Corrección general de contornos multiparte (desarrollo)

**Base**: Vectorizador V2.6 más la rama multiparte previamente desarrollada.
**Rama**: `fix/multiparte-contornos-genericos`.
**Estado**: corrección de desarrollo; **no es una versión oficial, actualizador ni release**. `main` y la Suite quedan sin modificaciones.

## Anomalías tratadas

1. **Líneas muy finas y largas de la plantilla A4 conectadas al perímetro** tras unir dos imágenes. La segmentación inicial confunde tinta oscura con material.
2. **Orificios pequeños e irregulares** originados potencialmente por brillos, arandelas, textura u otras marcas. No existe evidencia suficiente para eliminarlos automáticamente en todos los casos.

## Solución aplicable a otras piezas

Se conserva la calibración ArUco de cada fotografía y la homografía del ensamblaje. El filtro posterior actúa únicamente en el plano métrico (5 píxeles por mm en el modo multiparte) y usa parámetros físicos, sin coordenadas ni geometrías de este ejemplo.

- Construye la envolvente exterior; busca ramas lineales largas y estrechas por diferencias entre la envolvente y una apertura morfológica auxiliar. La apertura se utiliza **solo para descubrir candidatos**, nunca para reemplazar toda la forma.
- Suprime un candidato si mide al menos 8 mm, tiene gran alargamiento, su grosor medio es como máximo 1,5 mm, **ambas fotografías cubren el punto** y no coinciden en representarlo como pieza.
- Preserva elementos finos cuando ambas imágenes los confirman, o cuando falta cobertura de una vista. Tampoco altera agujeros existentes, cotas de calibración ni transformaciones X/Y.
- Señala en **ámbar discontinuo** los huecos pequeños e irregulares que merecen inspección. Se mantienen editables en CAD y se conservan en el modelo; **no se borran ni convierten en círculos por suposición**.
- El usuario deberá comprobar agujeros ambiguos, bordes y cotas antes de exportar un modelo para fabricación. La detección no garantiza precisión metrológica.

## Pruebas y evidencias

- Prueba local con las dos fotos proporcionadas (sin incorporarlas al repositorio): se identificaron y suprimieron dos trazos espurios de aproximadamente 21,4 y 46,1 mm. Cambio de píxeles de la silueta: aproximadamente 0,32 %, sin modificar el algoritmo de calibración. Se señalaron dos contornos interiores ambiguos.
- Pruebas sintéticas: geometría original no alterada, perfiles muy finos reales conservados si las dos fotos los ven, detalles no verificados mantenidos si la segunda imagen no cubre la zona, limpieza a varias resoluciones y con piezas giradas.
- Pruebas de regresión existentes: apertura de rutas, sintaxis JS/Python, unión de dos fotos sintéticas con marcadores A4, generación DXF y STL de 2,5 mm y corrección experimental STL anterior.
- GitHub Actions: **23 tests superados** con Python 3.11 en Windows y Linux en la ejecución de validación de esta rama. Estas pruebas no sustituyen una comprobación real en el Windows del propietario.

## Tecnología y mantenimiento

Python 3.11 de pruebas; dependencias originales del proyecto: OpenCV `opencv-contrib-python-headless>=4.8,<5`, NumPy `>=1.24,<3`, FastAPI, ezdxf y Shapely. Para las comprobaciones geométricas locales se utilizó OpenCV 4.13.0.

REA no dispone de servidor MCP accesible desde este chat. ArtCraft, Rust y Godot evaluados y descartados para esta mejora, porque las funciones de OpenCV y NumPy ya existentes resultan suficientes. No se han instalado nuevas dependencias en el proyecto.

**Archivos**: `motor/filtrado_geometrico.py` (nuevo), `motor/multiparte.py`, `Vectorizador.html`, `tests/test_filtrado_geometrico.py` (nuevo) y workflow de validación.

**Reversión**: utilizar la rama `feat/vectorizacion-multiparte-a4` o la versión oficial `main`. No se modifican archivos privados, `.vect` ni los datos del instalador. Una nueva actualización para Windows requerirá una entrega específica y prueba posterior en el PC del propietario.
