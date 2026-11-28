"""Regresión exterior con polígonos de referencia definidos en milímetros."""
import unittest

import cv2
import numpy as np

from motor.filtrado_geometrico import podar_lineas_espurias


def muestra(pixeles_mm, angulo):
    pieza = np.zeros((100 * pixeles_mm, 100 * pixeles_mm), np.uint8)
    rotacion = cv2.getRotationMatrix2D((50., 50.), angulo, 1.)

    def rasterizar(puntos):
        puntos = np.asarray(puntos, dtype=float).reshape(-1, 1, 2)
        return np.rint(cv2.transform(puntos, rotacion) * pixeles_mm).astype(np.int32)

    cv2.fillPoly(pieza, [rasterizar([
        (20, 25), (73, 25), (73, 66), (45, 66), (45, 77), (20, 77),
    ])], 255)
    cv2.fillPoly(pieza, [rasterizar([(19, 30), (15, 30), (15, 32), (20, 32)])], 255)
    cv2.fillPoly(pieza, [rasterizar([(28, 36), (40, 36), (32, 47)])], 0)
    con_saliente = pieza.copy()
    cv2.fillPoly(con_saliente, [rasterizar([
        (55, 25), (55.6, 20.8), (58.7, 21.1), (59.5, 25),
    ])], 255)
    return pieza, con_saliente


class PrecisionPerimetroTest(unittest.TestCase):
    def test_suprime_saliente_corto_y_recupera_contorno_completo(self):
        for pixeles_mm in (3, 5, 10):
            for angulo in (0, 23, 47, 91, 163):
                with self.subTest(pixeles_mm=pixeles_mm, angulo=angulo):
                    pieza, saliente = muestra(pixeles_mm, angulo)
                    cobertura = np.full_like(pieza, 255)
                    resultado, incidencias = podar_lineas_espurias(
                        saliente, pixeles_mm, (saliente, pieza), (cobertura, cobertura))
                    self.assertEqual(len(incidencias), 1)
                    np.testing.assert_array_equal(resultado, pieza)

    def test_conserva_saliente_corto_si_ambas_vistas_lo_confirman(self):
        _, saliente = muestra(5, 23)
        cobertura = np.full_like(saliente, 255)
        resultado, incidencias = podar_lineas_espurias(
            saliente, 5, (saliente, saliente), (cobertura, cobertura))
        self.assertEqual(incidencias, [])
        np.testing.assert_array_equal(resultado, saliente)

    def test_conserva_saliente_cuando_parte_no_tiene_segunda_cobertura(self):
        pieza, saliente = muestra(5, 0)
        cobertura = np.full_like(pieza, 255)
        # La cobertura puede faltar en la punta o justo en el pie, fuera
        # del residuo morfológico que identificó inicialmente el saliente.
        for zona in (slice(100, 108), slice(123, 125)):
            with self.subTest(zona=zona):
                parcial = cobertura.copy()
                parcial[zona, :] = 0
                resultado, incidencias = podar_lineas_espurias(
                    saliente, 5, (saliente, pieza), (cobertura, parcial))
                self.assertEqual(incidencias, [])
                np.testing.assert_array_equal(resultado, saliente)

    def test_tolera_desfase_pequeno_entre_perimetros(self):
        pieza, _ = muestra(5, 23)
        desplazada = np.roll(pieza, shift=(2, 3), axis=(0, 1))
        fusion = cv2.bitwise_or(pieza, desplazada)
        cobertura = np.full_like(pieza, 255)
        resultado, incidencias = podar_lineas_espurias(
            fusion, 5, (desplazada, pieza), (cobertura, cobertura))
        self.assertEqual(incidencias, [])
        np.testing.assert_array_equal(resultado, fusion)

    def test_no_abre_un_hueco_existente_al_recortar_un_saliente(self):
        pieza = np.zeros((200, 200), np.uint8)
        cv2.rectangle(pieza, (40, 40), (160, 160), 255, -1)
        saliente = pieza.copy()
        cv2.rectangle(saliente, (90, 20), (110, 40), 255, -1)
        cv2.rectangle(saliente, (97, 38), (103, 44), 0, -1)
        cobertura = np.full_like(pieza, 255)
        resultado, incidencias = podar_lineas_espurias(
            saliente, 5, (saliente, pieza), (cobertura, cobertura))
        self.assertEqual(incidencias, [])
        np.testing.assert_array_equal(resultado, saliente)


if __name__ == '__main__':
    unittest.main()
