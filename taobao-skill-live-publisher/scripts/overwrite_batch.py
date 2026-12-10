"""Overwrite existing Taobao skills with new frozen packages in several Ego task spaces at once.

For targets whose old workspace files need not be kept (the user's recorded decision). Per item, one worker:
  taobao-inspect      live target, listing mode and complete authorization readback (nothing is changed)
  replace-workspace   delete entries that are not in the new package, write its files (no clipboard)
  (readback)          the replace stage reloads the editor and reads every saved file back before anything is submitted
  taobao-submit-version   one submit of the next version, intent journaled first
  taobao-versions     review status readback, then a native download of that exact version compared with the frozen ZIP
Listing details and shop authorizations are not touched. A rerun only reconciles items that already have an intent.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import queue
import re
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

from package_io import collect, compare

SCRIPTS = Path(__file__).resolve().parent
lock = threading.Lock()
DONE = {'version_review', 'version_approved', 'version_rejected'}


def load(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def ego(script):
    result = subprocess.run(['ego-browser', 'nodejs'], input=script, text=True, capture_output=True)
    return result.returncode, result.stdout + result.stderr


def open_space(name):
    code, output = ego('const t=await taskSpace(' + json.dumps(name) + ');const p=t.page("p1");'
                       'await p.goto("https://work.open.taobao.com/open-skill/list");console.log("SPACE="+t.spaceId);')
    line = next((x for x in output.splitlines() if x.startswith('SPACE=')), None)
    if code or not line:
        raise RuntimeError('Could not open a worker task space: ' + output[-300:])
    return int(line.split('=', 1)[1])


def close_space(space):
    ego('const t=await taskSpace(' + str(space) + ');await t.finish({keep:[]});')


def tail(path):
    try:
        return next((x for x in Path(path).read_text().splitlines()[::-1] if x.startswith('Error')), '')[:240]
    except OSError:
        return ''


def package_files(path, nested=False):
    """Text files of the frozen ZIP (one root folder), exactly as they will be written; folders only with nested=True."""
    with zipfile.ZipFile(path) as archive:
        names = [n for n in archive.namelist() if not n.endswith('/')]
        root = names[0].split('/')[0] + '/'
        if any(not n.startswith(root) or (not nested and '/' in n[len(root):]) for n in names):
            raise ValueError('Package must hold top-level files under one root folder')
        out = []
        for n in names:
            content = archive.read(n).decode('utf-8')
            out.append({'path': n[len(root):], 'content': content, 'sha256': hashlib.sha256(content.encode()).hexdigest()})
        return out


class Item:
    def __init__(self, shared, item, batch, args):
        self.shared, self.item, self.args, self.row = shared, item, args, item['row']
        self.dir = batch / 'overwrite' / f"{self.row:04d}"
        self.dir.mkdir(parents=True, exist_ok=True)

    def ui(self, space, stage, config, attempts=1):
        config = {**config, 'row': self.row, 'noFocusSteal': self.args.use_space is None, 'resultPath': str(self.dir / (stage + '-result.json'))}
        if config['action'].startswith('taobao-'):
            config['viewportWidth'] = 1440
        save(self.dir / (stage + '-config.json'), config)
        for attempt in range(attempts):
            with (self.dir / (stage + '.log')).open('a') as log:
                code = subprocess.run([sys.executable, str(SCRIPTS / 'browser_cli.py'), '--config',
                                       str(self.dir / (stage + '-config.json')), '--space-id', str(space), '--page', self.args.use_page],
                                      stdout=log, stderr=subprocess.STDOUT).returncode
            if not code:
                return load(config['resultPath'])
            time.sleep(3)
        raise RuntimeError('UI stage ' + stage + ' failed: ' + tail(self.dir / (stage + '.log')))

    def run(self, space):
        item, d = self.item, self.dir
        sha = hashlib.sha256(Path(item['packagePath']).read_bytes()).hexdigest()
        if sha != item['packageSha256']:
            return {'phase': 'source_changed'}
        public = {'account': self.shared['account'], 'publicAppId': item['publicAppId'], 'formalCode': item['formalCode'],
                  'searchName': item['searchName'], 'fallbackMode': self.args.fallback_mode}
        base = {'public_app_id': item['publicAppId'], 'formal_code': item['formalCode'], 'package_sha256': sha}
        journal_path = d / 'version-journal.json'
        if not journal_path.exists():
            target_path = d / 'target.json'
            if item.get('knownTarget'):
                # Identity and the complete authorization list were read back earlier today by the reviewed stages; the editor
                # stage below still binds this URL to the formal code before anything is written.
                # The editor URL is always taken from the card's own entry in this run: a URL saved at creation points at the
                # first version's record, not at the current draft.
                draft = self.ui(space, 'draft-editor', {'action': 'taobao-open-draft-editor', **public}, attempts=5)
                target = {**item['knownTarget'], 'editorUrl': draft['editorUrl'], 'wasListed': draft['listed'], 'hadListing': draft['listed']}
                save(target_path, target)
            else:
                target = self.ui(space, 'inspect', {'action': 'taobao-inspect', **public, 'receiptPath': str(target_path)}, attempts=5)
            proof_path = d / 'replace-receipt.json'
            # The stage reloads the editor and reads every saved file back; that readback is the pre-submit proof, because
            # the "当前草稿" ZIP of an import-created skill is not rebuilt by file saves.
            # A package with folders goes through the tree variant; `preserveTopLevel` names platform-generated entries
            # (such as the bound tools' `reference/` documents) that stay untouched.
            nested = bool(item.get('nestedPackage'))
            proof = self.ui(space, 'replace', {'action': 'replace-workspace-tree' if nested else 'replace-workspace',
                            'editorUrl': target['editorUrl'], 'formalCode': target['formalCode'],
                            'files': package_files(item['packagePath'], nested), 'packageSha256': sha,
                            **({'preserveTopLevel': item.get('preserveTopLevel', [])} if nested else {}),
                            'deleteOldFilesAuthorized': self.shared['deleteOldFilesDecision'], 'receiptPath': str(proof_path)}, attempts=3)
            if not proof.get('verified') or proof.get('expected_package_sha256') != sha:
                return {'phase': 'workspace_differs', 'reason': 'reload readback did not match the package', **base}
            entries = self.ui(space, 'versions-before', {'action': 'taobao-versions', **public}, attempts=4)['entries']
            if any(x['reviewStatus'] == '审核中' for x in entries):
                return {'phase': 'earlier_version_under_review', 'reason': 'workspace replaced and verified; submit after the pending review ends', **base}
            versions = [tuple(map(int, x['version'].split('.'))) for x in entries if re.fullmatch(r'\d+\.\d+\.\d+', x['version'])]
            if not versions:
                return {'phase': 'no_prior_version', 'reason': 'workspace replaced and verified; no version record to increment', **base}
            major, minor, patch = max(versions)
            self.ui(space, 'open-editor', {'action': 'open-known-editor', 'editorUrl': target['editorUrl'], 'formalCode': target['formalCode']}, attempts=3)
            try:
                self.ui(space, 'submit', {'action': 'taobao-submit-version', 'target': target, 'proofPath': str(proof_path),
                        'packagePath': item['packagePath'], 'packageSha256': sha, 'ossSource': item['ossSource'],
                        'expectedVersion': f'{major}.{minor}.{patch + 1}', 'journalPath': str(journal_path), 'note': item['versionNote']})
            except RuntimeError as error:
                if not journal_path.exists():
                    return {'phase': 'version_not_submitted', 'reason': str(error)[:240], **base}
        version = load(journal_path)[-1]['version']
        rows = self.ui(space, 'versions', {'action': 'taobao-versions', **public}, attempts=4)['rows']
        line = next((x for x in rows if x.split('\t')[0].strip() == version), None)
        phase = ('version_unknown' if not line else 'version_review' if '审核中' in line else 'version_approved' if '审核通过' in line
                 else 'version_rejected' if any(x in line for x in ['拒绝', '不通过', '驳回']) else 'version_unknown')
        # What was actually published: download that exact version's package and compare it file by file.
        package_proof = d / 'version-package-proof.json'
        if line and not package_proof.exists():
            try:
                editor = load(d / 'target.json')['editorUrl']
                self.ui(space, 'open-editor-version', {'action': 'open-known-editor', 'editorUrl': editor, 'formalCode': item['formalCode']}, attempts=3)
                result = self.ui(space, 'version-download', {'action': 'download-draft', 'formalCode': item['formalCode'], 'editorUrl': editor,
                                 'version': version, 'downloadsDir': str(self.args.downloads_directory),
                                 'operationFile': str(d / 'version-operation.json')}, attempts=2)
                out = d / f'version-{version}.zip'
                if out.exists():
                    out.unlink()
                collect(result, self.args.downloads_directory, out)
                save(package_proof, compare(item['packagePath'], out, item['formalCode'], [], {}))
            except Exception as error:
                return {'phase': phase, 'version': version, 'version_readback': line, 'version_package': 'not_verified',
                        'reason': f'{type(error).__name__}: {error}'[:200], **base}
        verified = package_proof.exists() and load(package_proof).get('verified')
        return {'phase': phase if verified or not package_proof.exists() else 'version_package_mismatch', 'version': version,
                'version_readback': line, 'version_package': 'verified' if verified else 'not_verified', **base}


def record(batch, row, value):
    with lock:
        path = batch / 'overwrite-results.json'
        results = [x for x in (load(path) if path.exists() else []) if x['row'] != row] + [{'row': row, **value}]
        save(path, sorted(results, key=lambda x: x['row']))
        print(json.dumps({'row': row, 'phase': value['phase'], 'reason': str(value.get('reason', ''))[:160], 'handled': len(results)},
                         ensure_ascii=False), flush=True)


def worker(index, jobs, shared, batch, args, spaces):
    if args.use_space is not None:
        space = args.use_space  # the caller's own space: not opened or closed here
    else:
        space = open_space(f"{args.space_prefix}-{index + 1}")
        spaces.append(space)
    while not (args.pause_file and args.pause_file.exists()):
        try:
            item = jobs.get_nowait()
        except queue.Empty:
            break
        try:
            record(batch, item['row'], Item(shared, item, batch, args).run(space))
        except Exception as error:  # one item's failure must not stop the other workers
            record(batch, item['row'], {'phase': 'needs_reconciliation', 'reason': f'{type(error).__name__}: {error}'[:300]})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--plan', type=Path, required=True, help='{"shared": {account, deleteOldFilesDecision}, "items": [...]}')
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--downloads-directory', type=Path, required=True)
    parser.add_argument('--fallback-mode', choices=['定向订购', '公开订购'], required=True)
    parser.add_argument('--rows', help='Explicit comma-separated rows; otherwise every planned item')
    parser.add_argument('--pause-file', type=Path)
    parser.add_argument('--space-prefix', default='taobao-overwrite-worker')
    parser.add_argument('--recheck-review', action='store_true', help='Also read back items whose version was still under review')
    parser.add_argument('--use-space', type=int, help='Run one worker in this existing task space instead of opening new ones')
    parser.add_argument('--use-page', default='p1')
    args = parser.parse_args()
    if not 1 <= args.workers <= 10:
        raise ValueError('Use between 1 and 10 worker task spaces')
    plan, batch = load(args.plan), args.batch.resolve()
    if not plan['shared'].get('deleteOldFilesDecision') or not plan['shared'].get('account'):
        raise ValueError('The plan must record the account and the user decision that old workspace files need not be kept')
    if len({x['formalCode'] for x in plan['items']}) != len(plan['items']):
        raise ValueError('Planned formal codes must be unique')
    selected = {int(x) for x in args.rows.split(',')} if args.rows else None
    results = batch / 'overwrite-results.json'
    settled = DONE - {'version_review'} if args.recheck_review else DONE
    done = {x['row'] for x in (load(results) if results.exists() else []) if x['phase'] in settled}
    items = [x for x in plan['items'] if (selected is None or x['row'] in selected) and x['row'] not in done]
    jobs = queue.Queue()
    for item in items:
        jobs.put(item)
    spaces, threads = [], []
    try:
        for index in range(1 if args.use_space is not None else min(args.workers, len(items))):
            thread = threading.Thread(target=worker, args=(index, jobs, plan['shared'], batch, args, spaces))
            thread.start()
            threads.append(thread)
            time.sleep(3)
        for thread in threads:
            thread.join()
    finally:
        for space in spaces:
            close_space(space)
    print(json.dumps({'finished': True, 'spaces_closed': len(spaces)}), flush=True)


if __name__ == '__main__':
    main()
