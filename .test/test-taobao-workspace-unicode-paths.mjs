import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {replaceWorkspaceTree} from '../taobao-skill-live-publisher/scripts/workspace_replace_tree.mjs';

const reachedBrowser = new Error('validated before any browser operation');
const page = {url() { throw reachedBrowser; }};
const makeFile = (path) => ({
  path,
  content: 'sample',
  sha256: createHash('sha256').update('sample').digest('hex'),
});
const config = {
  editorUrl: 'https://work.open.taobao.com/open-skill/skill-detail?dataId=1',
  deleteOldFilesAuthorized: true,
};
for (const path of ['references/取数说明.md', 'scripts/模板例.py']) {
  await assert.rejects(
    replaceWorkspaceTree(page, {...config, files: [makeFile('SKILL.md'), makeFile(path)]}),
    (error) => error === reachedBrowser,
  );
}
for (const path of ['../notes.md', 'references/../notes.md', '/notes.md', 'references\\notes.md']) {
  await assert.rejects(
    replaceWorkspaceTree(page, {...config, files: [makeFile('SKILL.md'), makeFile(path)]}),
    /Unsupported package path/,
  );
}
