/** Replace a Taobao skill workspace that has folders with a frozen text-only package, without the clipboard.
 *
 * Same contract as workspace_replace.mjs (nothing is published, old entries are deleted only on the recorded user
 * decision), extended to nested paths: Markdown goes through the CodeMirror view, every other text file through the
 * Monaco model. Top-level entries named in cfg.preserveTopLevel are left exactly as they are (for example the
 * platform-generated `reference/` tool documents that belong to the bound capabilities).
 * Tree rows are addressed by their position in the fully expanded tree, because file names repeat across folders.
 */
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {tree,waitForUiIdle} from './browser.mjs';
import {closeDialog} from './taobao.mjs';

const ROW='.tbd-tree-treenode[role=treeitem]';
const sha=text=>createHash('sha256').update(text,'utf8').digest('hex');

async function expandAll(page) {
  for(let i=0;i<200;i++){
    const point=await page.evaluate(row=>{
      const s=[...document.querySelectorAll(row+'[aria-expanded=false] .tbd-tree-switcher')][0];
      if(!s)return null;s.scrollIntoView({block:'nearest'});const r=s.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};
    },ROW);
    if(!point)return;
    await page.mouse.click(point.x,point.y);
    await page.waitForTimeout(500);
  }
  throw Error('Workspace tree did not finish expanding');
}

async function entries(page) {
  await expandAll(page);
  return (await tree(page)).map(x=>({...x,dir:x.expanded!==null}));
}

async function rowPoint(page,index,part) {
  let seen=null;
  for(let i=0;i<80;i++){
    seen=await page.evaluate(({row,index,part})=>{
      const node=document.querySelectorAll(row)[index];
      const e=part==='more'?node?.querySelector('span[class*="moreIcon--"]'):node?.querySelector('.tbd-tree-node-content-wrapper');
      if(!e)return {missing:true};e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();
      const top=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
      return r.width>0&&e.contains(top)?{x:r.x+r.width/2,y:r.y+r.height/2}
        :{covered:top?top.tagName+'.'+String(top.className).slice(0,60):'nothing',rect:[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
    },{row:ROW,index,part});
    if(seen.x)return seen;
    if(i===40)await page.mouse.move(1150,900);  // a tooltip of the row under the pointer may be the cover
    await page.waitForTimeout(250);
  }
  throw Error('Tree row '+index+' ('+part+') is not clickable: '+JSON.stringify(seen));
}

/** Run one row-menu entry until `done()` reports its effect. The dropdown opens on hover and toggles on click, and an
 * entry clicked while the menu is still animating is swallowed, so the visible effect is the only reliable receipt. */
async function rowMenu(page,index,label,done) {
  const entryPoint=()=>page.evaluate(label=>{
    const item=[...document.querySelectorAll('[role=menuitem]')].find(e=>e.innerText.trim()===label&&e.getBoundingClientRect().height>0);
    const r=item?.getBoundingClientRect();
    return !r?null:{x:r.x+r.width/2,y:r.y+r.height/2,clear:item.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))};
  },label);
  for(let attempt=0;attempt<6;attempt++){
    if(await done())return;
    await page.mouse.move(1150,900);  // leave the tree so a menu left open by a previous attempt closes
    await page.waitForTimeout(500);
    // Hover the row at its drag handle: hovering a truncated file name opens a tooltip that covers the menu entries.
    const handle=await page.evaluate(({row,index})=>{
      const node=document.querySelectorAll(row)[index];if(!node)return null;node.scrollIntoView({block:'nearest'});
      const w=node.querySelector('.tbd-tree-node-content-wrapper').getBoundingClientRect(),r=node.getBoundingClientRect();
      return {x:Math.max(r.x+6,w.x-14),y:w.y+w.height/2};
    },{row:ROW,index});
    if(!handle)throw Error('Tree row '+index+' is gone');
    await page.mouse.move(handle.x,handle.y);
    await page.waitForTimeout(250);
    const more=await rowPoint(page,index,'more');
    await page.mouse.move(more.x,more.y);
    await page.waitForTimeout(800);
    let entry=await entryPoint();
    if(!entry){await page.mouse.click(more.x,more.y);await page.waitForTimeout(800);entry=await entryPoint();}
    if(!entry)continue;
    await page.mouse.move(entry.x,entry.y);
    await page.waitForTimeout(450);
    const now=await entryPoint();
    if(!now||!now.clear||Math.abs(now.y-entry.y)>1)continue;
    await page.mouse.click(now.x,now.y);
    for(let i=0;i<12;i++){
      if(await done())return;
      await page.waitForTimeout(300);
    }
  }
  throw Error('Tree menu entry had no effect: '+label);
}

async function find(page,path) {
  const list=await entries(page),hit=list.filter(x=>x.path===path);
  if(hit.length>1)throw Error('Duplicate workspace path '+path);
  return hit[0]||null;
}

