"""Regresiones del recuadro CAD y del coliso exportado en DXF y STL."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import unittest

import ezdxf
import numpy as np

from motor.editor_cad import dxf_editado
from motor.extrusion_stl import construir_stl
from test_precision_compatibilidad import triangulos_stl

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('node'), 'Node.js no disponible')
class EdicionCADTest(unittest.TestCase):
    def ejecutar(self, prueba):
        codigo = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const editor = fs.readFileSync('editor.js', 'utf8');
const prueba = fs.readFileSync(0, 'utf8');
const document = {getElementById:()=>({style:{}})};
const cv = {width: 843, height: 527, getBoundingClientRect:()=>({
    left:31.75,top:91.25,width:576.5,height:335.25
})};
vm.runInNewContext(editor + '\n' + prueba, {assert, console, document, cv, devicePixelRatio:1.25, redraw:()=>{}});
"""
        resultado = subprocess.run(['node', '-e', codigo], input=prueba, cwd=ROOT,
                                   capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        return resultado.stdout

    def test_puntero_usa_el_rectangulo_real_y_la_resolucion_del_lienzo(self):
        self.ejecutar(r"""
cad.view={x:82,y:454,s:6};
const punto=[37,19],mapa=cadScreen(punto),r=cv.getBoundingClientRect();
const evento={clientX:r.left+mapa[0]*r.width/cv.width,
              clientY:r.top+mapa[1]*r.height/cv.height};
const real=cadAt(...cadCanvasPos(evento));
assert.ok(Math.hypot(real[0]-punto[0],real[1]-punto[1])<1e-10);
""")

    def test_coliso_es_cerrado_y_conserva_semicirculos_en_dxf_y_stl(self):
        texto = self.ejecutar(r"""
const vertices = cadVerticesColiso([10, 10], [16, 18], 2);
assert.deepEqual(Array.from(vertices, v=>v[2]), [0,1,0,1]);
assert.equal(cadVerticesColiso([0,0], [0,0], 3), null);
assert.equal(cadVerticesColiso([0,0], [5,7], 0), null);
assert.ok(Math.abs(cadRadioColiso([10,10], [16,18], [8.4,11.2])-2) < 1e-9);
console.log(JSON.stringify(vertices));
""")
        exterior = {'id': 'pieza', 'tipo': 'rectangle', 'capa': 'CONTORNO_EXTERIOR',
                    'a': [0, 0], 'b': [30, 28]}
        coliso = {'id': 'coliso', 'tipo': 'polyline', 'capa': 'AGUJEROS',
                  'cerrada': True, 'vertices': json.loads(texto)}
        entidades = [exterior, coliso]
        doc = ezdxf.read(io.StringIO(dxf_editado(entidades).decode('utf-8')))
        agujero, = doc.modelspace().query('LWPOLYLINE[layer=="AGUJEROS"]')
        self.assertTrue(agujero.closed)
        np.testing.assert_array_equal(np.asarray(agujero.get_points('xyb'))[:, 2], [0, 1, 0, 1])
        malla, info = construir_stl(entidades, 2.5, precision_stl='maxima')
        np.testing.assert_allclose(np.ptp(triangulos_stl(malla).reshape(-1, 3), axis=0), [30, 28, 2.5])
        self.assertAlmostEqual(info['volumen_mm3'], (30*28 - 10*4 - np.pi*4) * 2.5, delta=.3)

    def test_acota_un_coliso_guardado_y_lo_redimensiona_desde_su_centro(self):
        texto = self.ejecutar(r"""
const segmentos=cadVerticesColiso([10,10],[16,18],2);
const sentidoInverso=segmentos.slice().reverse().map(([x,y],i)=>[x,y,i%2?-1:0]);
const guardado={tipo:'polyline',cerrada:true,vertices:sentidoInverso.slice(1).concat(sentidoInverso.slice(0,1))};
const medidas=cadMedidasColiso(guardado);
assert.ok(Math.abs(medidas.longitud-14)<1e-10);
assert.ok(Math.abs(medidas.diametro-4)<1e-10);
assert.equal(cadRedimensionarColiso(medidas,6,6),null);
const vertices=cadRedimensionarColiso(medidas,18.5,5.25);
const resultado=cadMedidasColiso({...guardado,vertices});
assert.ok(Math.abs(resultado.longitud-18.5)<1e-10);
assert.ok(Math.abs(resultado.diametro-5.25)<1e-10);
for(const k of [0,1])assert.ok(Math.abs(resultado.a[k]+resultado.b[k]-medidas.a[k]-medidas.b[k])<1e-10);
const cruz=(resultado.a[0]-resultado.b[0])*(medidas.a[1]-medidas.b[1])-
           (resultado.a[1]-resultado.b[1])*(medidas.a[0]-medidas.b[0]);
assert.ok(Math.abs(cruz)<1e-10);
vertices[0][0]+=.5;
assert.equal(cadMedidasColiso({...guardado,vertices}),null);
console.log(JSON.stringify(cadRedimensionarColiso(medidas,18.5,5.25)));
""")
        agujero = {'id': 'medido', 'tipo': 'polyline', 'cerrada': True,
                   'capa': 'AGUJEROS', 'vertices': json.loads(texto)}
        exterior = {'id': 'pieza', 'tipo': 'rectangle', 'capa': 'CONTORNO_EXTERIOR',
                    'a': [0, 0], 'b': [30, 28]}
        _, info = construir_stl([exterior, agujero], 2.5, precision_stl='maxima')
        area = (18.5 - 5.25) * 5.25 + np.pi * (5.25/2)**2
        self.assertAlmostEqual(info['volumen_mm3'], (30*28-area)*2.5, delta=.3)

    def test_recuadro_borra_restos_y_tramos_en_un_unico_deshacer(self):
        self.ejecutar(r"""
cadRefresh = () => {};
const borde = {id:'borde',tipo:'polyline',capa:'CONTORNO_EXTERIOR',cerrada:true,
 vertices:[[0,0,0],[5,0,0],[6,1,0],[5,2,0],[0,2,0]]};
const resto = {id:'resto',tipo:'line',capa:'DIBUJO',a:[4.25,2.75],b:[5.25,2.75]};
const circulo = {id:'circulo',tipo:'circle',capa:'AGUJEROS',cx:4,cy:1,radio:1};
const arco = {id:'arco',tipo:'arc',capa:'DIBUJO',a:[4.5,2],b:[6.5,2],paso:[5.5,3.4]};
const curva = {id:'curva',tipo:'curve',capa:'DIBUJO',a:[4.5,1],c1:[5,3.6],c2:[6,3.6],b:[6.5,1]};
cad.entities = [borde, resto, circulo, arco, curva];
const original = JSON.stringify(cad.entities);
cadSeleccionarRecuadro([7, -3], [4, 1]);
assert.equal(JSON.stringify(cad.selectedIds), '["resto","curva"]');
assert.equal(JSON.stringify(cad.selectedSegments),'[{"id":"borde","index":1},{"id":"borde","index":2}]');
cadBorrar();
assert.equal(cad.undo.length, 1);
assert.equal(cad.entities.length, 3);
assert.equal(cad.entities[0].cerrada, false);
assert.equal(cad.entities[0].vertices.length, 4);
assert.ok(cad.entities.some(e => e.id === 'arco'));
assert.ok(cad.entities.some(e => e.id === 'circulo'));
cadDeshacer();
assert.equal(JSON.stringify(cad.entities), original);
cadRehacer();
assert.equal(cad.entities.length, 3);
""")


if __name__ == '__main__':
    unittest.main()
