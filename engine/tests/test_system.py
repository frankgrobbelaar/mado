"""What the engine asks of Windows: programs it starts never outlive it, and COM stays open
for it."""

import ctypes
import subprocess
import sys

import pytest

# A stand-in engine: ends its programs with it, starts one that would run a minute, and says
# whether that's so and which program it started.
ENGINE = """
import subprocess, sys, time
from mado.system import end_programs_with_engine
print(end_programs_with_engine(), flush=True)
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(child.pid, flush=True)
time.sleep(60)
"""
_SYNCHRONIZE = 0x0010_0000


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows job object")
def test_programs_the_engine_starts_end_with_it():
    engine = subprocess.Popen([sys.executable, "-c", ENGINE], stdout=subprocess.PIPE, text=True)
    assert engine.stdout is not None
    assert engine.stdout.readline().strip() == "True"
    child = int(engine.stdout.readline())

    engine.kill()  # as the app ends an engine that won't stop, or a crash
    engine.wait()

    assert _ends(child, within=10)


# A stand-in engine: holds COM's shared apartment open (or not), then asks from a thread of its
# own, one that never opened COM, which apartment it's in.
APARTMENT = """
import ctypes, sys, threading
from mado.system import keep_com_open
if sys.argv[1] == "kept":
    print(keep_com_open(), flush=True)
def ask():
    kind, qualifier = ctypes.c_int(), ctypes.c_int()
    said = ctypes.windll.ole32.CoGetApartmentType(ctypes.byref(kind), ctypes.byref(qualifier))
    print(said & 0xFFFFFFFF, kind.value, qualifier.value, flush=True)
asking = threading.Thread(target=ask)
asking.start()
asking.join()
"""
_IN_THE_SHARED_APARTMENT = "0 1 1"  # S_OK, APTTYPE_MTA, APTTYPEQUALIFIER_IMPLICIT_MTA
_NOT_IN_COM = 0x800401F0  # CO_E_NOTINITIALIZED


@pytest.mark.skipif(sys.platform != "win32", reason="COM")
def test_com_stays_open_for_the_engine_so_no_thread_closing_it_pulls_it_from_another():
    """Search asks the Windows Runtime for OCR's languages from a thread that never opened COM,
    while the wallpaper's thread opens COM and closes it again. Were that close the process's
    last, COM would go from under search's call: an access violation that ended the engine."""
    alone = subprocess.run(
        [sys.executable, "-c", APARTMENT, "alone"], capture_output=True, text=True
    )
    kept = subprocess.run([sys.executable, "-c", APARTMENT, "kept"], capture_output=True, text=True)

    assert int(alone.stdout.split()[0]) == _NOT_IN_COM
    assert kept.stdout.splitlines() == ["True", _IN_THE_SHARED_APARTMENT]


def _ends(pid: int, *, within: float) -> bool:
    """Whether the program `pid` ends within that many seconds (or has ended)."""
    if sys.platform != "win32":
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.OpenProcess(_SYNCHRONIZE, 0, pid)
    if not handle:
        return True  # gone already
    try:
        return kernel.WaitForSingleObject(handle, int(within * 1000)) == 0  # it ended
    finally:
        kernel.CloseHandle(handle)
