"""Build a Pages artifact containing public assets only."""
from pathlib import Path
import argparse
import json
import shutil

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--repository', default='')
args = parser.parse_args()
target = ROOT / '_site'
if target.exists():
    raise SystemExit('_site already exists; choose a clean checkout for a release build.')
shutil.copytree(ROOT / 'site', target)
if args.repository:
    parts = args.repository.split('/')
    if len(parts) != 2 or not all(p and all(c.isalnum() or c in '._-' for c in p) for p in parts):
        raise SystemExit('Use owner/repository for --repository')
    url = 'https://github.com/' + args.repository
    with (target / 'assets/profile.js').open('a', encoding='utf-8') as f:
        f.write('\nwindow.PORTFOLIO_PROFILE.repository ||= ' + json.dumps(url) + ';\n')
        f.write('window.PORTFOLIO_PROFILE.github ||= ' + json.dumps('https://github.com/' + parts[0]) + ';\n')
(target / '.nojekyll').touch()
print('Built static portfolio in _site/')
