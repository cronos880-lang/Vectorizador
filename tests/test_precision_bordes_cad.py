"""Reconstrucción métrica de rectas, arcos observados y esquinas."""
import io
import unittest

import cv2
import ezdxf
import numpy as np
from ezdxf.path import make_path
from shapely import Polygon, affinity

from motor.editor_cad import documento_inicial
from motor.exportar import dxf, geometria
from motor.extrusion_stl import construir_stl
from motor.multiparte import _contornos


CUADRILATERO = [(20, 20), (42, 25), (39, 48), (17, 52)]
TRIANGULO = [(20, 20), (42, 25), (35, 48)]
POLIGONO_CON_MUESCA = [(20, 20), (40, 21), (40, 36), (35, 35),
                      (35, 45), (41, 45), (37, 49), (18, 48)]


def detectar_hueco(vertices, angulo, radio, px_mm):
    nominal = Polygon(vertices)
    if radio:
        nominal = nominal.buffer(-radio, join_style='mitre').buffer(radio, quad_segs=32)
    nominal = affinity.rotate(nominal, angulo)
    mascara = np.zeros((86 * px_mm, 72 * px_mm), np.uint8)
    cv2.rectangle(mascara, (7 * px_mm, 6 * px_mm), (64 * px_mm, 68 * px_mm), 255, -1)
    borde = np.rint(np.asarray(nominal.exterior.coords) * px_mm).astype(np.int32)
    cv2.fillPoly(mascara, [borde], 0)
    referencia = Polygon(np.asarray(nominal.exterior.coords) * [1, -1] + [-7, 68])
    return {'contornos': _contornos(mascara)}, referencia


def agujero_dxf(vector, px_mm):
    documento = ezdxf.read(io.StringIO(dxf(vector, px_mm, px_mm).decode('utf-8')))
    agujero, = documento.modelspace().query('LWPOLYLINE[layer=="AGUJEROS"]')
    perfil = Polygon([(v.x, v.y) for v in make_path(agujero).flattening(.005)])
    return agujero, perfil


class BordesCADTest(unittest.TestCase):
    def test_perimetro_multiparte_conserva_esquinas_y_escotadura(self):
        px_mm = 5
        nominal = affinity.rotate(Polygon(POLIGONO_CON_MUESCA), 23)
        mascara = np.zeros((340, 360), np.uint8)
        borde = np.rint(np.asarray(nominal.exterior.coords) * px_mm).astype(np.int32)
        cv2.fillPoly(mascara, [borde], 255)
        vector = {'contornos': _contornos(mascara), 'origen_multiparte': True}
        exterior, = vector['contornos']
        doc = ezdxf.read(io.StringIO(dxf(vector, px_mm, px_mm).decode('utf-8')))
        perimetro, = doc.modelspace().query('LWPOLYLINE[layer=="CONTORNO_EXTERIOR"]')
        vertices = np.asarray(perimetro.get_points('xyb'))
        origen = np.min(np.asarray(exterior['puntos']) / px_mm * [1, -1], axis=0)
        referencia = np.asarray(nominal.exterior.coords) * [1, -1] - origen
        self.assertLess(len(vertices), len(exterior['puntos']))
        self.assertTrue(np.all(vertices[:, 2] == 0))
        self.assertLess(Polygon(vertices[:, :2]).hausdorff_distance(Polygon(referencia)), .31)
        for esquina in referencia[:-1]:
            self.assertLess(np.linalg.norm(vertices[:, :2] - esquina, axis=1).min(), .34)

    def test_evita_dientes_en_lados_rectos_y_conserva_la_muesca_y_esquinas(self):
        for angulo in (0, 23, 74):
            with self.subTest(angulo=angulo):
                vector, referencia = detectar_hueco(POLIGONO_CON_MUESCA, angulo, 0, 5)
                raster = vector['contornos'][1]['puntos']
                agujero, perfil = agujero_dxf(vector, 5)
                vertices = np.asarray(agujero.get_points('xyb'))
                self.assertTrue(perfil.is_valid)
                self.assertLessEqual(len(agujero), 11)
                self.assertLess(len(agujero), len(raster))
                self.assertTrue(np.all(vertices[:, 2] == 0))
                self.assertLess(perfil.hausdorff_distance(referencia), .31)
                for esquina in referencia.exterior.coords[:-1]:
                    distancia = np.linalg.norm(vertices[:, :2] - esquina, axis=1).min()
                    self.assertLess(distancia, .34)

    def test_cambios_de_direccion_ya_redondeados_producen_arcos_y_rectas(self):
        for vertices, angulo, radio, px_mm, minimo_arcos in (
            (TRIANGULO, 23, 1.5, 5, 3),
            (CUADRILATERO, 74, 2.4, 5, 3),
            (POLIGONO_CON_MUESCA, 23, 3.8, 5, 4),
            (CUADRILATERO, 23, 2.4, 8, 3),
        ):
            with self.subTest(angulo=angulo, radio=radio, px_mm=px_mm):
                vector, referencia = detectar_hueco(vertices, angulo, radio, px_mm)
                formas, resumen = geometria(vector, px_mm, px_mm)
                agujero, perfil = agujero_dxf(vector, px_mm)
                self.assertTrue(perfil.is_valid)
                self.assertGreaterEqual(resumen['arcos_cad'], minimo_arcos)
                self.assertGreaterEqual(sum(abs(v[2]) > .001 for v in agujero.get_points('xyb')), minimo_arcos)
                self.assertEqual(formas[1][1], 'poly_bulge')
                self.assertLessEqual(len(agujero), 14)
                self.assertLess(perfil.hausdorff_distance(referencia), .26)
                entidades = documento_inicial(vector, px_mm, px_mm)['entidades']
                _, info = construir_stl(entidades, 2.5, precision_stl='maxima')
                self.assertEqual(info['piezas'], 1)
                self.assertAlmostEqual(info['volumen_mm3'], (57 * 62 - perfil.area) * 2.5, delta=.6)


if __name__ == '__main__':
    unittest.main()
