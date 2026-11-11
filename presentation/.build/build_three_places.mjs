import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { Presentation, PresentationFile } from '@oai/artifact-tool';

const SKILL='/Users/kskoufaris/.codex/plugins/cache/openai-primary-runtime/presentations/26.1013.11914/skills/presentations';
const ROOT='/Users/kskoufaris/cernbox/Workspace/Python_toolkit/FCCeeOpticsAndDynamicsTuning/presentation';
const BUILD=path.join(ROOT,'.build','three-places');
const FINAL=path.join(ROOT,'output','FCCee_three_places.pptx');
process.env.RUNTIME_NODE_MODULES='/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
process.env.RUNTIME_NODE='/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node';
process.env.RUNTIME_PYTHON='/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3';
process.env.RUNTIME_BIN_DIR='/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override';
const {finalizePresentation}=await import(pathToFileURL(path.join(SKILL,'container_tools/artifact_tool_utils.mjs')).href);
const FONT='Liberation Sans';
const C={ink:'#172E46',muted:'#4D6275',blue:'#245D8C',bluePale:'#EDF4FA',amber:'#956113',amberPale:'#FCF5E8',teal:'#007D7A',tealPale:'#EAF6F3',line:'#D7E0E6',white:'#FFFFFF'};
const P=Presentation.create({slideSize:{width:1280,height:720}});

