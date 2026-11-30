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
assert.equal(cadCotaViva(),'Eje horizontal · Ø 4.000 · L total 14.000 mm');
assert.equal(cadResolverPunto([20,.4]).point[1],.4);
cad.draft.second=null;cad.mouse=cadResolverPunto([20,.4]).point;
assert.equal(cadCotaViva(),'Horizontal · Entre centros 20.000 mm');
cad.entities=[{id:'extremo',tipo:'line',a:[20,.4],b:[22,2]}];
assert.equal(cadResolverPunto([20,.45]).point[1],.4);
cad.entities=[];
cad.tool='measure';cad.draft=null;cad.measure={mode:'points',start:[0,0],end:null};
cad.mouse=[3,4];assert.equal(cadCotaViva(),'Distancia 5.000 mm');
cad.mouse=cadResolverPunto([.4,20]).point;
assert.equal(cadCotaViva(),'Vertical · Distancia 20.000 mm');
cadMeasureClick([.4,20]);
assert.equal(cad.measure.end[0],0);
assert.equal(cad.measure.end[1],20);
assert.ok(cad.measure.result.endsWith('Vertical'));
assert.equal(cadCotaViva(),'');

for(const herramienta of ['arc','curve','circle']){
    cad.tool=herramienta;cad.draft={first:[0,0],points:[[0,0]]};
    cad.mouse=cadResolverPunto([20,.4]).point;
    assert.ok(cadCotaViva().startsWith('Horizontal'));
    if(herramienta!=='circle'){
        cad.draft.points.push([10,0]);
        assert.equal(cadResolverPunto([20,.4]).point[1],.4);
    }
}
cad.tool='rectangle';cad.draft={first:[0,0]};
cad.mouse=cadResolverPunto([20,.4]).point;
assert.equal(cadCotaViva(),'Horizontal 20.000 · Vertical 0.400 mm');
cad.tool='select';cad.draft=null;cad.drag={base:{id:'linea',tipo:'line',a:[0,0],b:[10,5]},handle:'b'};
cad.mouse=cadResolverPunto([20,.4]).point;
assert.equal(cadCotaViva(),'Horizontal · 20.000 mm');

const guia={id:'guia',tipo:'line',a:[30,40],b:[70,40]};
const detalle={id:'detalle',tipo:'line',a:[42,41.5],b:[41,45]};
cad.entities=[circulo,guia,detalle];cad.view.s=10;
for(const handle of ['center',null]){
    const start=handle==='center'?[7.15,13]:[4,13];
    const d={base:circulo,handle,start};
    // La coordenada referenciada es el centro real, aunque se agarre el borde.
    const q=cadPreverArrastre(d,[start[0]+35,start[1]+27.3]);
    assert.equal(q.snap.id,'guia');
    assert.equal(q.snap.label,'Centro sobre línea');
    assert.equal(q.ent.cx,42);
    assert.equal(q.ent.cy,40);
    assert.equal(q.ent.radio,3);
    assert.equal(cadPreverArrastre(d,start).ent.cy,13);
}
cad.entities=[circulo,guia];
assert.equal(cadAjustarCentroCirculo([50.2,40.3],circulo.id).kind,'medio');
assert.equal(cadAjustarCentroCirculo([75,40.3],circulo.id),null);
assert.equal(cadAjustarCentroCirculo([43,50],circulo.id),null);

cad.view={x:0,y:0,s:1};
cadDibujarAvisos([319,5],'20.000 mm','PUNTO MEDIO',true);
assert.equal(textos.length,3);
assert.equal(cajas.length,1);
assert.ok(textos[1][2]>textos[0][2]&&textos[2][2]>textos[1][2]);
assert.equal(textos[0][1],textos[1][1]);
const [x,y,w,h]=cajas[0];
assert.ok(x>=0&&y>=0&&x+w<=320&&y+h<=250);
`;
const textos=[],cajas=[];
const ctx={save(){},restore(){},strokeRect(){},measureText:t=>({width:t.length*10}),
    fillRect:(...v)=>cajas.push(v),fillText:(...v)=>textos.push(v)};
vm.runInNewContext(editor + '\n' + pruebas, {
    assert, devicePixelRatio:2, document:{getElementById:()=>({})}, redraw:()=>{},
    cv:{width:320,height:250},ctx,textos,cajas
});
"""
        resultado = subprocess.run(
            ['node', '-'], input=codigo, cwd=ROOT, capture_output=True, encoding='utf-8')
        self.assertEqual(resultado.returncode, 0, resultado.stderr)


if __name__ == '__main__':
    unittest.main()
