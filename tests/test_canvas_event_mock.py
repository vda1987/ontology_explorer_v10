"""Optional Node.js mock test of the actual editor payload and Python integration path.
Does NOT replace a live Streamlit/PyVis browser test. Run with Node.js available.
"""
import contextlib
import json
from pathlib import Path
import sys
import types

from rdflib import Graph, URIRef, Literal, RDF, RDFS, OWL

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

class Session(dict):
    __getattr__=dict.__getitem__
    __setattr__=dict.__setitem__
class Rerun(BaseException): pass

def deco(func=None,**kwargs):
    return func if callable(func) else (lambda f:f)

def noop(*args,**kwargs): pass
st=types.ModuleType('streamlit')
st.session_state=Session();st.cache_data=deco;st.cache_resource=deco;st.set_page_config=noop
st.spinner=lambda *args,**kwargs:contextlib.nullcontext()
for method in ('title','caption','info','warning','error','success','write'):
    setattr(st,method,noop)
st.button=lambda *args,**kwargs:False
st.rerun=lambda:(_ for _ in ()).throw(Rerun())
components=types.ModuleType('streamlit.components');v1=types.ModuleType('streamlit.components.v1');components.v1=v1
st.components=components
captured={}
def declare(*args,**kwargs):
    def component(**args):captured.update(args);return None
    return component
v1.declare_component=declare;v1.html=lambda html,**kwargs:captured.update(editor_html=html)
pyvis=types.ModuleType('pyvis');network=types.ModuleType('pyvis.network');network.Network=type('Network',(),{});pyvis.network=network
sys.modules.update({'streamlit':st,'streamlit.components':components,'streamlit.components.v1':v1,'pyvis':pyvis,'pyvis.network':network})

import app, legacy_editor as editor
from canvas_workspace import CanvasDocument, LAYER, NEW_LAYER, node_layers, layer_color
from ontology_engine import read_graph, VIS, label_of
app.init_state()

# Vis DataSet behavior required by the actual V10.1 editor script.
MOCK='''<!doctype html><html><head><meta charset="utf-8"></head><body><div id="mynetwork" style="width:100%;height:900px;"></div><script>
class DataSet {
  constructor(){this.m=new Map();}
  get length(){return this.m.size;}
  add(items){for(const i of Array.isArray(items)?items:[items]){if(this.m.has(i.id))throw Error('duplicate id '+i.id);this.m.set(i.id,{...i});}}
  update(items){for(const i of Array.isArray(items)?items:[items])this.m.set(i.id,{...this.m.get(i.id),...i});}
  get(query){if(query===undefined)return [...this.m.values()];if(typeof query==='object'&&query!==null)return [...this.m.values()].filter(query.filter||(()=>true));return this.m.get(query)||null;}
  remove(items){for(const i of Array.isArray(items)?items:[items])this.m.delete(typeof i==='object'?i.id:i);}
  clear(){this.m.clear();}
}
var nodes=new DataSet(),edges=new DataSet();
// Test-only storage for opaque-origin srcdoc documents.
try{localStorage.getItem('test')}catch(e){const store=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)}});}
var network={handlers:{},stopSimulation(){},startSimulation(){},setOptions(){},redraw(){},once(){},fit(){},unselectAll(){},on(n,f){this.handlers[n]=f;},getPositions(ids){return Object.fromEntries(ids.map(id=>[id,{x:0,y:0}]));},emit(n,data){this.handlers[n]?.(data);}};
</script></body></html>'''
class MockNetwork:
    def generate_html(self,**kwargs):return MOCK
editor.build_pyvis=lambda *args,**kwargs:MockNetwork()

PROD='https://example.org/legre-demo/production#'; DIST='https://example.org/legre-demo/distribution#'
a=CanvasDocument('demo_integration_production.ttl',(ROOT/'demo_integration_production.ttl').read_bytes())
b=CanvasDocument('demo_integration_distribution.ttl',(ROOT/'demo_integration_distribution.ttl').read_bytes())
old=app.commit_canvas(None,[a],300,800,30000)

