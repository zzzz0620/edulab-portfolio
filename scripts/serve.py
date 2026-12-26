"""Serve only the public portfolio, never the repository or local configuration."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse

parser = argparse.ArgumentParser()
parser.add_argument('--port', type=int, default=4173)
args = parser.parse_args()
site = Path(__file__).resolve().parents[1] / 'site'
handler = partial(SimpleHTTPRequestHandler, directory=str(site))
with ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
    print(f'Portfolio: http://127.0.0.1:{args.port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
