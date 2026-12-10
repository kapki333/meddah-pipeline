"""YouTube thumbnail (1280x720), kanal kalıbı:
solda yırtık parşömen üstünde dev, dar harfli kanca yazısı (siyah + kırmızı satırlar),
sağda sahne görseli, sağ üstte kırmızı "BÖLÜM N" etiketi, sağ altta Meddah madalyonu.

Kullanım:
  python pipeline/thumbnail.py <gorsel> <cikis.jpg> "GEMİLER|*KARADAN MI|*YÜRÜDÜ?" "22 NİSAN 1453" [--odak 0.6] [--bolum 11]
Başlıkta "|" satır böler; "*" ile başlayan satır kırmızı yazılır.
--odak: sahnenin yatayda hangi kısmı sağ tarafta görünsün (0=sol, 1=sağ).
--bolum: verilmezse çıkış yolundaki bölüm klasörünün numarasından alınır (bolumler/11-.../cikti/...).
"""
import argparse
import random
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H = 1280, 720
FONT = r"C:\Windows\Fonts\impact.ttf"
PARSOMEN = (244, 237, 222)
SIYAH = (20, 18, 16)
KIRMIZI = (206, 22, 28)
PANEL = 560          # sol panelin ortalama genişliği
KENAR = 34           # panel içi kenar boşluğu


def yirtik_kenar(rng):
    """Sol panelin sağ kenarı: dikey boyunca düzensiz, yırtık kâğıt gibi bir çizgi."""
    noktalar, x = [], PANEL
    for y in range(0, H + 12, 12):
        x = max(PANEL - 40, min(PANEL + 40, x + rng.uniform(-14, 14)))
        noktalar.append((x + rng.uniform(-6, 6), y))
    return noktalar


def sahne(gorsel, odak):
    img = Image.open(gorsel).convert("RGB")
    if odak < 0.4:  # ana figür solda: yazının altında kalmasın diye sahne aynalanır
        img, odak = img.transpose(Image.FLIP_LEFT_RIGHT), 1 - odak
    olcek = max(W / img.width, H / img.height) * 1.04
    img = img.resize((int(img.width * olcek), int(img.height * olcek)), Image.LANCZOS)
    # Odak noktası sağ panelin ortasına (x ≈ 920) gelsin
    hedef = int(img.width * odak) - 920
    x = max(0, min(img.width - W, hedef))
    img = img.crop((x, (img.height - H) // 2, x + W, (img.height - H) // 2 + H))
    return ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.3)).enhance(1.12)


