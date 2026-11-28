"""Motor V1.1: referencia V0.1 intacta y modo de afinado conservador.

La calibración afín opcional compensa inclinación/cizalla en la fotografía,
pero NO es una rectificación de perspectiva proyectiva ni prueba metrológica.
"""
from __future__ import annotations
import io
import base64
from typing import Any
import numpy as np
import cv2
from motor.reconstruccion import (
    borde_hueco, evidencia_hueco, lineas_cad, referencia_fondo, silueta_binaria,
)

MAX_PIXELS = 32_000_000


def decodificar(foto: bytes) -> np.ndarray:
    raw = np.frombuffer(foto, dtype=np.uint8)
    imagen = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if imagen is None:
        raise ValueError('No se ha podido leer la foto. Utiliza JPG o PNG.')
    alto, ancho = imagen.shape[:2]
    if alto * ancho > MAX_PIXELS or min(alto, ancho) < 150:
        raise ValueError('Dimensiones de imagen fuera de rango.')
    return imagen


def _lineas_regla(gris: np.ndarray):
    h, w = gris.shape
    bordes = cv2.Canny(gris, 55, 150)
    min_len = max(20, round(min(w, h) * 0.05))
    detectadas = cv2.HoughLinesP(bordes, 1, np.pi/180, threshold=36,
                                minLineLength=min_len, maxLineGap=5)
    # No se extrapolan escalas si no hay repeticiones estables.
    ys, xs = [], []
    if detectadas is None:
        return ys, xs
    for linea in detectadas[:, 0]:
        x1, y1, x2, y2 = map(int, linea)
        largo_h, largo_v = abs(x1-x2), abs(y1-y2)
        if (abs(y1-y2) <= 3 and largo_h >= max(36, int(0.059*w))
            and min(x1,x2) > .71*w and max(x1,x2) < .90*w
            and 0.015*h < (y1+y2)/2 < .79*h):
            ys.append((y1+y2)/2)
        if (abs(x1-x2) <= 3 and largo_v >= max(36, int(.032*h))
            and .75*h < min(y1,y2) < .9*h and max(y1,y2) < .90*h
            and .015*w < (x1+x2)/2 < .78*w):
            xs.append((x1+x2)/2)
    return ys, xs


def _estimar_periodo(valores):
    """Inferir paso de 1 cm de líneas principales sin confundir múltiplos."""
    valores = sorted(set(round(float(v)) for v in valores))
    # Hough puede devolver ambos bordes del mismo trazo.
    grupos = []
    for v in valores:
        if grupos and v-grupos[-1][-1] <= 4:
            grupos[-1].append(v)
        else:
            grupos.append([v])
    marcas = np.array([np.median(g) for g in grupos], dtype=float)
    if len(marcas) < 4:
        return None
    deltas = np.diff(marcas)
    # Marcas principales de cm pueden estar separadas por 1,2,3... cm.
    propuestas = []
    for d in deltas:
        for n in (1,2,3,4):
            px = d/n
            if 28 <= px <= 220:
                propuestas.append(px)
    if not propuestas:
        return None
    mejor = (0,None)
    for p in propuestas:
        errores = []
        aciertos = 0
        for i in range(len(marcas)):
            for j in range(i+1,len(marcas)):
                d = marcas[j]-marcas[i]
                k = round(d/p)
                if k < 1 or k > 30: continue
                e=abs(d-k*p)
                if e < max(2.0, p*.035):
                    aciertos += 1
                    errores.append(e)
        # Penalizar submúltiplos (5mm) buscando la mayor cadencia plausible
        score = aciertos + .002*p - np.median(errores)*.08 if errores else 0
        if score > mejor[0]: mejor = (score, p)
    if mejor[0] < 4:
        return None
    periodo = float(mejor[1])
    # estimación más precisa usando todas las diferencias consistentes
    ajustadas=[]
    for i in range(len(marcas)):
        for j in range(i+1,len(marcas)):
            delta=marcas[j]-marcas[i]
            k=round(delta/periodo)
            if 1<=k<=30 and abs(delta-k*periodo)<max(2.,periodo*.035):
                ajustadas.append(delta/k)
    if len(ajustadas) < 4: return None
    p=float(np.median(ajustadas))
    return round(p/10,4) # px/mm


def estimar_escala(imagen: np.ndarray) -> dict[str,Any]:
    gris=cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    ys,xs=_lineas_regla(gris)
    sy=_estimar_periodo(ys)
    sx=_estimar_periodo(xs)
    # El cálculo es orientativo en V0.1: no corrige perspectiva de la cámara.
    return {'px_mm_x': sx,'px_mm_y': sy,
            'metodo':'reglas_detectadas' if (sx and sy) else 'incompleto',
            'advertencia':'Escala estimada en la fotografía; sin rectificación de perspectiva.'}


