"""Kodla çizilen hareketli 2D grafikler (haritalar, şemalar) -> mp4.

Kanalın parşömen/minyatür paletini kullanır. Her grafik, t (saniye) alıp kare döndüren bir fonksiyondur.

Kullanım: python pipeline/grafik.py halic_haritasi cikis.mp4
"""
import math
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1920, 1080, 30
# Palet (RGB)
PARSOMEN = (236, 222, 186)
KARA = (214, 196, 150)
SU = (52, 92, 110)
SU_ACIK = (70, 115, 132)
KONTUR = (26, 20, 16)
ALTIN = (201, 162, 39)
BORDO = (122, 31, 43)
LACIVERT = (31, 47, 77)
FONT = r"C:\Windows\Fonts\georgiab.ttf"
FONT_I = r"C:\Windows\Fonts\georgiai.ttf"


def yumusak(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def aralik(t, bas, son):
    """t'nin [bas, son] içindeki ilerlemesi (0..1, yumuşatılmış)."""
    return yumusak((t - bas) / (son - bas))


def kismi_cizgi(noktalar, oran):
    """Çoklu çizginin baştan 'oran' kadarlık kısmı + uçtaki nokta ve yön."""
    p = np.array(noktalar, np.float32)
    parcalar = np.linalg.norm(np.diff(p, axis=0), axis=1)
    hedef = parcalar.sum() * oran
    sonuc, toplam = [tuple(p[0])], 0.0
    for i, l in enumerate(parcalar):
        if toplam + l >= hedef:
            k = (hedef - toplam) / max(l, 1e-6)
            uc = p[i] + (p[i + 1] - p[i]) * k
            sonuc.append(tuple(uc))
            yon = math.atan2(*(p[i + 1] - p[i])[::-1])
            return sonuc, tuple(uc), yon
        sonuc.append(tuple(p[i + 1]))
        toplam += l
    return sonuc, tuple(p[-1]), math.atan2(*(p[-1] - p[-2])[::-1])


def kesikli(ciz, noktalar, renk, genislik=6, dolu=22, bos=14, kaydir=0.0):
    """Kesikli çizgi; 'kaydir' ile çizgiler akıyormuş gibi kayar."""
    p = np.array(noktalar, np.float32)
    desen, konum = dolu + bos, -kaydir % (dolu + bos)
    for a, b in zip(p[:-1], p[1:]):
        l = float(np.linalg.norm(b - a))
        s = 0.0
        while s < l:
            faz = (konum + s) % desen
            if faz < dolu:
                e = min(l, s + dolu - faz)
                ciz.line([tuple(a + (b - a) * s / l), tuple(a + (b - a) * e / l)], fill=renk, width=genislik)
                s = e
            else:
                s += desen - faz
        konum += l


def yazi(ciz, xy, metin, boyut, renk=KONTUR, gorunurluk=1.0, italik=False, zemin=None):
    if gorunurluk <= 0:
        return
    font = ImageFont.truetype(FONT_I if italik else FONT, boyut)
    renk = tuple(int(c * gorunurluk + z * (1 - gorunurluk)) for c, z in zip(renk, zemin or KARA))
    ciz.text(xy, metin, font=font, fill=renk, anchor="mm")


def gemi(ciz, xy, aci, olcek=1.0, renk=BORDO):
    """Yan görünüş küçük kadırga ikonu, 'aci' yönünde."""
    govde = [(-30, 0), (30, 0), (22, 10), (-22, 10)]
    yelken = [(0, -2), (0, -34), (18, -6)]
    ca, sa = math.cos(aci), math.sin(aci)
    yon = 1 if ca >= 0 else -1  # gemi ters dönmesin, yalnızca yatay yönünü değiştirsin

    def d(px, py):
        px *= yon
        return (xy[0] + px * olcek, xy[1] + py * olcek)
    ciz.polygon([d(*p) for p in govde], fill=renk, outline=KONTUR)
    ciz.polygon([d(*p) for p in yelken], fill=PARSOMEN, outline=KONTUR)


def kadirga(ciz, xy, aci, olcek):
    """Resimli harita için detaylı kadırga: kavisli gövde, kürekler, direk ve üçgen (latin) yelken.
    RGBA katmanda kullanılır; renkler açıkça opak verilir."""
    yon = 1 if math.cos(aci) >= 0 else -1

    def d(px, py):
        return (xy[0] + px * yon * olcek, xy[1] + py * olcek)
    govde = [(-34, -2), (30, -2), (40, -10), (34, 4), (22, 12), (-24, 12), (-36, 4)]
    for k in range(-20, 24, 8):  # kürekler
        ciz.line([d(k, 8), d(k - 6, 20)], fill=KONTUR + (255,), width=max(1, int(2 * olcek)))
    ciz.polygon([d(*p) for p in govde], fill=BORDO + (255,), outline=KONTUR + (255,), width=max(1, int(2 * olcek)))
    ciz.line([d(0, -2), d(0, -46)], fill=KONTUR + (255,), width=max(1, int(3 * olcek)))   # direk
    ciz.polygon([d(-2, -48), d(26, -10), d(-18, -10)], fill=PARSOMEN + (255,), outline=KONTUR + (255,),
                width=max(1, int(2 * olcek)))                                              # yelken
    ciz.polygon([d(0, -46), d(0, -56), d(14, -51)], fill=BORDO + (255,))                 # flama


def cadir(ciz, x, y, olcek):
    if olcek <= 0:
        return
    s = 16 * olcek
    ciz.polygon([(x - s, y + s * 0.7), (x + s, y + s * 0.7), (x, y - s)], fill=BORDO, outline=KONTUR)


def parsomen_doku():
    r = np.random.default_rng(3)
    gurultu = cv2.GaussianBlur(r.random((H // 6, W // 6)).astype(np.float32), (0, 0), 2)
    gurultu = cv2.resize(gurultu, (W, H))[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    vinyet = 1 - 0.35 * np.clip(np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - H / 2) / H) ** 2) * 1.6 - 0.35, 0, 1)
    return (0.92 + 0.08 * gurultu) * vinyet[..., None]


# ---------------------------------------------------------------- Haliç haritası (S13-S15)
AVRUPA = [(0, 0), (1560, 0), (1560, 330), (1520, 470), (1300, 450), (1000, 420), (750, 392), (560, 386),
          (470, 402), (560, 424), (780, 438), (1050, 472), (1300, 500), (1480, 522), (1400, 620),
          (1150, 720), (850, 790), (560, 832), (300, 862), (0, 885)]
ASYA = [(1680, 0), (W, 0), (W, H), (1720, H), (1690, 820), (1650, 610), (1672, 330)]
GEMI_YOLU = [(1610, 230), (1480, 190), (1330, 215), (1210, 290), (1140, 360), (1110, 430)]
ZINCIR = [(1462, 518), (1478, 462)]


def halic_haritasi(t, doku):
    img = Image.new("RGB", (W, H), SU)
    ciz = ImageDraw.Draw(img)
    # Hafif dalga çizgileri
    for i in range(14):
        y = 60 + i * 75 + 6 * math.sin(t * 0.8 + i)
        ciz.line([(0, y), (W, y + 4)], fill=SU_ACIK, width=2)
    ciz.polygon(AVRUPA, fill=KARA, outline=KONTUR, width=4)
    ciz.polygon(ASYA, fill=KARA, outline=KONTUR, width=4)

    # 1) Kara surları: üç sıra, sırayla çizilir
    for i, x in enumerate((500, 516, 532)):
        oran = aralik(t, 0.8 + i * 0.35, 2.4 + i * 0.35)
        if oran > 0:
            ust, alt = 412, 835
            ciz.line([(x, ust), (x, ust + (alt - ust) * oran)], fill=KONTUR, width=6 - i)
    for k in range(8):
        if aralik(t, 2.0 + k * 0.08, 2.3 + k * 0.08) > 0:
            y = 440 + k * 52
            ciz.rectangle([(526, y), (542, y + 16)], fill=KONTUR)
    zemin = KARA
    yazi(ciz, (980, 620), "KONSTANTİNOPOLİS", 46, LACIVERT, aralik(t, 1.8, 2.8), zemin=zemin)
    yazi(ciz, (430, 620), "KARA SURLARI", 26, KONTUR, aralik(t, 2.2, 3.0), italik=True, zemin=zemin)
    yazi(ciz, (980, 900), "MARMARA DENİZİ", 34, PARSOMEN, aralik(t, 1.0, 2.0), italik=True, zemin=SU)
    yazi(ciz, (900, 412), "HALİÇ", 28, PARSOMEN, aralik(t, 1.2, 2.2), italik=True, zemin=SU)
    yazi(ciz, (1615, 700), "BOĞAZ", 26, PARSOMEN, aralik(t, 1.2, 2.2), italik=True, zemin=SU)
    yazi(ciz, (1320, 360), "GALATA", 26, KONTUR, aralik(t, 1.4, 2.4), italik=True, zemin=zemin)

    # 2) Haliç zinciri
    oran = aralik(t, 3.4, 4.4)
    if oran > 0:
        parca, _, _ = kismi_cizgi(ZINCIR, oran)
        for a, b in zip(parca[:-1], parca[1:]):
            ciz.line([a, b], fill=KONTUR, width=7)
        for k in range(int(6 * oran)):
            p = (ZINCIR[0][0] + (ZINCIR[1][0] - ZINCIR[0][0]) * k / 6, ZINCIR[0][1] + (ZINCIR[1][1] - ZINCIR[0][1]) * k / 6)
            ciz.ellipse([(p[0] - 6, p[1] - 6), (p[0] + 6, p[1] + 6)], outline=ALTIN, width=3)
        yazi(ciz, (1395, 545), "zincir", 24, PARSOMEN, aralik(t, 3.8, 4.6), italik=True, zemin=SU)

    # 3) Osmanlı ordugâhı: çadırlar sırayla belirir
    r = np.random.default_rng(7)
    for k, (x, y) in enumerate(zip(r.uniform(150, 470, 40), r.uniform(450, 820, 40))):
        cadir(ciz, x, y, min(1.0, aralik(t, 4.5 + k * 0.04, 4.9 + k * 0.04) * 1.2))
    yazi(ciz, (300, 400), "OSMANLI ORDUGÂHI", 26, BORDO, aralik(t, 5.0, 6.0), zemin=zemin)
    for k in range(4):  # Boğaz'daki Osmanlı donanması
        if aralik(t, 5.2 + k * 0.15, 5.6 + k * 0.15) > 0:
            gemi(ciz, (1615, 300 + k * 45), 0, 0.8)

    # 4) 22 Nisan: gemiler karadan Haliç'e (akan kesikli çizgi + hareket eden gemi)
    oran = aralik(t, 6.5, 10.5)
    if oran > 0:
        parca, uc, yon = kismi_cizgi(GEMI_YOLU, oran)
        kesikli(ciz, parca, ALTIN, 7, kaydir=t * 40)
        gemi(ciz, uc, yon, 1.2)
        yazi(ciz, (1330, 120), "22 Nisan 1453", 34, BORDO, aralik(t, 6.8, 7.6), zemin=zemin)
        yazi(ciz, (1330, 160), "gemiler karadan Haliç'e", 26, KONTUR, aralik(t, 7.0, 7.8), italik=True, zemin=zemin)
    if t > 10.5:  # varış: Haliç'te birkaç gemi
        for k in range(3):
            gemi(ciz, (1080 - k * 70, 440 + 8 * math.sin(t * 2 + k)), math.pi, 0.9)

    kare = np.asarray(img, np.float32) * doku
    return np.clip(kare, 0, 255).astype(np.uint8)[:, :, ::-1]  # BGR


# ---------------------------------------------------------------- Resimli harita üstüne hareketli katman
# Koordinatlar S05 görselinin 2000 px genişlikteki görünümünden; çizimde orijinal çözünürlüğe ölçeklenir.
from pathlib import Path  # noqa: E402
from PIL import ImageFilter  # noqa: E402

KOK = Path(__file__).resolve().parent.parent
S05 = KOK / "bolumler" / "12-son-gece" / "gorseller" / "S05.jpg"
SUR_HATTI = [(690, 110), (540, 300), (420, 560), (450, 990)]
ZINCIR_R = [(1255, 410), (1305, 495)]
GEMI_YOLU_R = [(1480, 230), (1390, 180), (1270, 160), (1150, 185), (1060, 230), (1000, 275), (975, 298)]
ETIKETLER = [  # (metin, x, y, başlangıç sn)
    ("KARA SURLARI", 215, 420, 2.4),
    ("HALİÇ", 905, 230, 3.4), ("GALATA", 1190, 300, 3.7), ("BOĞAZ", 1560, 500, 4.0),
    ("MARMARA DENİZİ", 1000, 960, 4.3), ("KONSTANTİNOPOLİS", 1000, 610, 3.0),
    ("zincir", 1370, 450, 5.6), ("OSMANLI ORDUGÂHI", 255, 650, 6.6),
]
_resim_onbellek = {}


def _resim():
    if "taban" not in _resim_onbellek:
        img = Image.open(S05).convert("RGB")
        _resim_onbellek["olcek"] = img.width / 2000
        _resim_onbellek["taban"] = img
    return _resim_onbellek["taban"], _resim_onbellek["olcek"]


def kartus(ciz, xy, metin, boyut, gorunurluk):
    """Parşömen zeminli, ince altın çerçeveli etiket; belirirken hafifçe büyür."""
    if gorunurluk <= 0:
        return
    font = ImageFont.truetype(FONT, int(boyut * (0.85 + 0.15 * gorunurluk)))
    x0, y0, x1, y1 = ciz.textbbox(xy, metin, font=font, anchor="mm")
    a = int(235 * gorunurluk)
    ciz.rounded_rectangle([x0 - 18, y0 - 12, x1 + 18, y1 + 12], radius=10,
                          fill=PARSOMEN + (a,), outline=ALTIN + (a,), width=4)
    ciz.text(xy, metin, font=font, fill=KONTUR + (int(255 * gorunurluk),), anchor="mm")


def halic_harita_resimli(t, _doku):
    taban, o = _resim()
    k = lambda pts: [(x * o, y * o) for x, y in pts]  # noqa: E731
    katman = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    ciz = ImageDraw.Draw(katman)

    # 1) Kara surları: parlayan altın hat boydan boya çizilir
    oran = aralik(t, 1.0, 3.0)
    if oran > 0:
        parca, _, _ = kismi_cizgi(k(SUR_HATTI), oran)
        ciz.line(parca, fill=ALTIN + (255,), width=int(14 * o), joint="curve")
    # 2) Haliç zinciri
    oran = aralik(t, 5.0, 6.0)
    if oran > 0:
        parca, _, _ = kismi_cizgi(k(ZINCIR_R), oran)
        ciz.line(parca, fill=KONTUR + (255,), width=int(10 * o))
        ciz.line(parca, fill=ALTIN + (255,), width=int(4 * o))
    # 3) Ordugâh: tabandaki çadırların üstünde nabız gibi atan kırmızı halkalar
    nabiz = aralik(t, 6.4, 7.2)
    if nabiz > 0:
        for (x, y) in [(150, 520), (240, 560), (130, 770), (200, 920)]:
            r = (38 + 10 * math.sin(t * 4)) * o
            ciz.ellipse([x * o - r, y * o - r, x * o + r, y * o + r], outline=BORDO + (int(200 * nabiz),), width=int(6 * o))
    # 4) 22 Nisan: kesikli altın yol + ilerleyen gemi
    oran = aralik(t, 7.8, 11.8)
    if oran > 0:
        parca, uc, yon = kismi_cizgi(k(GEMI_YOLU_R), oran)
        kesikli(ciz, parca, ALTIN + (255,), int(9 * o), dolu=int(30 * o), bos=int(18 * o), kaydir=t * 50 * o)
        kadirga(ciz, uc, yon, 1.3 * o)

    # Parlama: çizgilerin bulanık kopyası alta
    parlama = katman.filter(ImageFilter.GaussianBlur(10 * o))
    kare = taban.convert("RGBA")
    kare.alpha_composite(parlama)
    kare.alpha_composite(katman)

    # Etiketler ve başlık ayrı katmanda (parlamasız)
    yazi_k = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    yc = ImageDraw.Draw(yazi_k)
    for metin, x, y, bas in ETIKETLER:
        kartus(yc, (x * o, y * o), metin, int(30 * o), aralik(t, bas, bas + 0.6))
    kartus(yc, (1650 * o, 330 * o), "22 Nisan: gemiler karadan Haliç'e", int(34 * o), aralik(t, 8.0, 8.8))
    kartus(yc, (1000 * o, 46 * o), "KUŞATMA, NİSAN 1453", int(38 * o), aralik(t, 0.3, 1.0))
    kare.alpha_composite(yazi_k)

    # Hafif kamera: başta biraz uzak, sona doğru yavaşça yaklaş (piksel altı, titremesiz)
    z = 1.0 + 0.06 * yumusak(t / 14)
    cw, ch = taban.width / z, taban.height / z
    cx, cy = taban.width / 2, taban.height / 2
    kare = kare.convert("RGB").transform((W, H), Image.EXTENT,
                                        (cx - cw / 2, cy - ch / 2 + (taban.height - taban.width * H / W) / 2 / z,
                                         cx + cw / 2, cy + ch / 2 - (taban.height - taban.width * H / W) / 2 / z),
                                        Image.BICUBIC)
    kare = np.asarray(kare, np.float32)
    giris = aralik(t, 0, 0.8)  # parşömenden açılış
    kare = kare * giris + np.array(PARSOMEN, np.float32) * (1 - giris)
    return np.clip(kare, 0, 255).astype(np.uint8)[:, :, ::-1]


# ---------------------------------------------------------------- Ortak: resimli harita üstüne katman
MOR = (91, 42, 110)
_harita_onbellek = {}


def _harita(ad):
    """Bölüm görseli; varsa montajın yama/başlık uygulanmış kopyası kullanılır."""
    if ad not in _harita_onbellek:
        bolum = KOK / "bolumler" / "12-son-gece"
        yol = bolum / "cikti" / "gecici" / "gorseller" / f"{ad}.jpg"
        img = Image.open(yol if yol.exists() else bolum / "gorseller" / f"{ad}.jpg").convert("RGB")
        _harita_onbellek[ad] = (img, img.width / 2000)
    return _harita_onbellek[ad]


def _harita_kare(taban, katman, yazi_k, t, sure, yakinlasma=0.06):
    """Parlamalı katman + yazılar + yavaş kamera + parşömenden açılış."""
    kare = taban.convert("RGBA")
    kare.alpha_composite(katman.filter(ImageFilter.GaussianBlur(10 * taban.width / 2752)))
    kare.alpha_composite(katman)
    kare.alpha_composite(yazi_k)
    z = 1.0 + yakinlasma * yumusak(t / sure)
    kirp = (taban.height - taban.width * H / W) / 2
    cw, ch = taban.width / z, (taban.height - 2 * kirp) / z
    cx, cy = taban.width / 2, taban.height / 2
    kare = kare.convert("RGB").transform((W, H), Image.EXTENT, (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2),
                                         Image.BICUBIC)
    f = np.asarray(kare, np.float32)
    g = aralik(t, 0, 0.8)
    f = f * g + np.array(PARSOMEN, np.float32) * (1 - g)
    return np.clip(f, 0, 255).astype(np.uint8)[:, :, ::-1]


def _yumusat(pts, tur=3):
    """Chaikin köşe yumuşatma: köşeli çokgeni el çizimi gibi akıcı sınıra çevirir."""
    for _ in range(tur):
        yeni = []
        for a, b in zip(pts, pts[1:] + pts[:1]):
            yeni += [(0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]),
                     (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])]
        pts = yeni
    return pts