async function remove(page,path) {
  const node=await find(page,path);
  if(!node)return;
  await rowMenu(page,node.index,'删除',async()=>{
    if(!(await tree(page)).some(x=>x.path===path))return true;
    const confirm=await page.evaluate(()=>{
      const d=[...document.querySelectorAll('[role=dialog],.tbd-popover,.tbd-popconfirm')].find(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0&&/删除/.test(e.innerText));
      const b=[...(d?.querySelectorAll('button')||[])].find(e=>/^(确\s*定|确\s*认|删\s*除)$/.test(e.innerText.trim()));
      if(!b)return null;const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};
    });
    if(confirm){await page.mouse.click(confirm.x,confirm.y);await page.waitForTimeout(500);}
    return !(await tree(page)).some(x=>x.path===path);
  });
  await waitForUiIdle(page,{timeout:20000,quietMs:300}).catch(()=>page.waitForTimeout(800));
}

async function create(page,path,kind) {
  const parent=path.includes('/')?path.slice(0,path.lastIndexOf('/')):'',name=path.split('/').at(-1);
  const holder=parent?await find(page,parent):(await entries(page))[0];
  if(!holder)throw Error('Parent folder missing for '+path);
  const input='input[placeholder="'+(kind==='dir'?'文件夹名称':'文件名称')+'"]';
  await rowMenu(page,holder.index,kind==='dir'?'新建文件夹':'新建文件',()=>page.evaluate(s=>!!document.querySelector(s),input));
  await page.fill(input,name);
  await page.press(input,'Enter');
  await page.waitForFunction(s=>!document.querySelector(s),input,{timeout:20000});
  for(let i=0;i<50;i++){
    if(await find(page,path))return;
    await page.waitForTimeout(300);
  }
  throw Error('Created entry did not appear: '+path);
}

async function open(page,path) {
  const node=await find(page,path);
  if(!node||node.dir)throw Error('Workspace file missing: '+path);
  const selected=()=>page.evaluate(({row,index})=>!!document.querySelectorAll(row)[index]?.querySelector('.tbd-tree-node-selected'),{row:ROW,index:node.index});
  for(let attempt=0;attempt<8&&!(await selected());attempt++){
    // Selecting a row is idempotent, so a click that the tree swallowed is simply repeated.
    const point=await rowPoint(page,node.index,'name');
    await page.mouse.click(point.x,point.y);
    for(let i=0;i<12&&!(await selected());i++)await page.waitForTimeout(250);
  }
  if(!(await selected()))throw Error('Workspace file could not be selected: '+path);
  if(path.endsWith('.md'))await page.waitForFunction(()=>!!document.querySelector('.cm-content')?.cmTile?.view,undefined,{timeout:30000});
  else await page.waitForFunction(()=>window.monaco?.editor?.getModels().length===1&&!!document.querySelector('.monaco-editor'),undefined,{timeout:30000});
  await page.waitForTimeout(1200);  // the opened file's own content loads into the editor model after selection
}

const read=(page,path)=>page.evaluate(md=>md?document.querySelector('.cm-content').cmTile.view.state.doc.toString():window.monaco.editor.getModels()[0].getValue(),path.endsWith('.md'));

async function write(page,file) {
  await open(page,file.path);
  if(await read(page,file.path)===file.content)return false;
  await page.evaluate(({md,text})=>{
    if(md){const v=document.querySelector('.cm-content').cmTile.view;v.dispatch({changes:{from:0,to:v.state.doc.length,insert:text}});return;}
    const m=window.monaco.editor.getModels()[0];
    m.setEOL(0);  // LF, so the model returns exactly the package text
    m.pushEditOperations([],[{range:m.getFullModelRange(),text}],()=>null);
  },{md:file.path.endsWith('.md'),text:file.content});
  if(await read(page,file.path)!==file.content)throw Error('Editor did not take the exact text of '+file.path);
  const dirty='button[class*="flowingBorderBtn--"]';
  await page.waitForSelector(dirty,{timeout:20000});
  await page.evaluate(()=>window.scrollTo({left:document.documentElement.scrollWidth,top:0}));
  const point=await page.evaluate(s=>{const r=document.querySelector(s).getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};},dirty);
  await page.mouse.click(point.x,point.y);
  await page.waitForFunction(s=>!document.querySelector(s),dirty,{timeout:40000});
  await page.waitForTimeout(400);
  return true;
}

