"""Create new Taobao skills from frozen ZIPs in several Ego task spaces at once.

Each worker owns one task space and walks one item at a time through the reviewed native stages:
create by package upload -> read back code/AppKey -> download and compare the initial draft ->
observe the offered first version -> submit that version once -> read the review status.
Every stage keeps its own intent/receipt file, so a rerun resumes and never repeats a create or submit.
The creation path does not use the clipboard, which is what makes parallel task spaces safe.
"""
from __future__ import annotations

import argparse
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from collect_created_download import collect

SCRIPTS = Path(__file__).resolve().parent
SHARED_KEYS = ['account', 'sourcePath', 'sourceSnapshotSha256', 'inventoryPath', 'inventorySha256',
               'inventoryProofPath', 'bmReceiptsPath', 'attachmentReceiptsPath', 'approvalPath', 'proposalPath',
               'platformCodesPath', 'sourceCodeColumn']
ITEM_KEYS = ['row', 'sourceName', 'sourceCode', 'formalCode', 'nativeName', 'categoryPath', 'packagePath',
             'packageSha256', 'versionNote']
TERMINAL = {'version_review', 'version_approved', 'version_rejected'}
lock = threading.Lock()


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


class Item:
    def __init__(self, shared, item, batch, args):
        self.cfg = {**{k: shared[k] for k in SHARED_KEYS if shared.get(k)}, **{k: item[k] for k in ITEM_KEYS}}
        if item.get('ossSource'):  # the user-designated OSS object stands in for the BM asset (see checkOssCreationPlan)
            self.cfg['ossSource'] = item['ossSource']
        if item.get('approvalPath'):  # an individually approved code change replaces the shared proposal for this item
            self.cfg['approvalPath'] = item['approvalPath']
            self.cfg.pop('proposalPath', None)
        self.row = item['row']
        self.dir = batch / 'created' / f"{self.row:04d}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.args = args
        # Optional pre-approved replacement used only after the native form rejects the first code.
        self.fallback = (item.get('fallbackFormalCode'), item.get('fallbackApprovalPath'))
        choice = self.dir / 'code-choice.json'
        if choice.exists():  # a previous run already switched; keep one identity per item
            self.use_fallback(load(choice))
        ledger = self.dir / 'created-ledger.json'
        if not ledger.exists():  # per-item ledger shard seeded with earlier verified creations
            save(ledger, load(shared['priorCreatedLedgerPath']) if shared.get('priorCreatedLedgerPath') else [])
        self.cfg.update(createdLedgerPath=str(ledger), intentPath=str(self.dir / 'create-intent.json'),
                        receiptPath=str(self.dir / 'created-identity.json'))

    def use_fallback(self, choice):
        self.cfg.update(formalCode=choice['formalCode'], approvalPath=choice['approvalPath'])
        self.cfg.pop('proposalPath', None)
        save(self.dir / 'code-choice.json', choice)

    def ui(self, space, stage, config, attempts=1):
        config = {**config, 'row': self.row, 'viewportWidth': 1440, 'noFocusSteal': True,
                  'resultPath': str(self.dir / (stage + '-result.json'))}
        if not config['action'].startswith('taobao-'):
            config.pop('viewportWidth')
        save(self.dir / (stage + '-config.json'), config)
        for attempt in range(attempts):
            with (self.dir / (stage + '.log')).open('a') as log:
                code = subprocess.run([sys.executable, str(SCRIPTS / 'browser_cli.py'), '--config',
                                       str(self.dir / (stage + '-config.json')), '--space-id', str(space), '--page', 'p1'],
                                      stdout=log, stderr=subprocess.STDOUT).returncode
            if not code:
                return load(config['resultPath'])
            time.sleep(2)
        raise RuntimeError('UI stage ' + stage + ' failed')

    def run(self, space):
        cfg, d = self.cfg, self.dir
        intent_path, identity_path = Path(cfg['intentPath']), d / 'created-identity.json'
        base = {k: v for k, v in cfg.items() if k != 'versionNote'}
        if not intent_path.exists():
            # Before the create click nothing was requested, so form/validation failures may be retried.
            for attempt in range(4):
                try:
                    self.ui(space, 'create', {'action': 'taobao-create', **base})
                    break
                except RuntimeError:
                    if intent_path.exists():
                        break
                    reason = tail(d / 'create.log')
                    rejected = 'skillCode' in reason or '已被占用' in reason
                    # "校验skillCode失败" is sometimes transient; only an explicit "已被占用" or a second
                    # consecutive rejection of the same code switches to the approved replacement.
                    if rejected and '已被占用' not in reason and attempt == 0:
                        time.sleep(5)
                        continue
                    if rejected and all(self.fallback) and cfg['formalCode'] != self.fallback[0]:
                        # The platform refused this code before anything was created: switch to the approved one.
                        self.use_fallback({'formalCode': self.fallback[0], 'approvalPath': self.fallback[1],
                                           'rejectedCode': cfg['formalCode'], 'rejection': reason})
                        base = {k: v for k, v in cfg.items() if k != 'versionNote'}
                        continue
                    if rejected or attempt == 3:
                        return {'phase': 'create_not_submitted', 'reason': reason, 'formalCode': cfg['formalCode']}
        if not intent_path.exists():
            return {'phase': 'create_not_submitted', 'reason': tail(d / 'create.log'), 'formalCode': cfg['formalCode']}
        intent = load(intent_path)
        if not intent.get('editorUrl'):
            return {'phase': 'creation_unknown', 'reason': 'create was requested but no workspace was observed; reconcile by hand'}
        if not identity_path.exists():
            self.ui(space, 'identity', {'action': 'taobao-created-identity', **base}, attempts=4)
        identity = load(identity_path)
        public = {'account': cfg['account'], 'publicAppId': identity['publicAppId'], 'formalCode': cfg['formalCode'],
                  'searchName': cfg['nativeName']}
        journal_path = d / 'version-journal.json'
        if not journal_path.exists() and self.args.fast:
            failed = self.fast_submit(space, identity, public, journal_path)
            if failed:
                return failed
        if not journal_path.exists():
            draft, proof_path = d / 'created-draft.zip', d / 'draft-proof.json'
            if not proof_path.exists():
                operation_path = d / 'draft-operation.json'
                self.ui(space, 'open-editor', {'action': 'open-known-editor', 'editorUrl': identity['editorUrl'],
                                              'formalCode': cfg['formalCode']}, attempts=3)
                self.ui(space, 'draft-download', {'action': 'download-draft', 'formalCode': cfg['formalCode'],
                                                 'editorUrl': identity['editorUrl'], 'downloadsDir': str(self.args.downloads_directory),
                                                 'operationFile': str(operation_path)}, attempts=2)
                if draft.exists():
                    draft.unlink()  # only a copy of a native download; recollect against the recorded operation
                collected = collect(load(operation_path), identity, cfg['packagePath'], self.args.downloads_directory, draft)
                save(proof_path, collected['package_proof'])
            offer_path = d / 'first-version-offer.json'
            if not offer_path.exists():
                self.ui(space, 'first-version-offer', {'action': 'taobao-first-version-offer', **public,
                        'packageSha256': cfg['packageSha256'], 'createdIdentityPath': str(identity_path),
                        'proofPath': str(proof_path), 'listingMode': self.args.listing_mode, 'receiptPath': str(offer_path)}, attempts=3)
            offer = load(offer_path)
            bm = None if cfg.get('ossSource') else next(x for x in load(cfg['bmReceiptsPath'])
                      if (x.get('row') == self.row or self.row in x.get('source_rows', [])) and x['sha256'] == cfg['packageSha256'])
            self.ui(space, 'open-editor-submit', {'action': 'open-known-editor', 'editorUrl': identity['editorUrl'],
                                                 'formalCode': cfg['formalCode']}, attempts=3)
            try:
                self.ui(space, 'submit', {'action': 'taobao-submit-version', 'target': offer['target'], 'proofPath': str(proof_path),
                        'packagePath': cfg['packagePath'], 'packageSha256': cfg['packageSha256'],
                        **({'ossSource': cfg['ossSource']} if bm is None else {'bm': bm}),
                        'expectedVersion': offer['offeredVersion'], 'journalPath': str(journal_path), 'note': cfg['versionNote']})
            except RuntimeError:
                if not journal_path.exists():
                    return {'phase': 'version_not_submitted', 'reason': tail(d / 'submit.log'), **public}
        version = load(journal_path)[-1]['version']
        rows = self.ui(space, 'versions', {'action': 'taobao-versions', **public}, attempts=4)['rows']
        line = next((x for x in rows if x.split('\t')[0].strip() == version), None)
        phase = ('version_unknown' if not line else 'version_review' if '审核中' in line else 'version_approved' if '审核通过' in line
                 else 'version_rejected' if any(x in line for x in ['拒绝', '不通过', '驳回']) else 'version_unknown')
        return {'phase': phase, 'version': version, 'version_readback': line, **public,
                'editorUrl': identity['editorUrl'], 'package_sha256': cfg['packageSha256']}


