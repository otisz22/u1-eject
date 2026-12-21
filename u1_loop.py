#!/usr/bin/env python3
"""
U1 Loop: print ejecting G-code files one after the other on a Snapmaker U1 (Moonraker), only while
every cycle ends cleanly.

A new print starts only if the last one reached "complete", its eject block reported
"U1 Eject: done", and the X/Y motor positions from before and after the push agree after re-homing
(the push was not blocked). Anything else - pause, error, cancel, timeout, missing or odd data -
stops the loop and leaves the printer alone. The printer's own clean-bed check at the start of every
print is the last gate. Each cycle's bed cooling time and result are saved.

  python3 u1_loop.py --file A.gcode [--file B.gcode ...] --cycles 3 --out DIR --printer http://PRINTER_IP:7125
With several files, the loop takes them in turn.
"""
import argparse, json, os, re, sys, time, urllib.request

STEP_MM = 40.0 / (200 * 64)      # U1 X/Y: rotation distance / (full steps * microsteps)


def lost_steps(messages):
    """X and Y shift in mm between the last two GET_POSITION reports, or None if they are missing."""
    rep = []
    for m in messages:
        v = {}
        for name in ('mcu', 'stepper'):
            q = re.search(r'(?<![a-z])%s: stepper_x:(-?[\d.]+) stepper_y:(-?[\d.]+)' % name, m)
            if q:
                v[name] = (float(q.group(1)), float(q.group(2)))
        if len(v) == 2:
            rep.append([v['mcu'][i] * STEP_MM - v['stepper'][i] for i in (0, 1)])
    if len(rep) < 2:
        return None
    a, b = [rep[-1][i] - rep[-2][i] for i in (0, 1)]
    return (a + b) / 2.0, (a - b) / 2.0          # CoreXY: a = x + y, b = x - y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', required=True, action='append', help='G-code file name on the printer (repeatable)')
    ap.add_argument('--cycles', type=int, default=3)
    ap.add_argument('--out', required=True)
    ap.add_argument('--printer', default=os.environ.get('U1_PRINTER', 'http://127.0.0.1:7125'))
    ap.add_argument('--max-hours', type=float, default=3.0, help='longest allowed time for one cycle')
    ap.add_argument('--max-shift', type=float, default=1.0, help='largest allowed X/Y shift after the push, mm')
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
        name = a.file[(c - 1) % len(a.file)]
        st, fn, bed = state()
        if not (c == 1 and a.first_running):
            if st not in ('complete', 'standby', 'cancelled'):
                log('STOP: printer is %s, not idle - cycle %d not started' % (st, c)); return 1
            t_start = time.time()
            post('/printer/print/start?filename=%s' % urllib.request.quote(name))
            log('cycle %d: started %s (bed %.1f C)' % (c, name, bed))
        else:
            t_start = time.time() - 60
            log('cycle 1: already running, watching')
        seen, hot, cool = False, None, None
        while True:
            time.sleep(10)
            try:
                st, fn, bed = state()
            except Exception as e:
                log('read error %r' % e); continue
            if st == 'printing' and seen:
                if bed >= 60:
                    hot, cool = time.time(), None
                elif hot and cool is None and bed <= 35:
                    cool = time.time() - hot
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
        shift = lost_steps([m.get('message', '') for m in msgs])
        errs = [m['message'] for m in msgs if m.get('type') == 'response' and ('!!' in m['message'] or 'rror' in m['message'])]
        log('cycle %d: %s after %.1f min, eject done=%s, bed %.1f C, cooling 60-35 C: %s, shift after push: %s' % (
            c, st, dur / 60, done, bed, '%.1f min' % (cool / 60) if cool else 'not seen',
            'X %.2f Y %.2f mm' % shift if shift else 'no data'))
        for e in errs[:5]:
            log('  console: %s' % e[:200])
        json.dump(dict(cycle=c, file=name, state=st, minutes=round(dur / 60, 1), eject_done=done,
                       cooling_60_35_s=round(cool) if cool else None, shift_xy_mm=shift, errors=errs[:20]),
                  open(os.path.join(a.out, 'cycle_%02d.json' % c), 'w'), indent=1)
        if done and (shift is None or max(abs(shift[0]), abs(shift[1])) > a.max_shift):
            log('STOP: the push was blocked or could not be checked - look at the plate.'); return 1
        if st != 'complete' or not done:
            log('STOP: cycle %d did not end cleanly - no new print is started.' % c); return 1
        grab_cam('after%02d' % c)
        time.sleep(20)
    log('all %d cycles finished' % a.cycles)
    return 0

if __name__ == '__main__':
    sys.exit(main())
