"""Reconstrucción métrica de una pieza plana fotografiada en DOS posiciones.

Cada foto se calibra por sus propios marcadores A4 V2/V2.1; la alineación
de la PIEZA se estima por rasgos internos, no por la posición del papel.
Modo independiente de la vectorización de una sola fotografía (V2.6).
No modifica ni almacena las fotografías originales.
"""
from __future__ import annotations

import base64
import math
import cv2
import numpy as np

from motor.agujeros_adicionales import _ya_existe, recuperar_agujeros
from motor.huecos_multiparte import restaurar_huecos_sobre_papel
from motor.marcadores_a4 import PAGE_H_MM, PAGE_W_MM, calibracion_marcadores, detectar_marcadores
from motor.vectorizar import decodificar
from motor.filtrado_geometrico import contorno_dudoso, podar_lineas_espurias, tramos_plantilla
from motor.reconstruccion import ajustar_circulo, borde_hueco, evidencia_hueco, referencia_fondo

PIXELS_MM = 5.0
MAX_CANVAS_PIXELS = 12_000_000


def _mascara_pieza(gris: np.ndarray, umbral: int, marcadores=()) -> np.ndarray:
    """Aceptar la pieza aunque salga de la foto, descartando ruido y marcadores."""
    mascara = cv2.compare(gris, int(umbral), cv2.CMP_LT)
    # Se excluye únicamente la tinta de marcadores realmente visibles. Un
    # marcador oculto por la pieza no indica ausencia de material en su lugar.
    for esquinas in marcadores:
        cv2.fillConvexPoly(mascara, np.rint(esquinas).astype(np.int32), 0)
    cantidad, etiquetas, estadisticas, _ = cv2.connectedComponentsWithStats(
        mascara, connectivity=8)
    alto, ancho = gris.shape
    candidatos = []
    for i in range(1, cantidad):
        x, y, w, h, area = map(int, estadisticas[i])
        if area < max(64, int(alto * ancho * .001)):
            continue
        lados = sum((x <= 1, y <= 1, x + w >= ancho - 1, y + h >= alto - 1))
        if lados >= 3:
            continue
        candidatos.append((area, i))
    if not candidatos:
        raise ValueError('No se ha encontrado una parte de pieza suficientemente visible.')
    indice = max(candidatos)[1]
    return np.uint8(etiquetas == indice) * 255


def _preparar(foto: bytes, numero: int, umbral: int) -> dict:
    imagen = decodificar(foto)
    marcadores = detectar_marcadores(imagen)
    escala = calibracion_marcadores(imagen, found=marcadores)
    if escala.get('estado') != 'detectada':
        raise ValueError(
            f'Foto {numero}: no se puede calibrar con la plantilla A4. '
            'Se necesitan al menos tres marcadores legibles de la misma versión. '
            + escala.get('descripcion', '')
        )
    gris = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    mascara = _mascara_pieza(gris, umbral, marcadores.values())
    H = np.asarray(escala['proyectiva_automatica']['matriz'], dtype=np.float64)
    return {'imagen': imagen, 'gris': gris, 'mascara': mascara, 'H': H, 'cal': escala,
            'marcadores': tuple(marcadores.values()),
            'dudosos': _huecos_opticos_dudosos(imagen, mascara)}


