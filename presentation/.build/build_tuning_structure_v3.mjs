import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { Presentation, PresentationFile } from '@oai/artifact-tool';

const SKILL='/Users/kskoufaris/.codex/plugins/cache/openai-primary-runtime/presentations/26.1013.11914/skills/presentations';
const ROOT='/Users/kskoufaris/cernbox/Workspace/Python_toolkit/FCCeeOpticsAndDynamicsTuning/presentation';
const BUILD=path.join(ROOT,'.build','tuning-structure-v3');
const FINAL=path.join(ROOT,'output','FCCee_tuning_structure_v3.pptx');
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
 text(s,'page',`${P.slides.items.length} / 4`,1148,684,68,20,15,C.muted,false,'right');
 return s;
}

{
 const s=slide('The three places','Reference models, tuning definitions and Python / Xsuite functions');
 const items=[
  {x:64,name:'acc-models',title:'ACC-MODELS',purpose:'Reference from the designers',color:C.blue,pale:C.bluePale},
  {x:456,name:'tuning-data',title:'TUNING DATA',purpose:'Definitions and named recipes',color:C.amber,pale:C.amberPale},
  {x:848,name:'study-toolkit',title:'STUDY TOOLKIT',purpose:'Python / Xsuite functions',color:C.teal,pale:C.tealPale}
 ];
 items.forEach(q=>{
  box(s,q.name,q.x,212,368,420,q.color,q.pale);
  text(s,`${q.name}-title`,q.title,q.x+20,237,328,48,32,q.color,true);
  text(s,`${q.name}-purpose`,q.purpose,q.x+20,295,328,42,23,C.muted);
 });
 const left=['FCC LCC lattice','Optics and strengths','Standard knobs*','Circuit definitions*'];
 left.forEach((t,i)=>text(s,`model-content-${i}`,t,84,359+i*51,328,42,27,C.ink));
 text(s,'errors-label','Error specifications',476,350,328,35,26,C.amber,true);
 text(s,'errors-examples','Limits, seeds and distributions',476,388,328,40,24);
 text(s,'development-knobs-label','Development knobs',476,420,328,35,26,C.amber,true);
 text(s,'development-knobs-examples','Physics, definition and names',476,458,328,40,24);
 text(s,'recipe-label','Tuning steps',476,490,328,35,26,C.amber,true);
 text(s,'recipe-description','Workflow and recipe name',476,528,328,35,24);
 text(s,'environment-documentation-label','Environment',476,560,328,35,26,C.amber,true);
 text(s,'environment-documentation-description','Documentation and versions',476,598,328,35,24);
 ['Environment activation','Lattice setup','Error application','Corrections','Individual study folders','Helpers'].forEach((t,i)=>text(s,`code-content-${i}`,t,868,350+i*45,328,40,27,C.ink));
 text(s,'availability-note','*Standard knobs and circuit definitions as they become available.',64,649,1152,30,22,C.muted);
 s.speakerNotes.text='The three places follow the agreed proposal. ACC-MODELS holds the designer LCC lattice, reference optics and strengths, with standard knobs and circuits when available. TUNING DATA holds error specifications, development-knob definitions, named tuning recipes and the environment explanation, supported versions, environment identifier and usage instructions. STUDY TOOLKIT holds the reusable Python/Xsuite functions in dedicated folders, including an environment folder for download and activation. Each individual study has its own folder. Each physics folder includes a usage example for at least its basic functions and can save its resulting lattice. The environment folder includes a download/activation example. IP tuning, injection bumps and nonlinear correction knobs can remain in TUNING DATA until the designers accept them into ACC-MODELS. The physical hosting and repository layout remain open. Source: user requirements in this conversation.';
}

{
 const s=slide('TUNING DATA: definitions and named recipes','The data specifies what the toolkit applies and the order of the tuning steps');
 const columns=[
  {x:64,name:'error-definitions',title:'Errors',lines:'Type: alignment, field, noise\nMagnitude, limits and units\nSystematic or random\nSeed for random errors\nUniform or Gaussian\nElement families and locations'},
  {x:456,name:'knob-definitions',title:'Knobs',lines:'Physics purpose\nMathematical definition\nKnob and variable names\n\nExamples:\nIP tuning, injection bumps,\nnonlinear corrections'},
  {x:848,name:'tuning-steps',title:'Tuning steps',lines:'Ordered workflow\nSelected errors and knobs\nCorrection choices\nA name for each recipe\nRecipe version'}
 ];
 columns.forEach(q=>{
  box(s,q.name,q.x,184,368,300,C.amber,C.amberPale);
  text(s,`${q.name}-title`,q.title,q.x+20,205,328,46,31,C.amber,true);
  text(s,`${q.name}-body`,q.lines,q.x+20,266,328,206,24);
 });
 text(s,'environment-documentation-heading','Environment documentation',64,507,398,38,26,C.amber,true);
 text(s,'environment-documentation-details','Purpose, versions, lxplus and offline usage\nEnvironment / image identifier and download reference',485,507,731,68,24,C.ink);
 text(s,'naming-example-label','Proposed recipe name based on the selected choices',64,585,1152,37,27,C.amber,true);
 text(s,'naming-example','LCC_Z__quadAlign__randomGauss__IPtune__orbitSVD_opticsSVD__seed42__v01',64,630,1152,37,24);
 s.speakerNotes.text='TUNING DATA documents each error type, magnitude/limits and units, whether it is systematic or random, the seed for random errors, the distribution and the assigned element families and locations. For Gaussian errors, distinguish the standard deviation from any truncation limit. For uniform errors, record the bounds. Knobs document their physics purpose, mathematical definition and names of the knobs and associated variables. Tuning recipes document the ordered workflow and selected error/knob/correction settings. Environment explanations belong here: purpose, software versions, supported execution routes, environment/image identifier, download reference and instructions. The corresponding download/activation code belongs in STUDY TOOLKIT/environment. The shown recipe name is an illustrative proposed convention, not an existing identifier. It combines a working-point label, error label and systematic/random distribution choice, knob choice, correction workflow, seed and recipe version. The full recipe records all numerical settings and its environment identity. Change the recipe version when any recorded definition, limit or step changes. Source: the user’s requested additions in this conversation.';
}

