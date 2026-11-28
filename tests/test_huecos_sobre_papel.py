"""La base A4 uniforme evita ensuciar huecos que dejan ver otro soporte."""
from unittest import TestCase

import cv2
import numpy as np

from motor.huecos_multiparte import restaurar_huecos_sobre_papel


class HuecosSobrePapelTest(TestCase):
    def setUp(self):
        mascara = np.zeros((180, 240), np.uint8)
        cv2.rectangle(mascara, (20, 20), (220, 155), 255, -1)
        self.nitida = mascara.copy()
        vertices = np.int32([[83, 47], [158, 61], [147, 113], [106, 125], [79, 100]])
        cv2.fillPoly(self.nitida, [vertices], 0)
        self.otro_fondo = self.nitida.copy()
        for y in range(47, 125, 8):
            self.otro_fondo[y:y+5, 79:130] = mascara[y:y+5, 79:130]
        self.cobertura = np.full_like(mascara, 255)
        self.papel = self.cobertura.copy()
        self.fuera = np.zeros_like(mascara)

    def test_recupera_borde_que_muestra_fondo_uniforme(self):
        unida = cv2.bitwise_or(self.nitida, self.otro_fondo)
        self.assertGreater(np.count_nonzero(unida != self.nitida), 200)
        nueva, total = restaurar_huecos_sobre_papel(
            unida, (self.nitida, self.otro_fondo), (self.cobertura, self.cobertura),
            (self.papel, self.fuera), 5)
        self.assertEqual(total, 1)
        np.testing.assert_array_equal(nueva, self.nitida)

    def test_conserva_discrepancia_en_papel_o_sin_apoyo(self):
        mascara_llena = self.nitida.copy()
        mascara_llena[46:126, 78:160] = 255
        for otra, papel in ((self.otro_fondo, self.papel), (mascara_llena, self.fuera)):
            with self.subTest(mismo_fondo=papel is self.papel):
                unida = cv2.bitwise_or(self.nitida, otra)
                nueva, total = restaurar_huecos_sobre_papel(
                    unida, (self.nitida, otra), (self.cobertura, self.cobertura),
                    (self.papel, papel), 5)
                self.assertEqual(total, 0)
                np.testing.assert_array_equal(nueva, unida)
