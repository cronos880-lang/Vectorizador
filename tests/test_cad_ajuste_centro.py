"""Verifica el ajuste del editor a centros y circunferencias."""
import shutil
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('node'), 'Node.js no disponible')
class AjusteCentroCADTest(unittest.TestCase):
    def test_centro_exacto_en_linea_y_coliso_con_circunferencia_separada(self):
        codigo = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const editor = fs.readFileSync('editor.js', 'utf8');
const pruebas = `
const circulo = {id:'hueco',tipo:'circle',cx:7,cy:13,radio:3};
cad.entities = [circulo];
cad.view.s = 2;
for (const herramienta of ['line','coliso']) {
    cad.tool = herramienta;
    const centro = cadResolverPunto([7.4, 12.8]);
    assert.equal(centro.snap.kind, 'centro');
    assert.equal(centro.snap.label, 'Centro');
    assert.equal(centro.point[0], 7);
    assert.equal(centro.point[1], 13);

    const borde = cadResolverPunto([10.2, 13]);
    assert.equal(borde.snap.kind, 'trazado');
    assert.equal(borde.point[0], 10);
    assert.equal(borde.point[1], 13);
}
assert.equal(cadSnapPoint([7, 13], 'hueco'), null);

cad.view.s = 20;
cad.tool = 'line';
assert.equal(cadSnapPoint([7.79, 13]).kind, 'centro');
assert.equal(cadSnapPoint([7.81, 13]), null);
cad.view.s = 2;
cad.draft = {first:[6, 0]};
cad.entities.push({id:'base',tipo:'line',a:[6,0],b:[18,0]});
const final = cadResolverPunto([7.3, 13.3]);
assert.equal(final.snap.kind, 'centro');
assert.equal(final.point[0], 7);
assert.equal(final.point[1], 13);
assert.equal(final.angle, null);
const slot={id:'ranura',tipo:'polyline',cerrada:true,vertices:cadVerticesColiso([4,6],[10,14],2)};
cad.entities=[slot];cad.draft=null;cad.view.s=12;
const medio=cadResolverPunto([7.25,9.7]);
assert.equal(medio.snap.label,'Centro del coliso');
assert.equal(medio.snap.kind,'centro');
assert.equal(medio.point[0],7);
assert.equal(medio.point[1],10);
assert.notEqual(cadResolverPunto([8.6,8.8]).snap.kind,'centro');

cad.entities=[];cad.draft={first:[0,0]};
cad.mouse=cadResolverPunto([.4,20]).point;
assert.equal(cad.mouse[0],0);
assert.equal(cadCotaViva(),'Vertical · 20.000 mm');
cad.mouse=cadResolverPunto([20,.4]).point;
assert.equal(cadCotaViva(),'Horizontal · 20.000 mm');
assert.equal(cadResolverPunto([4,5]).point[0],4);
cad.tool='coliso';cad.mouse=[6,8];
assert.equal(cadCotaViva(),'Entre centros 10.000 mm');
cad.draft.second=[10,0];cad.mouse=[3,2];
assert.equal(cadCotaViva(),'Ø 4.000 · L total 14.000 mm');
cad.tool='measure';cad.draft=null;cad.measure={mode:'points',start:[0,0],end:null};
cad.mouse=[3,4];assert.equal(cadCotaViva(),'Distancia 5.000 mm');
cad.measure.end=[3,4];assert.equal(cadCotaViva(),'');
`;
vm.runInNewContext(editor + '\n' + pruebas, {assert, devicePixelRatio:2});
"""
        resultado = subprocess.run(
            ['node', '-'], input=codigo, cwd=ROOT, capture_output=True, encoding='utf-8')
        self.assertEqual(resultado.returncode, 0, resultado.stderr)


if __name__ == '__main__':
    unittest.main()
