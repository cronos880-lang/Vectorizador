"""Limpieza conservadora de geometría multiparte, en coordenadas métricas.

Busca prolongaciones exteriores con fondo observado en la otra foto.
Dos brazos del mismo trazo impreso se pueden verificar conjuntamente
con la plantilla calibrada. Los huecos dudosos se indican para revisión.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
import cv2
import numpy as np


def tramos_plantilla(plantilla: str) -> np.ndarray:
    """Ejes de las reglas y los controles de 100 mm de los PDF del repositorio."""
    tramos = {
        'V2': (
            ((0, 28), (182, 28)), ((182, 28), (182, 297)),
            ((30, 279), (130, 279)), ((14, 75), (14, 175)),
        ),
        'V2.1': (
            ((12, 38), (198, 38)), ((198, 38), (198, 260)),
            ((42, 256), (142, 256)), ((36, 88), (36, 188)),
        ),
    }
    return np.asarray(tramos.get(plantilla, ()), dtype=np.float64).reshape(-1, 2, 2)


@dataclass(frozen=True)
class _BrazoImpreso:
    caja: tuple[slice, slice]
    pixeles: np.ndarray
    inicio: float
    fin: float
    fondo_observado: float
    largo_mm: float
    ancho_mm: float


def _buscar_tramo_impreso(
    puntos: np.ndarray, tramos: np.ndarray, pixeles_mm: float,
) -> tuple[int, float, float, np.ndarray] | None:
    for indice, (origen, fin) in enumerate(tramos):
        eje = fin - origen
        largo = float(np.linalg.norm(eje))
        if not math.isfinite(largo) or largo < 16 * pixeles_mm:
            continue
        eje /= largo
        relativo = puntos - origen
        avance = relativo @ eje
        transversal = relativo @ [-eje[1], eje[0]]
        angosto = np.abs(transversal) <= 1.8 * pixeles_mm
        sobre_papel = (avance >= -.8 * pixeles_mm) & (avance <= largo + .8 * pixeles_mm)
        impreso = angosto & sobre_papel
        if np.mean(impreso) >= .93:
            return indice, float(avance.min()), float(avance.max()), impreso
    return None


def _podar_brazos_impresos(
    candidatos: dict[tuple[int, int], list[_BrazoImpreso]],
    lineas_plantilla: tuple[np.ndarray | None, np.ndarray | None],
    nucleo: np.ndarray,
    rechazados: np.ndarray,
    pixeles_mm: float,
) -> list[dict]:
    incidencias = []
    for (vista, indice), brazos in candidatos.items():
        origen, fin = lineas_plantilla[vista][indice]
        eje = (fin - origen) / np.linalg.norm(fin - origen)
        brazos.sort(key=lambda brazo: brazo.inicio)
        for izquierda, derecha in zip(brazos, brazos[1:]):
            separacion = derecha.inicio - izquierda.fin
            if separacion < 8 * pixeles_mm:
                continue
            if max(izquierda.fondo_observado, derecha.fondo_observado) < .60:
                continue
            # El trazo debe continuar a ambos lados de un área de material
            # ancho; dos rayas de fondo separadas no sirven de corroboración.
            muestras = np.arange(izquierda.fin + 1, derecha.inicio)
            x, y = np.rint(origen + muestras[:, None] * eje).astype(int).T
            validas = (x >= 0) & (x < nucleo.shape[1]) & (y >= 0) & (y < nucleo.shape[0])
            if not np.all(validas) or np.mean(nucleo[y, x] > 0) < .75:
                continue
            for brazo in (izquierda, derecha):
                destino = rechazados[brazo.caja]
                if not np.any(brazo.pixeles & (destino == 0)):
                    continue
                destino[brazo.pixeles] = 255
                incidencias.append({
                    'tipo': 'trazo_impreso_corroborado',
                    'longitud_mm': round(brazo.largo_mm, 2),
                    'anchura_media_mm': round(brazo.ancho_mm, 2),
                })
    return incidencias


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
    *,
    semilla_impresa: bool = False,
) -> tuple[tuple[slice, slice], np.ndarray] | None:
    """Recupera la base si es visible en las dos vistas y está bien delimitada."""
    h, w = semilla.shape
    y0, y1 = max(y-distancia_px, 0), min(y+h+distancia_px, pieza.shape[0])
    x0, x1 = max(x-distancia_px, 0), min(x+w+distancia_px, pieza.shape[1])
    caja = np.s_[y0:y1, x0:x1]
    soporte_contrario = ausente[caja] & vistas[caja]
    diferencia = np.uint8(presente[caja] & ~soporte_contrario & (pieza[caja] > 0))
    _, etiquetas = cv2.connectedComponents(diferencia, connectivity=8)
    origen = np.s_[y-y0:y-y0+h, x-x0:x-x0+w]
    etiquetas_semilla = etiquetas[origen][semilla]
    componente = np.isin(etiquetas, np.unique(etiquetas_semilla[etiquetas_semilla > 0]))
    no_observados = componente & ~vistas[caja]
    if semilla_impresa:
        # La regla permite identificar solo la semilla. Todo píxel añadido
        # al recuperar la base todavía necesita una observación de fondo.
        no_observados[origen][semilla] = False
        if np.any(no_observados):
            return np.s_[y:y+h, x:x+w], semilla
    elif np.any(no_observados):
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
    *,
    lineas_plantilla: tuple[np.ndarray | None, np.ndarray | None] | None = None,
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
    candidatos_impresos: dict[tuple[int, int], list[_BrazoImpreso]] = {}

    # La primera apertura propone filamentos. La segunda permite descubrir
    # salientes más cortos y gruesos. Solo se alteran residuos corroborados.
    for radio_mm, buscar_salientes in ((.7, False), (2.7, True)):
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
            presencia1, presencia2 = primera[caja], segunda[caja]
            solo1, solo2 = presencia1 & ~presencia2, presencia2 & ~presencia1
            desde_primera = np.count_nonzero(solo1 & region) >= np.count_nonzero(solo2 & region)
            unilateral = solo1 if desde_primera else solo2
            presente, ausente = (primera, segunda) if desde_primera else (segunda, primera)
            vertices = cv2.findNonZero(np.uint8(region))
            largo, corto = sorted(cv2.minAreaRect(vertices)[1], reverse=True)
            largo, corto = max(largo, 1.), max(corto, 1.)
            largo_mm = (largo + 1) / pixeles_mm
            ancho_mm = area / ((largo + 1) * pixeles_mm)
            filamento = (largo_mm >= 8 and largo / corto >= 5.5
                        and ancho_mm <= 3.5)
            conocidas = vistas[caja]
            if (lineas_plantilla is not None and buscar_salientes and largo_mm >= 8
                    and ancho_mm <= 3.6 and largo / corto >= 3):
                for vista, lineas in enumerate(lineas_plantilla):
                    if lineas is None or not len(lineas):
                        continue
                    presente_vista, contra = (primera, segunda) if vista == 0 else (segunda, primera)
                    if np.count_nonzero(region & presente_vista[caja]) < .95 * area:
                        continue
                    confirmados = region & conocidas & contra[caja]
                    if np.count_nonzero(confirmados) > .06 * area:
                        continue
                    tramo = _buscar_tramo_impreso(
                        vertices.reshape(-1, 2) + [x, y], lineas, pixeles_mm)
                    if tramo is None:
                        continue
                    indice, inicio, fin, sobre_impreso = tramo
                    banda = np.zeros_like(region)
                    columnas, filas = vertices.reshape(-1, 2).T
                    banda[filas, columnas] = sobre_impreso
                    fondo_observado = np.count_nonzero(region & conocidas & ~contra[caja]) / area
                    semilla = (region & (conocidas | banda) & ~confirmados
                               & presente_vista[caja] & (mascara[caja] > 0))
                    caja_impresa, pixeles = _recorte_corroborado(
                        semilla, radio + 1, x, y, vistas, mascara,
                        presente_vista, contra, semilla_impresa=True)
                    candidato = _BrazoImpreso(
                        caja_impresa, pixeles, inicio, fin, fondo_observado, largo_mm, ancho_mm)
                    candidatos_impresos.setdefault((vista, indice), []).append(candidato)

            if not np.all(conocidas[region]):
                continue
            if np.count_nonzero(unilateral & region) < .90 * area:
                continue
            if not filamento:
                if not buscar_salientes or largo_mm > 18:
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
                'longitud_mm': round(largo_mm, 2),
                'anchura_media_mm': round(ancho_mm, 2),
            })

    if candidatos_impresos:
        incidencias.extend(_podar_brazos_impresos(
            candidatos_impresos, lineas_plantilla, nucleo, rechazados, pixeles_mm))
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
