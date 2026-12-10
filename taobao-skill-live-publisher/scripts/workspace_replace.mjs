/** Replace a whole Taobao skill workspace with a frozen package, without the clipboard.
 *
 * For targets whose old files need not be kept: every workspace entry that is not part of the new package is deleted
 * through the tree menu, and each text file is written by the editor's own model (CodeMirror transaction for Markdown,
 * CDP text insertion for the JSON editor). No native paste is involved, so several task spaces can run this at once.
 * Nothing is published here; the caller must download the draft and compare the whole ZIP before submitting a version.
 */
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {nativeClick,nativeHover,menu,tree,waitForUiIdle} from './browser.mjs';
import {closeDialog} from './taobao.mjs';

const wrapper=name=>'.tbd-tree-node-content-wrapper[title='+JSON.stringify(name)+']';
const visibleDialog=page=>page.evaluate(()=>{const d=[...document.querySelectorAll('[role=dialog],.tbd-popover,.tbd-popconfirm')].find(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0);return d?d.innerText.slice(0,200):null;});

async function save(page) {
  const dirty='button[class*="flowingBorderBtn--"]';
  await page.waitForSelector(dirty,{timeout:20000});
  await page.evaluate(()=>window.scrollTo({left:document.documentElement.scrollWidth,top:0}));
  await page.mouse.move(500,400);
  await nativeClick(page,dirty);
  await page.waitForFunction(s=>!document.querySelector(s),dirty,{timeout:30000});
}

async function removeEntry(page,name) {
  await nativeHover(page,wrapper(name));
  await nativeClick(page,'.tbd-tree-treenode[role=treeitem]:has(> '+wrapper(name)+') span[class*="moreIcon--"]');
  await menu(page,'删除');
  // The platform asks once before deleting; confirm only a prompt that names a delete action.
  for(let i=0;i<20;i++){
    const gone=await page.evaluate(w=>!document.querySelector(w),wrapper(name));
    if(gone)break;
    const prompt=await visibleDialog(page);
    if(prompt&&/删除/.test(prompt)){
      const clicked=await page.evaluate(()=>{const d=[...document.querySelectorAll('[role=dialog],.tbd-popover,.tbd-popconfirm')].find(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0);
        const b=[...(d?.querySelectorAll('button')||[])].find(e=>/^(确\s*定|确\s*认|删\s*除)$/.test(e.innerText.trim()));if(!b)return false;const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};});
      if(clicked)await page.mouse.click(clicked.x,clicked.y);
    }
    await page.waitForTimeout(300);
  }
  await page.waitForFunction(w=>!document.querySelector(w),wrapper(name),{timeout:15000});
  await waitForUiIdle(page,{timeout:20000,quietMs:300});
}

