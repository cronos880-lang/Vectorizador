"""Resuelve huecos que muestran papel en una toma y otro fondo en la otra."""
from __future__ import annotations

import math
import cv2
import numpy as np


def restaurar_huecos_sobre_papel(unida, mascaras, coberturas, papeles, pixeles_mm):
    """Usa el hueco medido sobre A4 si la otra toma confirma parte de su vacío.

    Solo actúa cuando la otra vista cubre el hueco pero lo muestra sobre un
    fondo distinto, y la fusión ha perdido parte de ese hueco. Cada contorno
    debe estar cerrado en su propia toma y aparecer completo dentro del papel.
    """
    salida = unida.copy()
    margen = max(1, math.ceil(2 * pixeles_mm))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*margen+1, 2*margen+1))
    completos = tuple(cv2.erode(papel, kernel, borderType=cv2.BORDER_CONSTANT,
                                 borderValue=0) for papel in papeles)
    recuperados = 0
    for i, (mascara, papel) in enumerate(zip(mascaras, completos)):
        otra = 1-i
        bordes, jerarquia = cv2.findContours(mascara, cv2.RETR_CCOMP,
                                             cv2.CHAIN_APPROX_SIMPLE)
        if jerarquia is None:
            continue
        for borde, datos in zip(bordes, jerarquia[0]):
            if datos[3] < 0 or cv2.contourArea(borde) < .75 * pixeles_mm**2:
                continue
            x, y, ancho, alto = cv2.boundingRect(borde)
            recorte = np.s_[y:y+alto, x:x+ancho]
            zona = np.zeros((alto, ancho), np.uint8)
            cv2.drawContours(zona, [borde-np.array([x, y], np.int32)], -1, 1, cv2.FILLED)
            vacio = (zona != 0) & (mascara[recorte] == 0)
            area = np.count_nonzero(vacio)
            if area < .5 * pixeles_mm**2:
                continue
            if not np.all(papel[recorte][vacio] != 0):
                continue
            if np.mean(papeles[otra][recorte][vacio] != 0) > .20:
                continue
            vistas = (coberturas[i][recorte] != 0) & (coberturas[otra][recorte] != 0)
            if np.mean(vistas[vacio]) < .95 or np.mean(mascaras[otra][recorte][vacio & vistas] == 0) < .15:
                continue
            region = salida[recorte]
            if np.mean(region[vacio] != 0) < .08:
                continue
            region[vacio] = 0
            recuperados += 1
    return salida, recuperados
