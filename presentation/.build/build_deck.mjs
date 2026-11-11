import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { Presentation, PresentationFile } from '@oai/artifact-tool';

const SKILL_DIR = '/Users/kskoufaris/.codex/plugins/cache/openai-primary-runtime/presentations/26.1013.11914/skills/presentations';
const ROOT = '/Users/kskoufaris/cernbox/Workspace/Python_toolkit/FCCeeOpticsAndDynamicsTuning/presentation';
const BUILD = path.join(ROOT, '.build');
const OUTPUT = path.join(ROOT, 'output');
const PYTHON = '/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3';
process.env.RUNTIME_NODE_MODULES = '/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
process.env.RUNTIME_NODE = '/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node';
process.env.RUNTIME_PYTHON = PYTHON;
process.env.RUNTIME_BIN_DIR = '/Users/kskoufaris/.cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override';
const { resolvePresentationFont, finalizePresentation } = await import(pathToFileURL(path.join(SKILL_DIR, 'container_tools/artifact_tool_utils.mjs')).href);
const FONT = resolvePresentationFont({fontFamily:'Liberation Sans'});
const fontPolicy = { basis: 'design', families: [FONT] };
const C = { ink:'#172E46', muted:'#4D6275', line:'#AFBEC9', blue:'#245D8C', bluePale:'#EDF4FA', teal:'#007D7A', tealPale:'#EAF6F3', amber:'#956113', amberPale:'#FCF5E8', purple:'#67508C', purplePale:'#F3EFF8', white:'#FFFFFF' };
const P = Presentation.create({ slideSize:{ width:1280, height:720 } });

function text(slide, name, value, x,y,w,h, size=24, color=C.ink, bold=false, align='left') {
  const s=slide.shapes.add({ geometry:'textbox', name, position:{left:x,top:y,width:w,height:h}, fill:'none', line:{fill:'none',width:0} });
  s.text=value;
  s.text.style={typeface:FONT,fontSize:size,color,bold,alignment:align,verticalAlignment:'top',autoFit:'none',wrap:'square',insets:0};
  return s;
}
function box(slide,name,x,y,w,h,{fill=C.white,stroke=C.line,title='',body='',titleColor=C.ink,titleSize=28,bodySize=24,center=false}={}) {
  const s=slide.shapes.add({geometry:'rect',name,position:{left:x,top:y,width:w,height:h},fill,line:{fill:stroke,width:1.5}});
  if(title) text(slide,`${name}-title`,title,x+18,y+16,w-36,body?44:h-24,titleSize,titleColor,true,center?'center':'left');
  if(body) text(slide,`${name}-body`,body,x+18,y+65,w-36,h-75,bodySize,C.ink,false,center?'center':'left');
  return s;
}
function line(slide,name,x1,y1,x2,y2,color=C.line,width=2) {
  return slide.shapes.add({geometry:'line',name,position:{left:Math.min(x1,x2),top:Math.min(y1,y2),width:Math.abs(x2-x1),height:Math.abs(y2-y1)},fill:'none',line:{fill:color,width}});
}
function connect(slide,a,b,{from='right',to='left',color=C.muted,arrow=true,kind='straight'}={}) {
  return slide.shapes.connect(a,b,{kind,fromSide:from,toSide:to,line:{fill:color,width:2},...(arrow?{tail:{type:'triangle',width:'med',length:'med'}}:{})});
}
function slide(title,subtitle='') {
  const s=P.slides.add();
  s.background.fill=C.white;
  text(s,'title',title,64,42,1152,64,44,C.ink,true);
  if(subtitle)text(s,'subtitle',subtitle,64,108,1152,40,24,C.muted);
  const n=P.slides.items.length;
  text(s,'footer','Proposed structure, LCC lattices',64,684,950,20,15,C.muted);
  text(s,'page',`${n} / 6`,1148,684,68,20,15,C.muted,false,'right');
  return s;
}

