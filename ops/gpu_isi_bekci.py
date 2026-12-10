"""Ekran kartı sıcaklık bekçisi (AMD, sürücünün ADL kütüphanesi; amd-smi bu makinede çalışmıyor).

Her 30 sn kenar / sıcak nokta / bellek sıcaklığını, fan ve gücü kayitlar/gpu_isi.log'a yazar.
Sıcak nokta ya da bellek SINIR'ı geçerse ComfyUI'ı (yalnız main.py --disable-pinned işlemini, PID ile) kapatır;
Wan kuyruğu ComfyUI'ı yeniden açmadan önce kart soğumuş olur.
Kullanım: python pipeline/gpu_isi_bekci.py   (WMI ile gizli, BelowNormal)
"""
import ctypes as C
import datetime as dt
import pathlib
import subprocess
import time

SINIR = {"sıcak nokta": 100, "bellek": 100}  # °C; RX 9070 XT kendi kısıtlaması ~110
KAYIT = pathlib.Path(__file__).resolve().parent.parent / "kayitlar" / "gpu_isi.log"

adl = C.WinDLL("atiadlxx.dll")
_ALLOC = C.WINFUNCTYPE(C.c_void_p, C.c_int)
_tamp = []


def _al(n):
    b = C.create_string_buffer(n)
    _tamp.append(b)
    return C.cast(b, C.c_void_p).value


_m = _ALLOC(_al)


class _S(C.Structure):
    _fields_ = [("supported", C.c_int), ("value", C.c_int)]


class _O(C.Structure):
    _fields_ = [("size", C.c_int), ("sensors", _S * 256)]


ctx = C.c_void_p()
if adl.ADL2_Main_Control_Create(_m, 1, C.byref(ctx)) != 0:
    raise SystemExit("ADL açılamadı")
ALAN = {"kenar": 8, "bellek": 9, "sıcak nokta": 27, "fan %": 15, "güç W": 23, "yük %": 19}


def oku():
    for i in range(16):
        o = _O()
        o.size = C.sizeof(_O)
        if adl.ADL2_New_QueryPMLogData_Get(ctx, i, C.byref(o)) == 0:
            return {ad: o.sensors[k].value for ad, k in ALAN.items() if o.sensors[k].supported}
    return {}


def yaz(s):
    with KAYIT.open("a", encoding="utf-8") as f:
        f.write(f"[{dt.datetime.now():%d.%m %H:%M:%S}] {s}\n")


def comfy_kapat():
    cikti = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'main\\.py --disable-pinned' } | "
         "ForEach-Object { $_.ProcessId }"], capture_output=True, text=True).stdout.split()
    for pid in cikti:
        subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
    return cikti


yaz("bekçi başladı")
tepe = {}
while True:
    d = oku()
    for k, v in d.items():
        tepe[k] = max(tepe.get(k, v), v)
    asan = [k for k, s in SINIR.items() if d.get(k, 0) >= s]
    if asan:
        pidler = comfy_kapat()
        yaz(f"SICAK {d} -> ComfyUI kapatıldı (PID {', '.join(pidler) or '-'})")
        time.sleep(300)
        continue
    yaz(f"{d}  tepe: sıcak nokta {tepe.get('sıcak nokta')}, bellek {tepe.get('bellek')}")
    time.sleep(30)