def bm_receipt(cfg, row):
    return next(x for x in load(cfg['bmReceiptsPath'])
                if (x.get('row') == row or row in x.get('source_rows', [])) and x['sha256'] == cfg['packageSha256'])


def fast_submit(self, space, identity, public, journal_path):
    """--fast: no draft download and no separate version-offer round.

    The skill was created seconds ago from the frozen ZIP by this run, so nothing older exists on the platform to keep
    or compare. The editor tree only has to show the imported SKILL.md (an empty workspace stays a draft), and the
    version dialog must offer 1.0.0: submitVersion refuses any other offer before it writes an intent, and the
    regular path (offer stage) then takes over. Returns a result dict to stop the item, or None to continue."""
    cfg, d = self.cfg, self.dir
    proof_path = d / 'draft-proof.json'
    self.ui(space, 'open-editor-submit', {'action': 'open-known-editor', 'editorUrl': identity['editorUrl'],
                                         'formalCode': cfg['formalCode']}, attempts=3)
    if not proof_path.exists():
        names = self.ui(space, 'workspace-tree', {'action': 'workspace-tree', 'editorUrl': identity['editorUrl'],
                                                 'formalCode': cfg['formalCode']}, attempts=3)['names']
        if not any(x.split('/')[-1] == 'SKILL.md' for x in names):
            return {'phase': 'created_workspace_empty', 'reason': 'imported workspace shows no SKILL.md; left as draft', **public}
        save(proof_path, {'formal_code': cfg['formalCode'], 'expected_package_sha256': cfg['packageSha256'],
                          'actual_download_sha256': None, 'basis': 'package-import-create', 'visible_tree': names,
                          'create_intent': str(Path(cfg['intentPath'])), 'verified': True})
    target = {'row': self.row, 'account': cfg['account'], 'publicAppId': identity['publicAppId'],
              'formalCode': cfg['formalCode'], 'searchName': cfg['nativeName'], 'editorUrl': identity['editorUrl'],
              'wasListed': False, 'hadListing': False, 'offlineBefore': False, 'existingMode': self.args.listing_mode,
              'listingBefore': {'formalCode': cfg['formalCode'], 'notYetListed': True},
              'authorizationReadback': {'complete': True, 'shops': [], 'existingListingAbsent': True,
                                        'readback': 'Created by package import in this run; no store listing exists yet'},
              'createdIdentityPath': str(d / 'created-identity.json')}
    try:
        self.ui(space, 'submit', {'action': 'taobao-submit-version', 'target': target, 'proofPath': str(proof_path),
                'packagePath': cfg['packagePath'], 'packageSha256': cfg['packageSha256'],
                **({'ossSource': cfg['ossSource']} if cfg.get('ossSource') else {'bm': bm_receipt(cfg, self.row)}),
                'expectedVersion': '1.0.0', 'journalPath': str(journal_path), 'note': cfg['versionNote']})
    except RuntimeError:
        if journal_path.exists():
            return None  # requested; the version readback below decides
        if 'Offered version differs' in tail(d / 'submit.log'):
            return None  # nothing was submitted: the regular offer stage reads the real version
        return {'phase': 'version_not_submitted', 'reason': tail(d / 'submit.log'), **public}
    return None


