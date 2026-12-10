"""2.5D sahne animasyonu: derinlik haritasıyla parallax kamera + atmosfer efektleri.

Tek görselden, piksel altı hassasiyetle (titremesiz) hareketli klip üretir:
- Derinlik: Depth Anything V2 (yakın nesneler kamerayla daha çok hareket eder)
- Kamera: yakinlas / uzaklas / sola_kay / saga_kay / yukari_yakinlas (yumuşak hızlanma-yavaşlama)
- Efektler: sis, duman, kivilcim, yagmur, isik_titreme, ates_isigi; her sahnede hafif vinyet
- Kodlama: AMD ekran kartı (h264_amf), yoksa libx264

Kullanım (deneme): python pipeline/animasyon.py <gorsel.jpg> <cikis.mp4> --sure 8 --hareket saga_kay --efekt sis kivilcim
"""
import argparse
import subprocess
from pathlib import Path

import cv2
import numpy as np

FPS = 30
# 27 Kas, kullanıcı A/B/C karşılaştırmasında "b ve c kötü": 2.5D derinlik ve canlandırma kapalı; resim bükülmez,
# yalnız yavaş kamera + ışık/duman efektleri (Ekim sonundaki ilk düzen).
SABIT_KAMERA = True
KENAR = 1.12          # görseli çıktıdan %12 büyük tut: çerçeveler ve kamera payı
PARALLAX = 0.018      # yatay parallax genliği (çıktı genişliğinin oranı)
DOLLY = 0.05          # yakınlaşmada yakın/uzak ölçek farkı

_derinlik_modeli = None


def derinlik(gorsel, onbellek):
    """Görselin derinlik haritası (0=uzak, 1=yakın), önbellekli."""
    global _derinlik_modeli
    if onbellek.exists():
        return cv2.imread(str(onbellek), cv2.IMREAD_GRAYSCALE).astype(np.float32) / 255.0
    if _derinlik_modeli is None:
        from transformers import pipeline
        _derinlik_modeli = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device="cpu")
    from PIL import Image
    d = np.array(_derinlik_modeli(Image.open(gorsel).convert("RGB"))["predicted_depth"].squeeze(), dtype=np.float32)
    d = (d - d.min()) / max(1e-6, d.max() - d.min())
    onbellek.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(onbellek), (d * 255).astype(np.uint8))
    return d


def yumusak(t):
    return t * t * (3 - 2 * t)  # smoothstep: başta ve sonda yavaş


def kamera(hareket, t, w, h):
    """t (0..1) için: yakınlaşma, kaydırma (px), yatay parallax (px), dolly."""
    s = yumusak(t)
    pw = PARALLAX * w
    if hareket == "yakinlas":
        return 1.0 + 0.10 * s, (0.0, 0.0), 0.0, DOLLY * s
    if hareket == "uzaklas":
        return 1.10 - 0.10 * s, (0.0, 0.0), 0.0, DOLLY * (1 - s)
    if hareket == "yukari_yakinlas":
        return 1.0 + 0.12 * s, (0.0, -0.04 * h * s), 0.0, DOLLY * s
    if hareket == "sola_kay":
        return 1.04, (0.035 * w * (1 - 2 * s), 0.0), pw * (1 - 2 * s), 0.0
    if hareket == "saga_kay":
        return 1.04, (-0.035 * w * (1 - 2 * s), 0.0), -pw * (1 - 2 * s), 0.0
    return 1.03, (0.0, 0.0), 0.0, 0.0