export async function replaceWorkspace(page,cfg) {
  const url=new URL(cfg.editorUrl);
  if(url.origin!=='https://work.open.taobao.com'||url.pathname!=='/open-skill/skill-detail'||!/^\d+$/.test(url.searchParams.get('dataId')||''))throw Error('Observed editor URL required');
  if(!cfg.deleteOldFilesAuthorized)throw Error('Deleting old workspace files needs the recorded user decision');
  if(!Array.isArray(cfg.files)||!cfg.files.length||cfg.files.some(f=>f.path.includes('/')||!/\.(md|json)$/.test(f.path)))throw Error('Top-level .md/.json files only');
  if(!cfg.files.some(f=>f.path==='SKILL.md'))throw Error('Package SKILL.md required');
  for(const f of cfg.files)if(createHash('sha256').update(f.content,'utf8').digest('hex')!==f.sha256)throw Error('Frozen file digest changed');
  if(await page.url()!==cfg.editorUrl)await page.goto(cfg.editorUrl);
  // A version-records dialog left open by an earlier stage covers the tree.
  if(await page.evaluate(()=>[...document.querySelectorAll('[role=dialog]')].some(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0)))await closeDialog(page);
  await page.waitForFunction(code=>document.querySelector('.tbd-tree-treenode[role=treeitem] .tbd-tree-node-content-wrapper')?.getAttribute('title')===code,cfg.formalCode,{timeout:30000});
  if(await page.evaluate(()=>document.querySelector('.tbd-tree-treenode[role=treeitem]')?.getAttribute('aria-expanded'))==='false')
    await nativeClick(page,'.tbd-tree-treenode[role=treeitem]:has(> '+wrapper(cfg.formalCode)+') > .tbd-tree-switcher');
  await waitForUiIdle(page,{timeout:20000,quietMs:400});
  const top=async()=>(await tree(page)).filter(x=>x.path&&!x.path.includes('/')).map(x=>x.name);
  const before=await top(),keep=new Set(cfg.files.map(f=>f.path)),removed=[];
  if(!before.includes('SKILL.md'))throw Error('Workspace has no SKILL.md; not an imported skill');
  for(const name of before.filter(x=>!keep.has(x))){await removeEntry(page,name);removed.push(name);}
  const written=[];
  for(const file of cfg.files){
    if(!(await top()).includes(file.path)){
      await nativeHover(page,wrapper(cfg.formalCode));
      await nativeClick(page,'.tbd-tree-treenode[role=treeitem]:has(> '+wrapper(cfg.formalCode)+') span[class*="moreIcon--"]');
      await menu(page,'新建文件');
      await page.fill('input[placeholder="文件名称"]',file.path);
      await page.press('input[placeholder="文件名称"]','Enter');
      await page.waitForFunction(()=>!document.querySelector('input[placeholder="文件名称"]'),undefined,{timeout:20000});
    } else await nativeClick(page,wrapper(file.path));
    await page.waitForFunction(name=>document.querySelector('.tbd-tree-node-selected')?.getAttribute('title')===name,file.path,{timeout:30000});
    await waitForUiIdle(page,{timeout:20000,quietMs:300});
    if(file.path.endsWith('.md')){
      await page.waitForSelector('.cm-content',{timeout:20000});
      const same=await page.evaluate(text=>{const v=document.querySelector('.cm-content')?.cmTile?.view;if(!v)throw Error('Markdown editor model unavailable');
        if(v.state.doc.toString()===text)return true;v.dispatch({changes:{from:0,to:v.state.doc.length,insert:text}});return false;},file.content);
      const now=await page.evaluate(()=>document.querySelector('.cm-content').cmTile.view.state.doc.toString());
      if(now!==file.content)throw Error('Markdown editor did not take the exact text');
      if(!same)await save(page);
    } else {
      if(/[\r\n]/.test(file.content))throw Error('JSON files are written as one line');
      await page.waitForFunction(()=>!!window.monaco?.editor?.getModels().length&&!!document.querySelector('.monaco-editor'),undefined,{timeout:30000});
      await page.waitForTimeout(800);  // let the opened file's own content load into the model first
      const changed=await page.evaluate(text=>{const models=window.monaco.editor.getModels();if(models.length!==1)throw Error('Expected one JSON editor model, saw '+models.length);
        const m=models[0];if(m.getValue()===text)return false;m.pushEditOperations([],[{range:m.getFullModelRange(),text}],()=>null);if(m.getValue()!==text)throw Error('JSON editor did not take the exact text');return true;},file.content);
      if(!changed){written.push({path:file.path,sha256:file.sha256,unchanged:true});continue;}
      await save(page);
    }
    await waitForUiIdle(page,{timeout:30000,quietMs:500});
    written.push({path:file.path,sha256:file.sha256});
  }
  // Server readback: the "当前草稿" ZIP of an import-created skill is not rebuilt by file saves (observed 2026-11-24),
  // so the saved workspace is read again after a full reload, through the same tree and editors.
  await page.reload();
  await page.waitForFunction(code=>document.querySelector('.tbd-tree-treenode[role=treeitem] .tbd-tree-node-content-wrapper')?.getAttribute('title')===code,cfg.formalCode,{timeout:30000});
  await page.waitForFunction(()=>[...document.querySelectorAll('.tbd-tree-node-content-wrapper')].some(e=>e.getAttribute('title')==='SKILL.md'),undefined,{timeout:30000});
  await page.waitForTimeout(1500);  // the reloaded portal keeps polling, so network idle is not a usable signal here
  const after=await top(),readback=[];
  if(after.length!==cfg.files.length||after.some(x=>!keep.has(x)))throw Error('Saved workspace entries differ from the package: '+after.join(','));
  if((await tree(page)).some(x=>x.path.includes('/')))throw Error('Saved workspace still has nested entries');
  for(const file of cfg.files){
    await nativeClick(page,wrapper(file.path));
    await page.waitForFunction(name=>document.querySelector('.tbd-tree-node-selected')?.getAttribute('title')===name,file.path,{timeout:30000});
    await page.waitForTimeout(600);
    let text;
    if(file.path.endsWith('.md')){
      await page.waitForSelector('.cm-content',{timeout:20000});
      text=await page.evaluate(()=>document.querySelector('.cm-content').cmTile.view.state.doc.toString());
    } else {
      await page.waitForFunction(()=>window.monaco?.editor?.getModels().length===1&&window.monaco.editor.getModels()[0].getValue().length>0,undefined,{timeout:30000});
      text=await page.evaluate(()=>window.monaco.editor.getModels()[0].getValue());
    }
    if(text!==file.content)throw Error('Saved '+file.path+' differs from the package after reload ('+text.length+' vs '+file.content.length+' chars)');
    readback.push({path:file.path,sha256:createHash('sha256').update(text,'utf8').digest('hex')});
  }
  const result={row:cfg.row,editorUrl:cfg.editorUrl,formalCode:cfg.formalCode,before,removed,written,after,readback,
    verified:true,basis:'workspace-reload-readback',expected_package_sha256:cfg.packageSha256||null,at:new Date().toISOString()};
  if(cfg.receiptPath)await fs.writeFile(cfg.receiptPath,JSON.stringify(result,null,2));
  return result;
}