// Organogram: one package with four responsibilities and a shared foundation.
{
  const s=slide('FCC-ee optics and dynamics toolkit','Proposed organisation based on the whiteboard and our discussion');
  const root=box(s,'toolkit-root',425,162,430,68,{fill:C.blue,stroke:C.blue,title:'FCC-ee toolkit',titleColor:C.white,titleSize:32,center:true});
  const cols=[
    {x:64,title:'Models and inputs',body:'LCC models and strengths\nError specifications\nCorrection recipes',color:C.amber,pale:C.amberPale},
    {x:356,title:'Machine interface',body:'FCCOptics\nRegions, families and knobs\nCurrent machine state',color:C.blue,pale:C.bluePale},
    {x:648,title:'Shared tools',body:'Errors and correction\nOptics and tracking\nNumerical analysis',color:C.teal,pale:C.tealPale},
    {x:940,title:'Studies and results',body:'Study recipes and scans\nSaved states and results\nPlots and comparisons',color:C.purple,pale:C.purplePale}
  ];
  cols.forEach((c,i)=>{
    const b=box(s,`division-${i}`,c.x,290,276,205,{fill:c.pale,stroke:c.color,title:c.title,body:c.body,titleColor:c.color,titleSize:26,bodySize:23});
    connect(s,root,b,{from:'bottom',to:'top',kind:'elbow',arrow:false,color:C.line});
  });
  box(s,'foundation',64,545,1152,73,{fill:C.bluePale,stroke:C.blue,title:'Shared foundation: Xsuite and a tested Python environment',titleColor:C.blue,titleSize:27,center:true});
  text(s,'principle','Study functions combine the shared tools through FCCOptics.',64,638,1152,34,26,C.ink);
  s.speakerNotes.text=`This is a proposed organisation, not an implementation report. It translates the whiteboard into four responsibilities within one toolkit. Model and input data hold the lattice, strengths, error specifications and reusable correction recipes. FCCOptics supplies a consistent view of the live LCC machine. Shared functions perform reusable scientific operations. Studies choose their order and collect results. Xsuite remains the calculation engine. These divisions need clear interfaces, but do not require separate Python distributions or elaborate frameworks. File and class names other than FCCOptics remain illustrative. Scope is LCC only.\nSource: user discussion and supplied whiteboard photograph, /Users/kskoufaris/Desktop/20261015_141935.jpg. The earlier architecture review informed the boundary between state, effects, corrections and studies, but its GHC examples do not apply to the agreed LCC-only scope.`;
}

// The machine interface exposes the context and delegates numerical machinery.
{
  const s=slide('FCCOptics: the common machine interface','Each study uses the same machine definitions and controls');
  const a=box(s,'lcc-input',64,231,280,259,{fill:C.amberPale,stroke:C.amber,title:'LCC model data',body:'Lattice and strengths\nBeam parameters\nFamily and region map',titleColor:C.amber,titleSize:28});
  const b=box(s,'fccoptics',420,178,430,365,{fill:C.bluePale,stroke:C.blue,title:'FCCOptics',titleColor:C.blue,titleSize:34});
  const rows=['Live Xsuite model','Regions, families and knobs','Strengths, parameters and settings','Access to Twiss, updates and matching'];
  rows.forEach((v,i)=>text(s,`machine-feature-${i}`,v,442,256+i*65,386,56,25,C.ink));
  const c=box(s,'study-functions',928,231,288,259,{fill:C.purplePale,stroke:C.purple,title:'Study functions',body:'Optics correction\nNonlinear tuning\nTracking studies\nGround motion',titleColor:C.purple,titleSize:28});
  connect(s,a,b,{kind:'straight'});
  connect(s,c,b,{from:'left',to:'right',kind:'straight'});
  text(s,'input-arrow-label','load',350,320,65,27,23,C.muted,false,'center');
  text(s,'function-arrow-label','use',856,320,64,27,23,C.muted,false,'center');
  text(s,'state-rule','The live Xsuite model owns element values and expressions.',64,591,1152,37,27,C.blue,true);
  text(s,'isolation-rule','Each error seed or optimisation candidate gets an independent machine state.',64,634,1152,37,25,C.muted);
  s.speakerNotes.text=`FCCOptics is the small machine layer inspired by lhcoptics, adapted to LCC. Its main value is shared machine knowledge: element roles, physical magnet identities, regions, family selections, knobs and consistent settings. It exposes the native Xsuite model, Twiss and matching without maintaining a second independent set of element values or expressions. Twiss results describe a specific state and configuration. A settings snapshot and an independent machine copy are distinct. Correction algorithms remain ordinary functions in their domain modules, rather than accumulating as methods on one large class. Studies can read or deliberately update the supplied object and return explicit numerical results and changed controls. The displayed direction shows how study functions obtain the machine interface.\nSources: user discussion and whiteboard. Xsuite matching documentation: https://xsuite.readthedocs.io/en/latest/match.html . Xsuite Environment documentation: https://xsuite.readthedocs.io/en/latest/environment.html .`;
}

