"""Reconcile, list and authorize many skills at once, one Ego task space per worker.

Every skill has its own one-row batch directory (ROOT/rows/<row>/ with package-manifest.json and
taobao-version-journal.json), so the reviewed single-batch scripts run unchanged and no two workers ever
write the same ledger. Per row a worker runs, in order and only as far as the platform state allows:

  reconcile_batch.py            review status, approved-version package proof, online version, store state
  listing_batch.py prepare      only for an approved online version that was never listed
  listing_batch.py submit       needs --agreement-authorization (the user's recorded authorization) here
  reconcile_batch.py            read the listing outcome back
  authorization_batch.py        once listed and directed: ensure each named merchant, one at a time

Nothing is retried after a mutation intent exists; reruns only reconcile. Worker spaces are closed at the end.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ENV = {**os.environ, 'TAOBAO_SKILL_PARALLEL_WORKER': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
lock = threading.Lock()


def load(path):
    return json.loads(Path(path).read_text())


def ego(script):
    result = subprocess.run(['ego-browser', 'nodejs'], input=script, text=True, capture_output=True)
    return result.returncode, result.stdout + result.stderr


def open_space(name):
    code, output = ego('const t=await taskSpace(' + json.dumps(name) + ');const p=t.page("p1");'
                       'await p.goto("https://work.open.taobao.com/open-skill/list");const q=await t.newPage();'
                       'await q.goto("https://work.open.taobao.com/open-skill/list");'
                       'console.log("SPACE="+t.spaceId+" VERIFY="+q.label);')
    line = next((x for x in output.splitlines() if x.startswith('SPACE=')), None)
    if code or not line:
        raise RuntimeError('Could not open a worker task space: ' + output[-300:])
    space, verify = line.split()
    return int(space.split('=')[1]), verify.split('=')[1]


def close_space(space):
    ego('const t=await taskSpace(' + str(space) + ');await t.finish({keep:[]});')


def run(script, *arguments, log, attempts=1):
    for attempt in range(attempts):
        with log.open('a') as output:
            code = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, arguments)], stdout=output,
                                  stderr=subprocess.STDOUT, env=ENV).returncode
        if not code:
            return True
        time.sleep(3)
    return False


def phase(directory, row):
    path = directory / 'taobao-results.json'
    return next((x for x in (load(path) if path.exists() else []) if x['row'] == row), {})


def process(row, directory, space, verify, args):
    logs = directory / 'parallel-logs'
    logs.mkdir(exist_ok=True)
    reconcile = ['--batch', directory, '--space-id', space, '--page', 'p1', '--rows', row,
                 '--downloads-directory', args.downloads_directory]
    # Reconciliation is read-only apart from activating an already verified approved version, which is journaled.
    run('reconcile_batch.py', *reconcile, log=logs / 'reconcile.log', attempts=4)
    state = phase(directory, row)
    journal = directory / 'taobao-listing-journal.json'
    # A listing the platform refused outright (recorded as listing_rejected) may be prepared again with corrected metadata.
    open_intent = journal.exists() and any(x.get('phase') != 'listing_rejected' for x in load(journal))
    if state.get('phase') == 'approved_online_not_listed' and not open_intent and args.metadata:
        pages = directory / 'listing-pages.json'
        pages.write_text(json.dumps({str(row): 'p1'}))
        common = ['--batch', directory, '--metadata', args.metadata, '--pages', pages, '--verification-page', verify,
                  '--space-id', space]
        if run('listing_batch.py', *common, '--action', 'prepare', log=logs / 'listing-prepare.log', attempts=3):
            agreement = (['--agreement-authorization', args.agreement_authorization] if args.agreement_authorization
                         else ['--user-agreement-handled'] if args.user_agreement_handled else None)
            if agreement:
                # One attempt only: after the listing intent is written the outcome is reconciled, never resubmitted.
                run('listing_batch.py', *common, '--action', 'submit', *agreement, log=logs / 'listing-submit.log')
                time.sleep(5)
                run('reconcile_batch.py', *reconcile, log=logs / 'reconcile.log', attempts=4)
                state = phase(directory, row)
    summary = {'row': row, 'phase': state.get('phase', 'not_reconciled'), 'version': state.get('version'),
               'online_version': state.get('online_version'), 'public_app_id': state.get('public_app_id'),
               'formal_code': state.get('formal_code'), 'reason': str(state.get('reason', ''))[:200], 'authorization': {}}
    if state.get('phase') == 'listed':
        for merchant in args.merchant or []:
            output = directory / ('authorization-' + merchant)
            # A failed run stops itself before any retry; --resume only rechecks unresolved rows read-only first.
            run('authorization_batch.py', '--batch', directory, '--output-directory', output, '--merchant', merchant,
                '--space-id', space, '--page', 'p1', '--ensure', '--resume', log=logs / 'authorization.log')
            results = output / 'authorization-results.json'
            summary['authorization'][merchant] = next((x['phase'] for x in (load(results) if results.exists() else [])
                                                       if x['row'] == row), 'not_checked')
    return summary


def worker(index, jobs, args, spaces, out):
    if args.use_space is not None:
        # The caller's own space: page p1 works, --use-verify-page is its second Taobao page; not closed here.
        space, verify = args.use_space, args.use_verify_page
    else:
        space, verify = open_space(f"{args.space_prefix}-{index + 1}")
        spaces.append(space)
    while not (args.pause_file and args.pause_file.exists()):
        try:
            row = jobs.get_nowait()
        except queue.Empty:
            break
        try:
            summary = process(row, args.root / 'rows' / f'{row:04d}', space, verify, args)
        except Exception as error:  # keep the other workers going
            summary = {'row': row, 'phase': 'needs_reconciliation', 'reason': f'{type(error).__name__}: {error}'[:300]}
        with lock:
            results = [x for x in (load(out) if out.exists() else []) if x['row'] != row] + [summary]
            out.write_text(json.dumps(sorted(results, key=lambda x: x['row']), ensure_ascii=False, indent=2))
            print(json.dumps({k: summary.get(k) for k in ['row', 'phase', 'authorization', 'reason']}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, required=True, help='Directory holding rows/<row>/ one-row batches')
    parser.add_argument('--workers', type=int, default=6)
    parser.add_argument('--downloads-directory', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, help='Reviewed listing metadata keyed by row; omit to only reconcile/authorize')
    parser.add_argument('--agreement-authorization', type=Path, help="Recorded explicit user authorization to tick the agreement")
    parser.add_argument('--user-agreement-handled', action='store_true')
    parser.add_argument('--merchant', action='append', help='Merchant to ensure on listed directed skills; repeat for several')
    parser.add_argument('--rows', help='Comma-separated rows; default every rows/<row> directory')
    parser.add_argument('--pause-file', type=Path)
    parser.add_argument('--space-prefix', default='taobao-listing-worker')
    parser.add_argument('--use-space', type=int, help='Run one worker in this existing task space (when Ego has no room for more)')
    parser.add_argument('--use-verify-page', help='With --use-space: label of a second page of that space for verification')
    args = parser.parse_args()
    if (args.use_space is None) != (args.use_verify_page is None):
        raise ValueError('--use-space and --use-verify-page go together')
    if not 1 <= args.workers <= 10:
        raise ValueError('Use between 1 and 10 worker task spaces')
    args.root = args.root.resolve()
    rows = sorted(int(x) for x in args.rows.split(',')) if args.rows else sorted(int(p.name) for p in (args.root / 'rows').iterdir() if p.is_dir())
    jobs = queue.Queue()
    for row in rows:
        jobs.put(row)
    out, spaces, threads = args.root / 'listing-parallel-results.json', [], []
    for index in range(1 if args.use_space is not None else min(args.workers, len(rows))):
        thread = threading.Thread(target=worker, args=(index, jobs, args, spaces, out))
        thread.start()
        threads.append(thread)
        time.sleep(4)
    try:
        for thread in threads:
            thread.join()
    finally:  # also on Ctrl-C: worker windows count against Ego's task-space limit
        for space in spaces:
            close_space(space)
    print(json.dumps({'finished': True, 'spaces_closed': len(spaces)}), flush=True)


if __name__ == '__main__':
    main()