# 11. yüzyıl başı Bizans: Tuna'nın güneyindeki Balkanlar + Anadolu (S06 görselinin 2000 px koordinatları)
ESKI_BIZANS = _yumusat([(600, 235), (800, 175), (1000, 165), (1060, 235), (1085, 420), (1300, 445), (1500, 432),
                        (1700, 452), (1870, 525), (1880, 700), (1700, 790), (1450, 820), (1200, 765), (1000, 775),
                        (950, 620), (800, 785), (690, 770), (615, 640), (560, 480), (565, 320)])


def bizans_kuculmesi(t, _doku):
    """S06: Bizans'ın eski sınırı büzülerek İstanbul'a çekilir; kalan iki parça (İstanbul, Mora) vurgulanır."""
    taban, o = _harita("S06")
    katman = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    ciz = ImageDraw.Draw(katman)
    merkez = np.array([1040, 465], np.float32)
    belir = aralik(t, 0.8, 2.0)
    if belir > 0 and t < 8.2:
        olcek = 1 - 0.88 * aralik(t, 2.6, 7.6)
        pts = [tuple(((np.array(p) - merkez) * olcek + merkez) * o) for p in ESKI_BIZANS]
        solma = 1 - aralik(t, 7.2, 8.2)
        ciz.polygon(pts, fill=MOR + (int(70 * belir * solma),))
        kesikli(ciz, pts + [pts[0]], MOR + (int(255 * belir * solma),), int(8 * o), int(26 * o), int(14 * o), t * 30 * o)
    vurgu = aralik(t, 7.6, 8.6)
    if vurgu > 0:
        for (x, y, r0) in [(1040, 465, 85), (745, 690, 105)]:
            r = (r0 + 8 * math.sin(t * 4)) * o
            ciz.ellipse([x * o - r, y * o - r, x * o + r, y * o + r], outline=ALTIN + (int(255 * vurgu),), width=int(8 * o))
    yazi_k = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    yc = ImageDraw.Draw(yazi_k)
    eski = aralik(t, 1.0, 1.8) * (1 - aralik(t, 6.8, 7.6))
    kartus(yc, (1000 * o, 60 * o), "Bizans'ın eski sınırları", int(40 * o), eski)
    kartus(yc, (1000 * o, 60 * o), "1453: Bizans'tan geriye kalan", int(40 * o), aralik(t, 7.6, 8.4))
    kartus(yc, (760 * o, 330 * o), "OSMANLI", int(30 * o), aralik(t, 6.0, 6.8))
    kartus(yc, (1380 * o, 620 * o), "OSMANLI", int(30 * o), aralik(t, 6.2, 7.0))
    kartus(yc, (1040 * o, 370 * o), "KONSTANTİNOPOLİS", int(30 * o), aralik(t, 8.2, 9.0))
    kartus(yc, (745 * o, 830 * o), "MORA", int(30 * o), aralik(t, 8.5, 9.3))
    return _harita_kare(taban, katman, yazi_k, t, 14.0)


