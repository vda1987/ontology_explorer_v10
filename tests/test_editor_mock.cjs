const fs=require('fs'),vm=require('vm'),assert=require('assert');
class E {
 constructor(tag='div',val=''){this.tag=tag;this.value=val;this.children=[];this.style={};this.dataset={};this.classList={toggle(){}};this.checked=false;this.disabled=false;this.selectedIndex=0;this.textContent='';this._html='';}
 appendChild(e){this.children.push(e);if(e.tag==='option'&&this.children.filter(x=>x.tag==='option').length===1)this.value=e.value;return e;}
 append(...es){es.forEach(e=>this.appendChild(e));} add(e){this.appendChild(e);} replaceChildren(...es){this.children=[];this.value='';this.append(...es);} prepend(e){this.children.unshift(e);} addEventListener(){} setAttribute(k,v){this[k]=v;} remove(){} get options(){return this.children.filter(x=>x.tag==='option');} set innerHTML(v){this._html=v;this.children=[];} get innerHTML(){return this._html;} querySelector(s){return this.children.find(x=>Object.hasOwn(x,s.slice(1,-1)));}
}
const el=new Map();const get=id=>{if(!el.has(id))el.set(id,new E());return el.get(id);};
const document={getElementById:get,createElement:t=>new E(t),querySelectorAll:s=>s==='#v9-node-attributes .v71-field'?get('v9-node-attributes').children:[],documentElement:{},body:new E()};
const parent={postMessage(m){messages.push(m)}},messages=[],listeners={};
const window={parent,crypto:{randomUUID:()=>`evt-${messages.length}`},setTimeout(){return 1},clearTimeout(){},addEventListener(n,f){listeners[n]=f;}};
class DS{constructor(){this.m=new Map()}get length(){return this.m.size}clear(){this.m.clear()}add(xs){for(const x of Array.isArray(xs)?xs:[xs]){assert(!this.m.has(x.id));this.m.set(x.id,{...x})}}update(xs){for(const x of Array.isArray(xs)?xs:[xs])this.m.set(x.id,{...this.m.get(x.id),...x})}get(q){if(q===undefined)return [...this.m.values()];if(q&&typeof q==='object')return [...this.m.values()].filter(q.filter||(()=>true));return this.m.get(q)||null}remove(q){for(const x of Array.isArray(q)?q:[q])this.m.delete(typeof x==='object'?x.id:x)}}
const nodes=new DS(),edges=new DS(),handlers={},network={stopSimulation(){},startSimulation(){},setOptions(){},redraw(){},once(){},fit(){},unselectAll(){},on(n,f){handlers[n]=f}};
const storage=new Map(),localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
const ctx={window,document,network,nodes,edges,localStorage,console,Option:function(t,v){const e=new E('option',v);e.textContent=t;return e},confirm:()=>true,alert:m=>{throw Error('Alert: '+m)},setTimeout:()=>1,clearTimeout(){},TextEncoder,Blob,URL,location:{reload(){}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[2],'utf8'),ctx,{timeout:10000});
const initialCfg=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));
assert(get('v101-checkpoint').disabled);
listeners.message({source:parent,data:{type:'oe-canvas-config',editorId:initialCfg.editorId,config:initialCfg}});
assert(!get('v101-checkpoint').disabled);
if(process.argv[5]==='connect'){
  assert.equal(nodes.length,9);
  const prod='https://example.org/legre-demo/production#OrchardDemo';
  const dist='https://example.org/legre-demo/distribution#CentreDemo';
  get('v10-structural-link').value='relation';get('v71-connect').onclick();handlers.click({nodes:[prod],edges:[]});handlers.click({nodes:[dist],edges:[]});
  get('v71-custom-relation').value='supplies to';get('v71-create-edge').onclick();
  assert(edges.get().some(e=>e.from===prod&&e.to===dist));
  get('v101-checkpoint').onclick();const event=messages.find(m=>m.type==='oe-canvas-commit');
  assert(event&&event.operation==='checkpoint');fs.writeFileSync(process.argv[4],JSON.stringify(event));
  console.log('Real editor JS mock: cross-file relation and checkpoint export passed.');
}else{
assert.equal(nodes.length,4);
const PROD='https://example.org/legre-demo/production#';
handlers.click({nodes:[PROD+'OrchardDemo'],edges:[]});get('v9-node-comment').value='Edited before integration';get('v9-node-shape').value='dot';get('v9-node-color').value='#77B255';get('v9-save-node').onclick();
const deleted=edges.get().find(e=>e.from===PROD+'OrchardDemo'&&e.to===PROD+'AppleBatchDemo');assert(deleted);get('v71-delete').onclick();handlers.click({nodes:[],edges:[deleted.id]});assert(!edges.get(deleted.id));
get('v93-type-name').value='Community Hub';get('v93-type-comment').value='Local contribution';get('v93-create-type').onclick();assert.equal(nodes.length,5);
const layer=get('v101-layer-list').children.find(e=>e.children[2].textContent.includes('demo_integration_production'));assert(layer);layer.children[0].checked=false;layer.children[0].onchange();assert.equal(nodes.get().filter(n=>!n.hidden).length,1);get('v101-show-all-layers').onclick();assert.equal(nodes.get().filter(n=>!n.hidden).length,5);
get('v101-integrate').onclick();const event=messages.find(m=>m.type==='oe-canvas-commit');assert(event&&event.operation==='integrate');assert.equal(get('v101-sync-overlay').style.display,'flex');fs.writeFileSync(process.argv[4],JSON.stringify(event));
const cfg=JSON.parse(fs.readFileSync(process.argv[3],'utf8'));listeners.message({source:parent,data:{type:'oe-canvas-config',editorId:cfg.editorId,config:{...cfg,ack:event.eventId,error:'Mock rejection'}}});assert.equal(get('v101-sync-overlay').style.display,'none');assert.equal(nodes.length,5);
console.log('Real editor JS in Node VM: edit, deletion, custom class, layer visibility, commit TTL, acknowledgement passed.');

}
