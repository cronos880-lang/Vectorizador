"""Fotografía A4 sintética con geometría conocida y exportaciones reabiertas."""
from __future__ import annotations

import asyncio
import hashlib
import io
import struct
import unittest

import cv2
import ezdxf
import numpy as np
from ezdxf.path import make_path
from fastapi import UploadFile
from shapely import LineString, Polygon, union_all
from starlette.datastructures import Headers

from motor.marcadores_a4 import MARKER_ORIGINS_V21
from servidor import (
    Exportacion,
    ExportacionSTL,
    editor_iniciar,
    exportar,
    exportar_dxf_ajustado,
    exportar_stl,
    medidas,
    vectorizar,
)


EXTERIOR_MM = [(48, 108), (151, 108), (160, 118), (160, 188),
               (81, 188), (81, 182), (48, 182)]
CENTRO_MM = (72, 130)
RADIO_MM = 5.6
EXTREMOS_RANURA_MM = ((100, 137), (126, 137))
RADIO_RANURA_MM = 3.2
POLIGONO_MM = [(122, 155), (146, 156), (150, 167), (140, 177), (127, 174)]


def cad_nominal(puntos):
    """Traduce las coordenadas de la hoja al origen CAD de la pieza."""
    return [(x - 48, 188 - y) for x, y in puntos]


def foto_a4_con_perspectiva():
    """Rasteriza la pieza a 5 px/mm, con una impresión A4 al 98 %."""
    escala = 5
    pagina = np.full((297 * escala + 1, 210 * escala + 1, 3), 248, np.uint8)
    dic = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    for identificador, (x, y) in MARKER_ORIGINS_V21.items():
        x = round((105 + .98 * (x - 105)) * escala)
        y = round((148.5 + .98 * (y - 148.5)) * escala)
        marcador = cv2.aruco.generateImageMarker(dic, identificador, 88)
        pagina[y:y + 88, x:x + 88] = marcador[..., None]
    oscuro = (54, 66, 49)
    papel = (248, 248, 248)
    cv2.fillPoly(pagina, [np.array(EXTERIOR_MM, np.int32) * escala], oscuro)
    cv2.circle(pagina, tuple(v * escala for v in CENTRO_MM),
               round(RADIO_MM * escala), papel, -1)
    inicio, fin = [tuple(v * escala for v in p) for p in EXTREMOS_RANURA_MM]
    radio = round(RADIO_RANURA_MM * escala)
    cv2.line(pagina, inicio, fin, papel, 2 * radio - 1)
    for punto in (inicio, fin):
        cv2.circle(pagina, punto, radio, papel, -1)
    cv2.fillPoly(pagina, [np.array(POLIGONO_MM, np.int32) * escala], papel)

    origen = np.float32([(0, 0), (1050, 0), (1050, 1485), (0, 1485)])
    destino = np.float32([(220, 115), (1080, 200), (1130, 1220), (70, 1120)])
    matriz = cv2.getPerspectiveTransform(origen, destino)
    foto = cv2.warpPerspective(pagina, matriz, (1250, 1340), borderValue=(154, 157, 158))
    _, png = cv2.imencode('.png', foto)
    return png.tobytes()


def reabrir_dxf(datos):
    return ezdxf.read(io.StringIO(datos.decode('utf-8')))


def perfil_dxf(entidad):
    return Polygon([(p.x, p.y) for p in make_path(entidad).flattening(.01)])


def triangulos_stl(datos):
    numero = struct.unpack_from('<I', datos, 80)[0]
    if len(datos) != 84 + 50 * numero:
        raise ValueError('Tamaño STL binario incoherente.')
    registro = np.dtype([('normal', '<f4', 3), ('vertices', '<f4', (3, 3)), ('atributo', '<u2')])
    return np.frombuffer(datos, dtype=registro, count=numero, offset=84)['vertices']


class PrecisionExportacionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archivo = UploadFile(io.BytesIO(foto_a4_con_perspectiva()), filename='simulada.png',
                             headers=Headers({'content-type': 'image/png'}))
        cls.vector = asyncio.run(vectorizar(archivo, umbral=120, recorte='', recuperar=True))
        cal = cls.vector['calibracion']
        cls.parametros = dict(vector=cls.vector, px_mm_x=cal['px_mm_x'], px_mm_y=cal['px_mm_y'],
                              proyectiva=cal['proyectiva_automatica'], guardar_copia=False)

    def test_a4_rectificado_preserva_formas_en_editor_y_dxf_nominal(self):
        cal = self.vector['calibracion']
        self.assertEqual(cal['plantilla'], 'V2.1')
        self.assertEqual(cal['proyectiva_automatica']['origen_calibracion'], 'bordes_a4_con_aruco_v21')
        self.assertEqual(cal['marcadores_encontrados'], 4)
        datos = Exportacion(**self.parametros)
        cotas = medidas(datos)
        np.testing.assert_allclose(cotas['dimensiones_mm'], [112, 80], atol=.5)
        self.assertEqual(cotas['agujeros_circulares'], 1)
        self.assertEqual(cotas['ranuras_cad'], 1)

        cad = editor_iniciar(datos)
        self.assertEqual(len(cad['entidades']), 4)
        doc = reabrir_dxf(exportar(datos).body)
        self.assertFalse(doc.audit().has_errors)
        self.assertEqual(doc.units, 4)
        modelo = doc.modelspace()
        circulo, = modelo.query('CIRCLE[layer=="AGUJEROS"]')
        self.assertAlmostEqual(circulo.dxf.radius, RADIO_MM, delta=.22)
        np.testing.assert_allclose((circulo.dxf.center.x, circulo.dxf.center.y), [24, 58], atol=.55)
        exterior, = modelo.query('LWPOLYLINE[layer=="CONTORNO_EXTERIOR"]')
        borde = perfil_dxf(exterior)
        referencia = Polygon(cad_nominal(EXTERIOR_MM))
        self.assertLess(borde.hausdorff_distance(referencia), .75)
        agujeros = [(sum(abs(v[2]) > 1e-3 for v in e.get_points('xyb')), perfil_dxf(e))
                    for e in modelo.query('LWPOLYLINE[layer=="AGUJEROS"]')]
        agujeros.sort(key=lambda agujero: agujero[0])
        self.assertEqual([n for n, _ in agujeros], [0, 2])
        poligono, ranura = [p for _, p in agujeros]
        self.assertLess(poligono.hausdorff_distance(Polygon(cad_nominal(POLIGONO_MM))), .5)
        capsula = LineString(cad_nominal(EXTREMOS_RANURA_MM)).buffer(RADIO_RANURA_MM)
        self.assertLess(ranura.hausdorff_distance(capsula), .5)

    def test_stl_y_dxf_ajustado_coinciden_con_correccion_xy_y_offset(self):
        datos = ExportacionSTL(**self.parametros, grosor=2.5, offset_exterior=.3,
                              objetivo_ancho_mm=114, objetivo_alto_mm=77,
                              precision_stl='alta')
        stl = exportar_stl(datos)
        triangulos = triangulos_stl(stl.body)
        np.testing.assert_allclose(np.ptp(triangulos.reshape(-1, 3), axis=0),
                                   [114.6, 77.6, 2.5], atol=.03)
        tapa = union_all([Polygon(t[:, :2]) for t in triangulos if (t[:, 2] == 2.5).all()])
        self.assertEqual(tapa.geom_type, 'Polygon')
        self.assertEqual(len(tapa.interiors), 3)
        sha = hashlib.sha256(stl.body).hexdigest()
        self.assertEqual(stl.headers['X-Vectorizador-STL-SHA256'], sha)
        dxf = exportar_dxf_ajustado(datos.model_copy(update={'sha256_stl_esperado': sha}))
        self.assertEqual(dxf.headers['X-Vectorizador-STL-SHA256'], sha)
        doc = reabrir_dxf(dxf.body)
        self.assertFalse(doc.audit().has_errors)
        modelo = doc.modelspace()
        exterior, = modelo.query('LWPOLYLINE[layer=="CONTORNO_EXTERIOR"]')
        borde = perfil_dxf(exterior)
        np.testing.assert_allclose(borde.bounds, tapa.bounds, atol=.001)
        # Una corrección X/Y anisótropa deforma los círculos en elipses.
        self.assertEqual(len(modelo.query('CIRCLE')), 0)
        self.assertEqual(len(modelo.query('LWPOLYLINE[layer=="AGUJEROS"]')), 3)

    def test_vector_v26_sin_muestras_nuevas_conserva_circulo(self):
        vector = {'contornos': [
            {'tipo': 'exterior', 'puntos': [[10, 10], [210, 10], [210, 160], [10, 160]]},
            {'tipo': 'interior', 'puntos': [[110, 65], [130, 85], [110, 105], [90, 85]],
             'circulo': {'centro_px': [110, 85], 'radio_px': 20}},
        ]}
        datos = Exportacion(vector=vector, px_mm_x=5, px_mm_y=5, guardar_copia=False)
        self.assertEqual(medidas(datos)['dimensiones_mm'], [40, 30])
        doc = reabrir_dxf(exportar(datos).body)
        circulo, = doc.modelspace().query('CIRCLE[layer=="AGUJEROS"]')
        self.assertAlmostEqual(circulo.dxf.radius, 4)
        stl = exportar_stl(ExportacionSTL(**datos.model_dump(), grosor=2.5))
        np.testing.assert_allclose(np.ptp(triangulos_stl(stl.body).reshape(-1, 3), axis=0),
                                   [40, 30, 2.5], atol=.001)


if __name__ == '__main__':
    unittest.main()
