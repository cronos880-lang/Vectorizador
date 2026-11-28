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
vm.runInNewContext(editor + '\n' + prueba, {assert, console, document, redraw:()=>{}});
"""
        resultado = subprocess.run(['node', '-e', codigo], input=prueba, cwd=ROOT,
                                   capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        return resultado.stdout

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