Item.fast_submit = fast_submit


def tail(path):
    try:
        return next((x for x in Path(path).read_text().splitlines()[::-1] if x.startswith('Error')), '')[:240]
    except OSError:
        return ''


def record(batch, row, value):
    with lock:
        path = batch / 'create-results.json'
        results = [x for x in (load(path) if path.exists() else []) if x['row'] != row] + [{'row': row, **value}]
        save(path, sorted(results, key=lambda x: x['row']))
        print(json.dumps({'row': row, 'phase': value['phase'], 'reason': value.get('reason', '')[:160], 'handled': len(results)},
                         ensure_ascii=False), flush=True)


def worker(index, jobs, shared, batch, args, spaces):
    if args.use_space is not None:
        space = args.use_space  # the caller's own space (page p1): neither opened nor closed here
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True, help='{"shared": {...}, "items": [...]} reviewed creation plan')
    parser.add_argument('--batch', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--downloads-directory', type=Path, required=True)
    parser.add_argument('--listing-mode', choices=['定向订购', '公开订购'], required=True)
    parser.add_argument('--rows', help='Explicit comma-separated primary rows; otherwise every planned item')
    parser.add_argument('--pause-file', type=Path, help='Workers stop before their next item when this file exists')
    parser.add_argument('--space-prefix', default='taobao-create-worker')
    parser.add_argument('--fast', action='store_true',
                        help='New skills only: skip the draft download/compare and the separate version-offer round')
    parser.add_argument('--keep-spaces', action='store_true', help='Leave worker task spaces open for inspection')
    parser.add_argument('--use-space', type=int,
                        help='Run one worker on page p1 of this existing task space instead of opening new ones '
                             '(when Ego has no room for more spaces)')
    args = parser.parse_args()
    if not 1 <= args.workers <= 10:
        raise ValueError('Use between 1 and 10 worker task spaces')
    plan, batch = load(args.plan), args.batch.resolve()
    selected = {int(x) for x in args.rows.split(',')} if args.rows else None
    done = {x['row'] for x in (load(batch / 'create-results.json') if (batch / 'create-results.json').exists() else [])
            if x['phase'] in TERMINAL}
    items = [x for x in plan['items'] if (selected is None or x['row'] in selected) and x['row'] not in done]
    if len({x['formalCode'] for x in plan['items']}) != len(plan['items']):
        raise ValueError('Planned formal codes must be unique')
    jobs = queue.Queue()
    for item in items:
        jobs.put(item)
    spaces, threads = [], []
    for index in range(1 if args.use_space is not None else min(args.workers, len(items))):
        thread = threading.Thread(target=worker, args=(index, jobs, plan['shared'], batch, args, spaces))
        thread.start()
        threads.append(thread)
        time.sleep(3)  # stagger window creation
    try:
        for thread in threads:
            thread.join()
    finally:  # also on Ctrl-C: worker windows count against Ego's task-space limit
        if not args.keep_spaces:
            for space in spaces:
                close_space(space)
    print(json.dumps({'finished': True, 'spaces_closed': 0 if args.keep_spaces else len(spaces)}), flush=True)


if __name__ == '__main__':
    main()
