# Revisión de precisión geométrica del Vectorizador

## Estado acordado con el propietario

El propietario da por válida provisionalmente la vectorización de la PRUEBA 03, reparación 02 (`6471cc6`), para seguir trabajando en el editor CAD. Queda pendiente retomar la revisión geométrica con fotografías originales y cotas físicas, incluyendo perímetro, huecos y unión de tomas. Esta decisión permite avanzar con la edición y no constituye una aprobación de versión oficial.

Base de desarrollo `7c88ef30e510e976225f167c21c232dc094c4d0d`, rama `fix/multiparte-contornos-genericos`. La referencia oficial es V2.6 (`v2.6`, `810e77b1be5810d7edbc02c7c183c93007b7ad1d`). Estado del trabajo: corrección en desarrollo con validación sintética y revisión visual pendiente sobre una reconstrucción de las fotografías reales.

## Causas y cambios

| Etapa | Causa observada | Cambio |
| --- | --- | --- |
| Calibración A4 y exclusión | Las regiones impresas son candidatos oscuros. La unión aplicaba una similitud que podía reescalar una foto después de calibrarla. | Se mantiene la calibración ArUco por toma y se excluyen marcadores visibles en multiparte. La similitud se usa para controlar discrepancias. El ensamblaje usa una rotación y una traslación en milímetros. La ruta de una foto conserva la verificación y corrección con los bordes físicos A4 V2.1 y las alternativas de calibración existentes. |
| Máscara de una foto | La apertura con un núcleo 2×2 desplazaba la máscara un píxel en cada eje. Contar contornos antes y después de una mediana no detectaba cambios de esquinas o paredes delgadas. La superficie total de la pieza elevaba el mínimo para admitir un agujero. | Umbral sin apertura ni mediana en modo precisión. Selección del componente principal y medición del componente vacío. La ruta de referencia mantiene su máscara. |
| Alineación y fusión | Una misma ubicación podía sumar varias coincidencias SIFT. La unión por OR favorecía la envolvente exterior y reducía los huecos. El cierre y la apertura sobre el resultado podían cambiar detalles que aparecían en ambas tomas. | Coincidencias recíprocas y únicas, comprobación de su distribución y de su error en milímetros. En la cobertura común se concilian los bordes próximos mediante distancias a las máscaras. Las zonas visibles en una sola toma se conservan. |
| Salientes | La poda anterior analizaba el residuo de una apertura y exigía un filamento de al menos 8 mm con relación largo/anchura de 6 o más. Un saliente corto, o uno con una base ancha, podía quedar íntegro. | Se consideran ramas cortas y compactas, además de filamentos. Solo se retiran cuando una segunda vista cubre la zona y aporta evidencia de fondo. Se comprueba que la poda mantenga la conectividad y los huecos. |
| Huecos y superficie | La jerarquía de la máscara define recintos, incluso cuando son reflejos o impresión. El ajuste circular en píxeles no cuenta con la métrica para distinguir una elipse de perspectiva de una elipse real. | Se mide la transición material/vacío, se transforma al plano calibrado y se exige apoyo radial alrededor del perímetro para emitir una entidad `CIRCLE`. Las ranuras se comprueban con el ajuste de cápsula existente. Las formas no compatibles conservan su contorno. El color y brillo del fondo suministran evidencia óptica y, si es ambigua, se marca el recinto para revisión. En multiparte un vacío unilateral puede quedar invalidado por material observado en la otra vista. |
| CAD, DXF y STL | Un ajuste podía reducir un contorno cerrado a una polilínea de dos tramos curvos que el editor rechazaba. | Se mantiene una polilínea medida cuando el ajuste no produce al menos tres vértices. DXF y editor consumen la misma geometría y el STL conserva su validación topológica. Las correcciones dimensionales X/Y y el offset siguen aplicándose por la ruta existente. Los `.vect` sin muestras nuevas conservan su interpretación. |

