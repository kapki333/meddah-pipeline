"""Süreci (ve sonradan açacağı alt süreçleri) düşük önceliğe alır: ağır render bilgisayarı kasmasın.

30 Eki 2026: ctypes ile tipsiz çağrı (GetCurrentProcess() varsayılan int dönüşü) 64 bit Windows'ta sözde tanıtıcıyı bozdu,
SetPriorityClass sessizce başarısız oldu; montaj işçileri ve ffmpeg Normal öncelikte kaldı, kullanıcı "bilgisayar kasıyor" dedi.
"""
import sys

BELOW_NORMAL = 0x4000


def dusuk():
    """True: öncelik düştü (ya da Windows değil)."""
    if sys.platform != "win32":
        return True
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.SetPriorityClass.restype = ctypes.c_int
    k.GetPriorityClass.argtypes = [ctypes.c_void_p]
    k.GetPriorityClass.restype = ctypes.c_uint32
    h = k.GetCurrentProcess()
    k.SetPriorityClass(h, BELOW_NORMAL)
    return k.GetPriorityClass(h) == BELOW_NORMAL
