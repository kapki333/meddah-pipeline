"""Kodla sentezlenen ses efektleri kütüphanesi (telifsiz, indirme yok).

Kullanım: python pipeline/sfx.py            -> kanal/sfx/*.wav dosyalarını üretir
Montaj, montaj.json içindeki "sfx" alanıyla bunları sahnelere yerleştirir.
"""
from pathlib import Path

import numpy as np
from scipy import signal

ORAN = 48000
KLASOR = Path(__file__).resolve().parent.parent / "kanal" / "sfx"
r = np.random.default_rng(1453)


def t(sn):
    return np.arange(int(sn * ORAN)) / ORAN


def gurultu(sn):
    return r.standard_normal(int(sn * ORAN))


def bant(x, dus, yuk, derece=4):
    sos = signal.butter(derece, [dus, yuk], btype="band", fs=ORAN, output="sos")
    return signal.sosfilt(sos, x)


def alcak(x, kesim, derece=4):
    return signal.sosfilt(signal.butter(derece, kesim, btype="low", fs=ORAN, output="sos"), x)


def yuksek(x, kesim, derece=4):
    return signal.sosfilt(signal.butter(derece, kesim, btype="high", fs=ORAN, output="sos"), x)


def zarf(n, atak, sonum):
    """Hızlı yükselen, üstel sönen zarf (saniye cinsinden)."""
    x = np.arange(n) / ORAN
    return np.minimum(1, x / max(atak, 1e-4)) * np.exp(-np.maximum(0, x - atak) / sonum)


def normalle(x, tepe=0.9):
    return x / (np.abs(x).max() + 1e-9) * tepe


def yankila(x, gecikme=0.09, geri=0.35, adet=6):
    """Basit oda/sur yankısı."""
    y = np.concatenate([x, np.zeros(int(gecikme * adet * ORAN))])
    for k in range(1, adet + 1):
        d = int(gecikme * k * ORAN * (1 + 0.13 * k))
        if d < len(y):
            y[d:d + len(x)] += x[:len(y) - d] * geri ** k
    return y


def dongu_yumusat(x, sn=0.5):
    """Döngü sesinin başı ile sonu arasında dikiş olmasın."""
    n = int(sn * ORAN)
    x = x.copy()
    x[:n] = x[:n] * np.linspace(0, 1, n) + x[-n:] * np.linspace(1, 0, n)
    return x[:-n]


# ---------------------------------------------------------------- tek seferlik sesler
def top():
    n = int(4.0 * ORAN)
    patlama = alcak(gurultu(4.0), 900) * zarf(n, 0.004, 0.35)
    gumbur = np.sin(2 * np.pi * (45 * t(4.0) - 12 * t(4.0) ** 2)) * zarf(n, 0.01, 0.9)
    catirti = yuksek(gurultu(4.0), 2500) * zarf(n, 0.001, 0.05) * 0.5
    return normalle(yankila(patlama * 1.2 + gumbur * 0.9 + catirti, 0.18, 0.4, 5))


def davul():
    n = int(1.6 * ORAN)
    x = t(1.6)
    govde = np.sin(2 * np.pi * (70 * x - 25 * x ** 2)) * zarf(n, 0.003, 0.32)
    deri = bant(gurultu(1.6), 120, 900) * zarf(n, 0.001, 0.06) * 0.6
    return normalle(govde + deri)


def degnek():
    n = int(0.6 * ORAN)
    tok = sum(np.sin(2 * np.pi * f * t(0.6)) * a for f, a in [(420, 1), (1130, 0.5), (2400, 0.25)])
    vurus = bant(gurultu(0.6), 600, 4000) * zarf(n, 0.0005, 0.012)
    return normalle(yankila(tok * zarf(n, 0.001, 0.045) + vurus, 0.06, 0.25, 3))


def kilic():
    n = int(1.8 * ORAN)
    kismi = [(1870, 1), (2913, 0.7), (4210, 0.5), (5630, 0.35), (7150, 0.2)]
    cin = sum(np.sin(2 * np.pi * f * t(1.8) + r.uniform(0, 6)) * a * zarf(n, 0.001, 0.5 / (i + 1))
              for i, (f, a) in enumerate(kismi))
    return normalle(cin + yuksek(gurultu(1.8), 3000) * zarf(n, 0.0005, 0.02))


def zincir():
    x = np.zeros(int(2.0 * ORAN))
    for k in range(26):
        bas = int(r.uniform(0, 1.7) * ORAN)
        n = int(0.12 * ORAN)
        f = r.uniform(2500, 5200)
        x[bas:bas + n] += np.sin(2 * np.pi * f * t(0.12)) * zarf(n, 0.0005, 0.02) * r.uniform(0.3, 1)
    return normalle(x)


def kapi():
    n = int(2.2 * ORAN)
    x = t(2.2)
    f = 140 + 60 * np.sin(2 * np.pi * 0.7 * x) + 25 * np.sin(2 * np.pi * 7 * x)
    testere = signal.sawtooth(2 * np.pi * np.cumsum(f) / ORAN)
    gic = bant(testere, 300, 2500) * (np.sin(np.pi * x / 2.2) ** 0.5)
    return normalle(gic * (0.7 + 0.3 * np.sin(2 * np.pi * 11 * x)))