Se evaluó Hough como detector en imagen y se mantuvo el ajuste sobre el borde medido porque el reconocimiento necesita conservar el dato original hasta aplicar la homografía. Se usó OpenCV para ArUco, componentes, contornos, transformación de perspectiva, SIFT y distancia a máscaras. Se usó Shapely para comprobar desviaciones y topología y se mantuvo su triangulación existente. Una reparación topológica por sí misma no identifica si un saliente, una letra o un inserto pertenecen físicamente a la pieza.

## Verificación realizada

- Pasaron las 39 pruebas de `python -m unittest discover -s tests -v`. Las regresiones nuevas usan varias escalas, giros y niveles de contraste, con círculos, elipses, ranuras, polígonos, muescas, paredes delgadas e interferencias de superficie.
- Comparación visual entre fotografía A4 sintética, extracción, CAD reproyectado y geometría nominal. La pieza nominal de 112 × 80 mm dio 112,103 × 79,847 mm. Las distancias de Hausdorff al nominal fueron 0,347 mm en el exterior, 0,184 mm en el círculo, 0,228 mm en la ranura y 0,354 mm en el polígono en ese caso. Estas cifras corresponden a la escena sintética.
- En una prueba de saliente corto con 5 px/mm y 23° de giro, el filtro anterior dejó 406 píxeles de diferencia y el nuevo reprodujo la máscara nominal. Se revisó la superposición de la pestaña, la escotadura y el hueco triangular conservados.
- En dos máscaras sintéticas con desplazamientos de ±0,2 mm, la fusión redujo la discrepancia frente al nominal de 188 a 10 píxeles. El hueco medía 529 píxeles en el nominal, 477 en la unión por OR y 519 con la nueva fusión.
- Se reabrieron el DXF nominal, el DXF ajustado y el STL binario. La regresión con corrección X/Y y offset comprobó una envolvente de 114,6 × 77,6 × 2,5 mm y tres huecos pasantes en el STL. En Chromium se abrió en desarrollo un `.vect` generado con `main` y se verificaron foto, calibración, entidades y ajustes dimensionales.

Entorno local: Python 3.12.14, NumPy 2.5.5, OpenCV Contrib Headless 4.14.0.94, Shapely 2.2.0, ezdxf 1.4.5 y FastAPI 0.165.0. Se instalaron las dependencias declaradas. REA 6.8.0 se usó vía MCP local para comprobar el objetivo Chromium. Godot 4.6.3 está disponible, Rust no está disponible por `PATH` y ArtCraft no se pudo comprobar en este entorno. Estas herramientas no se incorporaron al motor.

## Alcance de la actualización de prueba de Windows

La actualización experimental permite probar la revisión en Windows con una instalación V2.6 compatible. El flujo de entrega comprueba la compilación, el ejecutable, la sustitución de archivos de programa, la copia, la restauración y la conservación de los datos de prueba en el runner de Windows. La comprobación con la instalación del propietario es independiente.

Queda pendiente recalcular con los archivos originales de las fotos, contrastar foto, silueta y CAD en la misma escala, revisar las letras y los insertos ambiguos y registrar las cotas físicas disponibles. La validez topológica del DXF y del STL y las pruebas sintéticas no acreditan por sí solas precisión física.

## Reparación 01 de la PRUEBA 03

La extracción de multiparte rechazaba cualquier máscara con más de un componente exterior. Al remuestrear y conciliar las dos vistas pueden quedar motas desconectadas, incluso dentro de un hueco. El motor ahora elimina únicamente componentes de hasta 2 mm² cuando el conjunto representa como máximo el 0,4 % del componente principal y 12 mm². Si se superan esos límites, informa de regiones separadas y mantiene el rechazo.

Pasaron 40 pruebas locales. Una regresión añade dos motas a la máscara de una unión sintética, una dentro de un agujero y otra fuera de la pieza. La unión recupera exactamente los contornos y la vista binaria de referencia y conserva la exportación DXF y la extrusión STL. Otra prueba verifica el rechazo de una región separada de tamaño apreciable. La ejecución con los JPG originales del propietario sigue pendiente.