BASKENT_YOLU = [(470, 175), (555, 255), (640, 300), (760, 290), (900, 330), (1050, 370), (1185, 355), (1290, 430)]


def baskent_tasiniyor(t, _doku):
    """S41: Edirne'den İstanbul'a parlayan bir ışık ilerler; İstanbul'daki yıldız parlar."""
    taban, o = _harita("S41")
    k = lambda pts: [(x * o, y * o) for x, y in pts]  # noqa: E731
    katman = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    ciz = ImageDraw.Draw(katman)
    ed = aralik(t, 0.8, 1.6)
    if ed > 0:  # Edirne: sönen eski başkent halkası
        r = 70 * o
        ciz.ellipse([470 * o - r, 160 * o - r, 470 * o + r, 160 * o + r],
                    outline=ALTIN + (int(255 * ed * (1 - 0.6 * aralik(t, 6.5, 8))),), width=int(7 * o))
    oran = aralik(t, 2.0, 6.5)
    if oran > 0:
        parca, uc, _ = kismi_cizgi(k(BASKENT_YOLU), oran)
        ciz.line(parca, fill=ALTIN + (255,), width=int(10 * o), joint="curve")
        r = 22 * o
        ciz.ellipse([uc[0] - r, uc[1] - r, uc[0] + r, uc[1] + r], fill=(255, 236, 170, 255))
    var = aralik(t, 6.5, 7.3)
    if var > 0:  # İstanbul: yeni başkent, büyüyen ışık halkaları
        for k_ in range(3):
            faz = ((t - 6.5) * 0.8 + k_ / 3) % 1
            r = (40 + 120 * faz) * o
            ciz.ellipse([1295 * o - r, 470 * o - r, 1295 * o + r, 470 * o + r],
                        outline=ALTIN + (int(230 * var * (1 - faz)),), width=int(6 * o))
    yazi_k = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    yc = ImageDraw.Draw(yazi_k)
    kartus(yc, (470 * o, 260 * o), "EDİRNE", int(30 * o), aralik(t, 1.0, 1.8))
    kartus(yc, (1295 * o, 580 * o), "İSTANBUL", int(34 * o), aralik(t, 6.6, 7.4))
    kartus(yc, (1000 * o, 60 * o), "1453: Yeni başkent İstanbul", int(40 * o), aralik(t, 7.0, 7.8))
    return _harita_kare(taban, katman, yazi_k, t, 10.0)


