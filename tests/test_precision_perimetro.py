"""Regresión exterior con polígonos de referencia definidos en milímetros."""
import unittest

import cv2
import numpy as np

from motor.filtrado_geometrico import podar_lineas_espurias, tramos_plantilla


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


def pieza_con_regla(pixeles_mm, angulo):
    """Regla A4 V2.1 que sobresale por los dos lados del cuerpo."""
    pieza = np.zeros((250 * pixeles_mm, 250 * pixeles_mm), np.uint8)
    rotacion = cv2.getRotationMatrix2D((110., 80.), angulo, 1.)
    rotacion[:, 2] += [20, 30]

    def transformar(puntos):
        puntos = np.asarray(puntos, dtype=np.float64).reshape(-1, 1, 2)
        return cv2.transform(puntos, rotacion).reshape(-1, 2) * pixeles_mm

    def pintar(mascara, puntos, color):
        cv2.fillPoly(mascara, [np.rint(transformar(puntos)).astype(np.int32)], color)

    pintar(pieza, [(70, 25), (134, 25), (134, 75), (96, 75), (96, 82), (70, 82)], 255)
    pintar(pieza, [(134, 62), (143, 62), (143, 64), (134, 64)], 255)
    pintar(pieza, [(85, 42), (91, 42), (88, 49)], 0)
    con_regla = pieza.copy()
    pintar(con_regla, [(16, 36.7), (195, 36.7), (195, 39.3), (16, 39.3)], 255)
    parcial = np.zeros_like(pieza)
    pintar(parcial, [(58, -100), (400, -100), (400, 300), (58, 300)], 255)
    lineas = transformar(tramos_plantilla('V2.1')).reshape(-1, 2, 2)
    return pieza, con_regla, parcial, lineas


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


class TrazosDeFondoTest(unittest.TestCase):
    def test_linea_gruesa_exterior_corrobora_fondo_en_ambas_extensiones(self):
        pieza, con_regla, _, _ = pieza_con_regla(5, 0)
        cobertura = np.full_like(pieza, 255)
        resultado, incidencias = podar_lineas_espurias(
            con_regla, 5, (con_regla, pieza), (cobertura, cobertura))
        np.testing.assert_array_equal(resultado, pieza)
        self.assertEqual([nota['tipo'] for nota in incidencias], ['prolongacion_unilateral'] * 2)

    def test_trazo_impreso_se_recorta_con_segunda_cobertura_parcial(self):
        for pixeles_mm, angulo in ((4, 0), (5, 23), (8, 89)):
            with self.subTest(pixeles_mm=pixeles_mm, angulo=angulo):
                pieza, con_regla, parcial, lineas = pieza_con_regla(pixeles_mm, angulo)
                cobertura = np.full_like(pieza, 255)
                resultado, incidencias = podar_lineas_espurias(
                    con_regla, pixeles_mm, (pieza, con_regla), (parcial, cobertura),
                    lineas_plantilla=(None, lineas))
                np.testing.assert_array_equal(resultado, pieza)
                self.assertIn('trazo_impreso_corroborado', [nota['tipo'] for nota in incidencias])

    def test_linea_desplazada_del_trazo_impreso_no_autoriza_recorte_parcial(self):
        pieza, con_regla, parcial, lineas = pieza_con_regla(5, 0)
        cobertura = np.full_like(pieza, 255)
        resultado, incidencias = podar_lineas_espurias(
            con_regla, 5, (con_regla, pieza), (cobertura, parcial),
            lineas_plantilla=(lineas + (0, 15), None))
        self.assertEqual([nota['tipo'] for nota in incidencias], ['prolongacion_unilateral'])
        np.testing.assert_array_equal(resultado[:, :450], con_regla[:, :450])

    def test_pestanas_alineadas_con_regla_se_conservan_si_otra_vista_las_confirma(self):
        pieza, con_regla, parcial, lineas = pieza_con_regla(5, 0)
        cobertura = np.full_like(pieza, 255)
        contraria = cv2.bitwise_and(con_regla, parcial)
        resultado, incidencias = podar_lineas_espurias(
            con_regla, 5, (con_regla, contraria), (cobertura, parcial),
            lineas_plantilla=(lineas, None))
        self.assertEqual(incidencias, [])
        np.testing.assert_array_equal(resultado, con_regla)


if __name__ == '__main__':
    unittest.main()