def _huecos_opticos_dudosos(imagen: np.ndarray, mascara: np.ndarray) -> list[np.ndarray]:
    bordes, jerarquia = cv2.findContours(mascara, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    interiores = [i for i, h in enumerate(jerarquia[0]) if h[3] >= 0]
    if not interiores:
        return []
    exterior = max((i for i, h in enumerate(jerarquia[0]) if h[3] < 0),
                   key=lambda i: cv2.contourArea(bordes[i]))
    fondo = referencia_fondo(imagen, bordes[exterior])
    dudosos = []
    for i in interiores:
        # El contorno de OpenCV incluye parte del material adyacente.
        # Los ópticos se evalúan con el componente vacío medido.
        if jerarquia[0][i, 3] != exterior or cv2.contourArea(bordes[i]) < 12:
            continue
        medicion = borde_hueco(mascara, bordes[i])
        if medicion is not None and evidencia_hueco(imagen, medicion[0], fondo) != 'compatible':
            dudosos.append(medicion[0])
    return dudosos


def _mascara_para_rasgos(foto: dict) -> np.ndarray:
    bordes, _ = cv2.findContours(foto['mascara'], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    silueta = np.zeros_like(foto['mascara'])
    cv2.drawContours(silueta, bordes, -1, 255, cv2.FILLED)
    for esquinas in foto.get('marcadores', ()):
        cv2.fillConvexPoly(silueta, np.rint(esquinas).astype(np.int32), 0)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    return cv2.erode(silueta, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)


def _ajuste_rigido(origen: np.ndarray, destino: np.ndarray) -> np.ndarray:
    """Ajuste ortogonal por mínimos cuadrados que conserva las distancias A4."""
    centro0 = origen.mean(axis=0)
    centro1 = destino.mean(axis=0)
    u, _, vt = np.linalg.svd((origen - centro0).T @ (destino - centro1))
    signo = np.linalg.det(vt.T @ u.T)
    rotacion = vt.T @ np.diag([1., np.sign(signo)]) @ u.T
    return np.column_stack((rotacion, centro1 - rotacion @ centro0))


def _alinear_pieza(a: dict, b: dict) -> tuple[np.ndarray, int, float]:
    """Corresponder rasgos de la pieza y comprobar una unión rígida métrica."""
    if not hasattr(cv2, 'SIFT_create'):
        raise ValueError('El OpenCV instalado no dispone de SIFT para unir fotografías.')
    detector = cv2.SIFT_create(nfeatures=6500, contrastThreshold=.01)
    k1, d1 = detector.detectAndCompute(a['gris'], _mascara_para_rasgos(a))
    k2, d2 = detector.detectAndCompute(b['gris'], _mascara_para_rasgos(b))
    if d1 is None or d2 is None or min(len(d1), len(d2)) < 2:
        raise ValueError('No hay suficientes detalles comunes para alinear las dos fotografías.')
    matcher = cv2.BFMatcher(cv2.NORM_L2)
    parejas = matcher.knnMatch(d1, d2, k=2)
    inversas = {
        (p.trainIdx, p.queryIdx) for p, q in matcher.knnMatch(d2, d1, k=2)
        if p.distance < .75 * q.distance
    }
    buenos = sorted(
        (p for p, q in parejas
         if p.distance < .75 * q.distance and (p.queryIdx, p.trainIdx) in inversas),
        key=lambda p: p.distance,
    )
    # SIFT puede duplicar una posición con varias orientaciones. Cada
    # ubicación debe contar una sola vez para validar la unión.
    usados1, usados2 = set(), set()
    origen, destino = [], []
    for pareja in buenos:
        p1, p2 = k1[pareja.queryIdx].pt, k2[pareja.trainIdx].pt
        if p1 in usados1 or p2 in usados2:
            continue
        usados1.add(p1)
        usados2.add(p2)
        origen.append(p1)
        destino.append(p2)
    if len(origen) < 9:
        raise ValueError('Las fotos no comparten suficientes detalles de la pieza.')
    origen = np.asarray(origen, dtype=np.float64)
    destino = np.asarray(destino, dtype=np.float64)
    mm1 = cv2.perspectiveTransform(origen.reshape(-1, 1, 2), a['H']).reshape(-1, 2)
    mm2 = cv2.perspectiveTransform(destino.reshape(-1, 1, 2), b['H']).reshape(-1, 2)
    T, inliers = cv2.estimateAffinePartial2D(
        mm2, mm1, method=cv2.RANSAC, ransacReprojThreshold=1.0,
        maxIters=10000, confidence=.999)
    if T is None or inliers is None:
        raise ValueError('La alineación no es geométricamente consistente.')
    indices = np.flatnonzero(inliers.ravel())
    if len(indices) < 9 or len(indices) < len(origen) * .14:
        raise ValueError('Coincidencias insuficientes para unir las partes con seguridad.')
    escala = math.hypot(T[0, 0], T[1, 0])
    if not .97 <= escala <= 1.03:
        raise ValueError('Las escalas entre fotos difieren más del 3 %. Repite las tomas.')
    coincidencias = mm1[indices] - mm1[indices].mean(axis=0)
    _, _, ejes = np.linalg.svd(coincidencias, full_matrices=False)
    largo, ancho = np.ptp(coincidencias @ ejes.T, axis=0)
    if largo < 18 or ancho < 5:
        raise ValueError('Las coincidencias están demasiado concentradas: se necesita más solape.')
    # La similitud detecta discrepancias entre calibraciones. El resultado
    # exportado utiliza solo rotación y traslación en los mm ya calibrados.
    T = _ajuste_rigido(mm2[indices], mm1[indices])
    estimados = cv2.transform(mm2[indices].reshape(-1, 1, 2), T).reshape(-1, 2)
    error = float(np.sqrt(np.mean(np.sum((estimados - mm1[indices]) ** 2, axis=1))))
    if not math.isfinite(error) or error > .70:
        raise ValueError('Error de unión demasiado grande; mejora el enfoque y el solape.')
    return np.vstack((T, [0., 0., 1.])), len(indices), error


def _distancia_firmada(mascara: np.ndarray) -> np.ndarray:
    interior = cv2.distanceTransform(mascara, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    interior -= cv2.distanceTransform(
        cv2.bitwise_not(mascara), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    return interior


def _fusionar_vistas(
    mascaras: tuple[np.ndarray, np.ndarray],
    coberturas: tuple[np.ndarray, np.ndarray],
    tolerancia: float,
) -> np.ndarray:
    """Reconciliar bordes coincidentes sin cortar las zonas de una sola vista."""
    unida = cv2.bitwise_or(*mascaras)
    diferencia = cv2.bitwise_xor(*mascaras)
    comun = cv2.bitwise_and(*coberturas) > 0
    contraste = (diferencia > 0) & comun
    if not contraste.any():
        return unida

    distancia1, distancia2 = map(_distancia_firmada, mascaras)
    proximos = (np.abs(distancia1) <= tolerancia) & (np.abs(distancia2) <= tolerancia)
    # Una discrepancia grande o cercana al recorte puede ser una extensión
    # conectada de la pieza. Conservar también su conexión con el solape.
    discrepancia_lejana = (diferencia > 0) & ~(proximos & comun)
    radio = math.ceil(tolerancia)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radio + 1,) * 2)
    junto_a_discrepancia = cv2.dilate(discrepancia_lejana.astype(np.uint8), kernel) > 0
    revisar = contraste & proximos & ~junto_a_discrepancia
    unida[revisar & (distancia1 + distancia2 < 0)] = 0
    return unida


def _aislar_pieza_unida(mascara: np.ndarray) -> tuple[np.ndarray, int]:
    """Descarta motas aisladas sin ocultar una segunda región de pieza."""
    cantidad, etiquetas, stats, _ = cv2.connectedComponentsWithStats(
        mascara, connectivity=8)
    if cantidad < 2:
        raise ValueError('No se obtuvo una silueta cerrada después de unir las fotos.')
    if cantidad == 2:
        return mascara, 0
    areas = stats[1:, cv2.CC_STAT_AREA]
    principal = int(np.argmax(areas))
    restos = np.delete(areas, principal)
    mm2 = PIXELS_MM**2
    if restos.max() > 2 * mm2 or restos.sum() > min(12 * mm2, .004 * areas[principal]):
        raise ValueError(
            'La unión deja regiones separadas de tamaño apreciable. '
            'Ajusta el contraste o comprueba el solape de las dos fotos.'
        )
    return cv2.compare(etiquetas, principal + 1, cv2.CMP_EQ), len(restos)


def _componer_fotos(imagenes: tuple[np.ndarray, np.ndarray],
                   coberturas: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    """Escoge la vista más alejada de su recorte, sin transparencia ni máscara CAD."""
    distancias = tuple(cv2.distanceTransform(c, cv2.DIST_L2, cv2.DIST_MASK_3)
                       for c in coberturas)
    elegir_segunda = cv2.compare(distancias[1], distancias[0], cv2.CMP_GT)
    foto = cv2.copyTo(imagenes[1], elegir_segunda, imagenes[0].copy())
    foto[cv2.bitwise_or(*coberturas) == 0] = (245, 245, 245)
    return foto


def _recuperados_en_vista(imagen: np.ndarray, mascara: np.ndarray):
    bordes, jerarquia = cv2.findContours(mascara, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if jerarquia is None:
        return []
    jerarquia = jerarquia[0]
    exterior = max((i for i, h in enumerate(jerarquia) if h[3] < 0),
                   key=lambda i: cv2.contourArea(bordes[i]))
    # Excluir las perforaciones ya detectadas en esta vista al buscar candidatos.
    contornos = [{'tipo': 'exterior', 'puntos': bordes[exterior].reshape(-1, 2).tolist()}]
    contornos.extend({'tipo': 'interior', 'puntos': borde.reshape(-1, 2).tolist()}
                     for borde, h in zip(bordes, jerarquia)
                     if h[3] == exterior and len(borde) >= 3)
    vector = recuperar_agujeros(imagen, {'contornos': contornos})
    return [c for c in vector['contornos'] if c.get('origen_deteccion') == 'recuperado']


def _confirmar_recuperados(
    imagenes: tuple[np.ndarray, np.ndarray],
    mascaras: tuple[np.ndarray, np.ndarray],
    error_mm: float,
) -> list[dict]:
    # Buscar en cada foto por su cuenta para evitar candidatos generados en la costura.
    primero, segundo = tuple(_recuperados_en_vista(i, m) for i, m in zip(imagenes, mascaras))
    tolerancia = min(3.5, max(1.5, 2 * error_mm * PIXELS_MM))
    resultado = []
    for candidato in primero:
        circulo = candidato['circulo']
        origen, radio = np.asarray(circulo['centro_px']), circulo['radio_px']
        compatibles = [
            (float(np.linalg.norm(origen - c['circulo']['centro_px'])), i, c)
            for i, c in enumerate(segundo)
            if abs(c['circulo']['radio_px'] - radio) <= max(1., radio * .18)
        ]
        if not compatibles:
            continue
        distancia, i, coincidencia = min(compatibles, key=lambda match: match[0])
        if distancia > tolerancia:
            continue
        segundo.pop(i)
        destino = coincidencia['circulo']['centro_px']
        centro = (origen + destino) / 2
        radio_medio = (radio + coincidencia['circulo']['radio_px']) / 2
        puntos = (np.asarray(candidato['puntos']) - origen) * (radio_medio / radio) + centro
        resultado.append({
            'tipo': 'interior', 'puntos': puntos.tolist(),
            'area_px2': round(math.pi * radio_medio ** 2, 2),
            'origen_deteccion': 'recuperado',
            'circulo': {'centro_px': centro.tolist(), 'radio_px': radio_medio},
        })
    return resultado


def _papel_proyectado(matriz: np.ndarray, cobertura: np.ndarray) -> np.ndarray:
    esquinas = np.array([[0., 0.], [PAGE_W_MM, 0.],
                         [PAGE_W_MM, PAGE_H_MM], [0., PAGE_H_MM]], np.float64)
    proyeccion = cv2.perspectiveTransform(esquinas.reshape(-1, 1, 2), matriz)
    papel = np.zeros_like(cobertura)
    cv2.fillConvexPoly(papel, np.rint(proyeccion).astype(np.int32), 255)
    return cv2.bitwise_and(papel, cobertura)


def _canvas(a: dict, b: dict, T: np.ndarray, error_mm: float = 0., *, recuperar: bool = False):
    matrices = (a['H'], T @ b['H'])
    puntos = []
    for foto, matriz in zip((a, b), matrices):
        contornos, _ = cv2.findContours(
            foto['mascara'], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        extremos = np.concatenate(contornos).astype(np.float64)
        puntos.extend(cv2.perspectiveTransform(
            extremos.reshape(-1, 1, 2), matriz).reshape(-1, 2))
    bordes = np.asarray(puntos)
    if not np.isfinite(bordes).all():
        raise ValueError('La perspectiva de las fotos no produce un plano de trabajo válido.')
    inferior = bordes.min(axis=0) - 7.
    superior = bordes.max(axis=0) + 7.
    wh = np.ceil((superior - inferior) * PIXELS_MM).astype(int)
    ancho, alto = map(int, wh)
    if (ancho <= 0 or alto <= 0 or ancho > 5000 or alto > 5000
            or ancho * alto > MAX_CANVAS_PIXELS):
        raise ValueError('La unión excede el tamaño de trabajo permitido.')
    ajuste = np.array([
        [PIXELS_MM, 0, -inferior[0] * PIXELS_MM],
        [0, PIXELS_MM, -inferior[1] * PIXELS_MM],
        [0, 0, 1],
    ], dtype=np.float64)
    mascaras = tuple(
        cv2.compare(cv2.warpPerspective(x['mascara'], ajuste @ H, (ancho, alto),
                                        flags=cv2.INTER_LINEAR), 127, cv2.CMP_GT)
        for x, H in zip((a, b), matrices)
    )
    # La falta de primer plano cerca de un borde de foto no demuestra
    # ausencia de material. Se reserva 1 mm de margen como zona no evaluable.
    radio = math.ceil(PIXELS_MM)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radio + 1,) * 2)
    coberturas_foto = tuple(
        cv2.warpPerspective(np.full(x['mascara'].shape, 255, np.uint8),
                            ajuste @ H, (ancho, alto), flags=cv2.INTER_NEAREST)
        for x, H in zip((a, b), matrices)
    )
    coberturas = tuple(cv2.erode(c, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0)
                       for c in coberturas_foto)
    coincidente = np.count_nonzero(cv2.bitwise_and(*mascaras))
    total = np.count_nonzero(cv2.bitwise_or(*mascaras))
    if total < 1000 or coincidente / total < .20 or coincidente / total > .96:
        raise ValueError('Las fotografías no muestran dos partes complementarias de la misma pieza.')
    tolerancia = PIXELS_MM * max(.4, min(.8, 2 * error_mm))
    unida = _fusionar_vistas(mascaras, coberturas, tolerancia)
    marcos = (ajuste, ajuste @ T)
    tramos = tramos_plantilla(a.get('cal', {}).get('plantilla', ''))
    lineas = tuple(
        cv2.perspectiveTransform(tramos.reshape(-1, 1, 2), marco).reshape(-1, 2, 2)
        if len(tramos) else None
        for marco in marcos
    )
    # El filtro tiene acceso a las observaciones de cada cámara antes de
    # fusionar. No se aplica apertura ni cierre a la geometría resultante.
    unida, filamentos = podar_lineas_espurias(
        unida, PIXELS_MM, mascaras, coberturas, lineas_plantilla=lineas)
    papeles = tuple(_papel_proyectado(marco, c) for marco, c in zip(marcos, coberturas))
    unida, huecos_papel = restaurar_huecos_sobre_papel(
        unida, mascaras, coberturas, papeles, PIXELS_MM)
    dudosos = np.zeros_like(unida)
    for foto, H in zip((a, b), matrices):
        for borde in foto.get('dudosos', ()):
            proyeccion = cv2.perspectiveTransform(borde.astype(np.float64), ajuste @ H)
            if np.isfinite(proyeccion).all():
                cv2.drawContours(dudosos, [np.rint(proyeccion).astype(np.int32)],
                                 -1, 255, cv2.FILLED)
    fotos = tuple(
        cv2.warpPerspective(foto['imagen'], ajuste @ H, (ancho, alto),
                            flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        for foto, H in zip((a, b), matrices)
    )
    mosaico = _componer_fotos(fotos, coberturas_foto)
    recuperados = []
    if recuperar:
        # La extensión de píxeles durante la interpolación solo asegura
        # muestras válidas junto al borde de la toma.
        for foto, cobertura in zip(fotos, coberturas_foto):
            foto[cobertura == 0] = (245, 245, 245)
        recuperados = _confirmar_recuperados(fotos, mascaras, error_mm)
    return unida, coincidente / total, filamentos, dudosos, mosaico, recuperados, huecos_papel


def _contornos(mascara: np.ndarray, dudosos: np.ndarray | None = None) -> list[dict]:
    bordes, jerarquia = cv2.findContours(
        mascara, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if jerarquia is None:
        raise ValueError('No se obtuvo una silueta cerrada después de unir las fotos.')
    jerarquia = jerarquia[0]
    exterior = [i for i, h in enumerate(jerarquia) if h[3] < 0]
    if len(exterior) != 1:
        raise ValueError('Las dos fotos no forman una sola pieza conectada.')
    indices = [exterior[0]] + [
        i for i, h in enumerate(jerarquia)
        if h[3] == exterior[0] and cv2.contourArea(bordes[i]) >= 8.]
    resultado = []
    for i in indices:
        curva = bordes[i]
        muestras = None
        if i != exterior[0]:
            medicion = borde_hueco(mascara, curva)
            if medicion is None:
                continue
            curva, muestras = medicion
        aprox = cv2.approxPolyDP(curva, .60, True).reshape(-1, 2)
        if len(aprox) < 3 and muestras is not None:
            continue
        if len(aprox) < 3 or len(aprox) > 40000:
            raise ValueError('Un contorno no admite una geometría CAD válida.')
        item = {
            'tipo': 'exterior' if i == exterior[0] else 'interior',
            'puntos': aprox.astype(float).tolist(),
            'borde_px': curva.reshape(-1, 2).tolist(),
            'area_px2': round(float(cv2.contourArea(curva)), 2),
        }
        if muestras is not None:
            item['muestras_hueco_px'] = muestras.tolist()
            optico = False
            if dudosos is not None:
                x, y, ancho, alto = cv2.boundingRect(curva)
                region = np.zeros((alto, ancho), np.uint8)
                cv2.drawContours(region, [curva - np.array([x, y], np.int32)],
                                 -1, 1, cv2.FILLED)
                optico = np.mean(dudosos[y:y+alto, x:x+ancho][region > 0] > 0) >= .6
            if optico or contorno_dudoso(curva, PIXELS_MM):
                item['revision_recomendada'] = True
                item['motivo_revision'] = ('El fondo del hueco difiere en al menos una toma.'
                                           if optico else 'Hueco pequeño e irregular.')
            circulo = ajustar_circulo(muestras, 1.)
            if circulo is not None:
                centro, radio = circulo
                item['circulo'] = {'centro_px': centro.tolist(), 'radio_px': radio}
        resultado.append(item)
        if len(resultado) > 100:
            raise ValueError('Demasiados huecos detectados. Ajusta el contraste y revisa la textura.')
    return resultado


def unir_dos_fotos(
    foto1: bytes, foto2: bytes, umbral: int = 120, *, recuperar: bool = False,
) -> dict:
    if not isinstance(umbral, int) or not 70 <= umbral <= 170:
        raise ValueError('Contraste de unión fuera de rango (70-170).')
    a = _preparar(foto1, 1, umbral)
    b = _preparar(foto2, 2, umbral)
    if a['cal']['plantilla'] != b['cal']['plantilla']:
        raise ValueError('Ambas fotografías deben utilizar la misma versión de plantilla A4.')
    T, coincidencias, error = _alinear_pieza(a, b)
    a.pop('gris')
    b.pop('gris')
    mascara, cobertura, filamentos, marcas_opticas, mosaico, candidatos, huecos_papel = _canvas(
        a, b, T, error, recuperar=recuperar)
    mascara, motas = _aislar_pieza_unida(mascara)
    loops = _contornos(mascara, marcas_opticas)
    exterior = np.asarray(loops[0]['puntos'], np.float32)
    recuperados = 0
    for candidato in candidatos:
        if len(loops) >= 100:
            break
        (cx, cy), r = candidato['circulo']['centro_px'], candidato['circulo']['radio_px']
        if (cv2.pointPolygonTest(exterior, (cx, cy), True) < 1.90 * r + 1.5
                or _ya_existe({'contornos': loops}, cx, cy, r)):
            continue
        loops.append(candidato)
        cv2.circle(mascara, (round(cx), round(cy)), round(r), 0, cv2.FILLED)
        recuperados += 1
    dudosos = sum(bool(x.get('revision_recomendada')) for x in loops)
    fondo = np.where(mascara > 0, 30, 250).astype(np.uint8)
    fondo = cv2.cvtColor(fondo, cv2.COLOR_GRAY2BGR)
    ok, png = cv2.imencode('.png', fondo, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    ok_foto, jpeg = cv2.imencode('.jpg', mosaico, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not (ok and ok_foto):
        raise ValueError('No se pudo crear la vista unificada.')
    data_url = 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
    foto_url = 'data:image/jpeg;base64,' + base64.b64encode(jpeg).decode('ascii')
    ys, xs = np.nonzero(mascara)
    return {
        'contornos': loops, 'silueta_png': data_url,
        # Nombre histórico de la respuesta. El formato real figura en la URL.
        'imagen_png': foto_url,
        'bbox_px': [int(xs.min()), int(ys.min()),
                    int(xs.max()-xs.min()+1), int(ys.max()-ys.min()+1)],
        'ancho_imagen': int(mascara.shape[1]),
        'alto_imagen': int(mascara.shape[0]),
        'modo': 'multiparte', 'origen_multiparte': True,
        'umbral': umbral, 'recorte': None, 'recuperar': recuperar,
        'agujeros_recuperados': recuperados,
        'calibracion': {
            'estado': 'detectada', 'metodo': 'union_metrica_dos_fotos',
            'px_mm_x': PIXELS_MM, 'px_mm_y': PIXELS_MM,
            'afin_automatica': None, 'proyectiva_automatica': None,
            'descripcion': (
                f'Dos fotografías calibradas con plantilla {a["cal"]["plantilla"]}. '
                f'{coincidencias} coincidencias; error de unión {error:.2f} mm.'),
        },
        'diagnostico': {
            'pieza_detectada': True, 'escala_disponible': True, 'codigo': 'REVISION',
            'mensaje': ('Pieza multiparte unificada. Comprueba visualmente perímetro, '
                        'agujeros, letras/texturas y cotas antes de exportar o fabricar. '
                        f'Error de alineación {error:.2f} mm (no es el error dimensional real). '
                        f'Prolongaciones falsas eliminadas: {len(filamentos)}. '
                        f'Huecos reconciliados sobre papel: {huecos_papel}. '
                        f'Huecos a revisar: {dudosos}.'),
            'solucion': 'Corrige los contornos en Editar CAD si hay agujeros o trazos espurios.',
        },
        'union': {
            'coincidencias': coincidencias, 'error_alineacion_mm': round(error, 3),
            'prolongaciones_descartadas': len(filamentos),
            'motas_aisladas_descartadas': motas,
            'huecos_papel_reconciliados': huecos_papel,
            'huecos_revision': dudosos,
            'cobertura_comun': round(float(cobertura), 4),
            'ancho_aproximado_mm': round((xs.max()-xs.min()) / PIXELS_MM, 2),
            'alto_aproximado_mm': round((ys.max()-ys.min()) / PIXELS_MM, 2),
        },
        'aviso': 'Unión automática provisional; no sustituye la comprobación física.',
    }
