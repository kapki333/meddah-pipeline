"""Dikey kurgu (21 Kas 2026): Shorts görüntüsü tam ekran, kurgu ile hareket eder.

Kullanıcı geri bildirimi (21 Kas): "sağa sola sallanması aşırı saçma ... dalga efekti koyuyorsun adamın yüzü
dalgalanıyor ... sen resmi oynatıyorsun sadece". Eski dikey düzenin üç hareketi kaldırıldı:
  - 16 sn'lik sağa-sola gidiş-dönüş kaydırma (shorts.on_plan)
  - derinlik parallax'ı (animasyon.render; yüzü büküyordu)
  - canlandırmanın çarpıtmaları (nefes, sancak dalgası, çene)

Yeni düzen:
  - Görsel tam ekran (2752x1536 kaynaktan 9:16 kesit; bulanık arka plan yok)
  - Her görsel 2-4 çekime bölünür: geniş, orta, yakın (yüz/el/ayrıntı). Kesitler canlandırma planındaki parça
    kutularından (yuz, bas, el, govde...) seçilir; plan yoksa görüntünün dikkat çeken bölgesinden.
  - Çekim içinde yalnız düz, yavaş yakınlaşma (merkez sabit; yana kayma yok)
  - Çekim başında kısa "vuruş" (hafif büyükten oturma), çekimler arası sert kesme
  - Atmosfer efektleri (sis, duman, kıvılcım) üstte kalır: görüntüyü bükmezler

Kullanım: render(gruplar, cikis) ; gruplar = [(gorsel_yolu, saniye, efektler), ...]
"""
import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

FPS = 30
W, H = 1080, 1920
ORAN = W / H
CEKIM = 2.3        # hedef çekim süresi (sn)
TAM_CEKIM = 3.0    # tam hareketli kurguda en uzun çekim (sn); 2 sn'lik Wan klibi en çok 1.5 kat yavaşlatılır
YAKLAS = 0.0       # 22 Kas: kullanıcı "saçma bir yakınlaştırma efekti var" dedi; çekim içinde kamera hareketi yok
# 27 Kas (hareket kapalı, A düzeni): görsel başına tek tam boy çekim + yavaş kamera. Dört kesit arasında otomatik geçiş
# yakın kesitte başları kesiyor, asıl kişiyi dışarıda bırakıyordu (Sultana hayır: Mehmed'in başı kadraj dışında).
TEK_CEKIM = True
YAVAS = 0.06
VURUS = 0.0        # 22 Kas: kesme vuruşu da kaldırıldı (sert, temiz kesme)
VURUS_KARE = 6     # vuruşun oturma süresi (kare)
YATAY_GENIS = 0.62  # uzun videonun Wan kesiti (zincir): görsel yüksekliğinin oranı
EN_DAR = 0.56      # en yakın çekimde kesit yüksekliği / görsel yüksekliği (daha darı bulanıklaşır)
ODAK_TUR = ("yuz", "bas", "agiz", "goz")
IKINCIL_TUR = ("el", "govde", "alev", "kandil", "sancak")


def _yumusak(t):
    return t * t * (3 - 2 * t)


def _plan(gorsel):
    """Canlandırma planı: bolumler/<b>/canlandirma/<sahne>.json (yoksa None)."""
    g = Path(gorsel)
    p = g.parent.parent / "canlandirma" / f"{g.stem}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, ValueError):
        return None


def _dikkat(img):
    """Plan yoksa: kenar yoğunluğunun ağırlık merkezi (yatay), kaba bir dikkat noktası."""
    k = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (344, 192))
    e = cv2.GaussianBlur(np.abs(cv2.Laplacian(k, cv2.CV_32F)), (0, 0), 12)
    e[:, :20] = e[:, -20:] = 0
    ys, xs = np.mgrid[0:192, 0:344]
    s = e.sum() or 1.0
    return float((xs * e).sum() / s / 344), float((ys * e).sum() / s / 192)


KADRAJ = Path(__file__).resolve().parent.parent / "kanal" / "kadraj.json"


KADRAJ_DIKEY = KADRAJ.with_name("kadraj_dikey.json")  # 23 Kas: yalnız dikey (Shorts/kesit) elle odaklar


