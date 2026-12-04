"""Print what the sandbox's check answers on this Mac, for the probe only."""
import collections, ctypes, os
lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
print("NO_REPORT", hex(ctypes.c_int.in_dll(lib, "SANDBOX_CHECK_NO_REPORT").value))
lib.sandbox_check.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
lib.sandbox_check.restype = ctypes.c_int
room = lib.proc_listallpids(None, 0) + 64
pids = (ctypes.c_int * room)()
n = lib.proc_listallpids(pids, ctypes.sizeof(pids))
print("pids", n)
home = os.path.realpath(os.path.expanduser("~")).encode()
sandboxed = collections.Counter(); reads = collections.Counter()
for pid in pids[:n]:
    a = lib.sandbox_check(pid, None, 0); sandboxed[(a, ctypes.get_errno() if a < 0 else 0)] += 1
    b = lib.sandbox_check(pid, b"file-read-data", 1 | 0x40000000, ctypes.c_char_p(home + b"/x"))
    try:
        os.kill(pid, 0); ours = True
    except OSError:
        ours = False
    reads[(b, ctypes.get_errno() if b < 0 else 0, ours)] += 1
print("in a sandbox (answer, errno):", dict(sandboxed))
print("may read home/x (answer, errno, ours):", dict(reads))
print("own pid folder:", lib.sandbox_check(os.getpid(), b"file-read-data", 1 | 0x40000000, ctypes.c_char_p(home)))
print("filter 99 on own pid:", lib.sandbox_check(os.getpid(), b"file-read-data", 99 | 0x40000000, ctypes.c_char_p(home)), ctypes.get_errno())
print("own pid, a missing path:", lib.sandbox_check(os.getpid(), b"file-read-data", 1 | 0x40000000, ctypes.c_char_p(home + b"/no-such-file")))
