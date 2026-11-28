"""Limpieza conservadora de geometría multiparte, en coordenadas métricas.

Busca prolongaciones exteriores locales y exige que la otra fotografía
muestre fondo en la misma zona. Las máscaras auxiliares no sustituyen la
silueta original. Los huecos dudosos se indican para revisión.
"""
from __future__ import annotations

import math
import cv2
import numpy as np


def _exterior(mascara: np.ndarray) -> np.ndarray:
    bordes, _ = cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    exterior = np.zeros_like(mascara)
    cv2.drawContours(exterior, bordes, -1, 255, cv2.FILLED)
    return exterior


def _topologia(mascara: np.ndarray) -> tuple[int, int]:
    _, jerarquia = cv2.findContours(mascara, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if jerarquia is None:
        return 0, 0
    interiores = int(np.count_nonzero(jerarquia[0, :, 3] >= 0))
    return len(jerarquia[0]) - interiores, interiores


def _recorte_corroborado(
    semilla: np.ndarray,
    distancia_px: int,
    x: int,
    y: int,
    vistas: np.ndarray,
    pieza: np.ndarray,
    presente: np.ndarray,
    ausente: np.ndarray,
) -> tuple[tuple[slice, slice], np.ndarray] | None:
    """Recupera la base si es visible en las dos vistas y está bien delimitada."""
    h, w = semilla.shape
    y0, y1 = max(y-distancia_px, 0), min(y+h+distancia_px, pieza.shape[0])
    x0, x1 = max(x-distancia_px, 0), min(x+w+distancia_px, pieza.shape[1])
    caja = np.s_[y0:y1, x0:x1]
    diferencia = np.uint8(presente[caja] & ~ausente[caja] & (pieza[caja] > 0))
    _, etiquetas = cv2.connectedComponents(diferencia, connectivity=8)
    etiquetas_semilla = etiquetas[y-y0:y-y0+h, x-x0:x-x0+w][semilla]
    componente = np.isin(etiquetas, np.unique(etiquetas_semilla[etiquetas_semilla > 0]))
    if not np.all(vistas[caja][componente]):
        return None
    if (np.any(componente[0]) or np.any(componente[-1])
            or np.any(componente[:, 0]) or np.any(componente[:, -1])
            or np.count_nonzero(componente) > 2 * np.count_nonzero(semilla)):
        return np.s_[y:y+h, x:x+w], semilla
    return caja, componente


def podar_lineas_espurias(
    mascara: np.ndarray,
    pixeles_mm: float,
    observaciones: tuple[np.ndarray, np.ndarray],
    coberturas: tuple[np.ndarray, np.ndarray],
) -> tuple[np.ndarray, list[dict]]:
    """Retira filamentos y salientes locales con evidencia en ambas vistas."""
    if mascara.ndim != 2 or mascara.dtype != np.uint8:
        raise ValueError('Máscara de geometría inválida.')
    if not (math.isfinite(pixeles_mm) and 1 <= pixeles_mm <= 30):
        raise ValueError('La resolución métrica no es válida.')
    if len(observaciones) != 2 or len(coberturas) != 2 or any(
        x.shape != mascara.shape for x in (*observaciones, *coberturas)
    ):
        raise ValueError('Las fotografías calibradas no coinciden con el lienzo.')

    exterior = _exterior(mascara)
    # Un agujero, reflejo o inserto interior de una observación no equivale
    # a fondo exterior y no debe servir como evidencia para recortar.
    primera, segunda = (_exterior(np.uint8(obs > 0)) > 0 for obs in observaciones)
    vistas = (coberturas[0] > 0) & (coberturas[1] > 0)
    rechazados = np.zeros_like(mascara)
    incidencias: list[dict] = []

    # La primera apertura propone filamentos. La segunda permite descubrir
    # salientes más cortos y gruesos. Solo se alteran residuos corroborados.
    for radio_mm in (.7, 2.7):
        radio = max(1, int(math.ceil(pixeles_mm * radio_mm)))
        kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (2 * radio + 1, 2 * radio + 1))
        nucleo = cv2.morphologyEx(exterior, cv2.MORPH_OPEN, kernel)
        residuos = cv2.subtract(exterior, nucleo)
        cantidad, etiquetas, stats, _ = cv2.connectedComponentsWithStats(
            residuos, connectivity=8)

        for i in range(1, cantidad):
            x, y, w, h, area = map(int, stats[i])
            if area < max(4, 1.25 * pixeles_mm ** 2):
                continue
            caja = np.s_[y:y+h, x:x+w]
            region = etiquetas[caja] == i
            if not np.all(vistas[caja][region]):
                continue
            presencia1, presencia2 = primera[caja], segunda[caja]
            solo1, solo2 = presencia1 & ~presencia2, presencia2 & ~presencia1
            desde_primera = np.count_nonzero(solo1 & region) >= np.count_nonzero(solo2 & region)
            unilateral = solo1 if desde_primera else solo2
            presente, ausente = (primera, segunda) if desde_primera else (segunda, primera)
            if np.count_nonzero(unilateral & region) < .90 * area:
                continue

            vertices = cv2.findNonZero(np.uint8(region))
            largo, corto = sorted(cv2.minAreaRect(vertices)[1], reverse=True)
            largo, corto = max(largo, 1.), max(corto, 1.)
            ancho_medio = area / largo
            filamento = (largo >= 8 * pixeles_mm and largo / corto >= 6
                        and ancho_medio <= 1.5 * pixeles_mm)
            if not filamento:
                if radio_mm < 2 or largo > 18 * pixeles_mm:
                    continue
                # Una discrepancia próxima a la segunda silueta puede ser
                # solo error de registro. Un saliente compacto debe adentrarse
                # claramente en el fondo, lejos de esa banda de incertidumbre.
                margen = math.ceil(2. * pixeles_mm)
                y0, y1 = max(y-margen, 0), min(y+h+margen, mascara.shape[0])
                x0, x1 = max(x-margen, 0), min(x+w+margen, mascara.shape[1])
                distancia = cv2.distanceTransform(
                    np.uint8(~ausente[y0:y1, x0:x1]), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
                distancias = distancia[y-y0:y-y0+h, x-x0:x-x0+w][region]
                if np.mean(distancias > 2. * pixeles_mm) < .12:
                    continue

            descartar = region & unilateral & (mascara[caja] > 0)
            if np.count_nonzero(descartar & (rechazados[caja] == 0)) < .5 * area:
                continue
            recorte = _recorte_corroborado(
                descartar, radio + 1, x, y, vistas, mascara, presente, ausente)
            if recorte is None:
                continue
            caja, descartar = recorte
            rechazados[caja][descartar] = 255
            incidencias.append({
                'tipo': 'prolongacion_unilateral',
                'longitud_mm': round(largo / pixeles_mm, 2),
                'anchura_media_mm': round(ancho_medio / pixeles_mm, 2),
            })

    resultado = cv2.bitwise_and(mascara, cv2.bitwise_not(rechazados))
    # Una rama contradictoria podría unir zonas fuera de la cobertura.
    # No interrumpir esa conexión ni abrir una perforación hacia el exterior.
    if incidencias and _topologia(resultado) != _topologia(mascara):
        return mascara.copy(), []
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
