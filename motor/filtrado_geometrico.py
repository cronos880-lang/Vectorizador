"""Limpieza conservadora de geometría multiparte, en coordenadas métricas.

Solo suprime filamentos lineales estrechos si hay evidencia CONTRADICTORIA
en dos fotografías que cubren la misma zona. Los huecos dudosos se señalan
pero NO se eliminan ni se cambian automáticamente: pueden ser reales.
No contiene reglas para una fotografía, pieza, marca o posición específicas.
"""
from __future__ import annotations

import math
import cv2
import numpy as np


def podar_lineas_espurias(
    mascara: np.ndarray,
    pixeles_mm: float,
    observaciones: tuple[np.ndarray, np.ndarray],
    coberturas: tuple[np.ndarray, np.ndarray],
) -> tuple[np.ndarray, list[dict]]:
    """Retira únicamente los brazos largos/finos negados por la segunda vista.

    Una abertura, pestaña o nervio fino visto en ambas fotos se conserva.
    Si la segunda foto no cubre esa región, se conserva por seguridad.
    """
    if mascara.ndim != 2 or mascara.dtype != np.uint8:
        raise ValueError('Máscara de geometría inválida.')
    if not (math.isfinite(pixeles_mm) and 1 <= pixeles_mm <= 30):
        raise ValueError('La resolución métrica no es válida.')
    if len(observaciones) != 2 or len(coberturas) != 2 or any(
        x.shape != mascara.shape for x in (*observaciones, *coberturas)
    ):
        raise ValueError('Las fotografías calibradas no coinciden con el lienzo.')
    bordes, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not bordes:
        return mascara.copy(), []
    exterior = np.zeros_like(mascara)
    cv2.drawContours(exterior, [max(bordes, key=cv2.contourArea)], -1, 255, -1)

    radio = max(1, int(math.ceil(pixeles_mm * .7)))
    kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (2 * radio + 1, 2 * radio + 1))
    nucleo = cv2.morphologyEx(exterior, cv2.MORPH_OPEN, kernel)
    residuos = cv2.subtract(exterior, nucleo)
    cantidad, labels, stats, _ = cv2.connectedComponentsWithStats(residuos, 8)
    rechazados = np.zeros_like(mascara)
    incidencias: list[dict] = []

    for i in range(1, cantidad):
        x, y, w, h, area = map(int, stats[i])
        if area < 2 * pixeles_mm ** 2:
            continue
        roi = labels[y:y+h, x:x+w] == i
        coords_yx = np.column_stack(np.where(roi)).astype(np.float32)
        if len(coords_yx) < 3:
            continue
        vertices = np.column_stack((coords_yx[:, 1], coords_yx[:, 0]))
        largo, corto = sorted(cv2.minAreaRect(vertices)[1], reverse=True)
        largo, corto = max(largo, 1), max(corto, 1)
        ancho_medio = area / largo
        # Magnitudes físicas: no dependen de la resolución de la fotografía.
        if not (largo >= 8 * pixeles_mm
                and largo / corto >= 6
                and ancho_medio <= 1.5 * pixeles_mm):
            continue

        v1 = coberturas[0][y:y+h, x:x+w][roi] > 0
        v2 = coberturas[1][y:y+h, x:x+w][roi] > 0
        vistas = v1 & v2
        if np.mean(vistas) < .80:
            continue  # Sin segunda observación: NO borrar posibles detalles reales.
        p1 = observaciones[0][y:y+h, x:x+w][roi] > 0
        p2 = observaciones[1][y:y+h, x:x+w][roi] > 0
        if np.mean(p1[vistas] & p2[vistas]) > .10:
            continue  # Ambas tomas confirman un perfil estrecho verdadero.

        rechazados[y:y+h, x:x+w][roi] = 255
        incidencias.append({
            'tipo': 'prolongacion_unilateral',
            'longitud_mm': round(largo / pixeles_mm, 2),
            'anchura_media_mm': round(ancho_medio / pixeles_mm, 2),
        })

    resultado = cv2.bitwise_and(mascara, cv2.bitwise_not(rechazados))
    return resultado, incidencias


def contorno_dudoso(contorno: np.ndarray, pixeles_mm: float) -> bool:
    """Marca como dudosos brillos pequeños e irregulares sin alterar su CAD."""
    area = float(cv2.contourArea(contorno))
    if area <= 0 or area / (pixeles_mm * pixeles_mm) > 15.0:
        return False
    perimetro = float(cv2.arcLength(contorno, True))
    if perimetro <= 0:
        return False
    circularidad = 4 * math.pi * area / (perimetro * perimetro)
    convexa = cv2.convexHull(contorno)
    solidez = area / max(float(cv2.contourArea(convexa)), 1.0)
    simplificado = cv2.approxPolyDP(
        contorno, max(.3 * pixeles_mm, .03 * perimetro), True)
    poligono_limpio = len(simplificado) <= 5 and solidez >= .95
    return circularidad < .75 and solidez < .94 and not poligono_limpio