// Shared tools: explicit responsibilities rather than a large helpers module.
{
  const s=slide('Shared tools and their responsibilities','Study-specific functions reuse these operations');
  const rows=[
    ['Errors','Select magnets by family and location.\nApply one saved error realisation.','Applied errors\nand a report',C.amber],
    ['Correction','Build a response. Solve the correction.\nUpdate the selected controls.','Settings and\nresiduals',C.teal],
    ['Tracking and\nanalysis','Track particles and calculate observables.\nReturn numerical results before plotting.','Tracking data and\nphysics results',C.blue],
    ['Study support','Create particles, store results and plot.\nUse named modules for support functions.','Particles, files\nand figures',C.purple]
  ];
  const table=s.tables.add({rows:5,columns:3,left:64,top:163,width:1152,height:452,columnWidths:[290,620,242],values:[['Module','Responsibility','Returns'],...rows.map(r=>r.slice(0,3))]});
  table.styleOptions={headerRow:true,bandedRows:false};
  table.borders.assign({fill:'#D7E0E6',width:1,style:'solid'});
  for(let r=0;r<5;r++){
    table.rows[r].height=r===0?52:100;
    for(let c=0;c<3;c++){
      const cell=table.getCell(r,c);
      cell.fill=r===0?C.bluePale:C.white;
      cell.text.style={typeface:FONT,fontSize:r===0?25:(c===0?26:24),color:r===0?C.blue:(c===0?rows[r-1][3]:C.ink),bold:r===0||c===0,verticalAlignment:'middle',autoFit:'none',insets:{top:10,bottom:10,left:14,right:14}};
    }
  }
  text(s,'common-error-rule','One errors module supports every study.',64,646,1152,34,27,C.teal,true);
  s.speakerNotes.text=`The whiteboard's Errors and Corrections packages remain explicit divisions. Replace the broad Helpers label with named support modules as actual needs emerge, such as particles, storage and plotting. Generate an error realisation once, save it, and apply it to physical magnets through the LCC family/location mapping. Define replacement or addition explicitly to prevent double application. Preserve physical magnet identity if the Xsuite lattice uses slices. Ground motion can reuse the application mechanism, while a separate time-dependent model determines correlated movement. The correction module provides the response and solver logic. Analysis functions produce numerical outputs before plotting. Record units, conventions, validity and changes to machine state. Optional packages can later connect through small adapters.\nSource: user discussion, whiteboard and source-review conclusions. This slide describes the proposed division of responsibilities.`;
}

// One concrete workflow, with a separate orbit stage and optics response loop.
{
  const s=slide('Optics correction workflow','The first complete study to implement and validate');
  const stages=[
    {x:64,t:'Nominal model',b:'LCC lattice\nReference Twiss',c:C.blue,p:C.bluePale},
    {x:360,t:'Apply errors',b:'Family and location\nSaved realisation',c:C.amber,p:C.amberPale},
    {x:656,t:'Orbit correction',b:'Xsuite SVD\nor MICADO',c:C.teal,p:C.tealPale},
    {x:952,t:'Optics correction',b:'SVD response\nSelected knobs',c:C.teal,p:C.tealPale}
  ].map((q,i)=>box(s,`stage-${i}`,q.x,169,264,143,{fill:q.p,stroke:q.c,title:q.t,body:q.b,titleColor:q.c,titleSize:27,bodySize:24}));
  for(let i=0;i<stages.length-1;i++)connect(s,stages[i],stages[i+1]);
  text(s,'loop-heading','Optics correction loop',64,350,1100,38,28,C.teal,true);
  const stepNames=['Measure optics','Build response','Solve with SVD','Update controls','Check residuals'];
  const loop=stepNames.map((t,i)=>{
    const b=box(s,`loop-step-${i}`,64+i*240,411,192,90,{fill:C.white,stroke:C.teal,title:t,titleColor:C.teal,titleSize:25,center:true});
    return b;
  });
  for(let i=0;i<loop.length-1;i++)connect(s,loop[i],loop[i+1],{color:C.teal});
  connect(s,loop[4],loop[0],{from:'bottom',to:'bottom',kind:'elbow',color:C.teal});
  text(s,'repeat-label','Repeat until the target tolerances or iteration limit',281,538,718,36,24,C.muted,false,'center');
  text(s,'saved-output','Saved output: corrected state, errors, solver settings and correction diagnostics',64,621,1152,43,25,C.ink,true);
  s.speakerNotes.text=`A study loads the nominal LCC model and reference optics, then applies a saved alignment/field-error realisation selected by family and machine location. Orbit correction uses the native Xsuite SVD or MICADO implementation where appropriate. MICADO is documented for orbit and trajectory correction, and should not be presented as a ready-made general optics correction solver. Severe errors can require threading before a closed orbit exists. The optics correction stage defines observables such as beta beating, phase, dispersion and coupling, and permitted controls. Build or validate the response, solve with suitable SVD truncation/regularisation, update controls and re-evaluate. Save control labels, units, response reference, solver settings, residuals and convergence/failure status. Recompute the response when required. A failed Twiss solve is a recorded failure, rather than a successful corrected machine.\nSource: user requirements. Xsuite orbit and trajectory correction documentation: https://xsuite.readthedocs.io/en/latest/trajectory_correction.html . Xsuite matching documentation: https://xsuite.readthedocs.io/en/latest/match.html .`;
}