def boyut_bul(metin, genislik, en_buyuk):
    """Satırı panel genişliğine yayacak en büyük punto (Impact dar olduğu için satırlar farklı boyda olur)."""
    lo, hi = 30, en_buyuk
    while lo < hi:
        orta = (lo + hi + 1) // 2
        if ImageFont.truetype(FONT, orta).getlength(metin) <= genislik:
            lo = orta
        else:
            hi = orta - 1
    return lo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gorsel")
    ap.add_argument("cikis")
    ap.add_argument("baslik")
    ap.add_argument("alt")
    ap.add_argument("--odak", type=float, default=0.6)
    ap.add_argument("--bolum", type=int)
    ap.add_argument("--etiket", help="rozet yazısı (ör. \"BÖLÜM 3\"); verilmezse BÖLÜM <bolum>")
    a = ap.parse_args()
    if a.bolum is None:
        m = re.match(r"(\d+)-", Path(a.cikis).resolve().parent.parent.name)
        a.bolum = int(m.group(1)) if m else None
    rng = random.Random(a.baslik)

    img = sahne(a.gorsel, a.odak).convert("RGBA")

    # Kenar boyunca mürekkep serpintisi (sahne tarafında)
    serp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sc = ImageDraw.Draw(serp)
    for _ in range(420):
        y = rng.uniform(0, H)
        x = PANEL + abs(rng.gauss(0, 45))
        r = rng.choice([1, 1, 1, 2, 2, 3])
        sc.ellipse([x - r, y - r, x + r, y + r], fill=(15, 12, 10, rng.randint(120, 230)))
    img.alpha_composite(serp.filter(ImageFilter.GaussianBlur(0.6)))

    # Sol panel: parşömen + hafif doku + yırtık kenar + kenar gölgesi
    kenar = yirtik_kenar(rng)
    maske = Image.new("L", (W, H))
    ImageDraw.Draw(maske).polygon([(0, 0)] + kenar + [(0, H)], fill=255)
    golge = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    golge.putalpha(maske.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.75)))
    img.alpha_composite(golge, (10, 0))
    doku = np.array(Image.new("RGB", (W, H), PARSOMEN), np.int16)
    gurultu = np.random.default_rng(7).normal(0, 7, (H, W, 1)).astype(np.int16)
    panel = Image.fromarray(np.clip(doku + gurultu, 0, 255).astype(np.uint8)).convert("RGBA")
    panel.putalpha(maske)
    img.alpha_composite(panel)

    # Kanca yazısı: her satır panel genişliğine yayılır, dikeyde %22 uzatılır (dar ve uzun, afiş gibi);
    # toplam yükseklik taşarsa hepsi orantılı küçülür
    UZAT = 1.22
    satirlar = [(s.strip().lstrip("*").strip(), s.strip().startswith("*")) for s in a.baslik.split("|") if s.strip()]
    genislik = PANEL - 2 * KENAR - 24
    boyutlar = [boyut_bul(m, genislik, 230) for m, _ in satirlar]
    alt_h = 76 if a.alt else 0
    BOSLUK = 8
    yuk1 = lambda b, m: int((ImageFont.truetype(FONT, b).getbbox(m)[3] - ImageFont.truetype(FONT, b).getbbox(m)[1]) * UZAT) + BOSLUK
    yukseklik = lambda bs: sum(yuk1(b, m) for b, (m, _) in zip(bs, satirlar))
    kullan = H - 2 * KENAR - alt_h
    if yukseklik(boyutlar) > kullan:
        k = kullan / yukseklik(boyutlar)
        boyutlar = [int(b * k) for b in boyutlar]
    y = KENAR + (kullan - yukseklik(boyutlar)) / 2
    for (metin, kirmizi), b in zip(satirlar, boyutlar):
        font = ImageFont.truetype(FONT, b)
        x0, y0, x1, y1 = font.getbbox(metin)
        katman = Image.new("RGBA", (x1 + 8, y1 - y0 + 8), (0, 0, 0, 0))
        ImageDraw.Draw(katman).text((0, -y0), metin, font=font, fill=(KIRMIZI if kirmizi else SIYAH) + (255,))
        katman = katman.resize((katman.width, int(katman.height * UZAT)), Image.LANCZOS)
        img.alpha_composite(katman, (KENAR, int(y)))
        y += katman.height - 8 + BOSLUK
    ciz = ImageDraw.Draw(img)

    # Alt bilgi: siyah şerit üstünde beyaz yazı
    if a.alt:
        font = ImageFont.truetype(FONT, 38)
        g = font.getlength(a.alt)
        yy = H - KENAR - 52
        ciz.rectangle([KENAR - 6, yy, KENAR + g + 14, yy + 52], fill=SIYAH)
        ciz.text((KENAR + 4, yy + 6), a.alt, font=font, fill=(245, 238, 222))

    # BÖLÜM etiketi
    if a.etiket or a.bolum:
        font = ImageFont.truetype(FONT, 46)
        metin = a.etiket or f"BÖLÜM {a.bolum}"
        g = int(font.getlength(metin))
        et = Image.new("RGBA", (g + 44, 70), (0, 0, 0, 0))
        ec = ImageDraw.Draw(et)
        ec.rectangle([0, 0, g + 43, 69], fill=(245, 238, 222))
        ec.rectangle([4, 4, g + 39, 65], fill=KIRMIZI)
        ec.text((22, 7), metin, font=font, fill=(255, 255, 255))
        et = et.rotate(3, expand=True, resample=Image.BICUBIC)
        img.alpha_composite(et, (W - et.width - 26, 22))

    # Kanal maskotu: Meddah madalyonu
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import grafik
        mad = grafik._madalyon(150)
        img.alpha_composite(mad, (W - mad.width - 22, H - mad.height - 18))
    except Exception as e:  # madalyon olmasa da thumbnail üretilsin
        print("madalyon eklenemedi:", e)

    img.convert("RGB").save(a.cikis, quality=95)
    print(a.cikis)


if __name__ == "__main__":
    main()