function text(s,name,value,x,y,w,h,size=24,color=C.ink,bold=false,align='left'){
 const sh=s.shapes.add({geometry:'textbox',name,position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 sh.text=value;
 sh.text.style={typeface:FONT,fontSize:size,color,bold,alignment:align,verticalAlignment:'top',autoFit:'none',wrap:'square',insets:0};
 return sh;
}
function box(s,name,x,y,w,h,color,pale){
 return s.shapes.add({geometry:'rect',name,position:{left:x,top:y,width:w,height:h},fill:pale,line:{fill:color,width:1.5}});
}
function connect(s,a,b){
 return s.shapes.connect(a,b,{fromSide:'bottom',toSide:'top',kind:'elbow',line:{fill:C.muted,width:2},tail:{type:'triangle',width:'med',length:'med'}});
}
function slide(title,subtitle){
 const s=P.slides.add();s.background.fill=C.white;
 text(s,'title',title,64,42,1152,64,44,C.ink,true);
 text(s,'subtitle',subtitle,64,108,1152,42,25,C.muted);
 text(s,'scope','FCC-ee LCC, proposed organisation',64,684,1040,20,15,C.muted);
 text(s,'page',`${P.slides.items.length} / 3`,1148,684,68,20,15,C.muted,false,'right');
 return s;
}

{
 const s=slide('The three places','ACC-MODELS holds the reference, STUDY DATA holds study inputs, and the TOOLKIT holds code');
 const items=[
  {x:64,name:'acc-models',title:'ACC-MODELS',purpose:'Reference from the designers',color:C.blue,pale:C.bluePale},
  {x:456,name:'study-data',title:'STUDY DATA',purpose:'Inputs and production recipes',color:C.amber,pale:C.amberPale},
  {x:848,name:'python-toolkit',title:'PYTHON TOOLKIT',purpose:'Python / Xsuite functions',color:C.teal,pale:C.tealPale}
 ];
 items.forEach(q=>{
  box(s,q.name,q.x,212,368,420,q.color,q.pale);
  text(s,`${q.name}-title`,q.title,q.x+20,237,328,48,32,q.color,true);
  text(s,`${q.name}-purpose`,q.purpose,q.x+20,295,328,42,23,C.muted);
 });
 const left=['FCC LCC lattice','Optics and strengths','Standard knobs*','Circuit definitions*'];
 left.forEach((t,i)=>text(s,`model-content-${i}`,t,84,359+i*51,328,42,27,C.ink));
 text(s,'errors-label','Error specifications',476,350,328,35,26,C.amber,true);
 text(s,'errors-examples','Alignment, field errors, noise',476,388,328,40,24);
 text(s,'development-knobs-label','Development knobs',476,443,328,35,26,C.amber,true);
 text(s,'development-knobs-examples','IP tuning, injection bumps,\nnonlinear corrections',476,481,328,65,24);
 text(s,'recipe-label','Tuned-lattice recipes',476,553,328,35,26,C.amber,true);
 text(s,'recipe-description','Steps and documentation',476,591,328,35,24);
 ['Lattice setup','Error application','Correction methods','Study functions','Shared helpers'].forEach((t,i)=>text(s,`code-content-${i}`,t,868,350+i*49,328,40,27,C.ink));
 text(s,'availability-note','*Standard knobs and circuit definitions as they become available.',64,649,1152,30,22,C.muted);
 s.speakerNotes.text='The three places follow the user’s proposed organisation. ACC-MODELS holds the designer LCC lattice, reference optics and strengths, with standard knobs and circuits when available. STUDY DATA holds error specifications, knobs still under development, and recipes documenting the production of tuned lattices. The PYTHON TOOLKIT holds the reusable Python/Xsuite implementation. IP tuning, injection bumps and nonlinear correction knobs can remain in study data until the designers accept them into ACC-MODELS. These are three logical places. Their hosting and repository layout remain open. Source: the user’s latest description in this conversation.';
}

{
 const s=slide('Folders inside the Python toolkit','Each study folder contains the functions needed for that study');
 const values=[
  ['Folder','Functions inside'],
  ['setup/','RF, emittances, beam–beam, applied offsets and reference values'],
  ['errors/  (shared)','Generate and apply errors by family and machine location'],
  ['optics_tuning/','Error application and orbit / optics correction workflows'],
  ['nonlinear_correction/','Nonlinear observables and correction procedures'],
  ['injection/','Required energy offsets and injection efficiency'],
  ['ground_motion/','Correlated motion and evolution in time'],
  ['feedback/','Measurements and correction updates'],
  ['helpers/','Shared support: particles, plotting, storage and other utilities']
 ];
 const table=s.tables.add({rows:9,columns:2,left:64,top:165,width:1152,height:474,columnWidths:[344,808],values});
 table.styleOptions={headerRow:true,bandedRows:false};
 table.borders.assign({fill:C.line,width:1,style:'solid'});
 for(let r=0;r<9;r++){
  table.rows[r].height=r===0?50:53;
  for(let c=0;c<2;c++){
   const cell=table.getCell(r,c);cell.fill=r===0?C.tealPale:C.white;
   cell.text.style={typeface:FONT,fontSize:r===0?26:24,color:r===0||c===0?C.teal:C.ink,bold:r===0||c===0,verticalAlignment:'middle',autoFit:'none',insets:{top:6,bottom:6,left:15,right:15}};
  }
 }
 text(s,'shared-functions-rule','Study folders reuse common functions from setup/, errors/ and helpers/.',64,652,1152,32,24,C.teal,true);
 s.speakerNotes.text='Folder names are a working sketch. The setup folder applies a chosen machine configuration. The injection folder calculates energy offsets required by injection studies, and can pass the chosen values to setup. The optics_tuning folder owns the workflow that applies errors and corrects the orbit and optics. A separate shared errors folder is the proposed adjustment: optics, injection and ground-motion tools can call the same application functions. Dedicated study functions remain together in their study folder. The helpers folder initially contains shared support, with specific modules for particles, plotting and storage as needed. Each study folder should be understandable and usable through explicit inputs and outputs while reusing the common functions. Source: user description and the immediately preceding design discussion.';
}

{
 const s=slide('How the three places work together','The Python toolkit reads the reference model and the selected study inputs');
 const a=box(s,'acc-models-input',64,187,452,180,C.blue,C.bluePale);
 text(s,'acc-models-title','ACC-MODELS',88,210,404,46,32,C.blue,true);
 text(s,'acc-models-inputs','LCC lattice\nReference optics and strengths',88,273,404,75,26);
 const d=box(s,'study-data-input',764,187,452,180,C.amber,C.amberPale);
 text(s,'study-data-title','STUDY DATA',788,210,404,46,32,C.amber,true);
 text(s,'study-data-inputs','Errors and development knobs\nTuned-lattice recipe',788,273,404,75,26);
 const tool=box(s,'python-toolkit-execution',337,472,606,132,C.teal,C.tealPale);
 text(s,'python-toolkit-title','PYTHON TOOLKIT',361,490,558,44,32,C.teal,true,'center');
 text(s,'python-toolkit-description','Prepare the lattice and run the chosen study',361,546,558,42,26,C.ink,false,'center');
 connect(s,a,tool);connect(s,d,tool);
 text(s,'model-link-label','Load the reference',310,380,300,37,25,C.blue);
 text(s,'data-link-label','Read the study inputs',685,380,290,37,25,C.amber);
 text(s,'example-output','Example output: a tuned lattice and its production record',64,638,1152,38,27,C.ink,true);
 s.speakerNotes.text='The arrows show data entering the toolkit. They do not imply a fourth repository or a chosen storage layout for results. A concrete optics-tuning study loads a designer LCC model from ACC-MODELS and reads the error specifications, development knobs and correction recipe from STUDY DATA. Python functions prepare the lattice, apply errors, perform the correction and produce the tuned lattice. Its production record documents the model version, input settings and steps used, so that the recipe can be reused. Source: user description in this conversation.';
}

await fs.mkdir(BUILD,{recursive:true});
await fs.mkdir(path.dirname(FINAL),{recursive:true});
await fs.writeFile(path.join(BUILD,'presentation.json'),JSON.stringify(P.toProto()));
for(const [i,s] of P.slides.items.entries()){
 const png=await P.export({slide:s,format:'png',scale:1.5});
 await fs.writeFile(path.join(BUILD,`slide-${i+1}.png`),new Uint8Array(await png.arrayBuffer()));
}
const candidatePath=path.join(BUILD,'candidate.pptx');
await(await PresentationFile.exportPptx(P)).save(candidatePath);
console.log(JSON.stringify({candidatePath,slideCount:P.slides.items.length}));
if(process.env.FINALIZE_DECK==='1'){
 const result=await finalizePresentation({workspaceDir:ROOT,candidatePath,finalPath:FINAL,pythonExecutable:process.env.RUNTIME_PYTHON,integrityValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit','--require-native-table-slide','2'],requiredNativeTableOwnerSlides:[2],requiredNativeChartOwnerSlides:[],fontPolicy:{basis:'design',families:[FONT]},verifyArtifactToolImport:true,receiptPath:path.join(BUILD,'validation.json')});
 console.log(JSON.stringify({finalPath:result.finalPath,layoutFindings:result.presentationLayout?.findingCount,importPassed:result.firstPartyImport?.passed}));
}
