"""
refresh_xlsx.py - refresh the raw leaflet text that validate_corpus.py reads,
for the leaflets refresh_apply.py updated. Always starts from the backup taken
before the first attempt, and strips the control characters openpyxl refuses
(the first attempt died half-way through writing on one of those).

    python refresh_xlsx.py --refresh-dir cmi_refresh_2026-12-11 --xlsx medsafe_CMI_combined.xlsx --backup medsafe_CMI_combined.backup-2026-12-12.xlsx
"""
import argparse, json
from pathlib import Path
import pandas as pd
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
import parse_cmi

ap = argparse.ArgumentParser()
ap.add_argument('--refresh-dir', required=True)
ap.add_argument('--xlsx', required=True)
ap.add_argument('--backup', required=True)
a = ap.parse_args()
rdir = Path(a.refresh_dir)
res = json.load(open(rdir / 'apply-result.json', encoding='utf-8'))
files = [t['file'] for t in res['text_changed']]
new = {f: ILLEGAL_CHARACTERS_RE.sub('', parse_cmi.extract_text(rdir / 'pdfs' / f)) for f in files}
df = pd.read_excel(a.backup)
assert len(df) == 1404, len(df)
hit = df.Filename.isin(new)
df.loc[hit, 'Content'] = df.loc[hit, 'Filename'].map(new)
df['Content'] = df['Content'].map(lambda s: ILLEGAL_CHARACTERS_RE.sub('', s) if isinstance(s, str) else s)
tmp = a.xlsx + '.tmp.xlsx'
df.to_excel(tmp, index=False)
back = pd.read_excel(tmp)
assert len(back) == len(df) and back.Content.notna().sum() == df.Content.notna().sum()
Path(tmp).replace(a.xlsx)
print(f'refreshed {int(hit.sum())} leaflet texts; {len(df)} rows written and read back OK')
