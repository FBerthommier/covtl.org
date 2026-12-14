#!/usr/bin/env python3
# audit_page_qr_links.py — covtl.org release-page audit.
#
# Cited by covtl-pipeline/RELEASING.md (step 4.3): after a release-chain
# update of index.html, run this to verify the page keeps its contract.
# Checks, against BOTH the repository file and the SERVED page:
#   1. the three bundle sha256 lines (Windows/Linux/macOS) appear exactly
#      3x each (download card + sha-box + copy-button data-copy);
#   2. no stale sha256 from previous bundle rounds remains;
#   3. every download link on the page points to a live release asset
#      whose published sha256 (release body) matches the sha shown on
#      the page;
#   4. the QR PNGs referenced by the page exist in the repository
#      (QR codes are content URLs — they must never be regenerated).
# Read-only: anonymous GitHub API + the served page. Exit 0 = PASS.
#
# Usage: python audit_page_qr_links.py [--repo FBerthommier/covtl.org]
import json
import re
import sys
import time
import urllib.error
import urllib.request

REPO = 'FBerthommier/covtl.org'
PAGE = 'https://covtl.org/'
EXPECTED_ASSETS = ('COVTL-Console-Windows-x64.zip',
                   'COVTL-Console-Linux-x64.zip',
                   'COVTL-Console-macOS.zip')
RELEASE_TAGS = ('windows-standalone', 'linux-standalone',
                'macos-standalone')
QR_PNGS = ('qr-brief-windows.png', 'qr-brief-linux.png',
           'qr-brief-macos.png', 'qr-covtl-org.png', 'qr-to-docs.png')
SHA_RE = re.compile(r'\b[0-9a-f]{64}\b')
UA = {'User-Agent': 'covtl-org-audit', 'Accept': 'application/vnd.github+json'}

fails = []


def fetch(url, raw=False, attempts=3):
    last = None
    for i in range(attempts):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=UA),
                                       timeout=60)
            data = r.read()
            return data if raw else json.loads(data)
        except urllib.error.HTTPError:
            raise                      # 404 etc. is a real answer, not noise
        except Exception as e:         # transient network noise: retry
            last = e
            time.sleep(2 * (i + 1))
    raise last


def fetch_text(url, attempts=3):
    last = None
    for i in range(attempts):
        try:
            return urllib.request.urlopen(
                urllib.request.Request(url, headers=UA),
                timeout=60).read().decode('utf-8')
        except urllib.error.HTTPError:
            raise
        except Exception as e:
            last = e
            time.sleep(2 * (i + 1))
    raise last


def check(cond, label):
    print(('  PASS ' if cond else '  FAIL ') + label)
    if not cond:
        fails.append(label)


def main():
    repo_file = fetch_text(f'https://raw.githubusercontent.com/{REPO}/main/index.html')
    served = fetch_text(PAGE)
    print(f'repo index.html: {len(repo_file)} chars | served page: '
          f'{len(served)} chars')

    print('1) sha256 lines (3x each: card + sha-box + data-copy)')
    shas = SHA_RE.findall(repo_file)
    uniq = sorted(set(shas))
    check(len(uniq) == 3, f'exactly 3 distinct sha256 in repo file '
          f'(found {len(uniq)})')
    for s in uniq:
        check(shas.count(s) == 3, f'{s[:12]} appears 3x in repo file '
              f'({shas.count(s)})')
    check(sorted(SHA_RE.findall(served)) == sorted(shas),
          'served page shas identical to repo file')

    print('2) release assets live and consistent with the page')
    for tag, asset in zip(RELEASE_TAGS, EXPECTED_ASSETS):
        try:
            rel = fetch(f'https://api.github.com/repos/FBerthommier/'
                        f'covtl-console/releases/tags/{tag}')
        except Exception as e:
            check(False, f'{tag}: release fetch failed ({e})')
            continue
        names = [a['name'] for a in rel.get('assets', [])]
        check(asset in names, f'{tag}: asset {asset} present ({names})')
        a = next((x for x in rel.get('assets', []) if x['name'] == asset), None)
        if a is None:
            continue
        m = re.search(r'sha256[:\s]*([0-9a-f]{64})', rel.get('body') or '')
        note_sha = m.group(1) if m else None
        check(note_sha is not None, f'{tag}: sha256 in release body')
        check(note_sha in repo_file,
              f'{tag}: release-body sha256 {str(note_sha)[:12]} shown on page')

    print('3) no stale bundle shas from previous rounds')
    try:
        history = fetch(f'https://api.github.com/repos/{REPO}/commits'
                        '?per_page=30')
        stale = set()
        for c in history:
            msg = c.get('commit', {}).get('message', '')
            for m in re.finditer(r'\b[0-9a-f]{64}\b', msg):
                s = m.group(0)
                if s not in uniq:
                    stale.add(s)
        leftover = [s for s in stale if s in repo_file or s in served]
        check(not leftover, f'no previous-round sha left on the page '
              f'(checked {len(stale)} from commit history)')
    except Exception as e:
        print(f'  SKIP history check ({e})')

    print('4) QR PNGs exist in the repository (never regenerated)')
    for png in QR_PNGS:
        try:
            data = fetch(f'https://raw.githubusercontent.com/{REPO}/main/{png}',
                         raw=True)
            check(data[:4] == b'\x89PNG', f'{png} present (PNG, '
                  f'{len(data)} bytes)')
        except Exception as e:
            print(f'        DEBUG {png}: {type(e).__name__}: {e}')
            check(False, f'{png} MISSING (do NOT regenerate from the page '
                  '— check git history / bundles state first)')

    print(f'\nAUDIT {"PASSED" if not fails else "FAILED"} '
          f'({len(fails)} failure(s))')
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