class Efektler:
    def __init__(self, adlar, w, h, sure, tohum):
        self.adlar, self.w, self.h = set(adlar), w, h
        r = np.random.default_rng(tohum)
        self.r = r
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        mesafe = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
        self.vinyet = np.clip(1.0 - 0.28 * np.maximum(0, mesafe - 0.55) ** 1.5, 0, 1)[..., None]
        if self.adlar & {"sis", "duman"}:
            # Düşük frekanslı gürültü dokusu: kayarak sürüklenen sis/duman
            kucuk = r.random((h // 40 + 2, (w * 2) // 40 + 2)).astype(np.float32)
            self.sis = cv2.GaussianBlur(cv2.resize(kucuk, (w * 2, h), interpolation=cv2.INTER_CUBIC), (0, 0), 25)
            self.sis = (self.sis - self.sis.min()) / (self.sis.max() - self.sis.min())
        if "kivilcim" in self.adlar:
            n = 140
            self.k_x = r.uniform(0, w, n)
            self.k_y = r.uniform(0, h, n)
            self.k_v = r.uniform(25, 90, n)       # yukarı hız px/sn
            self.k_s = r.uniform(1.5, 4.0, n)     # boyut
            self.k_f = r.uniform(0, 6.28, n)      # titreme fazı
        if "yagmur" in self.adlar:
            n = 450
            self.y_x = r.uniform(-0.2 * w, w, n)
            self.y_y = r.uniform(0, h, n)
            self.y_v = r.uniform(900, 1400, n)
            self.y_l = r.uniform(18, 40, n)

    def uygula(self, kare, saniye):
        f = kare.astype(np.float32)
        w, h = self.w, self.h
        if "isik_titreme" in self.adlar or "ates_isigi" in self.adlar:
            titreme = 1.0 + 0.05 * np.sin(saniye * 7.3) * np.sin(saniye * 3.1 + 1.0) + 0.02 * np.sin(saniye * 17)
            sicak = np.array([0.97, 1.0, 1.04], np.float32) if "ates_isigi" in self.adlar else 1.0  # BGR
            f *= titreme * sicak
        if "sis" in self.adlar or "duman" in self.adlar:
            kayma = int(saniye * 22) % w
            doku = self.sis[:, kayma:kayma + w][..., None]
            if "sis" in self.adlar:
                f = f * (1 - 0.22 * doku) + np.float32(225) * 0.22 * doku
            if "duman" in self.adlar:
                f = f * (1 - 0.30 * doku) + np.float32(70) * 0.30 * doku
        if "kivilcim" in self.adlar:
            katman = np.zeros((h, w, 3), np.float32)
            y = (self.k_y - self.k_v * saniye) % h
            x = self.k_x + 12 * np.sin(saniye * 1.7 + self.k_f)
            parlak = 0.6 + 0.4 * np.sin(saniye * 9 + self.k_f)
            for xi, yi, si, pi in zip(x, y, self.k_s, parlak):
                cv2.circle(katman, (int(xi), int(yi)), int(si), (60 * pi, 150 * pi, 255 * pi), -1, cv2.LINE_AA)
            f += cv2.GaussianBlur(katman, (0, 0), 3) * 1.6 + katman * 0.6
        if "yagmur" in self.adlar:
            katman = np.zeros((h, w), np.float32)
            y = (self.y_y + self.y_v * saniye) % h
            x = self.y_x + 0.25 * self.y_v * saniye % w
            for xi, yi, li in zip(x % w, y, self.y_l):
                cv2.line(katman, (int(xi), int(yi)), (int(xi + li * 0.25), int(yi + li)), 1.0, 1, cv2.LINE_AA)
            f = f * 0.88 + katman[..., None] * 110
        f *= self.vinyet
        return np.clip(f, 0, 255).astype(np.uint8)


def kodlayici():
    try:
        subprocess.run(["ffmpeg", "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "nullsrc=s=64x64:d=0.1",
                        "-c:v", "h264_amf", "-f", "null", "-"], check=True, capture_output=True)
        return ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20"]
    except subprocess.CalledProcessError:
        return ["-c:v", "libx264", "-preset", "medium", "-crf", "19"]


def render(gorsel, cikis, saniye, hareket="yakinlas", efektler=(), w=1920, h=1080, derinlik_yolu=None, tohum=0,
           derinlik_gucu=0.6, zarf=None):
    """derinlik_gucu: 0 = düz kamera (yüz bozulmaz), 1 = tam 2.5D. Karakter yakın planlarında düşük tutulur."""
    if SABIT_KAMERA:
        derinlik_gucu = 0.0
    kaynak = cv2.imread(str(gorsel))
    # Çıktıyı KENAR payıyla kaplayacak boyuta getir
    olcek = max(w * KENAR / kaynak.shape[1], h * KENAR / kaynak.shape[0])
    sw, sh = int(kaynak.shape[1] * olcek), int(kaynak.shape[0] * olcek)
    kaynak = cv2.resize(kaynak, (sw, sh), interpolation=cv2.INTER_AREA)
    d = derinlik(gorsel, derinlik_yolu or Path(gorsel).with_suffix(".derinlik.png"))
    # Güçlü yumuşatma: yüz/sarık gibi keskin derinlik geçişleri görüntüyü eğip bükmesin
    d = cv2.GaussianBlur(cv2.resize(d, (sw, sh), interpolation=cv2.INTER_LINEAR), (0, 0), 0.012 * sw)

    oy, ox = np.mgrid[0:h, 0:w].astype(np.float32)
    ox -= w / 2
    oy -= h / 2
    efekt = Efektler(efektler, w, h, saniye, tohum)
    n = max(1, int(round(saniye * FPS)))
    # 30 Eki: bölümde canlandırma açıksa her kare kaynağı canlandir.py'den gelir (göz, baş, el, sancak, alev...)
    import canlandir
    plan = None if SABIT_KAMERA else canlandir.plan_bul(gorsel)
    canli = None
    if plan is not None:
        z = None if zarf is None else np.interp(np.arange(n), np.linspace(0, n - 1, len(zarf)), zarf) if len(zarf) else None
        canli = canlandir.Canlandirici(kaynak, plan, olcek, n, tohum, z)
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                           "-r", str(FPS), "-i", "-", *kodlayici(), "-pix_fmt", "yuv420p", str(cikis)],
                          stdin=subprocess.PIPE)
    for i in range(n):
        t = i / max(1, n - 1)
        z, (px, py), par, dolly = kamera(hareket, t, w, h)
        # Temel eşleme (parallax'sız), bu noktalardaki derinliği oku
        bx = sw / 2 + px + ox / z
        by = sh / 2 + py + oy / z
        dd = cv2.remap(d, bx, by, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT) - 0.5
        # Yakın nesneler: yatayda daha çok kayar, dolly'de daha çok büyür
        par, dolly = par * derinlik_gucu, dolly * derinlik_gucu
        mx = bx + par * dd - ox / z * dolly * dd
        my = by - oy / z * dolly * dd
        kare = cv2.remap(kaynak if canli is None else canli.kare(i), mx, my, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        ff.stdin.write(efekt.uygula(kare, i / FPS).tobytes())
    ff.stdin.close()
    ff.wait()
    if ff.returncode:
        raise RuntimeError(f"ffmpeg hata: {cikis}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("gorsel")
    ap.add_argument("cikis")
    ap.add_argument("--sure", type=float, default=8)
    ap.add_argument("--hareket", default="yakinlas")
    ap.add_argument("--efekt", nargs="*", default=[])
    a = ap.parse_args()
    render(a.gorsel, a.cikis, a.sure, a.hareket, a.efekt)
