// Run the report's own calculations and handlers with small in-memory controls.
// This is a numerical and event test, not a browser or a layout renderer.
import {readFileSync,writeFileSync} from "node:fs"
import vm from "node:vm"
import assert from "node:assert/strict"

const file=process.argv[2]??"evidence/explore.html"
const body=readFileSync(file,"utf8")
const data=body.match(/<script id="records" type="application\/json">([\s\S]+?)<\/script>/)[1]
const program=body.match(/<script>\s*([\s\S]+?)<\/script>/)[1]
const raw=JSON.parse(data)
const summary=raw.pilot?null:JSON.parse(readFileSync("evidence/summary.json","utf8"))
class Field{
  constructor(){
    this.options=[]
    this.value=""
    this.textContent=""
    this.innerHTML=""
    this.clientWidth=660
    this.clientHeight=232
  }
  get selectedIndex(){return this.options.findIndex(o=>o.value===this.value)}
  set selectedIndex(v){this.value=this.options[v]?.value??""}
  add(o){this.options.push(o);if(this.options.length===1)this.value=o.value}
  replaceChildren(){this.options=[];this.value=""}
  setAttribute(name,value){this[name]=value}
}
const fields={}
for(const [,id] of body.matchAll(/ id="([A-Za-z]+)"/g)) fields[id]=new Field()
Object.assign(fields.records,{textContent:data})
Object.assign(fields.model,{value:"all"})
Object.assign(fields.budget,{value:"7"})
Object.assign(fields.subset,{value:"all"})
let resize
class Option{constructor(label,value){this.label=label;this.value=String(value)}}
const simulate=vm.compileFunction(program,["document","window","Option"])
simulate({getElementById:id=>fields[id]},{addEventListener:(event,fn)=>{if(event==="resize")resize=fn}},Option)
assert.equal(fields.baseline.value,"unmanaged")
assert.equal(fields.pair.options.length,raw.rows.length)
assert.ok(fields.curve.innerHTML.includes("polyline"))
assert.ok(fields.detail.innerHTML.includes("Decision IDs"))
if(process.argv[3]){
  const svg='<svg xmlns="http://www.w3.org/2000/svg" width="660" height="232"><rect width="660" height="232" fill="#f7f8f6"/><style>.axis{font-size:13px;font-family:sans-serif;fill:#556467}</style>'+fields.curve.innerHTML+'</svg>'
  writeFileSync(process.argv[3],svg)
}
fields.next.onclick()
assert.equal(fields.pair.selectedIndex,1)
fields.prev.onclick()
assert.equal(fields.pair.selectedIndex,0)
for(const width of [320,660,860]){
 fields.curve.clientWidth=width
 resize()
 assert.ok(!/undefined|NaN/.test(fields.curve.innerHTML))
}
let comparisons=0
for(const family of ["all","SMOL","QWEN"])for(const branch of ["all",...raw.branches])for(const arm of raw.arms){
 if(arm==="selective")continue
 fields.model.value=family
 fields.change.value=branch
 fields.baseline.value=arm
 fields.budget.value="7"
 fields.baseline.onchange()
 if(summary){
  const group=summary.groups[family+"/"+branch]
  const expected=group.selective_minus[arm]
  const got=Number.parseFloat(fields.difference.innerHTML)
  assert.ok(Math.abs(got-100*expected.delta[0])<=.05001)
  const endpoints=[...fields.uncertainty.textContent.matchAll(/[-+]?\d+\.\d+/g)].map(x=>Number(x[0]))
  assert.equal(endpoints.length,2)
  for(let i=0;i<2;i++) assert.ok(Math.abs(endpoints[i]-100*expected.delta[i+1])<=.05001)
  assert.equal(fields.pair.options.length,group.arms.selective.n)
  assert.ok(fields.situations.innerHTML.includes(">"+expected.wins+" wins<"))
  assert.ok(fields.situations.innerHTML.includes(">"+expected.losses+" losses<"))
 }
 const cohort=raw.rows.filter(i=>(family==="all"||i.model===family)&&(branch==="all"||i.branch===branch))
 for(const [index,cap] of [100,150,200,250,300,400,500,600].entries()){
  fields.budget.value=String(index)
  fields.budget.oninput()
  const count=name=>cohort.filter(r=>r.runs[name].tokens<=cap&&r.runs[name].ok).length
  const diff=(count("selective")-count(arm))*100/cohort.length
  assert.equal(fields.cap.textContent,cap)
  assert.ok(Math.abs(Number.parseFloat(fields.difference.innerHTML)-diff)<=.05001)
  assert.equal(fields.pair.options.length,cohort.length)
  comparisons++
 }
}
fields.change.value="unchanged"
fields.budget.value="0"
fields.subset.value="loss"
fields.change.onchange()
if(fields.pair.disabled){
 assert.ok(fields.next.disabled&&fields.prev.disabled)
 assert.match(fields.detail.innerHTML,/No pairs/)
}
fields.subset.value="all"
fields.subset.onchange()
assert.ok(!fields.pair.disabled)
assert.ok(!fields.detail.innerHTML.includes("undefined"))
console.log(comparisons+" budget and policy selections verified across "+raw.rows.length+" matched cells.")
