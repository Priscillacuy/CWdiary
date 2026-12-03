const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../static/js/app.js'),'utf8');
const functionSource=source.slice(source.indexOf('const loadingAnimals='),source.indexOf('async function loadActivityImages('));
let reduced=false;const visual={pending:false,loader:null,classList:{toggle(_,value){visual.pending=value;}},setAttribute(){},querySelector(){return this.loader;},append(node){this.loader=node;}};
const sandbox={matchMedia:()=>({matches:reduced}),document:{createElement(tag){return {tag,dataset:{},setAttribute(){},append(child){this.child=child;},remove(){visual.loader=null;}};}}};
vm.createContext(sandbox);vm.runInContext(functionSource,sandbox);
const names=[];
for(let i=0;i<18;i++){
  sandbox.setActivityImageLoading(visual,true);const loader=visual.loader;assert(visual.pending);
  const name=loader.dataset.animal;names.push(name);assert(loader.child.src.endsWith(name+'-run.webp'));
  sandbox.setActivityImageLoading(visual,true);assert.equal(visual.loader,loader); // Polling must not restart or swap the animation.
  sandbox.setActivityImageLoading(visual,false);assert(!visual.pending&&!visual.loader);
}
for(let i=0;i<18;i+=6)assert.equal(new Set(names.slice(i,i+6)).size,6);
assert(names.every((name,i)=>!i||name!==names[i-1]));
reduced=true;sandbox.setActivityImageLoading(visual,true);assert(visual.loader.child.src.endsWith(visual.loader.dataset.animal+'-run-poster.webp'));sandbox.setActivityImageLoading(visual,false);
console.log('Six-animal shuffle, no consecutive repeats, polling stability, cleanup and reduced motion passed');