def render_args(data, **override):
    config={'editorId':data['session_id'],'bridgeEnabled':True,'requestId':st.session_state.pending_request_id,'pendingCount':len(st.session_state.pending_documents),
            'pendingNames':[d.name for d in st.session_state.pending_documents], 'ack':st.session_state.canvas_ack,'error':st.session_state.canvas_error,
            'maxNodes':300,'maxEdges':800,'layerColors':{name:layer_color(name) for _,n in data['projection'].nodes(data=True) for name in n.get('layers',[])},'userNamespace':data['user_namespace']}
    config.update(override)
    editor.LABEL_OVERRIDES.clear()
    for s in set(data['graph'].subjects(RDFS.label,None)): editor.LABEL_OVERRIDES[str(s)]=label_of(data['graph'],s)
    editor.render_direct_graph_editor(data['graph'],Graph(),data['graph'],data['path'],data['path'].with_name('mod.ttl'),editor_projection=data['projection'],canvas_config=config)
    return {k:captured[k] for k in ('editor_html','editor_id','config','height')}


import re, subprocess, tempfile

def run_editor(data, mode, directory):
    args=render_args(data)
    script=re.findall(r'<script>(.*?)</script>',args['editor_html'],re.S)[-1]
    j=directory/'fixture.js'; cfg=directory/'config.json'; output=directory/'event.json'
    j.write_text(script,encoding='utf-8');cfg.write_text(json.dumps(args['config']),encoding='utf-8')
    subprocess.run(['node','--check',str(j)],check=True)
    subprocess.run(['node',str(ROOT/'tests/test_editor_mock.cjs'),str(j),str(cfg),str(output),mode],check=True)
    raw=json.loads(output.read_text(encoding='utf-8'))
    return {'editor_id':raw['editorId'],'event_id':raw['eventId'],'operation':raw['operation'],'request_id':raw['requestId'],'ttl':raw['ttl']}

def commit(value,data):
    try:app.process_canvas_event(value,data,300,800,30000)
    except Rerun:pass

with tempfile.TemporaryDirectory() as temp:
    directory=Path(temp)
    app.queue_documents([b])
    event=run_editor(old,'integrate',directory)
    commit(event,old)
    new=st.session_state.editor_data
    assert new['session_id']!=old['session_id'],st.session_state.canvas_error
    assert not st.session_state.pending_documents
    assert len(new['projection'])==9
    assert (URIRef(PROD+'OrchardDemo'),URIRef(PROD+'produces'),URIRef(PROD+'AppleBatchDemo')) not in new['graph']
    assert (URIRef(PROD+'OrchardDemo'),RDFS.comment,Literal('Edited before integration',lang='en')) in new['graph']
    assert (URIRef(PROD+'OrchardDemo'),VIS.color,Literal('#77B255')) in new['graph']
    assert (URIRef(DIST+'CentreDemo'),RDF.type,OWL.NamedIndividual) in new['graph']
    assert any(str(v)=='New contributions' for v in new['graph'].objects(None,LAYER))
    print('Python commit of actual editor-generated TTL passed; import, edit, style and deletion retained.')
    event=run_editor(new,'connect',directory)
    commit(event,new)
    updated=st.session_state.editor_data
    link=URIRef(updated['user_namespace']+'relation/supplies_to')
    assert (URIRef(PROD+'OrchardDemo'),link,URIRef(DIST+'CentreDemo')) in updated['graph']
    assert any(e.predicate==link for e in updated['source'].edges)
    commit(event,updated)
    assert st.session_state.editor_data is updated
    print('Cross-file link survived checkpoint and projected reload; replay ignored.')
    app.queue_documents([CanvasDocument('bad.ttl',b'not valid @ Turtle')])
    failed={'editor_id':updated['session_id'],'event_id':'reject','operation':'integrate','request_id':st.session_state.pending_request_id,'ttl':updated['bytes'].decode()}
    commit(failed,updated)
    assert st.session_state.editor_data is updated and st.session_state.pending_documents and st.session_state.canvas_error
    print('Invalid staged file rejection kept checkpoint and queue.')
subprocess.run(['node',str(ROOT/'tests/test_bridge_mock.cjs')],check=True)