# ---------------------------------------------------------------- Kanal girişi ve kapanışı
VARLIK = KOK / "kanal" / "varliklar"
KANAL_AYAR = {"siradaki": "Gemiler Karadan Yürüdü"}  # montaj, bölüme göre günceller
_kanal = {}


def _kaplat(img, w=W, h=H):
    o = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * o + 0.5), int(img.height * o + 0.5)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def _madalyon(cap):
    """Meddah'ın yüzü: yuvarlak kırpım + altın halka (karakter sayfasındaki sakin yüzden)."""
    from scipy import ndimage
    sayfa = Image.open(VARLIK / "meddah-sheet.png").convert("RGB")
    # Baş, sayfanın parşömen zemininden dekupe edilir (sakal y≈284'te biter, alttaki kafa y≈296'da başlar)
    kirpim = sayfa.crop((1030, 30, 1295, 291))
    a = np.asarray(kirpim, np.int16)
    zemin_renk = tuple(int(v) for v in a[200, 10])
    on_plan = np.abs(a - np.array(zemin_renk)).sum(-1) > 45
    on_plan = ndimage.binary_closing(on_plan, iterations=2)
    etiket, n = ndimage.label(on_plan)
    en_buyuk = 1 + int(np.argmax(ndimage.sum(on_plan, etiket, range(1, n + 1))))  # yandaki süsleme elenir
    bas_maske = ndimage.binary_fill_holes(etiket == en_buyuk)
    ys, xs = np.where(bas_maske)
    kutu = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    alfa = Image.fromarray((bas_maske * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))
    yuz = kirpim.crop(kutu)
    alfa = alfa.crop(kutu)
    # Başın görsel ağırlık merkezi dairenin merkezine gelir; olabildiğince büyük ama hiçbir noktası
    # halkaya yaklaşmaz (en uzak nokta yarıçapın %90'ında kalır)
    m = bas_maske[kutu[1]:kutu[3], kutu[0]:kutu[2]]
    my, mx = np.where(m)
    cy, cx = my.mean(), mx.mean()
    en_uzak = np.sqrt((mx - cx) ** 2 + (my - cy) ** 2).max()
    olcek = (cap / 2) * 0.90 / en_uzak
    boyut = (int(yuz.width * olcek), int(yuz.height * olcek))
    yuz, alfa = yuz.resize(boyut, Image.LANCZOS), alfa.resize(boyut, Image.LANCZOS)
    bas = Image.new("RGB", (cap, cap), zemin_renk)
    bas.paste(yuz, (int(cap / 2 - cx * olcek), int(cap / 2 - cy * olcek)), alfa)
    maske = Image.new("L", (cap, cap))
    ImageDraw.Draw(maske).ellipse([0, 0, cap - 1, cap - 1], fill=255)
    sonuc = Image.new("RGBA", (cap + 24, cap + 24), (0, 0, 0, 0))
    ciz = ImageDraw.Draw(sonuc)
    ciz.ellipse([0, 0, cap + 23, cap + 23], fill=ALTIN + (255,))
    ciz.ellipse([7, 7, cap + 16, cap + 16], fill=KONTUR + (255,))
    sonuc.paste(bas, (12, 12), maske)
    return sonuc