// Expansion remains through independent study modules using the same interface.
{
  const s=slide('Study modules as the toolkit grows','Each study combines shared tools with its own physics and sequence');
  const state=box(s,'shared-state',64,303,284,152,{fill:C.bluePale,stroke:C.blue,title:'FCCOptics',body:'Prepared machine state',titleColor:C.blue,titleSize:32,bodySize:25});
  const studies=[
    ['Nonlinear tuning','RDTs and Hamiltonian topology'],
    ['Acceptance and lifetime','Dynamic aperture, momentum acceptance and loss models'],
    ['Injection','Capture efficiency and injected beam dynamics'],
    ['Beam–beam','Collision configuration and tracking'],
    ['Ground motion','Time evolution, measurements and feedback']
  ];
  studies.forEach((q,i)=>{
    const y=163+i*87;
    const label=text(s,`study-${i}`,q[0],472,y,744,37,29,C.purple,true);
    text(s,`study-detail-${i}`,q[1],472,y+38,744,35,24,C.ink);
    connect(s,state,label,{from:'right',to:'left',kind:'elbow',color:C.line});
  });
  text(s,'shared-services','Common support: particles, tracking, numerical results, plotting and storage',64,638,1152,40,25,C.blue,true);
  s.speakerNotes.text=`The modules shown here are intended areas of expansion, not a claim that they are implemented. All start from an explicitly prepared machine state, and each declares its required physics configuration. A nonlinear study may use RDT/Hamiltonian observables and then validate a correction with tracking. Acceptance studies specify launch conditions and turn count. Lifetime additionally requires a declared loss mechanism or estimator. Injection defines the injected distribution, timed settings and capture criterion. Beam–beam can require both beams and coordinated execution. Ground motion advances correlated motion in time and interleaves measurements, corrections and performance evaluation. It is a feedback sequence, rather than a collection of unrelated static error draws. These cases reuse the same family mapping, controls and result conventions. Different physics approximations can require independent prepared states.\nSource: user's proposed study scope and whiteboard discussion.`;
}