def can():
    n = int(6.0 * ORAN)
    kismi = [(0.5, 0.6), (1.0, 1.0), (1.19, 0.8), (1.5, 0.5), (2.0, 0.45), (2.52, 0.3), (3.0, 0.2)]
    temel = 220
    x = sum(np.sin(2 * np.pi * temel * k * t(6.0)) * a * zarf(n, 0.002, 2.8 / k) for k, a in kismi)
    return normalle(yankila(x, 0.25, 0.3, 4))


def sayfa():
    n = int(0.9 * ORAN)
    x = bant(gurultu(0.9), 1500, 9000) * (np.sin(np.pi * np.arange(n) / n) ** 2)
    return normalle(x * (0.6 + 0.4 * np.abs(np.sin(2 * np.pi * 9 * t(0.9)))), 0.6)


def kazma():
    n = int(0.5 * ORAN)
    tas = bant(gurultu(0.5), 300, 3000) * zarf(n, 0.0005, 0.04)
    metal = np.sin(2 * np.pi * 1650 * t(0.5)) * zarf(n, 0.0005, 0.08) * 0.4
    return normalle(tas + metal)


# ---------------------------------------------------------------- döngüler (sahne boyunca)
def yagmur():
    sn = 12.5
    x = bant(gurultu(sn), 800, 9000, 2) * 0.35
    for _ in range(int(sn * 140)):  # tek tek damlalar
        bas, n = int(r.uniform(0, sn - 0.05) * ORAN), int(0.02 * ORAN)
        x[bas:bas + n] += bant(gurultu(0.02), 2000, 8000) * zarf(n, 0.0005, 0.004) * r.uniform(0.2, 1)
    return dongu_yumusat(normalle(x, 0.7))


def dalga():
    sn = 12.5
    x = t(sn)
    kabarma = 0.55 + 0.45 * np.sin(2 * np.pi * x / 6.2) ** 2
    return dongu_yumusat(normalle(alcak(gurultu(sn), 700, 2) * kabarma + bant(gurultu(sn), 1500, 6000) * kabarma ** 3 * 0.2, 0.6))


def ates():
    sn = 12.5
    x = alcak(gurultu(sn), 500, 2) * 0.4
    for _ in range(int(sn * 35)):
        bas, n = int(r.uniform(0, sn - 0.05) * ORAN), int(0.015 * ORAN)
        x[bas:bas + n] += bant(gurultu(0.015), 1500, 7000) * zarf(n, 0.0002, 0.003) * r.uniform(0.3, 1.5)
    return dongu_yumusat(normalle(x, 0.6))


def ruzgar():
    sn = 12.5
    x = t(sn)
    siddet = 0.4 + 0.6 * (np.sin(2 * np.pi * x / 5.3) * 0.5 + 0.5) ** 2
    return dongu_yumusat(normalle(bant(gurultu(sn), 200, 1200, 2) * siddet, 0.6))


def kalabalik():
    """Uzak kalabalık uğultusu: farklı formantlara süzülmüş, rastgele genlik oynayan ses katmanları."""
    sn = 12.5
    x = np.zeros(int(sn * ORAN))
    for _ in range(40):
        f = r.uniform(250, 900)
        oynama = alcak(np.abs(gurultu(sn)), 4, 2)
        x += bant(gurultu(sn), f, f * 1.6, 2) * oynama
    return dongu_yumusat(normalle(alcak(x, 2500), 0.55))


def mehter():
    """8 saniyelik mehter ritmi döngüsü: kös + davul + zil."""
    sn, bpm = 8.0, 90
    x = np.zeros(int(sn * ORAN) + ORAN)
    vurus = 60 / bpm
    d = davul()
    zil = yuksek(gurultu(0.4), 5000) * zarf(int(0.4 * ORAN), 0.001, 0.12) * 0.25
    desen = [1, 0, 0.6, 0, 1, 0.5, 0.6, 0]  # 8'lik ölçü
    for k in range(int(sn / vurus * 2)):
        g = desen[k % len(desen)]
        if g:
            bas = int(k * vurus / 2 * ORAN)
            x[bas:bas + len(d)] += d[: len(x) - bas] * g
        if k % 4 == 2:
            bas = int(k * vurus / 2 * ORAN)
            x[bas:bas + len(zil)] += zil[: len(x) - bas]
    return normalle(x[: int(sn * ORAN)], 0.8)


SESLER = {
    "top": top, "davul": davul, "degnek": degnek, "kilic": kilic, "zincir": zincir, "kapi": kapi, "can": can,
    "sayfa": sayfa, "kazma": kazma, "yagmur": yagmur, "dalga": dalga, "ates": ates, "ruzgar": ruzgar,
    "kalabalik": kalabalik, "mehter": mehter,
}


def uret():
    import wave
    KLASOR.mkdir(parents=True, exist_ok=True)
    for ad, f in SESLER.items():
        x = (np.clip(f(), -1, 1) * 32767).astype(np.int16)
        with wave.open(str(KLASOR / f"{ad}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(ORAN)
            w.writeframes(x.tobytes())
        print(f"  {ad}.wav ({len(x) / ORAN:.1f} sn)")


if __name__ == "__main__":
    uret()