def kanal_giris(t, _doku):
    if "giris" not in _kanal:
        _kanal["giris"] = _kaplat(Image.open(VARLIK / "tezhip-cerceve.jpg").convert("RGB")).convert("RGBA")
        _kanal["madalyon"] = _madalyon(230)
    kare = _kanal["giris"].copy()

    # Madalyon: küçükten büyüyerek belirir
    m = aralik(t, 0.3, 1.2)
    if m > 0:
        md = _kanal["madalyon"]
        boy = int(md.width * (0.6 + 0.4 * m))
        md = md.resize((boy, boy), Image.LANCZOS)
        md.putalpha(md.getchannel("A").point(lambda a: int(a * m)))
        kare.alpha_composite(md, (W // 2 - boy // 2, 385 - boy // 2))

    # Başlık: soldan sağa mürekkeple yazılıyormuş gibi açılır, sonra üstünden ışık geçer
    yazi_k = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    yc = ImageDraw.Draw(yazi_k)
    font = ImageFont.truetype(FONT, 100)
    yc.text((W // 2 + 5, 640 + 6), "MEDDAHIN DEFTERİ", font=font, fill=KONTUR + (150,), anchor="mm")
    yc.text((W // 2, 640), "MEDDAHIN DEFTERİ", font=font, fill=BORDO + (255,), anchor="mm",
            stroke_width=3, stroke_fill=ALTIN + (255,))
    acilis = aralik(t, 1.0, 2.5)
    x0, _, x1, _ = yc.textbbox((W // 2, 640), "MEDDAHIN DEFTERİ", font=font, anchor="mm")
    sinir = x0 - 40 + (x1 - x0 + 80) * acilis
    maske = np.clip((sinir - np.arange(W)) / 40.0, 0, 1)[None, :] * np.ones((H, 1))
    alfa = np.asarray(yazi_k.getchannel("A"), np.float32) * maske
    yazi_k.putalpha(Image.fromarray(alfa.astype(np.uint8)))
    kare.alpha_composite(yazi_k)

    alt = aralik(t, 2.4, 3.1)
    if alt > 0:
        ak = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(ak).text((W // 2, 740), "Osmanlı'dan Hikâyeler", font=ImageFont.truetype(FONT_I, 54),
                                fill=LACIVERT + (int(255 * alt),), anchor="mm")
        kare.alpha_composite(ak)

    f = np.asarray(kare.convert("RGB"), np.float32)
    isik = aralik(t, 3.2, 4.3)
    if 0 < isik < 1:  # çapraz ışık süzmesi
        yy, xx = np.mgrid[0:H, 0:W]
        merkez = -400 + (W + 800) * isik
        f *= 1 + 0.35 * np.exp(-((xx + yy * 0.5 - merkez) / 90.0) ** 2)[..., None] * ((yy > 570) & (yy < 710))[..., None]
    f *= min(aralik(t, 0, 0.5), 1 - aralik(t, 4.5, 5.0))  # siyahtan aç, siyaha kapa
    return np.clip(f, 0, 255).astype(np.uint8)[:, :, ::-1]


def kanal_bitis(t, _doku):
    """Bitiş ekranı: YouTube'un 'sıradaki video' (solda) ve 'abone ol' (sağda) öğeleri için süslü yuvalar."""
    if "bitis" not in _kanal:
        arka = _kaplat(Image.open(VARLIK / "meddah-kapanis.jpg").convert("RGB"))
        arka = Image.fromarray((np.asarray(arka, np.float32) * 0.45).astype(np.uint8)).convert("RGBA")
        _kanal["bitis"] = arka
    kare = _kanal["bitis"].copy()
    k = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ciz = ImageDraw.Draw(k)
    g1, g2, g3 = aralik(t, 0.3, 1.2), aralik(t, 0.8, 1.7), aralik(t, 1.2, 2.1)
    kartus(ciz, (W // 2, 120), "Defterimiz açık, bir sonraki hikâyede görüşmek üzere", 44, g1)
    if g2 > 0:  # sıradaki bölüm yuvası (16:9)
        a = int(255 * g2)
        ciz.rectangle([150, 290, 1010, 774], fill=(20, 12, 8, int(170 * g2)), outline=ALTIN + (a,), width=6)
        ciz.rectangle([164, 304, 996, 760], outline=ALTIN + (int(a * 0.6),), width=2)
        ciz.text((580, 470), "SIRADAKİ BÖLÜM", font=ImageFont.truetype(FONT, 46), fill=PARSOMEN + (a,), anchor="mm")
        ciz.text((580, 560), KANAL_AYAR["siradaki"], font=ImageFont.truetype(FONT_I, 50), fill=ALTIN + (a,), anchor="mm")
    if g3 > 0:  # abone ol yuvası
        # YouTube'un "abone ol" öğesi sabit boyutlu bir daire: çapı video yüksekliğinin ~%25'i (1080p'de ~270 px).
        # Halka bu dairenin hemen dışında durur; merkez tam dikey ortada (540) ki editörde orta çizgiye yapışsın.
        a = int(255 * g3)
        cx, cy, r = 1690, 540, 135
        ciz.ellipse([cx - r - 4, cy - r - 4, cx + r + 4, cy + r + 4], fill=(20, 12, 8, int(170 * g3)))
        ciz.ellipse([cx - r - 14, cy - r - 14, cx + r + 14, cy + r + 14], outline=ALTIN + (a,), width=6)
        ciz.ellipse([cx - r - 26, cy - r - 26, cx + r + 26, cy + r + 26], outline=ALTIN + (int(a * 0.6),), width=2)
        ciz.text((cx, cy + r + 70), "ABONE OL", font=ImageFont.truetype(FONT, 46), fill=PARSOMEN + (a,), anchor="mm")
    kare.alpha_composite(k)
    f = np.asarray(kare.convert("RGB"), np.float32) * (1 - aralik(t, 14.0, 15.0))
    return np.clip(f, 0, 255).astype(np.uint8)[:, :, ::-1]


GRAFIKLER = {"halic_haritasi": (halic_haritasi, 13.0), "halic_harita_resimli": (halic_harita_resimli, 14.0),
             "kanal_giris": (kanal_giris, 5.0), "kanal_bitis": (kanal_bitis, 15.0),
             "bizans_kuculmesi": (bizans_kuculmesi, 14.0), "baskent_tasiniyor": (baskent_tasiniyor, 10.0)}


def render_sureli(ad, cikis, saniye, w=W, h=H):
    """Grafiği sahnenin süresine uydurarak render eder (animasyon zaman çizelgesi orantılı uzar/kısalır)."""
    fonk, sure = GRAFIKLER[ad]
    doku = parsomen_doku()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from animasyon import kodlayici
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}",
                           "-r", str(FPS), "-i", "-", *kodlayici(), "-pix_fmt", "yuv420p", cikis], stdin=subprocess.PIPE)
    for i in range(max(1, int(round(saniye * FPS)))):
        kare = fonk(i / FPS * sure / saniye, doku)
        if (w, h) != (W, H):
            kare = cv2.resize(kare, (w, h), interpolation=cv2.INTER_AREA)
        ff.stdin.write(kare.tobytes())
    ff.stdin.close()
    ff.wait()
    if ff.returncode:
        raise RuntimeError(f"ffmpeg hata: {cikis}")


def render(ad, cikis):
    fonk, sure = GRAFIKLER[ad]
    doku = parsomen_doku()
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    from animasyon import kodlayici
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", *kodlayici(), "-pix_fmt", "yuv420p", cikis], stdin=subprocess.PIPE)
    for i in range(int(sure * FPS)):
        ff.stdin.write(fonk(i / FPS, doku).tobytes())
    ff.stdin.close()
    ff.wait()


if __name__ == "__main__":
    render(sys.argv[1], sys.argv[2])
