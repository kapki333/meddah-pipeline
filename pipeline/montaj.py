"""Bölüm montajı: ses parçaları + sahne görselleri -> zamanlanmış video, SRT altyazı.

Kullanım:
  python pipeline/montaj.py bolumler/12-son-gece            # tam render
  python pipeline/montaj.py bolumler/12-son-gece --taslak   # hızlı, düşük çözünürlüklü önizleme
  python pipeline/montaj.py bolumler/12-son-gece --zamanlama  # sadece zamanlama + SRT

Girdi:  senaryo.md, ses/manifest.json + ses/*.wav, gorseller/<Sahne>.jpg, (isteğe bağlı) montaj.json
Çıktı:  cikti/<bolum>.mp4, cikti/<bolum>.srt, cikti/youtube-bolumler.txt, cikti/zamanlama.json
"""
import argparse
import difflib
import json
import re
import shutil
import subprocess
import wave
import sys
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))  # animasyon.py (alt süreçlerde de)

ARA = 0.35      # ses parçaları arasındaki sessizlik (sn)
GECIS = 0.6     # sahneler arası çapraz geçiş (sn)
FPS = 30
HAREKETLER = ["yakinlas", "sola_kay", "uzaklas", "saga_kay", "yukari_yakinlas"]
FONT = r"C:\Windows\Fonts\georgiab.ttf"
SES_NORMAL = "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"  # YouTube hedef ses yüksekliği


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def sure(wav):
    with wave.open(str(wav)) as w:
        return w.getnframes() / w.getframerate()


def normal(kelime):
    kelime = kelime.replace("I", "ı").replace("İ", "i").lower()
    return re.sub(r"[^\wçğıöşü]", "", kelime)


def senaryo_kelimeleri(senaryo):
    """Konuşulan her kelime için (sahne, kelime, konuşan) listesi, senaryo sırasıyla."""
    sonuc, sahne = [], None
    diyalog = re.compile(r"^\*\*(.+?) \(canlandırma\):\*\*\s*(.+)$")
    for satir in senaryo.read_text(encoding="utf-8").splitlines():
        if satir.startswith("## Kaynak"):
            break
        if satir.startswith("### "):
            sahne = satir[4:].strip()
            continue
        m = diyalog.match(satir)
        if satir.startswith("> "):
            metin, konusan = satir[2:], "Meddah"
        elif m:
            metin, konusan = m.group(2), m.group(1)
        else:
            continue
        sonuc += [(sahne, k, konusan) for k in metin.split()]
    return sonuc


def zamanlama(bolum):
    from faster_whisper import WhisperModel

    ses = bolum / "ses"
    manifest = json.loads((ses / "manifest.json").read_text(encoding="utf-8"))
    eksik = [p["dosya"] for p in manifest if not (ses / p["dosya"]).exists()]
    if eksik:
        print(f"UYARI: eksik ses parçaları atlandı (taslak olur): {eksik}")
        manifest = [p for p in manifest if p["dosya"] not in eksik]
    model = WhisperModel("small", device="cpu", compute_type="int8")
    whisper_k, ofset, parca_zamanlari = [], 0.0, []
    for p in manifest:
        wav = ses / p["dosya"]
        uzunluk = sure(wav)
        parcalar, _ = model.transcribe(str(wav), language="tr", word_timestamps=True)
        for seg in parcalar:
            for w in seg.words:
                whisper_k.append((normal(w.word), ofset + w.start, ofset + w.end))
        parca_zamanlari.append({"dosya": p["dosya"], "baslangic": ofset, "sure": uzunluk})
        ofset += uzunluk + ARA
    toplam = ofset - ARA

    senaryo = senaryo_kelimeleri(bolum / "senaryo.md")
    if eksik:  # taslak: yalnızca sesi olan sahneler
        mevcut_sahneler = {s for p in manifest for s in p["sahneler"]}
        senaryo = [x for x in senaryo if x[0] in mevcut_sahneler]
    a = [normal(x[1]) for x in senaryo]
    b = [w[0] for w in whisper_k]
    eslesme = {}
    for blok in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for j in range(blok.size):
            eslesme[blok.a + j] = blok.b + j
    print(f"Hizalama: {len(eslesme)}/{len(a)} senaryo kelimesi eşleşti")

    def kelime_zamani(i, uc="bas"):
        # Eşleşmeyen kelime: en yakın eşleşen komşudan tahmin
        for d in range(len(a)):
            for k in (i - d, i + d) if uc == "bas" else (i + d, i - d):
                if k in eslesme:
                    w = whisper_k[eslesme[k]]
                    return w[1] if uc == "bas" else w[2]
        return 0.0

    sahneler, gorulen = [], set()
    for i, (sahne, _, _) in enumerate(senaryo):
        if sahne not in gorulen:
            gorulen.add(sahne)
            sahneler.append({"sahne": sahne, "baslangic": max(0.0, kelime_zamani(i) - 0.15)})
    sahneler[0]["baslangic"] = 0.0
    # Eksik ses parçası (taslak) varsa o sahnelerin zamanı bulunamaz: sesi bitmiş sahneleri at
    sahneler = [s for s in sahneler if s["baslangic"] < toplam - 0.5]
    for s, sonraki in zip(sahneler, sahneler[1:] + [None]):
        s["sure"] = (sonraki["baslangic"] if sonraki else toplam + 1.5) - s["baslangic"]
    sahneler = [s for s in sahneler if s["sure"] > 0.3]
    for s, sonraki in zip(sahneler, sahneler[1:] + [None]):
        s["sure"] = (sonraki["baslangic"] if sonraki else toplam + 1.5) - s["baslangic"]

    # Altyazı satırları: senaryo metni, en çok ~42 karakter, cümle sonunda ve konuşan değişince kır
    satirlar, mevcut = [], []
    for i, (_, k, kim) in enumerate(senaryo):
        mevcut.append(i)
        metin = " ".join(senaryo[j][1] for j in mevcut)
        sonraki_kim = senaryo[i + 1][2] if i + 1 < len(senaryo) else None
        if len(metin) > 38 or k[-1] in ".?!:" or sonraki_kim != kim:
            satirlar.append({"metin": metin, "konusan": kim,
                             "bas": kelime_zamani(mevcut[0]), "son": kelime_zamani(mevcut[-1], "son")})
            mevcut = []
    return {"toplam": toplam, "parcalar": parca_zamanlari, "sahneler": sahneler, "altyazi": satirlar}