def extraer_contornos(imagen: np.ndarray, umbral:int=120, modo:str="precision", recorte=None, exclusiones=None)->dict[str,Any]:
    """Detección de una pieza aislada con orificios y contorno exterior cerrado.

    El modo referencia reproduce la V0.1, sin alteraciones. En precisión se
    miden los bordes de los huecos antes de clasificarlos en el plano calibrado.
    """
    if modo not in ('referencia','precision'):
        raise ValueError('Modo de vectorización no reconocido.')
    if not 40<=umbral<=220:raise ValueError('Umbral fuera de rango.')
    h,w=imagen.shape[:2]
    gray=cv2.cvtColor(imagen,cv2.COLOR_BGR2GRAY)
    if recorte is not None and modo!='referencia':
        if not isinstance(recorte,(list,tuple)) or len(recorte)!=4:raise ValueError('Recorte inválido.')
        try: x0,y0,x1,y1=(int(float(v)) for v in recorte)
        except (ValueError,TypeError) as e: raise ValueError('Recorte inválido.') from e
        if not (0<=x0<x1<=w and 0<=y0<y1<=h and x1-x0>=25 and y1-y0>=25):
            raise ValueError('El recorte debe cubrir una región válida de la foto.')
    elif modo=='referencia':
        x0,y0,x1,y1=0,0,int(.75*w),int(.77*h)
    else:
        # Área amplia: evita el sesgo de tener que colocar siempre las piezas
        # en el cuadrante superior izquierdo de la hoja.
        x0,y0,x1,y1=0,0,int(.97*w),int(.95*h)
    roi=gray[y0:y1,x0:x1]
    mask = (silueta_binaria(roi, umbral) if modo == 'referencia'
            else cv2.compare(roi, umbral, cv2.CMP_LT))
    if exclusiones:
        # Marcadores V2: no confundirlos con piezas negras. Se excluyen solo
        # cuando realmente se han identificado sus cuatro esquinas ArUco.
        for esquinas in exclusiones.values():
            poly=np.rint(np.asarray(esquinas,float)-[x0,y0]).astype(np.int32)
            centro=poly.mean(axis=0)
            poly=np.rint(centro+(poly-centro)*1.09).astype(np.int32)
            cv2.fillConvexPoly(mask,poly,0)
    total,etiquetas,stats,_=cv2.connectedComponentsWithStats(mask,8)
    candidatos=[]
    for i in range(1,total):
        x,y,ww,hh,area=map(int,stats[i])
        if (area>=max(150,h*w*.0001) and
            x>2 and y>2 and x+ww<roi.shape[1]-2 and y+hh<roi.shape[0]-2 and
            (modo=='referencia' or
             (ww<roi.shape[1]*.90 and hh<roi.shape[0]*.9 and
              ww>6 and hh>6))):
            candidatos.append((area,i,x,y,ww,hh))
    if not candidatos:
        raise ValueError('No se encontró una pieza negra aislada. Delimita la pieza o ajusta el umbral.')
    area,etiqueta,x,y,ww,hh=max(candidatos)
    select=np.uint8(etiquetas==etiqueta)*255
    metodo = cv2.CHAIN_APPROX_SIMPLE if modo == 'referencia' else cv2.CHAIN_APPROX_NONE
    contours,hierarchy=cv2.findContours(select,cv2.RETR_CCOMP,metodo)
    salida=[]
    descartados = 0
    origen = np.array([x0, y0], np.int32)
    fondo = None
    if modo == 'precision' and hierarchy is not None:
        exterior = max((c for c, j in zip(contours, hierarchy[0]) if j[3] < 0),
                       key=cv2.contourArea)
        fondo = referencia_fondo(imagen, exterior + origen)
    if hierarchy is not None:
        for i,c in enumerate(contours):
            interior=int(hierarchy[0,i,3])!=-1
            muestras = None
            evidencia = None
            if interior and modo=='precision':
                medida = borde_hueco(select, c)
                if medida is None:
                    continue
                c, muestras = medida
                evidencia = evidencia_hueco(imagen, c + origen, fondo)
                if evidencia == 'superficie':
                    descartados += 1
                    continue
            a = cv2.contourArea(c)
            if muestras is None and a < 15:
                continue
            if modo=='referencia':
                poly=cv2.approxPolyDP(c,.65,True).reshape(-1,2)
            else:
                if interior:
                    poly = cv2.approxPolyDP(c, .55, True).reshape(-1, 2)
                else:
                    poly = lineas_cad(cv2.approxPolyDP(c, .01, True), (x, y, ww, hh))
            if len(poly)<3:continue
            puntos=poly.astype(float)+[x0,y0]
            item={'tipo':'interior' if interior else 'exterior',
                  'puntos':puntos.tolist(),'area_px2':round(a,2)}
            if modo == 'precision':
                item['borde_px'] = (c.reshape(-1, 2) + origen).tolist()
            if muestras is not None:
                item['muestras_hueco_px'] = (muestras + origen).tolist()
            if evidencia == 'dudoso':
                item['revision_recomendada'] = True
                item['motivo_revision'] = 'Interior distinto del fondo visible. Comprueba si es pasante.'
            salida.append(item)
    if not salida:raise ValueError('No se ha podido vectorizar el contorno.')
    # La bbox es la de la máscara, no la del círculo reconocido.
    # Vista intermedia binaria REAL de la pieza seleccionada, sin reglas,
    # sombras ni textura. El DXF sigue partiendo del contorno detectado.
    silueta=np.full((h,w),255,dtype=np.uint8)
    for item in salida:
        if item['tipo']=='exterior':
            cv2.fillPoly(silueta,[np.rint(item['puntos']).astype(np.int32)],0)
    for item in salida:
        if item['tipo']=='interior':
            cv2.fillPoly(silueta,[np.rint(item['puntos']).astype(np.int32)],255)
    ok,buffer=cv2.imencode('.png',silueta,[cv2.IMWRITE_PNG_COMPRESSION,5])
    preview='data:image/png;base64,'+base64.b64encode(buffer).decode('ascii') if ok else None
    return {'contornos':salida,'bbox_px':[x+x0,y+y0,ww,hh],
            'silueta_png':preview,
            'pixeles_pieza':int(area),'umbral':int(umbral),'modo':modo,
            'recorte':recorte,'ancho_imagen':w,'alto_imagen':h,
            'regiones_superficiales_descartadas':descartados,
            'aviso':'Foto: la precisión dimensional real sigue sin estar verificada.'}
