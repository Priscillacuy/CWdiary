const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync(require.resolve('../static/js/app.js'),'utf8');const functionSource=source.slice(source.indexOf('function setActivityImageLoading('),source.indexOf('async function loadActivityImages('));
let reduced=false;const visual={pending:false,loader:null,classList:{toggle(_,value){visual.pending=value;}},querySelector(){return this.loader;},append(node){this.loader=node;}};
const sandbox={matchMedia:()=>({matches:reduced}),document:{createElement(tag){return {tag,setAttribute(){},append(child){this.child=child;},remove(){visual.loader=null;}};}}};vm.createContext(sandbox);vm.runInContext(functionSource,sandbox);
sandbox.setActivityImageLoading(visual,true);const loader=visual.loader;assert(visual.pending);assert(loader.child.src.endsWith('cat-run.webp'));
sandbox.setActivityImageLoading(visual,true);assert.equal(visual.loader,loader); // Polling must not restart animation.
sandbox.setActivityImageLoading(visual,false);assert(!visual.pending&&!visual.loader);
reduced=true;sandbox.setActivityImageLoading(visual,true);assert(visual.loader.child.src.endsWith('cat-run-poster.webp'));sandbox.setActivityImageLoading(visual,false);
console.log('Animal loader lifecycle, polling reuse, removal and reduced motion passed');
