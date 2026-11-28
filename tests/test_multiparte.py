"""Regresión de multiparte con piezas y marcadores 100 % sintéticos.

No se publican las fotografías personales del propietario.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch
import cv2
import numpy as np

from motor.multiparte import unir_dos_fotos, _aislar_pieza_unida, _canvas, _mascara_pieza


def fotos_sinteticas():
    """Una pieza más larga que la imagen; dos fotos giradas 180° respecto a ella."""
    rng = np.random.default_rng(42)
    dic = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    page = np.full((1485, 1050, 3), 255, np.uint8)
    for mid, (x, y) in {10:(10,10),11:(182,10),12:(10,269),13:(182,269)}.items():
        marker = cv2.aruco.generateImageMarker(dic, mid, 90)
        page[y*5:y*5+90, x*5:x*5+90] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
    # Hoja girada a horizontal, como las dos tomas reales.
    src = np.float32([[0,0],[1049,0],[1049,1484],[0,1484]])
    dst = np.float32([[180,1380],[180,215],[1828,215],[1828,1380]])
    transform = cv2.getPerspectiveTransform(src,dst)
    base = cv2.warpPerspective(page, transform, (2000,1500),
                               flags=cv2.INTER_LINEAR, borderValue=(176,176,176))
    height,width=560,1840
    forma = np.zeros((height,width),np.uint8)
    poligono=np.array([(0,180),(190,110),(460,80),(870,135),
                       (1410,118),(1839,160),(1839,420),
                       (1410,455),(870,435),(460,490),(190,460),(0,390)],np.int32)
    cv2.fillPoly(forma,[poligono],255)
    for x,y,r in [(150,225,17),(360,180,11),(560,250,16),(760,330,19),
                  (1010,215,17),(1260,350,18),(1570,260,22)]:
        cv2.circle(forma,(x,y),r,0,-1)
    for x,y in [(550,390),(1120,220),(1600,370)]:
        cv2.rectangle(forma,(x,y),(x+80,y+27),0,-1)
    # Textura permanente de la pieza, necesaria para reconocer el solape.
    pigmento = rng.integers(30,73,(height,width),dtype=np.uint8)
    pigmento = cv2.GaussianBlur(pigmento,(3,3),0)
    textura = np.dstack((pigmento,pigmento,pigmento))
    fotos=[]
    for rotado,dy in [(False,360),(True,330)]:
        foto=base.copy()
        fg=cv2.rotate(forma,cv2.ROTATE_180) if rotado else forma
        rgb=cv2.rotate(textura,cv2.ROTATE_180) if rotado else textura
        x=530
        hi=min(height,1500-dy); wi=min(width,2000-x)
        ventana=foto[dy:dy+hi,x:x+wi]
        visible=fg[:hi,:wi]>0
        ventana[visible]=rgb[:hi,:wi][visible]
        assert cv2.aruco.ArucoDetector(dic).detectMarkers(
            cv2.cvtColor(foto,cv2.COLOR_BGR2GRAY))[1] is not None
        exito,buf=cv2.imencode('.jpg',foto,[cv2.IMWRITE_JPEG_QUALITY,94])
        assert exito
        fotos.append(bytes(buf))
    return fotos


class MultiparteTest(unittest.TestCase):
    def test_silueta_parcial_que_toca_borde_aceptada(self):
        gris=np.full((150,200),230,np.uint8)
        gris[50:100,70:]=30
        mask=_mascara_pieza(gris,120)
        self.assertGreater(np.count_nonzero(mask[:,-1]),0)

    def test_falta_plantilla_rechazo_seguro(self):
        foto=np.full((400,600,3),255,np.uint8)
        cv2.rectangle(foto,(100,140),(590,250),(30,30,30),-1)
        _,buf=cv2.imencode('.png',foto)
        with self.assertRaisesRegex(ValueError, 'Foto 1'):
            unir_dos_fotos(bytes(buf),bytes(buf),120)

    def test_dos_imagenes_y_proyecto_metrico(self):
        foto1,foto2=fotos_sinteticas()
        referencia=unir_dos_fotos(foto1,foto2)

        def unir_con_motas(*argumentos):
            mascara, cobertura, salientes, dudosos = _canvas(*argumentos)
            huecos, jerarquia = cv2.findContours(mascara, cv2.RETR_CCOMP,
                                                 cv2.CHAIN_APPROX_SIMPLE)
            borde = max((c for c, j in zip(huecos, jerarquia[0]) if j[3] >= 0),
                        key=cv2.contourArea)
            centro = cv2.moments(borde)
            x, y = (round(centro[k]/centro['m00']) for k in ('m10', 'm01'))
            mascara[y:y+2, x:x+2] = 255
            mascara[2:4, 2:4] = 255
            return mascara, cobertura, salientes, dudosos

        with patch('motor.multiparte._canvas', side_effect=unir_con_motas):
            result=unir_dos_fotos(foto1,foto2)
        self.assertEqual(result['union']['motas_aisladas_descartadas'], 2)
        self.assertEqual(result['contornos'], referencia['contornos'])
        self.assertEqual(result['silueta_png'], referencia['silueta_png'])
        self.assertEqual(result['modo'],'multiparte')
        self.assertEqual(result['calibracion']['px_mm_x'],5.)
        self.assertGreaterEqual(result['union']['coincidencias'],9)
        self.assertLess(result['union']['error_alineacion_mm'],.7)
        self.assertGreater(len(result['contornos']),1)
        self.assertGreater(result['union']['ancho_aproximado_mm'],60)
        self.assertGreater(result['union']['alto_aproximado_mm'],200)
        # Comprobar la ruta DXF sin alterar el contrato V2.6.
        from motor.exportar import geometria, dxf
        piezas,_=geometria(result,5.,5.)
        self.assertGreater(len(piezas),1)
        self.assertIn(b'SECTION',dxf(result,5.,5.))
        from motor.editor_cad import documento_inicial
        entidades=documento_inicial(result,5.,5.)['entidades']
        self.assertGreater(len(entidades),1)
        from motor.extrusion_stl import construir_stl
        malla, metadata=construir_stl(entidades, 2.5)
        self.assertGreater(len(malla), 84)
        self.assertEqual(metadata['grosor_mm'], 2.5)

    def test_no_descarta_una_region_separada_apreciable(self):
        mascara = np.zeros((100, 180), np.uint8)
        mascara[10:90, 10:130] = 255
        mascara[20:30, 150:156] = 255
        with self.assertRaisesRegex(ValueError, 'regiones separadas'):
            _aislar_pieza_unida(mascara)


if __name__ == '__main__':
    unittest.main()
