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

from motor.marcadores_a4 import calibracion_marcadores, detectar_marcadores
from motor.vectorizar import decodificar
from motor.filtrado_geometrico import podar_lineas_espurias, contorno_dudoso

PIXELS_MM = 5.0
MAX_CANVAS_PIXELS = 12_000_000


def _mascara_pieza(gris: np.ndarray, umbral: int) -> np.ndarray:
    """Aceptar la pieza aunque salga de la foto, descartando ruido y marcadores."""
    limite = max(70, min(115, int(umbral) - 35))
    mascara = np.uint8(cv2.GaussianBlur(gris, (3, 3), 0) < limite) * 255
    mascara = cv2.morphologyEx(
        mascara, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    cantidad, etiquetas, estadisticas, _ = cv2.connectedComponentsWithStats(mascara, 8)
    alto, ancho = gris.shape
    candidatos = []
    for i in range(1, cantidad):
        x, y, w, h, area = map(int, estadisticas[i])
        if area < max(4000, int(alto * ancho * .025)):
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
    mascara = _mascara_pieza(gris, umbral)
    H = np.asarray(escala['proyectiva_automatica']['matriz'], dtype=np.float64)
    return {'gris': gris, 'mascara': mascara, 'H': H, 'cal': escala}


def _alinear_pieza(a: dict, b: dict) -> tuple[np.ndarray, int, float]:
    """RANSAC en MILÍMETROS, con rasgos SOLO de la pieza y control de escala."""
    if not hasattr(cv2, 'SIFT_create'):
        raise ValueError('El OpenCV instalado no dispone de SIFT para unir fotografías.')
    detector = cv2.SIFT_create(nfeatures=6500, contrastThreshold=.01)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    k1, d1 = detector.detectAndCompute(
        a['gris'], cv2.erode(a['mascara'], kernel))
    k2, d2 = detector.detectAndCompute(
        b['gris'], cv2.erode(b['mascara'], kernel))
    if d1 is None or d2 is None:
        raise ValueError('No hay suficientes detalles comunes para alinear las dos fotografías.')
    parejas = cv2.BFMatcher(cv2.NORM_L2).knnMatch(d1, d2, k=2)
    buenos = [p for p, q in parejas if p.distance < .75 * q.distance]
    if len(buenos) < 9:
        raise ValueError('Las fotos no comparten suficientes detalles de la pieza.')
    origen = np.float32([k1[m.queryIdx].pt for m in buenos])
    destino = np.float32([k2[m.trainIdx].pt for m in buenos])
    mm1 = cv2.perspectiveTransform(origen.reshape(-1, 1, 2), a['H']).reshape(-1, 2)
    mm2 = cv2.perspectiveTransform(destino.reshape(-1, 1, 2), b['H']).reshape(-1, 2)
    T, inliers = cv2.estimateAffinePartial2D(
        mm2, mm1, method=cv2.RANSAC, ransacReprojThreshold=1.0,
        maxIters=10000, confidence=.999)
    if T is None or inliers is None:
        raise ValueError('La alineación no es geométricamente consistente.')
    indices = np.flatnonzero(inliers.ravel())
    if len(indices) < 9 or len(indices) < len(buenos) * .14:
        raise ValueError('Coincidencias insuficientes para unir las partes con seguridad.')
    escala = math.hypot(T[0, 0], T[1, 0])
    if not .97 <= escala <= 1.03:
        raise ValueError('Las escalas entre fotos difieren más del 3 %. Repite las tomas.')
    if min(np.ptp(mm1[indices], axis=0)) < 18:
        raise ValueError('Las coincidencias están demasiado concentradas: se necesita más solape.')
    estimados = cv2.transform(mm2[indices].reshape(-1, 1, 2), T).reshape(-1, 2)
    error = float(np.sqrt(np.mean(np.sum((estimados - mm1[indices]) ** 2, axis=1))))
    if not math.isfinite(error) or error > .70:
        raise ValueError('Error de unión demasiado grande; mejora el enfoque y el solape.')
    return np.vstack((T, [0., 0., 1.])), len(indices), error


def _canvas(a: dict, b: dict, T: np.ndarray):
    matrices = (a['H'], T @ b['H'])
    puntos = []
    for foto, matriz in zip((a, b), matrices):
        ys, xs = np.nonzero(foto['mascara'])
        extremos = np.array([
            [xs.min(), ys.min()], [xs.max(), ys.min()],
            [xs.max(), ys.max()], [xs.min(), ys.max()],
        ], dtype=np.float64)
        puntos.extend(cv2.perspectiveTransform(
            extremos.reshape(-1, 1, 2), matriz).reshape(-1, 2))
    bordes = np.asarray(puntos)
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
    máscaras = [
        cv2.warpPerspective(x['mascara'], ajuste @ H, (ancho, alto),
                            flags=cv2.INTER_NEAREST)
        for x, H in zip((a, b), matrices)
    ]
    coberturas = [
        cv2.warpPerspective(np.full(x['gris'].shape, 255, np.uint8),
                            ajuste @ H, (ancho, alto), flags=cv2.INTER_NEAREST)
        for x, H in zip((a, b), matrices)
    ]
    coincidente = np.count_nonzero(cv2.bitwise_and(*máscaras))
    total = np.count_nonzero(cv2.bitwise_or(*máscaras))
    if total < 1000 or coincidente / total < .20 or coincidente / total > .96:
        raise ValueError('Las fotografías no muestran dos partes complementarias de la misma pieza.')
    unida = cv2.bitwise_or(*máscaras)
    # Primero rellenar solo poros ópticos <1 mm y después eliminar hilos
    # o líneas de la mesa <1 mm, sin redondear intencionadamente esquinas.
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    unida = cv2.morphologyEx(unida, cv2.MORPH_CLOSE, k5)
    unida = cv2.morphologyEx(unida, cv2.MORPH_OPEN, k5)
    n, etiquetas, estadisticas, _ = cv2.connectedComponentsWithStats(unida, 8)
    indice = 1 + np.argmax(estadisticas[1:, cv2.CC_STAT_AREA])
    unida = np.uint8(etiquetas == indice) * 255
    # Podar SOLO las ramificaciones lineales negadas por otra fotografía
    # que realmente cubra la zona: nunca recortar perfiles sin evidencia.
    unida, filamentos = podar_lineas_espurias(
        unida, PIXELS_MM, tuple(máscaras), tuple(coberturas))
    return unida, coincidente / total, filamentos


def _contornos(mascara: np.ndarray) -> list[dict]:
    bordes, jerarquia = cv2.findContours(
        mascara, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if jerarquia is None:
        raise ValueError('No se obtuvo una silueta cerrada después de unir las fotos.')
    jerarquia = jerarquia[0]
    exterior = [i for i, h in enumerate(jerarquia) if h[3] < 0]
    if len(exterior) != 1:
        raise ValueError('Las dos fotos no forman una sola pieza conectada.')
    indices = [exterior[0]] + [
        i for i, h in enumerate(jerarquia)
        if h[3] == exterior[0] and cv2.contourArea(bordes[i]) >= 25.]
    if len(indices) > 100:
        raise ValueError('Demasiados huecos detectados. Ajusta el contraste y revisa la textura.')
    resultado = []
    for i in indices:
        curva = bordes[i]
        aprox = cv2.approxPolyDP(curva, .60, True).reshape(-1, 2)
        if len(aprox) < 3 or len(aprox) > 40000:
            raise ValueError('Un contorno no admite una geometría CAD válida.')
        item = {
            'tipo': 'exterior' if i == exterior[0] else 'interior',
            'puntos': aprox.astype(float).tolist(),
            'area_px2': round(float(cv2.contourArea(curva)), 2),
        }
        if i != exterior[0]:
            if contorno_dudoso(curva, PIXELS_MM):
                item['revision_recomendada'] = True
                item['motivo_revision'] = ('Hueco pequeño e irregular: podría ser '
                                          'un reflejo o un detalle de la superficie.')
            perimetro = cv2.arcLength(curva, True)
            area = float(cv2.contourArea(curva))
            (cx, cy), radio = cv2.minEnclosingCircle(curva)
            if perimetro > 0 and 4 <= radio <= 250 and area > 40:
                circularidad = 4 * math.pi * area / (perimetro ** 2)
                dist = np.linalg.norm(curva.reshape(-1, 2) - [cx, cy], axis=1)
                if circularidad > .82 and np.std(dist) / radio < .055:
                    item['circulo'] = {'centro_px': [float(cx), float(cy)],
                                       'radio_px': float(np.mean(dist))}
        resultado.append(item)
    return resultado


def unir_dos_fotos(foto1: bytes, foto2: bytes, umbral: int = 120) -> dict:
    if not isinstance(umbral, int) or not 70 <= umbral <= 170:
        raise ValueError('Contraste de unión fuera de rango (70-170).')
    a = _preparar(foto1, 1, umbral)
    b = _preparar(foto2, 2, umbral)
    if a['cal']['plantilla'] != b['cal']['plantilla']:
        raise ValueError('Ambas fotografías deben utilizar la misma versión de plantilla A4.')
    T, coincidencias, error = _alinear_pieza(a, b)
    mascara, cobertura, filamentos = _canvas(a, b, T)
    loops = _contornos(mascara)
    dudosos = sum(bool(x.get('revision_recomendada')) for x in loops)
    fondo = np.where(mascara > 0, 30, 250).astype(np.uint8)
    fondo = cv2.cvtColor(fondo, cv2.COLOR_GRAY2BGR)
    ok, png = cv2.imencode('.png', fondo, [cv2.IMWRITE_PNG_COMPRESSION, 6])
    if not ok:
        raise ValueError('No se pudo crear la vista unificada.')
    data_url = 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')
    ys, xs = np.nonzero(mascara)
    return {
        'contornos': loops, 'silueta_png': data_url, 'imagen_png': data_url,
        'bbox_px': [int(xs.min()), int(ys.min()),
                    int(xs.max()-xs.min()+1), int(ys.max()-ys.min()+1)],
        'ancho_imagen': int(mascara.shape[1]),
        'alto_imagen': int(mascara.shape[0]),
        'modo': 'multiparte', 'origen_multiparte': True,
        'umbral': umbral, 'recorte': None, 'agujeros_recuperados': 0,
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
                        f'Huecos pequeños a revisar: {dudosos}.'),
            'solucion': 'Corrige los contornos en Editar CAD si hay agujeros o trazos espurios.',
        },
        'union': {
            'coincidencias': coincidencias, 'error_alineacion_mm': round(error, 3),
            'prolongaciones_descartadas': len(filamentos),
            'huecos_revision': dudosos,
            'cobertura_comun': round(float(cobertura), 4),
            'ancho_aproximado_mm': round((xs.max()-xs.min()) / PIXELS_MM, 2),
            'alto_aproximado_mm': round((ys.max()-ys.min()) / PIXELS_MM, 2),
        },
        'aviso': 'Unión automática provisional; no sustituye la comprobación física.',
    }
