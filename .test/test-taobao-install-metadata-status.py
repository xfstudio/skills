"""Synthetic reproduction for checked legacy installation metadata."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import zipfile

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / 'taobao-skill-live-publisher/scripts'))
from package_io import compare

fixture = {
    'source': 'user-created',
    'createdAt': '2020-01-01T00:00:00Z',
    'ossUploaded': False,
    'updatedAt': '2020-01-02T00:00:00+00:00',
}
raw = json.dumps(fixture).encode('utf-8')
with tempfile.TemporaryDirectory() as out:
    left, right = Path(out) / 'fixed.zip', Path(out) / 'remote.zip'
    for path in (left, right):
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('synthetic-skill/SKILL.md', '---\nname: synthetic-skill\n---\n')
            if path == right:
                archive.writestr('synthetic-skill/.version.json', raw)
    checked = compare(left, right, 'synthetic-skill', (), {
        '.version.json': hashlib.sha256(raw).hexdigest(),
    })
    assert checked['verified']
