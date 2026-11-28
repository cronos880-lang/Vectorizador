"""Regresiones ópticas y geométricas con escenas rasterizadas de dimensiones conocidas."""
import unittest

import cv2
import numpy as np

from motor.agujeros_adicionales import recuperar_agujeros
from motor.editor_cad import documento_inicial
from motor.exportar import geometria
from motor.vectorizar import extraer_contornos


class PrecisionHuecosTest(unittest.TestCase):
    def test_mide_circulos_y_conserva_formas_en_distintos_materiales_y_tamanos(self):
        for factor, material, fondo, orientacion in (
            (1, (21, 28, 35), (188, 188, 188), None),
            (2, (86, 68, 53), (216, 224, 225), cv2.ROTATE_90_CLOCKWISE),
            (3, (116, 107, 87), (245, 242, 241), cv2.ROTATE_180),
        ):
            with self.subTest(factor=factor, material=material, orientacion=orientacion):
                imagen = np.full((210*factor, 310*factor, 3), fondo, dtype=np.uint8)
                cv2.rectangle(imagen, (30*factor, 27*factor), (280*factor, 177*factor), material, -1)
                cv2.circle(imagen, (69*factor, 63*factor), 7*factor, fondo, -1)
                cv2.circle(imagen, (231*factor, 119*factor), 18*factor, fondo, -1)
                cv2.ellipse(imagen, (130*factor, 69*factor), (20*factor, 14*factor),
                            21, 0, 360, fondo, -1)
                irregular = np.int32([(80, 100), (116, 100), (117, 113), (101, 113),
                                      (100, 126), (75, 123)]) * factor
                cv2.fillPoly(imagen, [irregular], fondo)
                if orientacion is not None:
                    imagen = cv2.rotate(imagen, orientacion)
                vector = extraer_contornos(imagen, 150)
                formas, resumen = geometria(vector, factor*3, factor*3)
                radios = sorted(datos[1] for _, tipo, datos in formas if tipo == 'circle')
                np.testing.assert_allclose(radios, [7/3, 18/3], atol=.12)
                self.assertEqual(resumen['agujeros_polilinea'], 2)
                self.assertEqual(len(documento_inicial(vector, factor*3, factor*3)['entidades']), 5)

    def test_luz_metal_y_textura_no_se_recuperan_como_huecos(self):
        papel = (193, 193, 193)
        imagen = np.full((310, 480, 3), papel, dtype=np.uint8)
        cv2.rectangle(imagen, (50, 45), (425, 256), (48, 56, 63), -1)
        # Descarte óptico de un brillo sobreexpuesto y un inserto de color propio.
        cv2.circle(imagen, (150, 110), 12, (252, 252, 252), -1)
        cv2.circle(imagen, (285, 110), 12, (210, 160, 145), -1)
        cv2.circle(imagen, (200, 190), 11, papel, -1)
        # Una sombra en un posible agujero exige comprobación, no borrado.
        cv2.circle(imagen, (340, 190), 10, (146, 146, 146), -1)
        cv2.line(imagen, (250, 175), (250, 205), (142, 142, 142), 1)
        cv2.rectangle(imagen, (7, 8), (35, 25), (18, 18, 18), -1)
        vector = extraer_contornos(imagen, 125)
        self.assertEqual(vector['regiones_superficiales_descartadas'], 2)
        self.assertEqual(vector['bbox_px'], [50, 45, 376, 212])
        huecos = [c for c in recuperar_agujeros(imagen, vector)['contornos'] if c['tipo'] == 'interior']
        self.assertEqual(len(huecos), 2)
        self.assertEqual(sum(bool(c.get('revision_recomendada')) for c in huecos), 1)

    def test_pared_delgada_y_esquina_sin_mediana_global(self):
        imagen = np.full((250, 340, 3), 218, dtype=np.uint8)
        cv2.rectangle(imagen, (35, 35), (305, 208), (47, 47, 47), -1)
        cv2.rectangle(imagen, (170, 36), (213, 43), (218, 218, 218), -1)
        vector = extraer_contornos(imagen, 125)
        self.assertEqual(vector['bbox_px'], [35, 35, 271, 174])
        exterior, hueco = vector['contornos']
        self.assertIn([35.0, 35.0], exterior['puntos'])
        self.assertEqual(hueco['tipo'], 'interior')
        self.assertEqual(len(hueco['puntos']), 4)
        self.assertEqual(geometria(vector, 5, 5)[1]['agujeros_circulares'], 0)


if __name__ == '__main__':
    unittest.main()
