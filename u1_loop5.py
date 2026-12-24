#!/usr/bin/env python3
"""
U1 Loop 5 (for files made by u1_eject.py v8 and add_photos.py): print ejecting G-code files one after the other on a Snapmaker U1 (Moonraker), only while
every cycle ends cleanly - and keep going through network dropouts.

The print itself runs on the printer. This program only needs the network for a few seconds between two
plates: to read how the last cycle ended and to start the next file. If the printer cannot be reached,
it waits and tries again (up to --offline-hours), it never starts anything blindly.

A new print starts only if the last one reached "complete", its eject block reported "U1 Eject: done",
and the camera picture taken at the photo pose matches the reference picture of the empty plate (--ref).
Without a picture (network) it stops, unless --no-photo lanes is given. The bed must be parked. Anything else - pause, error,
cancel, timeout, missing data - stops the loop and leaves the printer alone. The printer's own clean-bed
check at the start of every print is the last gate.

  python3 u1_loop3.py --file A.gcode [--file B.gcode ...] --ref empty_plate.jpg --hours 24 --out DIR --printer http://PRINTER_IP:7125
To end it early without touching the running print, create an empty file named STOP in the --out folder.
"""
import argparse, json, os, re, subprocess, sys, time, urllib.request

STEP_MM = 40.0 / (200 * 64)      # U1 X/Y: rotation distance / (full steps * microsteps)