// Contributor workflow and release environment, kept separate from the physics API.
{
  const s=slide('Development and reference environment','Contributors share a coding style and a tested software release');
  const steps=[
    {x:64,t:'Study contribution',b:'Function and example\nInputs and results'},
    {x:368,t:'Joint review',b:'Common coding style\nPhysics conventions'},
    {x:672,t:'Reference checks',b:'Small LCC study\nNumerical tolerances'},
    {x:976,t:'Toolkit release',b:'Package and lock file\nVersioned CPU image'}
  ].map((q,i)=>{
    const b=box(s,`development-${i}`,q.x,170,240,89,{fill:i===3?C.bluePale:C.white,stroke:C.blue,title:q.t,titleColor:C.blue,titleSize:25,center:true});
    text(s,`development-detail-${i}`,q.b,q.x,282,240,88,23,C.ink);
    return b;
  });
  for(let i=0;i<steps.length-1;i++)connect(s,steps[i],steps[i+1],{color:C.blue});
  const release=box(s,'release-environment',64,427,448,175,{fill:C.bluePale,stroke:C.blue,title:'Release environment',body:'Exact Python and package versions\nPreserved container identity',titleColor:C.blue,titleSize:29,bodySize:25});
  const local=text(s,'local-execution','Local work',672,423,544,40,29,C.teal,true);
  text(s,'local-execution-detail','Docker / Podman or native environment',672,467,544,40,24,C.ink);
  const cern=text(s,'cern-execution','CERN jobs',672,531,544,40,29,C.teal,true);
  text(s,'cern-execution-detail','Apptainer, with CVMFS distribution*',672,575,544,40,24,C.ink);
  connect(s,release,local,{kind:'elbow',color:C.blue});
  connect(s,release,cern,{kind:'elbow',color:C.blue});
  text(s,'distribution-note','*CVMFS distribution requires publication of the selected image.',64,621,1152,30,21,C.muted);
  text(s,'first-delivery','First release: FCCOptics, errors and a validated optics correction study',64,652,1152,31,24,C.ink,true);
  s.speakerNotes.text=`Contributors develop functions needed for their research. Joint review with the toolkit maintainer checks conventions, state changes, inputs/outputs, code style and a meaningful example. A release includes the Python package, an exact dependency lock and a versioned Linux CPU image. Preserve the image digest and older release artifacts. The image includes system libraries and compiler/runtime requirements needed by the selected Xsuite version. Native platforms require separate validation. Docker/Podman suit local container use, while Apptainer is the proposed CERN execution route. CVMFS availability requires the selected image to be published there. Evaluate a pinned xsuite-containers image as a potential base. Keep lattice versions, error realisations and seeds in the run record, because an image alone does not determine the physics result. Start with the minimum optics-correction study before implementing every future module.\nSources: user discussion. Existing Xsuite container project: https://github.com/ekatralis/xsuite-containers . CERN presentation on Xsuite containers, Apptainer and CVMFS, March 2026: https://indico.cern.ch/event/1657344/contributions/6965163/attachments/3242191/5785696/20260320_pdf_Katralis_Containers.pdf . Conda-lock formats: https://conda.github.io/conda-lock/output/ .`;
}

await fs.mkdir(BUILD,{recursive:true});
await fs.mkdir(OUTPUT,{recursive:true});
await fs.writeFile(path.join(BUILD,'presentation.json'),JSON.stringify(P.toProto()));
await fs.writeFile(path.join(BUILD,'font-policy.json'),JSON.stringify(fontPolicy,null,2));
for(const [i,s] of P.slides.items.entries()){
  const blob=await P.export({slide:s,format:'png',scale:1.5});
  await fs.writeFile(path.join(BUILD,`slide-${i+1}.png`),new Uint8Array(await blob.arrayBuffer()));
  const layout=await s.export({format:'layout'});
  await fs.writeFile(path.join(BUILD,`slide-${i+1}.layout.json`),await layout.text());
}
const montage=await P.export({format:'webp',montage:true,scale:0.75});
await fs.writeFile(path.join(BUILD,'montage.webp'),new Uint8Array(await montage.arrayBuffer()));
const candidatePath=path.join(BUILD,'candidate.pptx');
await(await PresentationFile.exportPptx(P)).save(candidatePath);
console.log(JSON.stringify({font:FONT,slides:P.slides.items.length,candidatePath}));
if(process.env.FINALIZE_DECK==='1'){
  const finalPath=path.join(OUTPUT,'FCCee_toolkit_structure_and_workflow.pptx');
  const result=await finalizePresentation({workspaceDir:ROOT,candidatePath,finalPath,pythonExecutable:PYTHON,integrityValidatorPath:path.join(SKILL_DIR,'container_tools/inspect_presentation_package_integrity.py'),layoutValidatorPath:path.join(SKILL_DIR,'container_tools/inspect_presentation_layout_geometry.py'),layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-bullet-geometry','--validate-heading-fit','--require-native-table-slide','3'],requiredNativeTableOwnerSlides:[3],requiredNativeChartOwnerSlides:[],fontPolicy,verifyArtifactToolImport:true,receiptPath:path.join(BUILD,'validation.json')});
  console.log(JSON.stringify(result));
}