def bolum_basliklari(senaryo):
    """'## BAŞLIK (süre)' -> o bölümün ilk sahnesi. YouTube bölüm (chapter) zaman damgaları için."""
    sonuc, baslik = [], None
    for satir in senaryo.read_text(encoding="utf-8").splitlines():
        if satir.startswith("## Kaynak"):
            break
        if satir.startswith("## "):
            baslik = re.sub(r"\s*\(.*\)$", "", satir[3:]).strip()
        elif satir.startswith("### ") and baslik:
            sonuc.append((baslik, satir[4:].strip()))
            baslik = None
    return sonuc


def tr_baslik(metin):
    """Türkçe büyük/küçük harf kurallarıyla 'Baş Harfler Büyük' (str.title() İ/ı'yı bozar)."""
    def kucuk(s):
        return s.replace("I", "ı").replace("İ", "i").lower()

    def buyuk(s):
        return s.replace("i", "İ").replace("ı", "I").upper()
    return " ".join(buyuk(k[:1]) + kucuk(k[1:]) for k in metin.split())


def chapter_yaz(senaryo, sahneler, yol):
    bas = {s["sahne"]: s["baslangic"] for s in sahneler}
    satirlar = []
    for baslik, sahne in bolum_basliklari(senaryo):
        if sahne not in bas:  # taslakta sesi olmayan bölüm
            continue
        t = int(bas[sahne]) if satirlar else 0
        satirlar.append(f"{t // 60}:{t % 60:02d} {tr_baslik(baslik)}")
    yol.write_text("\n".join(satirlar), encoding="utf-8")


def zamanlari_duzelt(satirlar):
    """Satırlar üst üste binmesin, çok kısa kalmasın."""
    onceki_son, sonuc = 0.0, []
    for s in satirlar:
        bas = max(s["bas"], onceki_son)
        son = max(s["son"], bas + 0.8)
        sonuc.append({**s, "bas": bas, "son": son})
        onceki_son = son
    return sonuc


def konusan_adi(kim, ayar):
    """Ekranda gösterilecek ad; Meddah (anlatıcı) için None."""
    return None if kim == "Meddah" else ayar.get("konusan_adlari", {}).get(kim, kim)


def tr_buyuk(s):
    return s.replace("i", "İ").replace("ı", "I").upper()