{
 const s=slide('Folders inside STUDY TOOLKIT','Each individual study has its own folder with dedicated functions');
 const values=[
  ['Folder','Functions inside'],
  ['environment/','Download and activate for lxplus or local offline use'],
  ['setup/','Set RF and emittances. Set up beam–beam.\nApply injection energy offset. Extract reference parameters.'],
  ['error_application/','Apply the errors specified in TUNING DATA'],
  ['corrections/','Orbit and optics correction functions'],
  ['nonlinear_correction/','Nonlinear observables and correction procedures'],
  ['injection_efficiency/','Required energy offsets and injection efficiency'],
  ['ground_motion/','Correlated motion and evolution in time'],
  ['feedback/','Measurements and correction updates'],
  ['helpers/','Shared support: particles, plotting, lattice saving and loading']
 ];
 const table=s.tables.add({rows:10,columns:2,left:64,top:165,width:1152,height:466,columnWidths:[344,808],values});
 table.styleOptions={headerRow:true,bandedRows:false};
 table.borders.assign({fill:C.line,width:1,style:'solid'});
 for(let r=0;r<10;r++){
  table.rows[r].height=r===0?46:(r===2?76:43);
  for(let c=0;c<2;c++){
   const cell=table.getCell(r,c);cell.fill=r===0?C.tealPale:C.white;
   cell.text.style={typeface:FONT,fontSize:r===0?26:24,color:r===0||c===0?C.teal:C.ink,bold:r===0||c===0,verticalAlignment:'middle',autoFit:'none',insets:{top:6,bottom:6,left:15,right:15}};
  }
 }
 text(s,'folder-contract','Every folder includes an example. Physics folders can save their resulting lattice.',64,649,1152,34,24,C.teal,true);
 s.speakerNotes.text='Folder responsibilities follow the user’s latest clarification. The environment folder contains download and activation functions/scripts for the environment documented in TUNING DATA, and a usage example. Download is needed when the selected environment is absent locally. Once the complete environment and study inputs are present locally, the local route should support offline work. Setup sets RF and emittances/beam inputs, installs the chosen beam–beam configuration, applies an injection energy offset and extracts reference parameters. Error application applies the chosen error definitions from TUNING DATA. Corrections contains correction functions. Each individual study has a dedicated folder such as nonlinear correction, injection efficiency, ground motion or feedback. Additional individual studies can add their own folders. Every folder includes an example of at least its basic functions. Physics folders can save their resulting lattice using common saving/loading helpers. The injection-efficiency functions calculate the required energy offset, while setup applies the selected value. Source: user requirements in this conversation.';
}

{
 const s=slide('How the three places work together','STUDY TOOLKIT reads the model and follows the selected tuning recipe');
 const a=box(s,'acc-models-input',64,187,452,180,C.blue,C.bluePale);
 text(s,'acc-models-title','ACC-MODELS',88,210,404,46,32,C.blue,true);
 text(s,'acc-models-inputs','LCC lattice\nReference optics and strengths',88,273,404,75,26);
 const d=box(s,'tuning-data-input',764,187,452,180,C.amber,C.amberPale);
 text(s,'tuning-data-title','TUNING DATA',788,210,404,46,32,C.amber,true);
 text(s,'tuning-data-inputs','Errors, knobs and tuning steps\nEnvironment documentation',788,273,404,75,26);
 const tool=box(s,'study-toolkit-execution',337,472,606,132,C.teal,C.tealPale);
 text(s,'study-toolkit-title','STUDY TOOLKIT',361,490,558,44,32,C.teal,true,'center');
 text(s,'study-toolkit-description','Activate the environment and run functions',361,546,558,42,26,C.ink,false,'center');
 connect(s,a,tool);connect(s,d,tool);
 text(s,'model-link-label','Load the reference',310,380,300,37,25,C.blue);
 text(s,'data-link-label','Read the tuning inputs',685,380,290,37,25,C.amber);
 text(s,'example-output','Saved lattices carry the tuning recipe name.',64,638,1152,38,27,C.ink,true);
 s.speakerNotes.text='The arrows show inputs entering STUDY TOOLKIT. ACC-MODELS supplies the designer LCC lattice and reference settings. TUNING DATA supplies the detailed errors, development knobs, named tuning workflow and environment explanation/version identity. STUDY TOOLKIT/environment downloads the selected environment when needed and activates it. Functions in the relevant folders execute the preparation, application, correction or individual study. Each physics folder can save the lattice resulting from its work. The recipe name and version identify the documented choices associated with the saved lattice. Examples demonstrate at least the basic functions in every folder. Source: user requirements in this conversation.';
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
 const result=await finalizePresentation({workspaceDir:ROOT,candidatePath,finalPath:FINAL,pythonExecutable:process.env.RUNTIME_PYTHON,integrityValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(SKILL,'container_tools/inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit','--require-native-table-slide','3'],requiredNativeTableOwnerSlides:[3],requiredNativeChartOwnerSlides:[],fontPolicy:{basis:'design',families:[FONT]},verifyArtifactToolImport:true,receiptPath:path.join(BUILD,'validation.json')});
 console.log(JSON.stringify({finalPath:result.finalPath,layoutFindings:result.presentationLayout?.findingCount,importPassed:result.firstPartyImport?.passed}));
}
