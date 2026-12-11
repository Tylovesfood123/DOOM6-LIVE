"""Railway launcher for DOOM V7. Python 3.11+, standard library only."""
import os
import json
import time
import subprocess
import tempfile
import textwrap
import urllib.request
from pathlib import Path

REPO = 'https://raw.githubusercontent.com/Tylovesfood123/DOOM6-LIVE/'
PIN = '4ec80e363da9f4f47281cd9ddc4f65632050516d'
ROOT = Path(__file__).resolve().parent
os.environ['BOT_TOKEN'] = os.environ['TELEGRAM_BOT_TOKEN']
os.environ['CHAT_ID'] = os.environ['TELEGRAM_CHAT_ID']
os.environ['DATA_KEY'] = os.environ.get('TWELVE_DATA_API_KEY', '')
os.environ['EVENT'] = 'schedule'

def fetch(ref):
    with urllib.request.urlopen(REPO + ref + '/.github/workflows/blank.yml', timeout=25) as r:
        return r.read().decode()

def shell_block(source):
    return textwrap.dedent(source.split('        run: |\n', 1)[1].split('\n      - name: Save intelligence history', 1)[0])

# Prefer the locally deployed V7 workflow, not mutable remote main.
v7 = (ROOT / '.github/workflows/blank.yml').read_text()
if 'MAX_AUTO_ALERTS' not in v7:
    raise RuntimeError('Expected the complete V7 workflow in this repository')
v3 = fetch(PIN)
work = Path(os.environ.get('DOOM_DATA_DIR', '/app/data'))
work.mkdir(parents=True, exist_ok=True)
os.chdir(work)
Path('.doom6').mkdir(exist_ok=True)
Path('.github/workflows').mkdir(parents=True, exist_ok=True)
Path('.github/workflows/blank.yml').write_text(v3)
script = shell_block(v7)
interval = max(60, int(os.environ.get('SCAN_INTERVAL_SECONDS', '120')))
print('DOOM V8 launcher started', flush=True)
while True:
    start = time.monotonic()
    try:
        result = subprocess.run(['bash', '-e', '-c', script], timeout=480)
        print('Scan exit code:', result.returncode, flush=True)
    except subprocess.TimeoutExpired:
        print('Scan timed out', flush=True)
    time.sleep(max(5, interval - (time.monotonic() - start)))