def srt_yaz(satirlar, yol, ayar):
    def t(s):
        ms = int(round(s * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    onceki_kim = None
    with open(yol, "w", encoding="utf-8") as f:
        for i, s in enumerate(zamanlari_duzelt(satirlar), 1):
            ad = konusan_adi(s["konusan"], ayar)
            metin = f"[{ad}] {s['metin']}" if ad and s["konusan"] != onceki_kim else s["metin"]
            f.write(f"{i}\n{t(s['bas'])} --> {t(s['son'])}\n{metin}\n\n")
            onceki_kim = s["konusan"]


def ass_renk(rgb, saydamlik=0):
    r, g, b = rgb
    return f"&H{saydamlik:02X}{b:02X}{g:02X}{r:02X}"


def katman_olaylari(satirlar, sahneler, ayar, t):
    """İsteğe bağlı ekran katmanları (montaj.json → "katmanlar": true):
    - "Kayıtlara göre" geçen satırda sol üstte bilgi etiketi, "Anlatılanlara göre"de etiket,
    - "Rivayet" geçen satırda ekrana vurulan kırmızı RİVAYET damgası,
    - "etiketler": {"S01": "KOSOVA OVASI · 1389"} sahne başında konum etiketi,
    - "rakamlar": {"S13": ["13 GÜN", "SİNA ÇÖLÜ"]} sahnenin ortasında dev rakam kartı."""
    if not ayar.get("katmanlar"):
        return [], []
    parsomen, altin, kontur, kirmizi = (236, 222, 186), (201, 162, 39), (26, 20, 16), (190, 24, 30)
    stiller = [
        f"Style: Etiket,Georgia,34,{ass_renk(parsomen)},&H000000FF,{ass_renk(kontur, 0x30)},&H00000000,-1,0,0,0,100,100,1,0,3,10,0,7,60,60,50,1",
        f"Style: EtiketAltin,Georgia,34,{ass_renk(altin)},&H000000FF,{ass_renk(altin)},&H00000000,-1,0,0,0,100,100,1,0,3,14,0,7,60,60,50,1",
        f"Style: Damga,Impact,170,{ass_renk(kirmizi)},&H000000FF,{ass_renk((245, 238, 222), 0x60)},&H00000000,0,0,0,0,100,100,6,0,1,3,0,5,0,0,0,1",
        f"Style: Rakam,Impact,230,{ass_renk(parsomen)},&H000000FF,{ass_renk(kontur)},&H90000000,0,0,0,0,100,100,2,0,1,10,6,5,0,0,0,1",
        f"Style: RakamAlt,Georgia,54,{ass_renk(altin)},&H000000FF,{ass_renk(kontur)},&H00000000,-1,0,0,0,100,100,6,0,1,5,3,5,0,0,0,1",
    ]
    T = chr(92)  # ASS etiketlerindeki ters eğik çizgi

    def efekt(*parcalar):
        return "{" + "".join(T + p for p in parcalar) + "}"

    olaylar, son_etiket = [], -10.0
    for s in satirlar:
        m = s["metin"].lower()
        etiket = "●  KAYITLARA GÖRE" if "kayıtlara göre" in m else ("●  ANLATILANLARA GÖRE" if "anlatılanlara göre" in m else None)
        if etiket and s["bas"] - son_etiket > 6:
            b, e = t(s["bas"]), t(s["bas"] + 3.2)
            olaylar += [f"Dialogue: 2,{b},{e},EtiketAltin,,0,0,0,,{efekt('fad(250,400)')}{etiket}",
                        f"Dialogue: 3,{b},{e},Etiket,,0,0,0,,{efekt('fad(250,400)')}{etiket}"]
            son_etiket = s["bas"]
        if "rivayet" in m:
            b, e = t(s["bas"]), t(s["bas"] + 2.6)
            # Damga: büyükten küçülerek "vurulur", eğik durur, sonra solar
            buyut = T + "fscx100" + T + "fscy100" + T + "alpha&H10&"
            ortak = ["pos(1420,330)", "an5", "frz12", "fscx170", "fscy170", "alpha&HFF&", f"t(0,160,{buyut})", "fad(0,500)"]
            # Çerçeve: dış dikdörtgen saat yönünde, iç dikdörtgen ters yönde çizilir (ortası boş kalır)
            # (libass çizimi, \an5 ile kutusunun ortasına hizalanır; koordinatlar pozitif olmalı)
            cerceve = ("m 0 0 l 760 0 760 230 0 230 m 18 18 l 18 212 742 212 742 18 "
                       "m 40 40 l 720 40 720 190 40 190 m 46 46 l 46 184 714 184 714 46")
            for katman, cizim in ((4, cerceve),):
                olaylar.append(f"Dialogue: {katman},{b},{e},Damga,,0,0,0,," + efekt(*ortak, "bord0", "shad0", "p1") + cizim
                               + efekt("p0"))
            olaylar.append(f"Dialogue: 5,{b},{e},Damga,,0,0,0,," + efekt(*ortak) + "RİVAYET")
    bas = {x["sahne"]: x["baslangic"] for x in sahneler}
    for sahne, metin in ayar.get("etiketler", {}).items():
        if sahne in bas:
            b, e = t(bas[sahne] + 0.4), t(bas[sahne] + 4.2)
            olaylar += [f"Dialogue: 2,{b},{e},EtiketAltin,,0,0,0,,{efekt('fad(300,400)')}●  {metin}",
                        f"Dialogue: 3,{b},{e},Etiket,,0,0,0,,{efekt('fad(300,400)')}●  {metin}"]
    for sahne, (buyuk, kucuk) in ayar.get("rakamlar", {}).items():
        if sahne in bas:
            b, e = t(bas[sahne] + 0.5), t(bas[sahne] + 4.5)
            buyut = T + "fscx100" + T + "fscy100"
            # Koyu, yarı saydam zemin: kart arkadaki yüze/sahneye binse de okunur kalsın (Bölüm 3 geri bildirimi)
            zemin = "m 0 0 l 960 0 960 380 0 380"
            olaylar.append(f"Dialogue: 4,{b},{e},Rakam,,0,0,0,,"
                           + efekt("pos(960,540)", "an5", "bord0", "shad0", "1c&H0A0D10&", "1a&H38&", "blur8", "fad(200,500)", "p1")
                           + zemin)
            olaylar += [f"Dialogue: 5,{b},{e},Rakam,,0,0,0,,"
                        + efekt("pos(960,470)", "fscx80", "fscy80", f"t(0,300,{buyut})", "fad(200,500)") + buyuk,
                        f"Dialogue: 5,{b},{e},RakamAlt,,0,0,0,," + efekt("pos(960,620)", "fad(400,500)") + kucuk]
    return stiller, olaylar


def ass_yaz(satirlar, yol, ayar, sahneler=None):
    """Videoya gömülen altyazı: parşömen kutu + altın çerçeve (iki katmanlı kutu: altta biraz daha büyük
    altın kutu), diyaloglarda üstte bordo zeminli konuşan etiketi ("ÇANDARLI HALİL PAŞA · canlandırma")."""
    parsomen, altin, kontur, bordo = (236, 222, 186), (201, 162, 39), (26, 20, 16), (122, 31, 43)
    stil = ("Style: {ad},Georgia,{boyut},{yazi},&H000000FF,{kutu},&H00000000,-1,0,0,0,100,100,0,0,3,"
            "{kalinlik},0,2,80,80,{alt},1")
    stiller = [
        stil.format(ad="AltCerceve", boyut=44, yazi=ass_renk(altin), kutu=ass_renk(altin), kalinlik=13, alt=64),
        stil.format(ad="Alt", boyut=44, yazi=ass_renk(kontur), kutu=ass_renk(parsomen, 0x10), kalinlik=9, alt=64),
        stil.format(ad="KimCerceve", boyut=30, yazi=ass_renk(altin), kutu=ass_renk(altin), kalinlik=10, alt=146),
        stil.format(ad="Kim", boyut=30, yazi=ass_renk(parsomen), kutu=ass_renk(bordo), kalinlik=7, alt=146),
    ]

    def t(s):
        cs = int(round(s * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"
    olaylar = []
    ek_stiller, ek_olaylar = katman_olaylari(zamanlari_duzelt(satirlar), sahneler or [], ayar, t)
    stiller += ek_stiller
    olaylar += ek_olaylar
    for s in zamanlari_duzelt(satirlar):
        metin = s["metin"].replace("{", "(").replace("}", ")")
        b, e = t(s["bas"]), t(s["son"])
        olaylar += [f"Dialogue: 0,{b},{e},AltCerceve,,0,0,0,,{metin}", f"Dialogue: 1,{b},{e},Alt,,0,0,0,,{metin}"]
        ad = konusan_adi(s["konusan"], ayar)
        if ad:
            etiket = tr_buyuk(ad) + "  ·  {\\i1}canlandırma"
            olaylar += [f"Dialogue: 0,{b},{e},KimCerceve,,0,0,0,,{etiket}", f"Dialogue: 1,{b},{e},Kim,,0,0,0,,{etiket}"]
    yol.write_text("\n".join([
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding", *stiller, "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *olaylar, ""]),
        encoding="utf-8")


def gorsel_hazirla(bolum, ayar, hedef):
    """Yamalar (ör. yabancı harita yazısını örtme) ve başlık yazılarını görsel kopyasına uygular."""
    hedef.mkdir(exist_ok=True)
    for kaynak in (bolum / "gorseller").glob("*.jpg"):
        ad = kaynak.stem
        yamalar = [y for y in ayar.get("yamalar", []) if y["sahne"] == ad]
        basliklar = [b for b in ayar.get("basliklar", []) if b["sahne"] == ad]
        if not yamalar and not basliklar:
            shutil.copy(kaynak, hedef / kaynak.name)
            continue
        img = Image.open(kaynak).convert("RGB")
        ciz = ImageDraw.Draw(img)
        for y in yamalar:
            x0, y0, x1, y1 = y["kutu"]
            # Kutunun hemen üstündeki şeritten zemin rengini al
            serit = img.crop((x0, max(0, y0 - 30), x1, y0)).resize((1, 1), Image.LANCZOS).getpixel((0, 0))
            ciz.rectangle(y["kutu"], fill=serit)
            font = ImageFont.truetype(FONT, y.get("boyut", 60))
            ciz.text(((x0 + x1) / 2, (y0 + y1) / 2), y["yazi"], font=font, fill=y.get("renk", "#3B2416"), anchor="mm")
        for b in basliklar:
            font = ImageFont.truetype(FONT, b.get("boyut", 200))
            orta = (img.width / 2, img.height / 2)
            ciz.text((orta[0] + 6, orta[1] + 6), b["yazi"], font=font, fill="#3B2416", anchor="mm")
            ciz.text(orta, b["yazi"], font=font, fill=b.get("renk", "#B08A1E"), anchor="mm")
        img.save(hedef / kaynak.name, quality=95)


def klip(gorsel, saniye, hareket, efektler, cikis, derinlik_yolu, tohum, taslak, grafik_adi=None, derinlik_gucu=0.6, zarf=None):
    """Sahne klibi: 2.5D derinlik kamerası + efektler (pipeline/animasyon.py) ya da kodla çizilen grafik."""
    w, h = (960, 540) if taslak else (1920, 1080)
    gecici_cikis = cikis.with_suffix(".yaziliyor.mp4")  # yarım kalan render önbelleğe girmesin
    wan = {} if grafik_adi else _wan_klipleri(gorsel)
    zincir = None if grafik_adi else _wan_zinciri(gorsel, saniye)
    if grafik_adi:
        import grafik
        grafik.render_sureli(grafik_adi, str(gecici_cikis), saniye, w, h)
    elif zincir:  # 22 Kas: devam eden tek çekim (SVI halkaları)
        import dikey_kurgu
        dikey_kurgu.render([(gorsel, saniye, efektler)], gecici_cikis, tohum, boyut=(w, h),
                           zincirler={str(gorsel): zincir})
    elif wan:  # 22 Kas: dört yatay kesitin Wan klibi hazır: sahne gerçek hareketli çekimlerle kurgulanır
        import dikey_kurgu
        dikey_kurgu.render([(gorsel, saniye, efektler)], gecici_cikis, tohum, wan, boyut=(w, h))
    else:
        import animasyon
        animasyon.render(gorsel, gecici_cikis, saniye, hareket, efektler, w, h, derinlik_yolu, tohum, derinlik_gucu, zarf)
    gecici_cikis.replace(cikis)
    return cikis.name


def _wan_klipleri(gorsel):
    """Görselin dört yatay Wan klibi ({(gorsel, kesit): klip}); hareket.json tarifi ya da klip eksikse {}."""
    import os
    import wan_klip
    if os.environ.get("WAN") == "yok":  # 26 Kas: Wan yüzleri eritti (Uzun 03); 2.5D kurgu
        return {}
    return wan_klip.hazir(gorsel, "y")


def _wan_zinciri(gorsel, saniye):
    """Devam eden çekimin yatay halkaları (hepsi hazırsa), yoksa None."""
    import os
    import wan_klip
    z = wan_klip.zincir_hazir(gorsel, "y", saniye)
    if z and os.environ.get("WAN") == "yok" and z[0].parent.name != "katman":  # katmanlı (Blender) çekim kalır
        return None
    return z


def klip_anahtari(gorsel, saniye, hareket, efektler, tohum, taslak, grafik_adi, derinlik_gucu=0.6, zarf=None):
    """Klibi etkileyen her şeyin özeti: aynıysa önceki render yeniden kullanılır."""
    import hashlib
    import canlandir
    araclar = Path(__file__).resolve().parent
    kod = "grafik.py" if grafik_adi else "animasyon.py"
    h = hashlib.sha1(Path(gorsel).read_bytes())
    h.update(json.dumps([round(saniye, 3), hareket, sorted(efektler), tohum, taslak, grafik_adi, derinlik_gucu,
                         (araclar / kod).read_text(encoding="utf-8")]).encode())
    wan_adlari = ([p.name for p in (_wan_zinciri(gorsel, saniye) or [])] or
                  sorted(p.name for p in _wan_klipleri(gorsel).values())) if not grafik_adi else []
    if wan_adlari:  # Wan kurgusu: klipler ve kurgu kodu anahtara girer
        h.update("".join(wan_adlari).encode())
        for p in (_wan_zinciri(gorsel, saniye) or []):
            if p.parent.name == "katman":  # 25 Kas: katmanlı canlandırma aynı adla yeniden basılabilir
                h.update(str(int(p.stat().st_mtime)).encode())
        h.update((araclar / "dikey_kurgu.py").read_bytes())
        return h.hexdigest()[:12]
    if not grafik_adi:
        imza = canlandir.imza(gorsel)
        if imza:  # canlandırma açık: plan, kod ve konuşma zarfı da anahtara girer
            h.update(imza.encode())
            h.update(json.dumps([round(float(v), 3) for v in (zarf or [])]).encode())
    return h.hexdigest()[:12]


def konusma_zarfi(bolum, zam, bas, saniye, konusan="Meddah"):
    """Sahne süresince kare başına konuşma şiddeti (0..1); yalnız o konuşanın ses parçalarından. Meddah'ın çenesi için."""
    import wave

    import numpy as np
    manifest = {p["dosya"]: p.get("konusan") for p in json.loads((bolum / "ses" / "manifest.json").read_text(encoding="utf-8"))}
    n = int(round(saniye * 30))
    e = np.zeros(n, np.float32)
    for p in zam["parcalar"]:
        if manifest.get(p["dosya"]) != konusan or p["baslangic"] > bas + saniye or p["baslangic"] + p["sure"] < bas:
            continue
        with wave.open(str(bolum / "ses" / p["dosya"])) as w:
            sr = w.getframerate()
            a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        for i in range(n):
            t = bas + i / 30 - p["baslangic"]
            if 0 <= t < p["sure"]:
                parca = a[int(t * sr):int(t * sr) + sr // 30]
                if len(parca):
                    e[i] = np.sqrt(np.mean(parca ** 2))
    if e.max() <= 0:
        return []
    e = np.convolve(e, [0.25, 0.5, 0.25], "same")
    return [round(float(v), 3) for v in np.clip((e - 0.01) / (np.percentile(e[e > 0], 95) - 0.01 + 1e-6), 0, 1)]


def derinlikleri_hazirla(gorseller, klasor):
    """Derinlik haritalarını tek süreçte sırayla üret (model paralel yüklenmesin), önbelleğe yaz."""
    import animasyon
    for g in gorseller:
        animasyon.derinlik(g, klasor / f"{g.stem}.png")


def sahne_isleri(bolum, ayar, zam, taslak, bitis_var):
    """Her sahne için klip işi (önbellek yolu dahil). Montaj ve Shorts aynı listeyi kullanır."""
    gecici = bolum / "cikti" / "gecici"
    hazir = gecici / "gorseller"
    gorsel_hazirla(bolum, ayar, hazir)
    ozel, efekt, grafikler = ayar.get("hareket", {}), ayar.get("efekt", {}), ayar.get("grafik", {})
    onbellek = gecici / "klipler"
    onbellek.mkdir(parents=True, exist_ok=True)
    derinlik_klasoru = bolum / "gorseller" / "derinlik"
    derinlikleri_hazirla([hazir / f"{s['sahne']}.jpg" for s in zam["sahneler"]], derinlik_klasoru)
    isler = []
    for i, s in enumerate(zam["sahneler"]):
        son = i == len(zam["sahneler"]) - 1 and not bitis_var
        hareket = ozel.get(s["sahne"], HAREKETLER[i % len(HAREKETLER)])
        gorsel, saniye = hazir / f"{s['sahne']}.jpg", s["sure"] + (0 if son else GECIS)
        guc = ayar.get("derinlik", {}).get(s["sahne"], ayar.get("derinlik_varsayilan", 0.6))
        zarf = None
        if ayar.get("canlandirma") and not grafikler.get(s["sahne"]):
            import canlandir
            plan = canlandir.plan_oku(bolum, s["sahne"])
            if plan and any(q["tur"] == "agiz" for q in plan.get("parcalar", [])):
                zarf = konusma_zarfi(bolum, zam, s["baslangic"], saniye) or None
        anahtar = klip_anahtari(gorsel, saniye, hareket, efekt.get(s["sahne"], []), i, taslak,
                                grafikler.get(s["sahne"]), guc, zarf)
        isler.append((gorsel, saniye, hareket, efekt.get(s["sahne"], []), onbellek / f"{s['sahne']}-{anahtar}.mp4",
                      derinlik_klasoru / f"{s['sahne']}.png", i, taslak, grafikler.get(s["sahne"]), guc, zarf))
    return isler


GIRIS_SURE = 5.0    # kanal girişi (sn)
# 11 Kas: GIRIS_SURE artık ESKİ açılışın süresi (1 sn siyah + logo); kayıtsız zamanlamalarda varsayılan.
# Yeni kurgular kısa açılış alır: siyah yok, logonun yazı tamamlandıktan sonraki son ~1,5 sn'si.
GIRIS_KISA = 1.5      # yeni açılış (sn)
GIRIS_KISA_BAS = 2.9  # kısa açılış, eski giriş klibinin bu saniyesinden kesilir (yazı tamam, kararma öncesi)
BITIS_SURE = 15.0   # bitiş ekranı (sn); YouTube bitiş ekranı öğeleri için en az 15 sn önerilir
SFX_ORAN = 48000


def giris_suresi(zam, ayar):
    """Bölüm videosundaki açılışın süresi (sn). Montaj bunu zamanlama.json'a 'giris' diye yazar;
    alan yoksa video eski açılışla kurgulanmıştır (5 sn). Videodan ses/görüntü kesen herkes bunu kullanmalı."""
    if zam.get("giris") is not None:
        return float(zam["giris"])
    return GIRIS_SURE if ayar.get("giris", True) else 0.0


def zamanlama_onbellekli(bolum):
    """Whisper zamanlamasını, senaryo ve ses dosyaları değişmedikçe yeniden hesaplama."""
    import hashlib
    ses = bolum / "ses"
    h = hashlib.sha1((bolum / "senaryo.md").read_bytes())
    h.update((ses / "manifest.json").read_bytes())
    for wav in sorted(ses.glob("*.wav")):
        h.update(f"{wav.name}{wav.stat().st_size}{wav.stat().st_mtime_ns}".encode())
    anahtar = h.hexdigest()
    yol = bolum / "cikti" / "zamanlama.json"
    if yol.exists():
        eski = json.loads(yol.read_text(encoding="utf-8"))
        if eski.get("anahtar") == anahtar:
            print("Zamanlama önbellekten (Whisper atlandı)")
            return eski
    zam = zamanlama(bolum)
    zam["anahtar"] = anahtar
    if yol.exists() and "giris" in eski:  # diskteki videonun açılış süresi kaybolmasın
        zam["giris"] = eski["giris"]
    yol.write_text(json.dumps(zam, ensure_ascii=False, indent=2), encoding="utf-8")
    return zam


def kanal_klibi(ad, saniye, taslak, kok, siradaki=""):
    """Kanal girişi/kapanışı: kanal/klipler altında önbellekli."""
    import hashlib
    import grafik
    klasor = kok / "kanal" / "klipler"
    klasor.mkdir(parents=True, exist_ok=True)
    kod = (Path(__file__).resolve().parent / "grafik.py").read_bytes()
    anahtar = hashlib.sha1(kod + f"{ad}{saniye:.3f}{taslak}{siradaki}".encode()).hexdigest()[:12]
    yol = klasor / f"{ad}-{anahtar}.mp4"
    if not yol.exists():
        if siradaki:
            grafik.KANAL_AYAR["siradaki"] = siradaki
        w, h = (960, 540) if taslak else (1920, 1080)
        gecici_yol = yol.with_suffix(".yaziliyor.mp4")
        grafik.render_sureli(ad, str(gecici_yol), saniye, w, h)
        gecici_yol.replace(yol)
        print(f"  {yol.name}")
    return yol


def efekt_izi_yaz(zam, ayar, giris, bitis_sure, toplam, sfx_klasor, yol):
    """montaj.json 'sfx' alanına göre efekt izini kurar. Sahne başına girdi biçimleri:
    'ad@t[:seviye]' tek sefer (sahne başından t sn sonra) | 'ad~[seviye]' sahne boyunca döngü |
    'ad*aralik[:seviye]' aralıklarla tekrar."""
    import numpy as np
    iz = np.zeros(int((toplam + 1) * SFX_ORAN), np.float32)
    sesler = {}

    def ses(ad):
        if ad not in sesler:
            if not (sfx_klasor / f"{ad}.wav").exists():  # kaldırılan/yasaklanan efekt: montajı düşürmesin
                print(f"  UYARI: sfx yok, atlandı: {ad}")
                sesler[ad] = np.zeros(1, np.float32)
                return sesler[ad]
            with wave.open(str(sfx_klasor / f"{ad}.wav")) as w:
                sesler[ad] = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        return sesler[ad]

    def koy(x, bas, seviye):
        i = int(bas * SFX_ORAN)
        if 0 <= i < len(iz):
            n = min(len(x), len(iz) - i)
            iz[i:i + n] += x[:n] * seviye

    def dongu(ad, bas, sure, seviye):
        x = ses(ad)
        n = int(sure * SFX_ORAN)
        tekrar = np.tile(x, n // len(x) + 1)[:n].copy()
        f = min(int(0.8 * SFX_ORAN), n // 3)
        tekrar[:f] *= np.linspace(0, 1, f)
        tekrar[-f:] *= np.linspace(1, 0, f)
        koy(tekrar, bas, seviye)

    if 0 < giris < GIRIS_SURE:  # kısa açılış: tek değnek vuruşu
        koy(ses("degnek"), 0.05, 0.8)
    elif giris:  # kanal girişinin sesleri
        koy(ses("sayfa"), 0.2, 0.6)
        koy(ses("degnek"), 1.0, 0.8)
        koy(ses("degnek"), 2.45, 0.8)
    for s in zam["sahneler"]:
        bas, sure = s["baslangic"] + giris, s["sure"] + GECIS
        for girdi in ayar.get("sfx", {}).get(s["sahne"], []):
            ad, seviye = girdi, 1.0
            if ":" in ad:
                ad, sv = ad.rsplit(":", 1)
                seviye = float(sv)
            if "@" in ad:
                ad, t = ad.split("@")
                koy(ses(ad), bas + float(t), seviye)
            elif "~" in ad:
                ad, sv = ad.split("~")
                dongu(ad, bas, sure, float(sv) if sv else seviye)
            elif "*" in ad:
                ad, aralik = ad.split("*")
                t = 0.3
                while t < sure - 0.3:
                    koy(ses(ad), bas + t, seviye)
                    t += float(aralik)
    iz = np.clip(iz, -1, 1)
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SFX_ORAN)
        w.writeframes((iz * 32767).astype(np.int16).tobytes())


def main():
    import oncelik
    oncelik.dusuk()  # 30 Eki: render bilgisayarı kasmasın (işçiler ve ffmpeg de devralır)
    ap = argparse.ArgumentParser()
    ap.add_argument("bolum")
    ap.add_argument("--taslak", action="store_true")
    ap.add_argument("--zamanlama", action="store_true")
    ap.add_argument("--altyazisiz", action="store_true", help="altyazıyı videoya gömme")
    # deneme: video, srt, bölüm damgaları ve ara dosyalar bu klasöre; bölümün cikti/ dosyalarına dokunulmaz
    ap.add_argument("--cikti", help="çıktı klasörü (deneme)")
    a = ap.parse_args()
    kok = Path(__file__).resolve().parent.parent
    bolum = kok / a.bolum
    cikti = Path(a.cikti).resolve() if a.cikti else bolum / "cikti"
    gecici = cikti / "gecici"
    gecici.mkdir(parents=True, exist_ok=True)
    ayar_yolu = bolum / "montaj.json"
    ayar = json.loads(ayar_yolu.read_text(encoding="utf-8")) if ayar_yolu.exists() else {}

    zam = zamanlama_onbellekli(bolum)
    # 11 Kas: yeni kurgu kısa açılışla. srt/bölüm damgaları diskteki videoya uymalı: tam render bunları
    # video bitince yeni girişle yazar; --zamanlama/--taslak diskteki videonun girişini kullanır.
    giris = GIRIS_KISA if ayar.get("giris", True) else 0.0
    ana_video = cikti / f"{bolum.name}.mp4"
    metin_giris = giris_suresi(zam, ayar) if (a.zamanlama or a.taslak) and ana_video.exists() else giris
    bitis_sure = BITIS_SURE if ayar.get("bitis", True) else 0.0

    def kaydir(g):
        # Video giriş kadar kaydığı için altyazı ve bölüm zamanları da kayar (ilk bölüm 0:00'da kalır)
        return ([{**s, "bas": s["bas"] + g, "son": s["son"] + g} for s in zam["altyazi"]],
                [{**s, "baslangic": s["baslangic"] + g} for s in zam["sahneler"]])

    def metinleri_yaz(g):
        alt, sah = kaydir(g)
        srt_yaz(alt, cikti / f"{bolum.name}.srt", ayar)
        chapter_yaz(bolum / "senaryo.md", sah, cikti / "youtube-bolumler.txt")
    kaymis_altyazi, kaymis_sahneler = kaydir(giris)
    if a.zamanlama or a.taslak:
        metinleri_yaz(metin_giris)
    ass_yol = gecici / "altyazi.ass"
    ass_yaz(kaymis_altyazi, ass_yol, ayar, kaymis_sahneler)
    print(f"Toplam ses: {zam['toplam'] / 60:.1f} dk, {len(zam['sahneler'])} sahne")
    if a.zamanlama:
        return

    # Ses: parçalar + aralarda sessizlik
    liste = gecici / "ses.txt"
    sessizlik = gecici / "ara.wav"
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", str(ARA), str(sessizlik))
    satirlar = []
    for i, p in enumerate(zam["parcalar"]):
        if i:
            satirlar.append(f"file '{sessizlik.as_posix()}'")
        satirlar.append(f"file '{(bolum / 'ses' / p['dosya']).as_posix()}'")
    liste.write_text("\n".join(satirlar), encoding="utf-8")
    anlatim = gecici / "anlatim.wav"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(liste), "-c", "copy", str(anlatim))

    # Görseller ve sahne klipleri
    isler = sahne_isleri(bolum, ayar, zam, a.taslak, bitis_sure > 0)
    sureler = [s["sure"] for s in zam["sahneler"]]
    yapilacak = [j for j in isler if not j[4].exists()]
    print(f"{len(isler)} sahne: {len(isler) - len(yapilacak)} önbellekten, {len(yapilacak)} render ediliyor...")
    if yapilacak:
        # 4 Kas: kullanıcı oyun açıkken çalışıyor; MONTAJ_ISCI ile işçi sayısı düşürülebilir (varsayılan 6).
        with ProcessPoolExecutor(max_workers=int(os.environ.get("MONTAJ_ISCI", 6))) as havuz:
            for ad in havuz.map(klip, *zip(*yapilacak)):
                print(f"  {ad}")

    # Kanal girişi ve kapanışı (ana süreçte; kapanış 'sıradaki bölüm' adını içerir)
    klipler = [j[4] for j in isler]
    on_secenek = {}  # girdi sırası -> ffmpeg girdi seçenekleri
    if giris:
        # kısa açılış: eski (önbellekli) giriş klibinin yazı tamamlandıktan sonraki kısmı; siyah açılış/kararma yok
        klipler.insert(0, kanal_klibi("kanal_giris", GIRIS_SURE + GECIS, a.taslak, kok))
        sureler.insert(0, giris)
        if giris < GIRIS_SURE:
            on_secenek[0] = ["-ss", f"{GIRIS_KISA_BAS:.3f}"]
    if bitis_sure:
        klipler.append(kanal_klibi("kanal_bitis", bitis_sure, a.taslak, kok, ayar.get("siradaki", "")))
        sureler.append(bitis_sure)
    print("Klipler hazır, birleştiriliyor...")

    # Çapraz geçişlerle birleştir (+ altyazıyı aynı kodlamada göm)
    girdiler, filtre, onceki, ofset = [], [], "[0:v]", 0.0
    for k, yol in enumerate(klipler):
        girdiler += [*on_secenek.get(k, []), "-i", str(yol)]
    for i in range(1, len(klipler)):
        ofset += sureler[i - 1]
        cikis = f"[v{i}]"
        filtre.append(f"{onceki}[{i}:v]xfade=transition=fade:duration={GECIS}:offset={ofset:.3f}{cikis}")
        onceki = cikis
    if not a.altyazisiz:
        ass_filtre = ass_yol.as_posix().replace(":", "\\:")
        filtre.append(f"{onceki}subtitles=filename='{ass_filtre}'[vs]")
        onceki = "[vs]"
    sessiz_video = gecici / "video.mp4"
    filtre_yolu = gecici / "filtre.txt"
    filtre_yolu.write_text(";\n".join(filtre), encoding="utf-8")
    # ffmpeg 7+: filtre dosyadan "-/filter_complex" ile okunur
    import animasyon
    ffmpeg(*girdiler, "-/filter_complex", str(filtre_yolu), "-map", onceki, *animasyon.kodlayici(),
           "-pix_fmt", "yuv420p", str(sessiz_video))

    # Ses: anlatım (girişten sonra başlar) + müzik + efektler; müzik ve efektler konuşmada kısılır
    toplam_video = sum(sureler)
    efekt_izi = gecici / "efektler.wav"
    efekt_izi_yaz(zam, ayar, giris, bitis_sure, toplam_video, kok / "kanal" / "sfx", efekt_izi)
    son_video = cikti / f"{bolum.name}{'-taslak' if a.taslak else ''}.mp4"
    muzik = bolum / ayar.get("muzik", "muzik.mp3")
    gecikme = int(giris * 1000)
    filtre = (f"[1:a]aresample=48000,adelay={gecikme}|{gecikme},apad=whole_dur={toplam_video:.2f},asplit=3[konusma][yan1][yan2];"
              f"[3:a]aresample=48000,volume={ayar.get('efekt_seviye', 0.5)}[e];"
              f"[e][yan2]sidechaincompress=threshold=0.02:ratio=6:attack=30:release=600[ed];")
    if muzik.exists():
        filtre += (f"[2:a]aresample=48000,volume={ayar.get('muzik_seviye', 0.22)},"
                   f"afade=t=in:d=1.5,afade=t=out:st={toplam_video - 4:.2f}:d=4[m];"
                   f"[m][yan1]sidechaincompress=threshold=0.02:ratio=7:attack=30:release=700[md];"
                   f"[konusma][md][ed]amix=inputs=3:duration=first:normalize=0,{SES_NORMAL}[a]")
        muzik_girdisi = ["-stream_loop", "-1", "-i", str(muzik)]
    else:
        filtre += f"[yan1]anullsink;[konusma][ed]amix=inputs=2:duration=first:normalize=0,{SES_NORMAL}[a]"
        muzik_girdisi = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono"]
    ffmpeg("-i", str(sessiz_video), "-i", str(anlatim), *muzik_girdisi, "-i", str(efekt_izi),
           "-filter_complex", filtre, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "192k", "-t", f"{toplam_video:.2f}", str(son_video))
    if not a.taslak:
        # video hazır: srt/bölüm damgaları ve açılış süresi bu videoya göre (Shorts/kesitler 'giris'i okur)
        metinleri_yaz(giris)
        zam["giris"] = giris
        zam_yol = (cikti if a.cikti else bolum / "cikti") / "zamanlama.json"
        zam_yol.write_text(json.dumps(zam, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Bitti: {son_video}")


if __name__ == "__main__":
    main()