## Reparación 02 de la PRUEBA 03

- **Composición.** La vista anterior devolvía la misma máscara para la foto y la silueta. Ahora genera una composición JPEG independiente, con las dos tomas rectificadas en la malla métrica del contorno. En el solape selecciona la observación más alejada de su recorte, para evitar bordes dobles causados por promediar tomas. La silueta PNG se conserva como vista separada.
- **Controles.** El contraste y la recuperación de agujeros se pueden cambiar tras unir dos fotos. Recalcular auto usa los originales retenidos durante la sesión. La recuperación adicional usa coincidencia de posición y radio en ambas tomas. El `.vect` sigue guardando la imagen de trabajo, que ahora es la composición. Al reabrirlo, Recalcular auto pide los originales. Se probó en Chromium el cambio de vista y opacidad, el recálculo, el fondo CAD y la reapertura del proyecto.
- **Líneas exteriores.** Cuando ambas fotografías observan el fondo, también se identifican ramas estrechas de más grosor. Con cobertura parcial se exige evidencia adicional de un segmento impreso de la plantilla calibrada y concordancia con el fondo observado. El trazado confirmado en ambas tomas y los apéndices con evidencia insuficiente se conservan. La regresión con una regla proyectada reproduce el CAD rasterizado en tres combinaciones de orientación y resolución y conserva las pestañas que otra toma confirma.
- **Huecos sobre una mesa y sobre papel.** Si una toma muestra el hueco completo dentro del A4 y la otra lo muestra sobre otro soporte y confirma parte del vacío, se puede mantener el perfil de la toma sobre papel. La prueba con un fondo rayado conserva todos los píxeles del hueco nominal y comprueba los casos sin evidencia suficiente.
- **Trazado CAD.** La reconstrucción usa las muestras densas del contorno calibrado para ajustar rectas y arcos observados; preserva los giros concentrados en esquinas y comprueba que el perfil resultante sea simple. Las regresiones cubren contornos triangulares, cuadriláteros, muescas y esquinas. En un caso sintético de ocho esquinas, el DXF obtuvo entre 9 y 10 vértices en lugar de 17 a 51 de la aproximación rasterizada. Los huecos sintéticos con rectas y arcos quedaron a menos de 0,26 mm de sus perfiles nominales. Se comprobó DXF reabierto y STL.

Las capturas del propietario sirven para localizar los defectos y motivan las regresiones. Falta confirmar el resultado sobre sus archivos originales y medir cuánto retoque manual queda en la pieza real.

## Mejoras de edición CAD posteriores a la reparación 02

- **Coliso.** Dos centros definen el eje y un punto lateral fija el ancho. Se guarda como un único contorno cerrado en la capa `AGUJEROS`, con dos rectas y dos semicírculos. Usa el formato de polilínea con bulges existente en DXF, STL y `.vect`.
- **Recuadro.** Selecciona entidades completas y tramos completos de un contorno mayor dentro del marco. El borrado se puede deshacer en una sola operación. Si se elimina un tramo de un perfil cerrado, el resto queda abierto para volver a cerrarlo en el editor.
- **Centro de círculo.** Línea y Coliso reconocen el centro exacto al acercar el cursor y muestran una cruz con la etiqueta CENTRO. La circunferencia sigue disponible para ajustar al borde.

Se verificó en Chromium el arrastre del recuadro, borrar, deshacer y rehacer, el ajuste de Línea al centro, los tres clics del coliso y su conservación al guardar y reabrir un `.vect`. Las regresiones respaldan el recuadro mixto, la conservación de dos semicírculos en el DXF reabierto y una extrusión STL de 2,5 mm con volumen y medidas de referencia.