export async function replaceWorkspaceTree(page,cfg) {
  const url=new URL(cfg.editorUrl);
  if(url.origin!=='https://work.open.taobao.com'||url.pathname!=='/open-skill/skill-detail'||!/^\d+$/.test(url.searchParams.get('dataId')||''))throw Error('Observed editor URL required');
  if(!cfg.deleteOldFilesAuthorized)throw Error('Deleting old workspace files needs the recorded user decision');
  const preserve=new Set(cfg.preserveTopLevel||[]);
  if(!Array.isArray(cfg.files)||!cfg.files.length||!cfg.files.some(f=>f.path==='SKILL.md'))throw Error('Package files with SKILL.md required');
  for(const f of cfg.files){
    if(!/^[A-Za-z0-9_][A-Za-z0-9_.\-]*(\/[A-Za-z0-9_][A-Za-z0-9_.\-]*)*$/.test(f.path)||preserve.has(f.path.split('/')[0]))throw Error('Unsupported package path '+f.path);
    if(/\r/.test(f.content)||sha(f.content)!==f.sha256)throw Error('Frozen LF text file required: '+f.path);
  }
  if(await page.url()!==cfg.editorUrl)await page.goto(cfg.editorUrl);
  await page.cdp('Emulation.setDeviceMetricsOverride',{width:1440,height:1802,deviceScaleFactor:1,mobile:false});
  if(await page.evaluate(()=>[...document.querySelectorAll('[role=dialog]')].some(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0)))await closeDialog(page);
  const rooted=()=>page.waitForFunction(({row,code})=>document.querySelector(row+' .tbd-tree-node-content-wrapper')?.getAttribute('title')===code,{row:ROW,code:cfg.formalCode},{timeout:30000});
  await rooted();
  const wanted=new Set(cfg.files.map(f=>f.path)),dirs=new Set();
  for(const f of cfg.files){const parts=f.path.split('/');for(let i=1;i<parts.length;i++)dirs.add(parts.slice(0,i).join('/'));}
  const before=(await entries(page)).filter(x=>x.path).map(x=>({path:x.path,dir:x.dir}));
  if(!before.some(x=>x.path==='SKILL.md'))throw Error('Workspace has no SKILL.md; not an imported skill');
  const managed=x=>!preserve.has(x.path.split('/')[0]);
  // Deepest first, so a folder is only removed after its own stale children were handled as one subtree.
  const stale=before.filter(x=>managed(x)&&!(x.dir?dirs.has(x.path):wanted.has(x.path)))
    .filter((x,_,all)=>!all.some(y=>y!==x&&y.dir&&x.path.startsWith(y.path+'/')&&!dirs.has(y.path)));
  const removed=[];
  for(const x of stale){await remove(page,x.path);removed.push(x.path);}
  for(const dir of [...dirs].sort((a,b)=>a.split('/').length-b.split('/').length||a.localeCompare(b)))
    if(!(await find(page,dir)))await create(page,dir,'dir');
  const written=[];
  for(const file of cfg.files){
    const created=!(await find(page,file.path));
    if(created)await create(page,file.path,'file');
    const changed=await write(page,file);
    written.push({path:file.path,sha256:file.sha256,created,changed});
    if(cfg.progressPath)await fs.writeFile(cfg.progressPath,JSON.stringify({removed,written},null,2));
  }
  // Server readback after a full reload: the draft ZIP of an import-created skill is not rebuilt by file saves.
  await page.reload();
  await rooted();
  await page.waitForFunction(row=>[...document.querySelectorAll(row+' .tbd-tree-node-content-wrapper')].some(e=>e.getAttribute('title')==='SKILL.md'),ROW,{timeout:30000});
  await page.waitForTimeout(1500);
  const after=(await entries(page)).filter(x=>x.path).map(x=>({path:x.path,dir:x.dir}));
  const got=after.filter(x=>managed(x)&&!x.dir).map(x=>x.path).sort(),want=[...wanted].sort();
  if(JSON.stringify(got)!==JSON.stringify(want))throw Error('Saved workspace files differ from the package: '+JSON.stringify({missing:want.filter(x=>!got.includes(x)),extra:got.filter(x=>!want.includes(x))}));
  const extraDirs=after.filter(x=>managed(x)&&x.dir&&!dirs.has(x.path)).map(x=>x.path);
  if(extraDirs.length)throw Error('Saved workspace keeps stale folders: '+extraDirs.join(','));
  const readback=[];
  for(const file of cfg.files){
    await open(page,file.path);
    const text=await read(page,file.path);
    if(text!==file.content)throw Error('Saved '+file.path+' differs from the package after reload ('+text.length+' vs '+file.content.length+' chars)');
    readback.push({path:file.path,sha256:sha(text)});
  }
  const result={row:cfg.row,editorUrl:cfg.editorUrl,formalCode:cfg.formalCode,before,removed,written,after,readback,
    preserved:after.filter(x=>!managed(x)).map(x=>x.path),verified:true,basis:'workspace-reload-readback',
    expected_package_sha256:cfg.packageSha256||null,at:new Date().toISOString()};
  if(cfg.receiptPath)await fs.writeFile(cfg.receiptPath,JSON.stringify(result,null,2));
  return result;
}
