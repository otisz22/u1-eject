#!/usr/bin/env python3
"""
U1 Loop: run the same ejecting G-code again and again on a Snapmaker U1 (Moonraker), only while
every cycle ends cleanly.

A new cycle starts only if the previous print reached "complete" AND its eject block reported
"U1 Eject: done" in the printer console. Anything else (paused, error, cancelled, missing eject
message, timeout) stops the loop and leaves the printer alone. The printer's own start-of-print
checks (build plate presence and the camera's clean-bed check) are the last gate before every
new print. If the printer refreshes its camera snapshot (camera/monitor.jpg), the new frame is saved;
it does not do that on every print.

  python3 u1_loop.py --file NAME.gcode --cycles 3 --out DIR --printer http://PRINTER_IP:7125
"""
import argparse, json, os, sys, time, urllib.request

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', required=True, help='G-code file name on the printer')
    ap.add_argument('--cycles', type=int, default=3)
    ap.add_argument('--out', required=True)
    ap.add_argument('--printer', default=os.environ.get('U1_PRINTER', 'http://127.0.0.1:7125'))
    ap.add_argument('--max-hours', type=float, default=3.0, help='longest allowed time for one cycle')
    ap.add_argument('--first-running', action='store_true', help='cycle 1 was already started by hand')
    a = ap.parse_args()
    U = a.printer
    os.makedirs(a.out, exist_ok=True)
    logf = open(os.path.join(a.out, 'loop.log'), 'a')

    def log(msg):
        line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
        print(line, flush=True); logf.write(line + '\n'); logf.flush()

    def get(path, timeout=10):
        return json.loads(urllib.request.urlopen(U + path, timeout=timeout).read())['result']

    def post(path):
        req = urllib.request.Request(U + path, data=b'', method='POST')
        return json.loads(urllib.request.urlopen(req, timeout=20).read())['result']

    def state():
        s = get('/printer/objects/query?print_stats=state,filename,print_duration&heater_bed=temperature')['status']
        return s['print_stats']['state'], s['print_stats'].get('filename'), s['heater_bed']['temperature']

    def console_since(t0):
        try:
            return [x for x in get('/server/gcode_store?count=300')['gcode_store'] if x['time'] >= t0]
        except Exception as e:
            log('console read error %r' % e); return []

    cam_mod = [None]
    def grab_cam(tag):
        try:
            files = get('/server/files/list?root=camera')
            mod = max((f['modified'] for f in files if f['path'] == 'monitor.jpg'), default=None)
            if mod and mod != cam_mod[0]:
                data = urllib.request.urlopen(U + '/server/files/camera/monitor.jpg', timeout=15).read()
                fn = os.path.join(a.out, '%s_%s.jpg' % (tag, time.strftime('%H%M%S', time.localtime(mod))))
                open(fn, 'wb').write(data); cam_mod[0] = mod
                log('camera frame saved: %s' % os.path.basename(fn))
        except Exception as e:
            log('camera error %r' % e)

    grab_cam('before')
    for c in range(1, a.cycles + 1):
        st, fn, bed = state()
        if not (c == 1 and a.first_running):
            if st not in ('complete', 'standby', 'cancelled'):
                log('STOP: printer is %s, not idle - cycle %d not started' % (st, c)); return 1
            t_start = time.time()
            post('/printer/print/start?filename=%s' % urllib.request.quote(a.file))
            log('cycle %d: started %s (bed %.1f C)' % (c, a.file, bed))
        else:
            t_start = time.time() - 60
            log('cycle 1: already running, watching')
        seen = False
        while True:
            time.sleep(10)
            try:
                st, fn, bed = state()
            except Exception as e:
                log('read error %r' % e); continue
            if st == 'printing':
                if not seen:
                    log('cycle %d: printing' % c)
                seen = True
                grab_cam('c%02d' % c)
            if seen and st in ('complete', 'cancelled', 'error', 'standby'):
                break
            if st == 'paused':
                log('STOP: cycle %d paused by the printer (check the plate / camera). Loop ends.' % c)
                return 1
            if time.time() - t_start > a.max_hours * 3600:
                log('STOP: cycle %d took longer than %.1f h' % (c, a.max_hours)); return 1
            if not seen and time.time() - t_start > 600:
                log('STOP: cycle %d did not start printing within 10 min (state %s)' % (c, st)); return 1
        dur = time.time() - t_start
        msgs = console_since(t_start)
        done = any('U1 Eject: done' in m.get('message', '') for m in msgs)
        errs = [m['message'] for m in msgs if m.get('type') == 'response' and ('!!' in m['message'] or 'rror' in m['message'])]
        log('cycle %d: %s after %.1f min, eject done=%s, bed %.1f C' % (c, st, dur / 60, done, bed))
        for e in errs[:5]:
            log('  console: %s' % e[:200])
        json.dump(dict(cycle=c, state=st, minutes=round(dur / 60, 1), eject_done=done, errors=errs[:20]),
                  open(os.path.join(a.out, 'cycle_%02d.json' % c), 'w'), indent=1)
        if st != 'complete' or not done:
            log('STOP: cycle %d did not end cleanly - no new print is started.' % c); return 1
        grab_cam('after%02d' % c)
        time.sleep(20)
    log('all %d cycles finished' % a.cycles)
    return 0

if __name__ == '__main__':
    sys.exit(main())
