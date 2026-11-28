"""Pruebas de limpieza general: sin fotos privadas ni geometría ajustada a una pieza."""
import unittest
import numpy as np
import cv2

from motor.filtrado_geometrico import podar_lineas_espurias, contorno_dudoso


def muestra(pixeles_mm=5, rotar=False):
    """Perfil con un tabulado largo estrecho y un agujero real."""
    pp=pixeles_mm
    m=np.zeros((54*pp, 94*pp),np.uint8)
    cv2.rectangle(m,(12*pp,10*pp),(82*pp,44*pp),255,-1)
    cv2.circle(m,(46*pp,27*pp),3*pp,0,-1)
    cv2.rectangle(m,(2*pp,20*pp),(12*pp,21*pp),255,-1)
    if rotar:
        m=cv2.rotate(m,cv2.ROTATE_90_CLOCKWISE)
    return m


class FiltradoGeometricoTest(unittest.TestCase):
    def prueba_escena(self,pp,rotar=False):
        mask=muestra(pp,rotar)
        # Primera foto ve el perfil + una línea de la plantilla; la segunda
        # lo ve sin la línea. Ambas fotos abarcan toda la región de prueba.
        a=mask.copy()
        b=mask.copy()
        linea=np.zeros_like(mask)
        if rotar:
            cv2.rectangle(linea,(20*pp,2*pp),(21*pp,12*pp),255,-1)
        else:
            cv2.rectangle(linea,(2*pp,20*pp),(12*pp,21*pp),255,-1)
        b[linea>0]=0
        cob=np.ones_like(mask)*255
        return mask,a,b,cob

    def test_quita_linea_falsa_en_escala_5_px_mm(self):
        mascara,a,b,c=self.prueba_escena(5)
        resultado, notas=podar_lineas_espurias(mascara,5,(a,b),(c,c))
        self.assertEqual(len(notas),1)
        self.assertEqual(cv2.boundingRect(cv2.findNonZero(resultado))[0],12*5-1 if False else 12*5)
        self.assertEqual(resultado[27*5,46*5],0)
        self.assertLess(np.count_nonzero(mascara!=resultado)/np.count_nonzero(mascara),.03)

    def test_quita_linea_falsa_en_otra_resolucion(self):
        mascara,a,b,c=self.prueba_escena(10)
        resultado, notas=podar_lineas_espurias(mascara,10,(a,b),(c,c))
        self.assertEqual(len(notas),1)
        self.assertEqual(cv2.boundingRect(cv2.findNonZero(resultado))[0],12*10)

    def test_cambia_orientacion_y_no_depende_de_coordenadas(self):
        mascara,a,b,c=self.prueba_escena(5,rotar=True)
        resultado, notas=podar_lineas_espurias(mascara,5,(a,b),(c,c))
        self.assertEqual(len(notas),1)
        self.assertLess(np.count_nonzero(mascara!=resultado)/np.count_nonzero(mascara),.03)

    def test_conserva_pestana_real_si_ambas_fotos_la_ven(self):
        m=muestra()
        c=np.ones_like(m)*255
        resultado,notas=podar_lineas_espurias(m,5,(m,m),(c,c))
        self.assertEqual(len(notas),0)
        np.testing.assert_array_equal(resultado,m)

    def test_no_borra_detalle_si_solo_una_foto_cubre_la_zona(self):
        m=muestra()
        c=np.ones_like(m)*255
        segunda=m.copy()
        segunda[20*5:22*5,:]=0
        visibilidad=c.copy()
        visibilidad[:,:12*5]=0
        resultado,notas=podar_lineas_espurias(m,5,(m,segunda),(c,visibilidad))
        self.assertEqual(notas,[])
        np.testing.assert_array_equal(resultado,m)

    def test_detecta_posibles_reflejos_sin_borrar_huecos(self):
        irregular=np.array([[[0,0]],[[20,0]],[[18,3]],[[8,5]],
                            [[19,13]],[[13,18]],[[1,8]]],np.int32)
        circulo=cv2.ellipse2Poly((30,30),(10,10),0,0,360,10).reshape(-1,1,2)
        triangulo=np.array([[[0,0]],[[20,0]],[[10,18]]],np.int32)
        self.assertTrue(contorno_dudoso(irregular,5))
        self.assertFalse(contorno_dudoso(circulo,5))
        self.assertFalse(contorno_dudoso(triangulo,5))

    def test_rechaza_parametros_incoherentes(self):
        m=muestra()
        with self.assertRaisesRegex(ValueError,'fotografías'):
            podar_lineas_espurias(m,5,(m,m),(m,m[:10]))


if __name__=='__main__':
    unittest.main()
