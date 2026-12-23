#!/usr/bin/env python3
"""Slice one series plate in FOUR colours (sweeper v8 + parts) with the Snapmaker Orca command line and add the
eject block. Colours go by height: the tallest quarter of the parts and the sweeper get the plate's main
filament, the shorter quarters the other three, so the upper layers need fewer tool changes.

This is the script as used on the test machine. It expects a work folder E with: settings/ (machine, process
and filament profiles exported from Snapmaker Orca, and a datadir), series/ (this folder), v8/ (the sweeper STL
and u1_eject.py) and work/. Set E and ORCA for your machine.   python3 slice_plate.py B"""
import subprocess, json, os, shutil, re, sys
E = os.environ.get('U1_EJECT_WORK', '/path/to/work')
S, SER, OUT = E + '/settings', E + '/series', E + '/v8'
ORCA = '/Applications/Snapmaker Orca.app/Contents/MacOS/Snapmaker_Orca'
CX, CY = 135.5, 136.0
COL = '#080A0D;#E2DEDB;#6C5BB1;#EEDDD2'
FIL = [S + '/filament_SnapSpeed.json'] * 4
MAIN = {'A': 1, 'B': 2, 'C': 3, 'D': 4, 'E': 1, 'F': 2, 'G': 2, 'H': 1}
pid = sys.argv[1]
INFILL = sys.argv[2] if len(sys.argv) > 2 else '8%'
man = json.load(open(SER + '/plate_%s.json' % pid))
main = MAIN[pid]
others = [f for f in (1, 2, 3, 4) if f != main]
objs = sorted(man['objects'], key=lambda o: (-o['h'], o['x'][0]))
n = len(objs)
sizes = [n // 4 + (1 if i < n % 4 else 0) for i in range(4)]
fil, k = {}, 0
for gi, sz in enumerate(sizes):
    for o in objs[k:k + sz]:
        fil[o['file']] = main if gi == 0 else others[gi - 1]
    k += sz
tag = 'v8_' + pid
work = E + '/work/' + tag
shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
proc = json.load(open(S + '/process_U1.json'))
proc.update({'enable_prime_tower': '0', 'brim_type': 'no_brim', 'brim_width': '0', 'skirt_loops': '0',
             'sparse_infill_density': INFILL, 'top_shell_layers': '3', 'top_shell_thickness': '0.6', 'bottom_shell_layers': '3'})
pj = work + '/process.json'; json.dump(proc, open(pj, 'w'))
items = [(E + '/v8/U1_eject_sweeper_v8.stl', main)] + [(SER + '/stl/' + o['file'], fil[o['file']]) for o in man['objects']]
asm = {"plates": [{"plate_name": "plate1", "need_arrange": False, "objects": [
    {"path": p, "count": 1, "subtype": "normal_part", "filaments": [f], "assemble_index": [i + 1],
     "pos_x": [CX], "pos_y": [CY], "pos_z": [0.0]} for i, (p, f) in enumerate(items)]}]}
aj = work + '/asm.json'; json.dump(asm, open(aj, 'w'))
cmd = [ORCA, '--datadir', S + '/datadir', '--debug', '2', '--curr-bed-type', 'Textured PEI Plate', '--slice', '0',
       '--outputdir', work, '--export-3mf', 'U1_%s.3mf' % tag, '--load-settings', S + '/machine_U1.json;' + pj,
       '--load-filaments', ';'.join(FIL), '--filament-colour', COL, '--load-assemble-list', aj]
p = subprocess.run(cmd, capture_output=True, text=True, cwd=work, timeout=900, env=dict(os.environ, TMPDIR=E + '/work'))
log = p.stdout + p.stderr; open(work + '/log.txt', 'w').write(log)
gp = work + '/plate_1.gcode'
warn = [l[-200:] for l in log.splitlines() if re.search(r'got warnings|got error|too close|outside|collision|unprintable|empty layer|floating|conflict', l, re.I)]
if not os.path.exists(gp):
    print(pid, 'SLICING FAILED, exit', p.returncode); print('\n'.join(log.splitlines()[-15:])); sys.exit(1)
txt = open(gp, errors='ignore').read()
info = {k: (re.search(pat, txt) or [None, '?'])[1] for k, pat in (('time', r'estimated printing time \(normal mode\) = (.+)'), ('g', r'; filament used \[g\] = (.+)'), ('tot', r'total filament used \[g\] = ([\d.]+)'), ('layers', r'total layer number: (\d+)'))}
tl = re.findall(r'^T(\d)\s*$', txt, re.M)
dst = OUT + '/U1_v5_%s.gcode' % pid
if os.path.exists(dst): os.remove(dst)
q = subprocess.run([sys.executable, E + '/v5/u1_eject.py', 'post', gp, '-o', dst], capture_output=True, text=True)
ok = q.returncode == 0 and os.path.exists(dst)
post = [l for l in q.stdout.splitlines() if re.search(r'^sweeper|stage 2|front stops|load centre|start line|active tool|one push|release|eject block', l)]
rec = dict(id=pid, title=man['title'], main=main, time=info['time'], grams=info['g'], total_g=info['tot'], layers=info['layers'],
           tools=sorted(set(tl)), tool_lines=len(tl), objects=len(re.findall(r'^EXCLUDE_OBJECT_DEFINE', txt, re.M)),
           bed=sorted(set(re.findall(r'^M1[49]0 S(\d+)', txt, re.M))), slicer_flags=len(warn), eject=ok,
           colours={o['file']: fil[o['file']] for o in man['objects']})
json.dump(rec, open(OUT + '/result_%s.json' % pid, 'w'), indent=1)
print('%s %-20s main T%d | %s, %s g (%s), %s layers, tools T%s, %d T-lines, objects %d, bed %s | slicer flags: %d | eject: %s' % (
    pid, man['title'], main - 1, info['time'], info['tot'], info['g'], info['layers'], ','.join(rec['tools']), len(tl), rec['objects'], ','.join(rec['bed']), len(warn), 'OK' if ok else 'REFUSED'))
for l in warn[:4]: print('   !', l)
for l in (post if ok else (q.stdout + q.stderr).splitlines()[-8:]): print('   ', l)