def _elle_odak(gorsel, dikey=False):
    """kanal/kadraj.json: {"bolumler/.../S31.jpg": [x_oran, y_oran]} elle verilen ana odak (22 Kas: S31'de otomatik
    kadraj sahipsiz atı dışarıda bıraktı, Wan sahneye binici ekledi)."""
    d = {}
    for dosya in ([KADRAJ_DIKEY] if dikey else []) + [KADRAJ]:
        try:
            for k, v in json.loads(dosya.read_text(encoding="utf-8")).items():
                d.setdefault(k, v)
        except (OSError, ValueError):
            pass
    g = Path(gorsel).resolve()
    # bölüm klasörü + sahne adıyla eşleşir: montajın cikti/gecici/gorseller kopyası da aynı kadrajı alır
    return next((v for k, v in d.items() if Path(k).stem == g.stem and Path(k).parts[1] in g.parts), None)


def odaklar(gorsel, img, elle_kullan=True):
    """[(cx, cy, boy)] piksel; önce yüzler (büyükten küçüğe), sonra ikincil parçalar. boy = kutu yüksekliği."""
    ih, iw = img.shape[:2]
    elle = _elle_odak(gorsel, elle_kullan)
    if elle == "genis":
        elle = None
    if elle:
        return [(elle[0] * iw, elle[1] * ih, ih * 0.3)]
    plan = _plan(gorsel)
    birincil, ikincil = [], []
    if plan:
        for p in plan.get("parcalar", []):
            x1, y1, x2, y2 = p["kutu"]
            n = ((x1 + x2) / 2, (y1 + y2) / 2, max(1.0, y2 - y1), (x2 - x1) * (y2 - y1))
            if p["tur"] in ("yuz", "bas"):
                birincil.append(n)
            elif p["tur"] in IKINCIL_TUR:
                ikincil.append(n)
    birincil.sort(key=lambda n: -n[3])
    ikincil.sort(key=lambda n: -n[3])
    sonuc = [n[:3] for n in birincil[:3]] + [n[:3] for n in ikincil[:2]]
    if not sonuc:
        fx, fy = _dikkat(img)
        sonuc = [(fx * iw, fy * ih, ih * 0.3)]
    return sonuc


def kesitler(gorsel, img, yakin=False, oran=ORAN):
    """Bir görselin dört sabit çekim kesiti [(cx, cy, ch)] (kenara kırpılmış): 0 geniş, 1 orta, 2 yakın,
    3 ikinci odak (yoksa orta-geniş). Kurgu ve Wan klipleri aynı kesitleri kullanır.
    oran: kesit genişlik/yükseklik (9:16 Shorts; 16:9 uzun video, 22 Kas)."""
    ih, iw = img.shape[:2]
    dikey = oran < 1  # 23 Kas: kadraj_dikey.json yalnız dikeyde; yatay zincir adları değişip boşuna yeniden üretiliyordu
    od = odaklar(gorsel, img, dikey)
    ana = od[0]
    # geniş çekim: bütün yükseklik, yatayda ana odak
    liste = [(ana[0], ih / 2, ih * 1.0)]
    elle = _elle_odak(gorsel, dikey) if dikey else None
    if elle == "genis":
        elle = None
    if elle and len(elle) > 2:  # 23 Kas: [x, y, yükseklik oranı]; görselin altı boşsa (09 S05) geniş çekim daralır
        liste[0] = (ana[0], elle[1] * ih, ih * elle[2])
    if not dikey:  # 26 Kas: uzun videoda bütün resim Wan'a küçük gidip yüzleri eritiyordu (kullanıcı: "yüzler çok kötü").
        # Shorts'taki gibi yakın kesit: Wan ölçeği ~0.5 (dikey kesitte 0.55), yüzler net kalır.
        liste[0] = (ana[0], ana[1] + ana[2] * 1.2, ih * YATAY_GENIS)
    # orta: ana odak çevresi
    liste.append((ana[0], ana[1] + ana[2] * 0.6, ih * (0.78 if yakin else 0.72)))
    # yakın: yüz (ya da ana odak) sıkı
    yz = ana[2] * 3.2 if ana[2] < ih * 0.3 else ih * 0.66
    liste.append((ana[0], ana[1] + ana[2] * 0.4, max(ih * EN_DAR, min(ih * 0.8, yz))))
    # dördüncü: ikinci bir odak varsa ona geç, yoksa orta-geniş
    if len(od) > 1:
        o = od[1]
        liste.append((o[0], o[1] + o[2] * 0.3, max(ih * EN_DAR, min(ih * 0.8, o[2] * 3.5))))
    else:
        liste.append((ana[0], ih / 2, ih * 0.86))
    sonuc = []
    for cx, cy, ch in liste:
        ch = min(ch, ih, iw / oran)
        cw = ch * oran
        sonuc.append((min(max(cx, cw / 2), iw - cw / 2), min(max(cy, ch / 2), ih - ch / 2), ch))
    return sonuc


