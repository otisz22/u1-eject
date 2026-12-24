#!/usr/bin/env python3
"""Start a command in its own session, detached from the shell that launched it, with its output in a file.
  python3 daemon.py OUTFILE command [args ...]"""
import os, sys

out = sys.argv[1]; cmd = sys.argv[2:]
if os.fork():
    os._exit(0)
os.setsid()
if os.fork():
    os._exit(0)
fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
nul = os.open(os.devnull, os.O_RDONLY)
os.dup2(nul, 0); os.dup2(fd, 1); os.dup2(fd, 2)
os.execvp(cmd[0], cmd)
