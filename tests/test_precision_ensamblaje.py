"""Piezas sintéticas con verdad geométrica para la fusión métrica de dos fotos."""
import unittest

import cv2
import numpy as np

from motor.multiparte import (
    _ajuste_rigido, _canvas, _contornos, _fusionar_vistas, _huecos_opticos_dudosos,
    _mascara_pieza,
)


class PrecisionEnsamblajeTest(unittest.TestCase):
    def test_alineacion_no_absorbe_un_error_de_escala(self):
        puntos = np.array([[-20., -5.], [20., -5.], [20., 5.], [-20., 5.]])
        for grados in (12., 172.9):
            with self.subTest(grados=grados):
                angulo = np.deg2rad(grados)
                c, s = np.cos(angulo), np.sin(angulo)
                rotacion = np.array([[c, -s], [s, c]])
                destino = 1.01 * puntos @ rotacion.T + [175., 45.]
                T = _ajuste_rigido(puntos, destino)
                np.testing.assert_allclose(T[:, :2], rotacion, atol=1e-12)
                np.testing.assert_allclose(T[:, 2], [175., 45.], atol=1e-12)
                trasladados = puntos @ T[:, :2].T + T[:, 2]
                self.assertAlmostEqual(np.linalg.norm(trasladados[1]-trasladados[0]), 40.)

    def test_umbral_respeta_material_claro_y_excluye_marcador_mayor(self):
        foto = np.full((300, 380), 233, np.uint8)
        foto[25:125, 25:125] = 25
        esquinas = (np.array([[25, 25], [124, 25], [124, 124], [25, 124]]),)
        for valor, umbral in ((38, 120), (150, 160)):
            with self.subTest(valor=valor):
                foto[180:186, 200:350] = valor
                mascara = _mascara_pieza(foto, umbral, esquinas)
                self.assertEqual(np.count_nonzero(mascara), 900)
                self.assertEqual(mascara[182, 300], 255)
                self.assertEqual(mascara[50, 50], 0)

    def test_reconciliacion_reduce_error_de_bordes_y_agujeros(self):
        referencia = np.zeros((145, 180), np.uint8)
        cv2.rectangle(referencia, (35, 36), (138, 103), 255, cv2.FILLED)
        cv2.circle(referencia, (85, 72), 13, 0, cv2.FILLED)
        vistas = (np.roll(referencia, -1, axis=1), np.roll(referencia, 1, axis=1))
        cobertura = np.full_like(referencia, 255)
        fusionada = _fusionar_vistas(vistas, (cobertura, cobertura), tolerancia=2.)
        error_or = np.count_nonzero(cv2.bitwise_or(*vistas) != referencia)
        error_fusion = np.count_nonzero(fusionada != referencia)
        self.assertGreater(error_or, 140)
        self.assertLess(error_fusion, error_or / 4)
        area_fusion = np.count_nonzero(fusionada[55:90, 65:105] == 0)
        area_real = np.count_nonzero(referencia[55:90, 65:105] == 0)
        self.assertAlmostEqual(area_fusion, area_real, delta=.02 * area_real)

    def test_union_conserva_ranura_estrecha_y_pestana_fuera_del_solape(self):
        referencia = np.zeros((220, 340), np.uint8)
        cv2.rectangle(referencia, (30, 60), (304, 160), 255, cv2.FILLED)
        cv2.rectangle(referencia, (40, 45), (42, 61), 255, cv2.FILLED)
        cv2.rectangle(referencia, (120, 80), (154, 82), 0, cv2.FILLED)
        cv2.circle(referencia, (176, 125), 13, 0, cv2.FILLED)
        vista1 = referencia[:, :235].copy()
        vista2 = referencia[:, 80:].copy()
        cv2.circle(vista1, (198, 89), 8, 0, cv2.FILLED)
        H = np.diag([.2, .2, 1.])
        T = np.array([[1., 0., 16.], [0., 1., 0.], [0., 0., 1.]])
        a = {'imagen': cv2.cvtColor(vista1, cv2.COLOR_GRAY2BGR), 'mascara': vista1, 'H': H}
        b = {'imagen': cv2.cvtColor(vista2, cv2.COLOR_GRAY2BGR), 'mascara': vista2, 'H': H}
        unida, solape, _, marcas, _, _, _ = _canvas(a, b, T)
        self.assertGreater(solape, .5)
        x, y, w, h = cv2.boundingRect(unida)
        self.assertEqual((w, h), (275, 116))
        np.testing.assert_array_equal(unida[y:y+h, x:x+w], referencia[45:161, 30:305])
        contornos = _contornos(unida, marcas)
        self.assertEqual(len(contornos), 3)
        circulos = [c['circulo'] for c in contornos if 'circulo' in c]
        self.assertEqual(len(circulos), 1)
        self.assertAlmostEqual(circulos[0]['radio_px'] / 5, 2.6, delta=.04)

    def test_detalle_de_superficie_persistente_se_marca_para_revision(self):
        foto = np.full((200, 220, 3), 175, np.uint8)
        foto[30:171, 30:191] = 50
        cv2.circle(foto, (70, 90), 10, (175, 175, 175), cv2.FILLED)
        cv2.circle(foto, (145, 90), 10, (255, 255, 255), cv2.FILLED)
        mascara = _mascara_pieza(cv2.cvtColor(foto, cv2.COLOR_BGR2GRAY), 120)
        dudosos = _huecos_opticos_dudosos(foto, mascara)
        self.assertEqual(len(dudosos), 1)
        self.assertEqual(cv2.boundingRect(dudosos[0]), (135, 80, 21, 21))
        marcas = np.zeros_like(mascara)
        cv2.drawContours(marcas, dudosos, -1, 255, cv2.FILLED)
        contornos = _contornos(mascara, marcas)
        self.assertEqual(len(contornos), 3)
        self.assertEqual(sum(c.get('revision_recomendada', False) for c in contornos), 1)


if __name__ == '__main__':
    unittest.main()
