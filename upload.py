#!/usr/bin/env python3
"""Upload G-code files to the printer (Moonraker) and prove that each one arrived whole: the file is read back and
its MD5 is compared with the local one. Uploading is safe to repeat. Nothing is started.
  python3 upload.py http://PRINTER_IP:7125 file1.gcode [file2.gcode ...]"""
import hashlib, os, sys, time, urllib.request

U = sys.argv[1]

def md5_remote(name):
    return hashlib.md5(urllib.request.urlopen(U + '/server/files/gcodes/' + urllib.request.quote(name), timeout=90).read()).hexdigest()

def upload(name, data):
    b = '----u1upload'
    head = ('--%s\r\nContent-Disposition: form-data; name="root"\r\n\r\ngcodes\r\n--%s\r\nContent-Disposition: form-data; '
            'name="file"; filename="%s"\r\nContent-Type: application/octet-stream\r\n\r\n' % (b, b, name)).encode()
    body = head + data + ('\r\n--%s--\r\n' % b).encode()
    r = urllib.request.Request(U + '/server/files/upload', data=body, headers={'Content-Type': 'multipart/form-data; boundary=' + b}, method='POST')
    urllib.request.urlopen(r, timeout=180).read()

bad = 0
for path in sys.argv[2:]:
    name = os.path.basename(path); data = open(path, 'rb').read(); want = hashlib.md5(data).hexdigest()
    ok, t0, n = False, time.time(), 0
    while not ok and time.time() - t0 < 1200:
        try:
            if md5_remote(name) == want:
                ok = True; break
        except Exception:
            pass
        try:
            n += 1; upload(name, data)
        except Exception as e:
            print('  %s: upload try %d failed (%s)' % (name, n, str(e)[:60]), flush=True); time.sleep(5)
    print('%s %s: %d bytes, md5 %s, %d upload(s), %.0f s' % ('OK ' if ok else 'BAD', name, len(data), want, n, time.time() - t0), flush=True)
    bad += 0 if ok else 1
sys.exit(1 if bad else 0)
