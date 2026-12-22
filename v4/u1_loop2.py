#!/usr/bin/env python3
"""
U1 Loop 2: print ejecting G-code files one after the other on a Snapmaker U1 (Moonraker), only while
every cycle ends cleanly - and keep going through network dropouts.

The print itself runs on the printer. This program only needs the network for a few seconds between two
plates: to read how the last cycle ended and to start the next file. If the printer cannot be reached,
it waits and tries again (up to --offline-hours), it never starts anything blindly.

A new print starts only if the last one reached "complete", its eject block reported "U1 Eject: done",
and the X/Y motor positions from before and after the push agree after re-homing to within --max-shift
(small slips of the current-limited motors pass, a blocked push does not). Anything else - pause, error,
cancel, timeout, missing data - stops the loop and leaves the printer alone. The printer's own clean-bed
check at the start of every print is the last gate.

  python3 u1_loop2.py --file A.gcode [--file B.gcode ...] --hours 24 --out DIR --printer http://PRINTER_IP:7125
To end it early without touching the running print, create an empty file named STOP in the --out folder.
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
    ap.add_argument('--cycles', type=int, default=999)
    ap.add_argument('--out', required=True)
    ap.add_argument('--printer', default=os.environ.get('U1_PRINTER', 'http://127.0.0.1:7125'))
    ap.add_argument('--max-hours', type=float, default=3.5, help='longest allowed time for one cycle')
    ap.add_argument('--max-shift', type=float, default=5.0, help='largest allowed X/Y shift after the push, mm')
    ap.add_argument('--hours', type=float, default=24.0, help='do not start a new cycle after this many hours (0 = no limit)')
    ap.add_argument('--offline-hours', type=float, default=6.0, help='give up after the printer was unreachable this long')
    ap.add_argument('--release', type=float, default=25.0, help='bed temperature the eject block waits for, C (for the log)')
    ap.add_argument('--first-cycle', type=int, default=1, help='number of the first cycle (when continuing a run)')
    a = ap.parse_args()
    U = a.printer
    os.makedirs(a.out, exist_ok=True)
    logf = open(os.path.join(a.out, 'loop.log'), 'a')

    def log(msg):
        line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
        print(line, flush=True); logf.write(line + '\n'); logf.flush()

    def get(path, timeout=12):
        return json.loads(urllib.request.urlopen(U + path, timeout=timeout).read())['result']

    def state():
        s = get('/printer/objects/query?print_stats=state,filename,print_duration&heater_bed=temperature')['status']
        return s['print_stats']['state'], s['print_stats'].get('filename'), s['heater_bed']['temperature'], s['print_stats'].get('print_duration') or 0.0

    class Offline(Exception):
        pass

    def patient(fn, what):
        """Call fn until it answers; the printer may be off the network for a while."""
        t0, n = time.time(), 0
        while True:
            try:
                r = fn()
                if n:
                    log('%s: printer reachable again after %.1f min' % (what, (time.time() - t0) / 60))
                return r
            except Exception as e:
                n += 1
                if n == 1 or n % 20 == 0:
                    log('%s: printer not reachable (%s), waiting' % (what, str(e)[:80]))
                if time.time() - t0 > a.offline_hours * 3600:
                    raise Offline(what)
                time.sleep(15 if n < 20 else 30)

    def start_print(name):
        """Start a file once. If the answer gets lost, look at the state before trying again."""
        t0, n = time.time(), 0
        while True:
            try:
                req = urllib.request.Request(U + '/printer/print/start?filename=%s' % urllib.request.quote(name), data=b'', method='POST')
                json.loads(urllib.request.urlopen(req, timeout=25).read())
                return
            except Exception as e:
                n += 1
                if n == 1 or n % 10 == 0:
                    log('start of %s not confirmed (%s)' % (name, str(e)[:80]))
                time.sleep(20)
                try:
                    st, fn, bed, dur = state()
                    if st == 'printing' and fn == name:
                        log('%s is printing - the start did arrive' % name); return
                    if st not in ('complete', 'standby', 'cancelled'):
                        raise Offline('printer is %s after an unconfirmed start' % st)
                except Offline:
                    raise
                except Exception:
                    pass
                if time.time() - t0 > a.offline_hours * 3600:
                    raise Offline('start')

    cam_mod = [None]
    def grab_cam(tag):
        try:
            files = get('/server/files/list?root=camera')
            mod = max((f['modified'] for f in files if f['path'] == 'monitor.jpg'), default=None)
            if mod and mod != cam_mod[0]:
                data = urllib.request.urlopen(U + '/server/files/camera/monitor.jpg', timeout=15).read()
                fn = os.path.join(a.out, '%s_%s.jpg' % (tag, time.strftime('%H%M%S', time.localtime(mod))))
                open(fn, 'wb').write(data); cam_mod[0] = mod
        except Exception:
            pass

    t_loop = time.time()
    log('loop 2 started: %d files, limit %.0f h, max shift %.1f mm, first cycle %d' % (len(a.file), a.hours, a.max_shift, a.first_cycle))
    try:
        for k in range(a.cycles):
            c = a.first_cycle + k
            name = a.file[k % len(a.file)]
            if os.path.exists(os.path.join(a.out, 'STOP')):
                log('STOP file found - no new print is started. %d cycles done by this loop.' % k); return 0
            if a.hours and time.time() - t_loop > a.hours * 3600:
                log('time limit of %.1f h reached - no new print is started. %d cycles done by this loop.' % (a.hours, k)); return 0
            st, fn, bed, dur = patient(state, 'before cycle %d' % c)
            if st not in ('complete', 'standby', 'cancelled'):
                log('STOP: printer is %s, not idle - cycle %d not started' % (st, c)); return 1
            t_start = time.time()
            start_print(name)
            log('cycle %d: started %s (bed %.1f C)' % (c, name, bed))
            seen, hot, cool, rel, nerr = False, None, None, None, 0
            while True:
                time.sleep(10)
                try:
                    st, fn, bed, dur = state()
                except Exception as e:
                    nerr += 1
                    if nerr % 30 == 1:
                        log('cycle %d: no answer from the printer (%d misses so far) - the print itself runs on the printer' % (c, nerr))
                    if time.time() - t_start > (a.max_hours + a.offline_hours) * 3600:
                        log('STOP: cycle %d: printer unreachable for too long' % c); return 1
                    continue
                if st == 'printing' and fn == name:
                    if not seen:
                        log('cycle %d: printing' % c)
                    seen = True
                    if bed >= 60:
                        hot, cool, rel = time.time(), None, None
                    elif hot and cool is None and bed <= 35:
                        cool = time.time() - hot
                    if hot and rel is None and bed <= a.release:
                        rel = time.time() - hot
                    if int(time.time()) % 60 < 10:
                        grab_cam('c%03d' % c)
                # the whole print may have passed while the printer was off the network
                if not seen and st == 'complete' and fn == name and dur > 120 and time.time() - t_start > 300:
                    seen = True
                if seen and st in ('complete', 'cancelled', 'error', 'standby'):
                    break
                if st == 'paused':
                    log('STOP: cycle %d paused by the printer (check the plate / camera). Loop ends.' % c); return 1
                if time.time() - t_start > a.max_hours * 3600:
                    log('STOP: cycle %d took longer than %.1f h' % (c, a.max_hours)); return 1
                if not seen and time.time() - t_start > 900:
                    log('STOP: cycle %d did not start printing within 15 min (state %s, file %s)' % (c, st, fn)); return 1
            dur_all = time.time() - t_start
            msgs = patient(lambda: [x for x in get('/server/gcode_store?count=400')['gcode_store'] if x['time'] >= t_start - 5], 'console of cycle %d' % c)
            done = any('U1 Eject: done' in m.get('message', '') for m in msgs)
            shift = lost_steps([m.get('message', '') for m in msgs])
            errs = [m['message'] for m in msgs if m.get('type') == 'response' and ('!!' in m['message'] or 'rror' in m['message']) and 'park extruder' not in m['message']]
            log('cycle %d: %s %s after %.1f min, eject done=%s, bed %.1f C, cooling 60-35 C: %s, 60-%.0f C: %s, shift after push: %s, missed reads %d' % (
                c, name, st, dur_all / 60, done, bed, '%.1f min' % (cool / 60) if cool else 'not seen', a.release,
                '%.1f min' % (rel / 60) if rel else 'not seen', 'X %.2f Y %.2f mm' % shift if shift else 'no data', nerr))
            for e in errs[:5]:
                log('  console: %s' % e[:200])
            json.dump(dict(cycle=c, file=name, state=st, minutes=round(dur_all / 60, 1), eject_done=done,
                           cooling_60_35_s=round(cool) if cool else None, cooling_60_release_s=round(rel) if rel else None,
                           release_c=a.release, shift_xy_mm=shift, missed_reads=nerr, errors=errs[:20],
                           ended=time.strftime('%Y-%m-%d %H:%M:%S')),
                      open(os.path.join(a.out, 'cycle_%03d.json' % c), 'w'), indent=1)
            if st != 'complete' or not done:
                log('STOP: cycle %d did not end cleanly - no new print is started.' % c); return 1
            if shift is None or max(abs(shift[0]), abs(shift[1])) > a.max_shift:
                log('STOP: the push was blocked or could not be checked - look at the plate.'); return 1
            grab_cam('after%03d' % c)
            time.sleep(20)
        log('all %d cycles finished' % a.cycles)
        return 0
    except Offline as e:
        log('STOP: gave up waiting for the printer (%s). Nothing was started.' % e)
        return 1

if __name__ == '__main__':
    sys.exit(main())