def sira(n, yakin=False):
    """n çekimin kesit sırası: kısa görselde geniş + yakın; uzunda geniş, orta, yakın, ikinci odak.
    4'ten fazla çekimde (tam hareketli kurgu) sıra başa dönmeden orta-yakın-ikinci odak arasında döner."""
    taban = {1: [0], 2: [0, 2], 3: [0, 1, 2], 4: [0, 1, 2, 3]}
    if yakin:  # yakın planlı görsel: zaten yakın, geniş başlamak yeter
        taban = {1: [0], 2: [0, 1], 3: [0, 1, 3], 4: [0, 1, 3, 2]}
    s = list(taban[min(n, 4)])
    while len(s) < n:
        s.append(s[1 + (len(s) - 1) % 3])
    return s


def cekimler(gorsel, img, sure, yakin=False):
    """Bir görselin çekim listesi: [(sure, cx, cy, kesit_yuksekligi)]."""
    if TEK_CEKIM:
        return [(sure, *kesitler(gorsel, img, yakin)[0])]
    n = int(max(1, min(4, round(sure / CEKIM))))
    ks = kesitler(gorsel, img, yakin)
    return [(sure / n, *ks[k]) for k in sira(n, yakin)]


def _kare(img, cx, cy, ch):
    """Kaynaktan (cx, cy) merkezli ch yüksekliğinde 9:16 kesit, W x H çıktıya (alt piksel, tek dönüşüm)."""
    ih, iw = img.shape[:2]
    ch = min(ch, ih)
    cw = ch * ORAN
    cx = min(max(cx, cw / 2), iw - cw / 2)
    cy = min(max(cy, ch / 2), ih - ch / 2)
    s = H / ch
    M = np.float32([[s, 0, W / 2 - cx * s], [0, s, H / 2 - cy * s]])
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def panel_mi(gorsel):
    """kanal/kadraj_dikey.json'da "genis": asıl kişiler dikey kesite sığmıyor (iki kişi iki uçta); resmin tamamı
    ortada, arkası aynı resmin bulanık büyütmesi (27 Kas)."""
    return TEK_CEKIM and _elle_odak(gorsel, True) == "genis"


def _panel(img, z=1.0):
    ih, iw = img.shape[:2]
    s = max(W / iw, H / ih)
    arka = cv2.resize(img, (int(iw * s), int(ih * s)), interpolation=cv2.INTER_AREA)
    y0, x0 = (arka.shape[0] - H) // 2, (arka.shape[1] - W) // 2
    arka = cv2.GaussianBlur(arka[y0:y0 + H, x0:x0 + W], (0, 0), 28)
    arka = (arka.astype(np.float32) * 0.55).astype(np.uint8)
    pw = int(W * 0.98 * z)
    ph = int(pw * ih / iw)
    on = cv2.resize(img, (pw, ph), interpolation=cv2.INTER_AREA if z <= 1 else cv2.INTER_CUBIC)
    if pw > W:
        k = (pw - W) // 2
        on, pw = on[:, k:k + W], W
    yy, xx = (H - ph) // 2, (W - pw) // 2
    arka[yy:yy + ph, xx:xx + pw] = on
    return arka


def kodlayici():
    import animasyon
    return animasyon.kodlayici()


def kesit(gorsel, i=0, oran=ORAN):
    """i. çekimin kaynak kesiti: Wan klibi bu kareden üretilir, kurguyla aynı kadraj."""
    img = cv2.imread(str(gorsel))
    plan = _plan(gorsel)
    cx, cy, ch = kesitler(gorsel, img, bool(plan and plan.get("yakin")), oran)[i]
    cw = ch * oran
    x0, y0 = int(round(cx - cw / 2)), int(round(cy - ch / 2))
    return img[y0:y0 + int(round(ch)), x0:x0 + int(round(cw))]


