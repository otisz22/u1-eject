#!/usr/bin/env python3
"""Start a G-code file that is already on the printer EXACTLY ONCE and watch it until it ends.
The start request is never repeated: if its answer is lost, the state shows whether the file is running.
  python3 run_once.py http://PRINTER_IP:7125 FILE.gcode [frame.jpg]"""
import json, sys, time, urllib.request

U, NAME = sys.argv[1], sys.argv[2]
FRAME = sys.argv[3] if len(sys.argv) > 3 else None

def log(*a):
    print(time.strftime('%Y-%m-%d %H:%M:%S'), *a, flush=True)

def status():
    r = urllib.request.urlopen(U + '/printer/objects/query?print_stats=state,filename&toolhead=position,homed_axes&idle_timeout=state', timeout=8)
    return json.loads(r.read())['result']['status']

def patient(fn, limit=600):
    t0 = time.time()
    while True:
        try:
            return fn()
        except Exception:
            if time.time() - t0 > limit:
                raise
            time.sleep(4)

st = patient(status)
if st['print_stats']['state'] not in ('complete', 'standby', 'cancelled', 'error') or st['idle_timeout']['state'] == 'Printing':
    log('printer is not idle, nothing started:', st['print_stats']); sys.exit(1)
size = patient(lambda: json.loads(urllib.request.urlopen(U + '/server/files/metadata?filename=' + urllib.request.quote(NAME), timeout=10).read())['result']['size'], 120)
log('file on the printer: %s, %d bytes' % (NAME, size))
try:
    req = urllib.request.Request(U + '/printer/print/start?filename=' + urllib.request.quote(NAME), data=b'', method='POST')
    log('start ->', urllib.request.urlopen(req, timeout=60).read()[:60])
except Exception as e:
    log('start request ended without an answer (not repeated):', repr(e)[:80])
t1, seen = time.time(), False
while time.time() - t1 < 1800:
    time.sleep(8)
    try:
        st = status()
    except Exception:
        continue
    ps = st['print_stats']
    if ps['filename'] == NAME and ps['state'] == 'printing' and not seen:
        seen = True; log('running on the printer')
    if ps['filename'] == NAME and ps['state'] in ('complete', 'error', 'cancelled', 'paused') and (seen or time.time() - t1 > 60):
        log('ended with state', ps['state']); break
    if ps['filename'] != NAME and time.time() - t1 > 120:
        log('the file never started:', ps); sys.exit(1)
time.sleep(8)
if FRAME:
    try:
        d = patient(lambda: urllib.request.urlopen(U + '/server/files/camera/monitor.jpg', timeout=25).read(), 180)
        open(FRAME, 'wb').write(d); log('camera frame', FRAME, len(d))
    except Exception as e:
        log('no frame', repr(e)[:60])
st = patient(status)
log('final:', st['print_stats'], 'homed axes "%s"' % st['toolhead']['homed_axes'], 'position', [round(v, 1) for v in st['toolhead']['position'][:3]])
