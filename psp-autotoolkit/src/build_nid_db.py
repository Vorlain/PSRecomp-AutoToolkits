import os, glob, csv, json, xml.etree.ElementTree as ET

repo = r'D:\PSPRecomp\PSPRecomp-AutoToolkit\data\psplibdoc_repo'
out_db = r'D:\PSPRecomp\PSPRecomp-AutoToolkit\data\nid_db.json'

nid_map = {}   # "0xXXXXXXXX" -> {"name": ..., "library": ...}
by_lib = {}

for c in glob.glob(os.path.join(repo, '**', '*.csv'), recursive=True):
    lib_guess = os.path.splitext(os.path.basename(c))[0]
    with open(c, encoding='utf-8', errors='ignore') as f:
        for row in csv.reader(f):
            if not row:
                continue
            nid = None
            name = None
            lib = lib_guess
            for i, col in enumerate(row):
                col = col.strip()
                if col.startswith('0x') and len(col) == 10:
                    nid = f'0x{int(col, 16):08X}'
                    if i + 1 < len(row) and row[i + 1].strip():
                        name = row[i + 1].strip()
                    if i >= 1 and row[0].strip() and not row[0].strip().startswith('0x'):
                        lib = row[0].strip()
                    break
            if nid and name and not name.startswith('0x'):
                nid_map[nid] = {'name': name, 'library': lib}
                by_lib.setdefault(lib, {})[nid] = name

for x in glob.glob(os.path.join(repo, '**', '*.xml'), recursive=True):
    try:
        root = ET.parse(x).getroot()
        for lib_el in root.findall('.//LIBRARY'):
            lib_name = (lib_el.findtext('NAME') or '').strip()
            for fn in lib_el.findall('.//FUNCTION'):
                nid_txt = (fn.findtext('NID') or '').strip()
                fn_name = (fn.findtext('NAME') or '').strip()
                if nid_txt.startswith('0x') and fn_name:
                    nid = f'0x{int(nid_txt, 16):08X}'
                    nid_map[nid] = {'name': fn_name, 'library': lib_name or 'unknown'}
                    if lib_name:
                        by_lib.setdefault(lib_name, {})[nid] = fn_name
    except Exception:
        pass

with open(out_db, 'w', encoding='utf-8') as f:
    json.dump({'total_nids': len(nid_map), 'nids': nid_map, 'libraries': by_lib}, f, indent=2)

print(f'Built nid_db.json with {len(nid_map)} named PSP functions across {len(by_lib)} libraries!')
for lib in ['ThreadManForUser', 'SysMemUserForUser', 'IoFileMgrForUser', 'sceGe_user', 'sceDisplay', 'sceCtrl', 'sceAudio', 'LoadExecForUser', 'ModuleMgrForUser']:
    print(f'  {lib:22s}: {len(by_lib.get(lib, {}))} named NIDs')
