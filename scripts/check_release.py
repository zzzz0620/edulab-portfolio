"""Lightweight release checks; print locations, never credential values."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import ast
import json
import re
import subprocess
import sys
import warnings

ROOT = Path(__file__).resolve().parents[1]
SKIP = {'.git', '.venv', 'venv', 'myenv', '__pycache__', 'node_modules', '_site', 'test-results', 'data', 'outputs', 'media', 'chroma_db', 'rag_store', 'staticfiles', '.pytest_cache'}
errors = []


def candidates():
    repository = subprocess.run(['git', 'rev-parse', '--show-toplevel'], cwd=ROOT, text=True, capture_output=True)
    if repository.returncode == 0 and Path(repository.stdout.strip()).resolve() == ROOT:
        result = subprocess.run(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z'], cwd=ROOT, capture_output=True, check=True)
        return sorted({ROOT / item.decode('utf-8') for item in result.stdout.split(b'\0') if item})
    return [p for p in ROOT.rglob('*') if p.is_file() and not any(part in SKIP for part in p.relative_to(ROOT).parts) and (not p.name.startswith('.env') or p.name == '.env.example')]


credential_patterns = [
    re.compile(r'sk-[A-Za-z0-9_-]{20,}'),
    re.compile(r'gh[pousr]_[A-Za-z0-9]{30,}'),
    re.compile(r'github_pat_[A-Za-z0-9_]{30,}'),
    re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
]
paths = candidates()
for path in paths:
    rel = path.relative_to(ROOT)
    if not path.is_file():
        errors.append(f'{rel}: tracked file is missing')
        continue
    if (path.name.startswith('.env') and path.name != '.env.example') or any(part in SKIP for part in rel.parts):
        errors.append(f'{rel}: runtime/private file must not be published')
    if path.suffix in {'.sqlite3', '.db', '.pem', '.key', '.pdf', '.docx', '.mp4', '.pkl'}:
        errors.append(f'{rel}: unexpected data or binary document in release')
    if path.stat().st_size > 5 * 1024 * 1024:
        errors.append(f'{rel}: unexpected file larger than 5 MiB')
    try:
        text = path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        continue
    for pattern in credential_patterns:
        if pattern.search(text):
            errors.append(f'{rel}: credential-like content detected (value omitted)')
    if path.suffix == '.py':
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', SyntaxWarning)
                ast.parse(text, filename=str(rel))
        except SyntaxError as error:
            errors.append(f'{rel}:{error.lineno}: invalid Python syntax')


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {'href', 'src'} and value:
                self.urls.append(value)


site = ROOT / 'site'
for path in site.glob('*.html'):
    parser = Links()
    parser.feed(path.read_text(encoding='utf-8'))
    for url in parser.urls:
        parts = urlsplit(url)
        if parts.scheme or parts.netloc or not parts.path:
            continue
        target = (path.parent / unquote(parts.path)).resolve()
        if not target.is_relative_to(site) or not target.is_file():
            errors.append(f'{path.relative_to(ROOT)}: local link is missing or outside published site: {parts.path}')

data_text = (site / 'assets/learning-data.js').read_text(encoding='utf-8')
data = json.loads(data_text.split('window.LEARNING_DATA = ', 1)[1].rstrip(';\n'))
assert len(data['modules']) == 10 and len(data['stages']) == 4
for module in data['modules']:
    for stage in data['stages']:
        q = module['stages'][stage]['quiz']
        if not module['stages'][stage]['explanation'] or not isinstance(q['answer'], int) or not 0 <= q['answer'] < len(q['options']):
            errors.append(f'learning-data: invalid lesson {module["id"]}/{stage}')

if errors:
    print('\n'.join(errors))
    sys.exit(1)
print(f'PASS: {len(paths)} release files; Python syntax, credential patterns, public links, and 40 stage lessons checked.')