def genis_kesit(gorsel):
    return kesit(gorsel, 0)


def _klip_kareleri(klip, w=W, h=H):
    cap = cv2.VideoCapture(str(klip))
    kareler = []
    while True:
        ok, k = cap.read()
        if not ok:
            break
        kareler.append(k if k.shape[:2] == (h, w) else cv2.resize(k, (w, h), interpolation=cv2.INTER_AREA))
    return kareler


def _esitle(kareler, n):
    """Klibi n kareye uydur: uzunsa baştan kes, kısaysa komşu kareleri harmanlayarak yavaşlat."""
    m = len(kareler)
    if n <= m:
        return kareler[:n]
    out = []
    for i in range(n):
        x = i * (m - 1) / max(1, n - 1)
        a, t = int(x), x - int(x)
        b = min(a + 1, m - 1)
        out.append(kareler[a] if t < 0.02 or a == b else cv2.addWeighted(kareler[a], 1 - t, kareler[b], t, 0))
    return out


def _zincir_kareleri(halkalar, n, w, h):
    """Halkaları uç uca n kareye yayar (gerekirse harmanlayarak yavaşlatır). Bellekte en çok iki halka tutulur
    (uzun video sahnesinde 9 halka x 61 kare 1080p tümü yüklenirse işçi başına ~3 GB olurdu)."""
    sayac = []
    for j, k in enumerate(halkalar):
        cap = cv2.VideoCapture(str(k))
        m = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        sayac += [(j, f) for f in range(1 if j else 0, m)]
    onbellek = {}

    def kare(x):
        j, f = sayac[x]
        if j not in onbellek:
            for eski in [e for e in onbellek if e < j - 1]:
                del onbellek[eski]
            onbellek[j] = _klip_kareleri(halkalar[j], w, h)
        kk = onbellek[j]
        return kk[min(f, len(kk) - 1)]

    # 22 Kas: kullanıcı "video ilerledikçe renkler değişiyor": her halka renkleri biraz kaydırıyor. Her kare ilk
    # karenin LAB ortalama/sapmasına sabitlenir (yavaş değişen istatistik: titreme olmaz).
    ilk = cv2.cvtColor(kare(0), cv2.COLOR_BGR2LAB).astype(np.float32)
    ref = [(ilk[..., c].mean(), ilk[..., c].std()) for c in range(3)]

    def sabitle(k):
        a = cv2.cvtColor(k, cv2.COLOR_BGR2LAB).astype(np.float32)
        for c, (mb, sb) in enumerate(ref):
            a[..., c] = (a[..., c] - a[..., c].mean()) * (sb / (a[..., c].std() + 1e-3)) + mb
        return cv2.cvtColor(np.clip(a, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)

    m = len(sayac)
    for i in range(n):
        x = i if n <= m else i * (m - 1) / max(1, n - 1)  # uzunsa kes (hızlandırma yok), kısaysa yavaşlat
        a, t = int(x), x - int(x)
        b = min(a + 1, m - 1)
        yield kare(a) if t < 0.02 or a == b else cv2.addWeighted(kare(a), 1 - t, kare(b), t, 0)  # SVI rengi korur; sabitle kapalı


def render(gruplar, cikis, tohum=0, klipler=None, boyut=(W, H), zincirler=None):
    """gruplar: [(gorsel, saniye, efektler)] -> tek dikey video (sessiz).
    klipler: {(str(gorsel), kesit_no): wan_klibi.mp4} (22 Kas). Görselin dört kesitinin de klibi varsa tam hareketli
    kurgu: her çekim kendi Wan klibini oynatır, sabit kare yok. Yalnız geniş kesitin (0) klibi varsa geniş çekim
    yerine o klip oynar; kalan süre orta/yakın sabit çekimlerle dolar.
    boyut: (1920, 1080) uzun video sahnesi (yatay kesit klipleri); bu boyutta yalnız tam hareketli kurgu çalışır.
    zincirler: {str(gorsel): [halka klipleri]} (22 Kas): tek, kesintisiz devam eden çekim; kesitlerden önce gelir."""
    klipler = klipler or {}
    zincirler = zincirler or {}
    import animasyon
    bw, bh = boyut
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{bw}x{bh}",
                           "-r", str(FPS), "-i", "-", "-vf", "unsharp=5:5:0.45", *kodlayici(), "-pix_fmt", "yuv420p",
                           str(cikis)], stdin=subprocess.PIPE)
    yazilan = 0
    hedef = 0.0
    for gi, (gorsel, sure, efektler) in enumerate(gruplar):
        img = cv2.imread(str(gorsel))
        plan = _plan(gorsel)
        yakin = bool(plan and plan.get("yakin"))
        efekt = animasyon.Efektler(list(efektler), bw, bh, sure, tohum + gi)
        g_bas = yazilan
        kalan = sure
        if str(gorsel) in zincirler:  # devam eden çekim: halkalar uç uca (sonrakinin ilk karesi öncekinin sonu)
            hedef += sure
            adet = int(round(hedef * FPS)) - yazilan
            for kare in _zincir_kareleri(zincirler[str(gorsel)], max(1, adet), bw, bh):
                ff.stdin.write(efekt.uygula(kare, (yazilan - g_bas) / FPS).tobytes())
                yazilan += 1
            continue
        kk = {i: p for (g, i), p in klipler.items() if g == str(gorsel)}
        if all(i in kk for i in range(4)):  # tam hareketli kurgu
            n = max(1, int(np.ceil(sure / TAM_CEKIM - 0.05)))
            for k in sira(n, yakin):
                hedef += sure / n
                adet = int(round(hedef * FPS)) - yazilan  # birikimli yuvarlama: toplam süre kaymasın
                for kare in _esitle(_klip_kareleri(kk[k], bw, bh), max(1, adet)):
                    ff.stdin.write(efekt.uygula(kare, (yazilan - g_bas) / FPS).tobytes())
                    yazilan += 1
            continue
        if (bw, bh) != (W, H):
            raise ValueError(f"{gorsel}: yatay kurguda dört kesitin Wan klibi gerekli")
        if 0 in kk:
            kareler = _klip_kareleri(kk[0])
            n_k = min(len(kareler), int(round(sure * FPS)))
            hedef += n_k / FPS
            for k in kareler[:n_k]:
                ff.stdin.write(efekt.uygula(k, (yazilan - g_bas) / FPS).tobytes())
                yazilan += 1
            kalan = sure - n_k / FPS
            if kalan < 0.6:  # kısa artık: klibin son karesi beklesin, yeni çekim açılmasın
                hedef += kalan
                for _ in range(int(round(hedef * FPS)) - yazilan):
                    ff.stdin.write(efekt.uygula(kareler[n_k - 1], (yazilan - g_bas) / FPS).tobytes())
                    yazilan += 1
                continue
            uzun = cekimler(gorsel, img, max(kalan, CEKIM * 3), yakin)
            liste = cekimler(gorsel, img, kalan, yakin)[1:] or [uzun[1]]  # geniş kadraj klipte gösterildi
            liste = [(kalan / len(liste), cx, cy, ch) for _, cx, cy, ch in liste]
        else:
            liste = cekimler(gorsel, img, sure, yakin)
        for ci, (cs, cx, cy, ch) in enumerate(liste):
            hedef += cs
            n = int(round(hedef * FPS)) - yazilan  # birikimli yuvarlama: toplam süre kaymasın
            ters = (gi + ci) % 3 == 2  # her üç çekimden biri yavaşça geri çekilir (tekdüzelik olmasın)
            for i in range(max(1, n)):
                t = i / max(1, n - 1)
                z = 1.0 + (YAVAS if TEK_CEKIM else YAKLAS) * _yumusak(1 - t if ters else t)
                if i < VURUS_KARE and (ci > 0 or gi > 0):
                    z += VURUS * (1 - _yumusak(i / VURUS_KARE))
                kare = _panel(img, z) if panel_mi(gorsel) else _kare(img, cx, cy, ch / z)
                kare = efekt.uygula(kare, (yazilan - g_bas) / FPS)
                ff.stdin.write(kare.tobytes())
                yazilan += 1
    ff.stdin.close()
    ff.wait()
    if ff.returncode:
        raise RuntimeError(f"ffmpeg hata: {cikis}")
    return yazilan / FPS


if __name__ == "__main__":
    import sys
    # deneme: python pipeline/dikey_kurgu.py cikis.mp4 gorsel1.jpg:4 gorsel2.jpg:6
    render([(a.rsplit(":", 1)[0], float(a.rsplit(":", 1)[1]), ()) for a in sys.argv[2:]], sys.argv[1])