def all_shifts(messages):
    """X/Y lost motion between every two consecutive GET_POSITION reports (mm)."""
    rep = []
    for m in messages:
        v = {}
        for name in ('mcu', 'stepper'):
            q = re.search(r'(?<![a-z])%s: stepper_x:(-?[\d.]+) stepper_y:(-?[\d.]+)' % name, m)
            if q:
                v[name] = (float(q.group(1)), float(q.group(2)))
        if len(v) == 2:
            rep.append([v['mcu'][i] * STEP_MM - v['stepper'][i] for i in (0, 1)])
    out = []
    for p, q in zip(rep, rep[1:]):
        a, b = q[0] - p[0], q[1] - p[1]
        out.append(((a + b) / 2.0, (a - b) / 2.0))
    return out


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
    ap.add_argument('--first', help='a file that is printed once, before the --file list starts')
    ap.add_argument('--out', required=True)
    ap.add_argument('--printer', default=os.environ.get('U1_PRINTER', 'http://127.0.0.1:7125'))
    ap.add_argument('--max-hours', type=float, default=3.5, help='longest allowed time for one cycle')
    ap.add_argument('--max-shift', type=float, default=5.0, help='largest allowed X/Y shift after the push, mm')
    ap.add_argument('--hours', type=float, default=24.0, help='do not start a new cycle after this many hours (0 = no limit)')
    ap.add_argument('--offline-hours', type=float, default=6.0, help='give up after the printer was unreachable this long')
    ap.add_argument('--release', type=float, default=25.0, help='bed temperature the eject block waits for, C (for the log)')
    ap.add_argument('--first-cycle', type=int, default=1, help='number of the first cycle (when continuing a run)')
    ap.add_argument('--ref', required=True, help='camera frame of the empty plate at the photo pose')
    ap.add_argument('--lane-shift', type=float, default=2.0, help='a lane counts as blocked above this lost motion, mm')
    ap.add_argument('--photo-frac', type=float, default=0.05, help='plate photo: largest changed share of the plate area that still counts as empty, percent')
    ap.add_argument('--photo-blocks', type=int, default=0, help='plate photo: most changed blocks that still count as empty')
    ap.add_argument('--no-photo', choices=('stop', 'lanes'), default='stop', help='no picture could be fetched: stop (default), or go on if no push or lane lost motion')
    ap.add_argument('--plates', required=True, help='folder with plate_X.json (part positions)')
    ap.add_argument('--gcode', required=True, help='folder with local copies of the G-code files')
    ap.add_argument('--max-recover', type=int, default=3, help='failed plates that may be cleared automatically in one run')
    ap.add_argument('--max-clear', type=int, default=4, help='clearing attempts in a row for one plate before the loop stops')
    ap.add_argument('--tangle', type=float, default=1.5, help='tangle score (percent) that must be seen twice in a row to stop a print')
    a = ap.parse_args()
    U = a.printer
    os.makedirs(a.out, exist_ok=True)
    logf = open(os.path.join(a.out, 'loop.log'), 'a')

    def log(msg):
        line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
        print(line, flush=True); logf.write(line + '\n'); logf.flush()

    def get(path, timeout=12):
        return json.loads(urllib.request.urlopen(U + path, timeout=timeout).read())['result']

    last = {}
    def state():
        s = get('/printer/objects/query?print_stats=state,filename,print_duration,info&heater_bed=temperature,target&toolhead=position,homed_axes')['status']
        last['pos'] = s['toolhead']['position']; last['target'] = s['heater_bed'].get('target'); last['homed'] = s['toolhead'].get('homed_axes'); last['layer'] = (s['print_stats'].get('info') or {}).get('current_layer') or 0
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

    import shutil
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import plate_check
    ref = os.path.join(a.out, 'plate_ref_current.jpg')
    shutil.copyfile(a.ref, ref)
    def cam_modified():
        try:
            return max((f['modified'] for f in get('/server/files/list?root=camera') if f['path'] == 'monitor.jpg'), default=None)
        except Exception:
            return None
    def grab_photo(c, old):
        """The printer renews its camera picture about once a minute. Only a picture that was renewed after the
        head was seen at the photo pose counts: old[0] is the time stamp of the picture that was there before."""
        m = cam_modified()
        if m is None: return None
        if old[0] is None:
            old[0] = m; return None
        if m == old[0] or m == old[1]: return None
        try:
            data = urllib.request.urlopen(U + '/server/files/camera/monitor.jpg', timeout=12).read()
            if len(data) < 20000 or data[-2:] != b'\xff\xd9' or cam_modified() != m: return None      # whole JPEG, not renewed meanwhile
            fn = os.path.join(a.out, 'plate_%03d_%s.jpg' % (c, time.strftime('%H%M%S')))
            open(fn, 'wb').write(data); old[1] = m; return fn
        except Exception:
            return None
    def try_frame(c, frames):
        """Saves the camera picture if it is a new one. frames: {time stamp of the picture on the printer: file}."""
        m = cam_modified()
        if m is None or m in frames: return
        try:
            data = urllib.request.urlopen(U + '/server/files/camera/monitor.jpg', timeout=12).read()
            if len(data) < 20000 or data[-2:] != b'\xff\xd9' or cam_modified() != m: return      # whole JPEG, not renewed meanwhile
            fn = os.path.join(a.out, 'frame_%03d_%s.jpg' % (c, time.strftime('%H%M%S', time.localtime(m))))
            open(fn, 'wb').write(data); frames[m] = fn
        except Exception:
            return
    import tangle, clear_job
    here = os.path.dirname(os.path.abspath(__file__))
    HOME = 'gcodes/pictures'
    def pics(after, before=None):
        """Pictures the printer saved on its own storage in a time span, oldest first."""
        fs = get('/server/files/directory?path=' + HOME, 15)['files']
        return sorted((f['modified'], f['filename'], f['size']) for f in fs if f['modified'] > after and (before is None or f['modified'] < before))
    def fetch(p):
        fn = os.path.join(a.out, 'pics', p[1])
        if os.path.exists(fn) and os.path.getsize(fn) == p[2]: return fn
        os.makedirs(os.path.dirname(fn), exist_ok=True)
        d = urllib.request.urlopen(U + '/server/files/' + HOME + '/' + p[1], timeout=12).read()
        if len(d) != p[2] or d[-2:] != b'\xff\xd9': raise IOError('picture not whole')
        open(fn, 'wb').write(d); return fn
    def plate_of(name):
        q = re.search(r'_([A-Z])\.gcode$', name)
        return json.load(open(os.path.join(a.plates, 'plate_%s.json' % q.group(1)))) if q else None
    height = lambda layer: 0.25 + 0.2 * max(0, layer - 1)
    recovered = [0]
    def recover(c, name, h_now, n=1, swept=False):
        """Cancel a failed print, clear the plate, prove on a picture that it is empty. True: the next plate may start."""
        if n == 1:
            recovered[0] += 1
            if recovered[0] > a.max_recover:
                log('STOP: %d plates were cleared already, more needs a person' % a.max_recover); return False
        t0 = time.time()
        while True:
            st, fn, bed, dur = patient(state, 'recovery of cycle %d' % c)
            if st in ('complete', 'cancelled', 'standby', 'error'): break
            if time.time() - t0 > 900: log('STOP: the failed print could not be cancelled'); return False
            try: urllib.request.urlopen(urllib.request.Request(U + '/printer/print/cancel', data=b'', method='POST'), timeout=40).read()
            except Exception as e: log('cancel not confirmed (%s)' % str(e)[:50])
            time.sleep(10)
        pl_ = plate_of(name)
        if swept: pl_['objects'] = []              # the parts are gone, only a remainder is left
        text = clear_job.make(pl_, h_now, open(os.path.join(a.gcode, name), encoding='utf-8').read().split('\n'), n)
        if text is None: log('STOP: plate of %s has no free spot for homing Z, clearing needs a person' % name); return False
        job = 'U1_clear_%s_%d.gcode' % (time.strftime('%m%d_%H%M'), n); path = os.path.join(a.out, job)
        open(path, 'w').write(text)
        if subprocess.call([sys.executable, os.path.join(here, 'upload.py'), U, path], stdout=logf, stderr=logf) != 0: log('STOP: clearing job not uploaded'); return False
        t_job = time.time(); start_print(job); log('cycle %d: clearing the plate, attempt %d of %d, with %s' % (c, n, a.max_clear, job))
        run = False
        while True:
            time.sleep(12)
            st, fn, bed, dur = patient(state, 'clearing')
            if fn == job and st == 'printing': run = True
            if fn == job and st == 'complete' and (run or time.time() - t_job > 120): break
            if fn == job and st in ('paused', 'cancelled', 'error'): log('STOP: the clearing job ended as %s' % st); return False
            if time.time() - t_job > 3600: log('STOP: the clearing job took too long'); return False
        ms = patient(lambda: [x for x in get('/server/gcode_store?count=200', 30)['gcode_store'] if x['time'] >= t_job - 5 and 'U1 clear: photo' in x.get('message', '')], 'console')
        if not ms: log('STOP: the clearing job did not report its photo'); return False
        ps = patient(lambda: pics(ms[-1]['time'] + 0.5), 'pictures')
        if not ps: log('STOP: no picture after clearing'); return False
        ok, frac, blocks = plate_check.empty(ref, patient(lambda: fetch(ps[-1]), 'picture'), a.photo_frac / 100.0, a.photo_blocks)
        log('cycle %d: after clearing %s: %.2f %% changed, %d blocks -> %s' % (c, ps[-1][1], frac * 100, blocks, 'EMPTY' if ok else 'NOT EMPTY'))
        if ok: return True
        if n >= a.max_clear: log('STOP: the plate is not empty after %d clearing attempts in a row' % n); return False
        return recover(c, name, h_now, n + 1, swept)
    t_loop = time.time()
    log('loop 5 (v8 + tangle watch) started: %d files, limit %.0f h, max shift %.1f mm, first cycle %d' % (len(a.file), a.hours, a.max_shift, a.first_cycle))
    try:
        for k in range(a.cycles):
            c = a.first_cycle + k
            name = a.first if (a.first and k == 0) else a.file[(k - (1 if a.first else 0)) % len(a.file)]
            if os.path.exists(os.path.join(a.out, 'STOP')):
                log('STOP file found - no new print is started. %d cycles done by this loop.' % k); return 0
            if a.hours and time.time() - t_loop > a.hours * 3600:
                log('time limit of %.1f h reached - no new print is started. %d cycles done by this loop.' % (a.hours, k)); return 0
            st, fn, bed, dur = patient(state, 'before cycle %d' % c)
            if st not in ('complete', 'standby', 'cancelled'):
                log('STOP: printer is %s, not idle - cycle %d not started' % (st, c)); return 1
            # the printer's own clean-bed check needs the state a finished print leaves: bed 200 mm below the nozzle, motors off
            t_park = time.time()
            while last.get('homed') or (last.get('pos') or [0, 0, 0])[2] < 195.0:
                if time.time() - t_park > 300:
                    log('STOP: the bed is not parked (Z %.1f, homed axes "%s") - cycle %d not started' % ((last.get('pos') or [0, 0, 0])[2], last.get('homed'), c)); return 1
                time.sleep(10)
                st, fn, bed, dur = patient(state, 'before cycle %d' % c)
            if st not in ('complete', 'standby', 'cancelled'):
                log('STOP: printer is %s, not idle - cycle %d not started' % (st, c)); return 1
            t_start = time.time()
            start_print(name)
            log('cycle %d: started %s (bed %.1f C)' % (c, name, bed))
            seen, hot, cool, rel, nerr = False, None, None, None, 0
            photo, t_pose, was_hot, old = None, None, False, [None, None]
            ejecting, frames = False, {}
            pl, t_pic, hits, failed, t_look = plate_of(name), t_start, 0, None, 0
            while True:
                time.sleep(10)
                try:
                    st, fn, bed, dur = state()
                except Exception as e:
                    nerr += 1
                    if ejecting: try_frame(c, frames)
                    if nerr % 30 == 1:
                        log('cycle %d: no answer from the printer (%d misses so far) - the print itself runs on the printer' % (c, nerr))
                    if time.time() - t_start > (a.max_hours + a.offline_hours) * 3600:
                        log('STOP: cycle %d: printer unreachable for too long' % c); return 1
                    continue
                if st == 'printing' and fn == name:
                    if not seen:
                        log('cycle %d: printing' % c)
                    seen = True
                    p = last.get('pos') or [0, 0, 0]
                    if bed >= 60: was_hot = True
                    if was_hot and last.get('target') == 0 and abs(p[0] - 200.0) < 1.0 and abs(p[1] - 267.0) < 1.0 and abs(p[2] - 19.0) < 0.6:
                        if t_pose is None:
                            t_pose = time.time(); log('cycle %d: photo pose reached' % c)
                    if was_hot and last.get('target') == 0:
                        ejecting = True
                    if ejecting: try_frame(c, frames)
                    if bed >= 60:
                        hot, cool, rel = time.time(), None, None
                    elif hot and cool is None and bed <= 35:
                        cool = time.time() - hot
                    if hot and rel is None and bed <= a.release:
                        rel = time.time() - hot
                    if last.get('target') and last['layer'] >= 2 and pl and time.time() - t_look > 25:
                        t_look = time.time()
                        try:
                            new = pics(t_pic)
                            for p_ in new[-3:]:
                                v = tangle.score(fetch(p_), pl, height(last['layer'])); t_pic = p_[0]
                                if v is None: continue
                                hits = hits + 1 if v[0] >= a.tangle else 0
                                if v[0] >= a.tangle: log('cycle %d: layer %d, picture %s: tangle score %.2f' % (c, last['layer'], p_[1], v[0]))
                                if hits >= 2: failed = 'tangled filament on the plate (score %.2f)' % v[0]
                        except Exception:
                            pass
                    if failed: break
                # the whole print may have passed while the printer was off the network
                if not seen and st == 'complete' and fn == name and dur > 120 and time.time() - t_start > 300:
                    seen = True
                if seen and st in ('complete', 'cancelled', 'error', 'standby'):
                    break
                if st == 'paused' and seen and last['layer'] >= 1:
                    failed = 'paused by the printer'; break
                if st == 'paused':
                    log('STOP: cycle %d paused by the printer before the first layer (check the plate / camera). Loop ends.' % c); return 1
                if time.time() - t_start > a.max_hours * 3600:
                    log('STOP: cycle %d took longer than %.1f h' % (c, a.max_hours)); return 1
                if not seen and time.time() - t_start > 900:
                    log('STOP: cycle %d did not start printing within 15 min (state %s, file %s)' % (c, st, fn)); return 1
            if failed:
                h_now = height(last['layer'])
                log('cycle %d: FAILED at layer %d: %s' % (c, last['layer'], failed))
                json.dump(dict(cycle=c, file=name, failed=failed, layer=last['layer'], at=time.strftime('%Y-%m-%d %H:%M:%S')), open(os.path.join(a.out, 'fail_%03d.json' % c), 'w'), indent=1)
                if not recover(c, name, h_now): return 1
                log('cycle %d: plate cleared, going on with the next plate' % c); continue
            for _ in range(9):                      # the last picture of the photo pose stays until the camera renews it
                try_frame(c, frames); time.sleep(7)
            dur_all = time.time() - t_start
            msgs = patient(lambda: [x for x in get('/server/gcode_store?count=500', 30)['gcode_store'] if x['time'] >= t_start - 5], 'console of cycle %d' % c)
            done = any('U1 Eject: done' in m.get('message', '') for m in msgs)
            tm = [max([x['time'] for x in msgs if k in x.get('message', '')] or [0]) for k in ('U1 Eject: photo', 'U1 Eject: done')]
            good = sorted(m for m in frames if tm[0] and tm[1] and tm[0] + 2 <= m <= tm[1] - 1)
            log('cycle %d: %d camera pictures saved during the eject, %d of them from the photo pose (%.0f s long)' % (c, len(frames), len(good), max(0, tm[1] - tm[0])))
            if good:
                photo = frames[good[-1]]
                log('cycle %d: plate photo %s, written %.0f s after the photo pose was reached' % (c, os.path.basename(photo), good[-1] - tm[0]))
            if not photo and tm[0] and tm[1]:          # the printer's own storage has the photo even when the network was down
                try:
                    ps = patient(lambda: pics(tm[0] + 3, tm[1] + 5), 'pictures of cycle %d' % c)
                    if ps: photo = patient(lambda: fetch(ps[-1]), 'plate photo'); log('cycle %d: plate photo from the printer: %s' % (c, ps[-1][1]))
                except Offline: raise
                except Exception as e: log('cycle %d: no stored photo (%s)' % (c, str(e)[:50]))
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
            sh = all_shifts([m.get('message', '') for m in msgs])
            worst = max([max(abs(v[0]), abs(v[1])) for v in sh[1:]] or [0.0])
            log('cycle %d: lost motion, sweeper push X %.2f Y %.2f mm; %d lanes, largest %.2f mm' % (
                c, sh[0][0] if sh else 0.0, sh[0][1] if sh else 0.0, max(0, len(sh) - 1), worst))
            blocked = [i for i, v in enumerate(sh[1:], 1) if max(abs(v[0]), abs(v[1])) > a.lane_shift]
            if blocked:
                log('cycle %d: blocked lanes (numbers in the order of the file): %s' % (c, blocked))
            if photo:
                try:
                    ok, frac, blocks = plate_check.empty(ref, photo, a.photo_frac / 100.0, a.photo_blocks)
                except Exception as e:
                    log('cycle %d: the plate photo could not be read (%s)' % (c, str(e)[:60])); photo = None
            if photo:
                log('cycle %d: plate photo %s: %.2f %% of the plate area changed, %d blocks -> %s' % (c, os.path.basename(photo), frac * 100, blocks, 'EMPTY' if ok else 'NOT EMPTY'))
                if not ok:
                    log('cycle %d: something is left on the plate, clearing it' % c)
                    if not recover(c, name, 0.25, 1, True): return 1
                    continue
                shutil.copyfile(photo, ref)
            else:
                log('cycle %d: no plate photo (network) - relying on the lanes and on the printer\'s own bed check' % c)
                if a.no_photo == 'stop':
                    log('STOP: no plate photo - a plate that was not seen empty is not printed on.'); return 1
                if blocked or not sh or max(abs(sh[0][0]), abs(sh[0][1])) > a.max_shift:
                    log('STOP: no photo and a blocked push or lane (or no position reports) - no new print is started.'); return 1
            json.dump(dict(cycle=c, file=name, lost_motion_mm=[[round(v[0], 2), round(v[1], 2)] for v in sh], blocked_lanes=blocked,
                           photo=os.path.basename(photo) if photo else None, photo_changed_percent=round(frac * 100, 3) if photo else None,
                           photo_blocks=blocks if photo else None), open(os.path.join(a.out, 'eject_%03d.json' % c), 'w'), indent=1)
            grab_cam('after%03d' % c)
            time.sleep(20)
        log('all %d cycles finished' % a.cycles)
        return 0
    except Offline as e:
        log('STOP: gave up waiting for the printer (%s). Nothing was started.' % e)
        return 1

if __name__ == '__main__':
    sys.exit(main())