La entrega **Edición CAD, PRUEBA 01** es un ZIP de actualización parcial sobre la PRUEBA 03, reparación 02 de Windows (`6471cc6`). Contiene `Vectorizador.html`, `editor.js` y `mejoras.js` de `1222051`. Se verificaron las huellas SHA-256 de los recursos de origen contra el portable publicado. El actualizador verifica el contenido local, guarda copias de los tres recursos y comprueba su restauración en el flujo de Windows. El parche no requiere descargar un nuevo ejecutable.

## Edición CAD, PRUEBA 02

El propietario confirmó que el recuadro de borrado funciona. La revisión se centró en dos puntos del editor.

- El código anterior convertía el puntero suponiendo que cada píxel CSS correspondía exactamente a `devicePixelRatio` píxeles del lienzo. Ahora usa el rectángulo medido en pantalla y las dimensiones reales del lienzo. Las herramientas de dibujo muestran una cruz anclada al puntero sin ajuste y una marca diferenciada cuando se captura un punto geométrico. Se probó en Chromium con escala de dispositivo 1,25 y el lienzo reescalado en ambos ejes. Queda pendiente confirmar el resultado en la pantalla del propietario.
- El coliso muestra longitud total de extremo a extremo y diámetro de los semicírculos. Las dos cotas se pueden editar conservando el centro y el eje. Se reconoce la misma geometría en proyectos `.vect` anteriores, incluso con el orden de vértices invertido. Se verificaron el cambio de cotas en navegador, deshacer y rehacer, la reapertura del proyecto, los arcos en DXF y el volumen STL.

## Edición CAD, PRUEBA 03

Línea, Coliso y Medir reconocen el punto medio entre los centros de los dos semicírculos de un coliso. El ajuste muestra **CENTRO DEL COLISO** y mantiene la captura al borde fuera de la zona central. En el editor CAD, arrastrar con el botón derecho traslada la vista, incluida la fotografía de fondo, y conserva el borrador, el zoom y el historial de edición.

## Edición CAD, PRUEBA 04

La línea indica Horizontal o Vertical durante el dibujo y ajusta a esos ejes al acercarse, con prioridad para los puntos de ajuste exactos y la escuadra existente. Coliso muestra en directo la distancia entre centros en el primer tramo y el diámetro y la longitud total en el segundo. Medir muestra la distancia provisional entre el primer punto y el puntero, y conserva la medida fijada con el segundo clic. Se probaron los tres flujos en Chromium y pasaron las 56 regresiones. Se mantienen el ajuste posterior de cotas y el desplazamiento con botón derecho.

## Edición CAD, PRUEBA 05

La guía de alineación se aplica a Línea, al eje del Coliso, a Medir entre puntos, al radio del Círculo, al primer tramo recto de Arco y Curva y al mover un extremo de una línea. La vista previa comparte el punto calculado con el clic que lo fija. Se conservan los enganches a geometría y la escuadra existente. Rectángulo muestra las dimensiones horizontal y vertical. El coliso mantiene la orientación del eje visible en la fase del diámetro.

Se comprobaron en Chromium la medición horizontal fijada con el segundo clic, las dos fases de un coliso vertical, la guía horizontal del arco y los flujos anteriores de edición. Las 56 pruebas locales pasaron. Las pruebas de Node incluyen la prioridad de un vértice cercano al eje, las fases que definen una curva, el radio, el rectángulo y la edición del extremo de una línea.

## Edición CAD, PRUEBA 06

La cota y los avisos de enganche y escuadra se reúnen en un recuadro con renglones independientes, ajustado a los límites del lienzo. En Elegir, al arrastrar un círculo desde el centro o la circunferencia, su centro se proyecta sobre el tramo recto cercano. Un extremo o punto medio del mismo tramo conserva su prioridad. La posición fijada coincide con la previsualizada y el radio se mantiene.

Se comprobaron en Chromium dos avisos simultáneos, el arrastre por centro y por borde y el deshacer del movimiento. Las 56 regresiones locales incluyen el recuadro cerca del borde de pantalla y la proyección del centro con puntos competidores próximos.
