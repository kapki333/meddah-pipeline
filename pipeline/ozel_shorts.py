"""Özel Shorts: döngülü senaryo (risk → büyük soru → ters köşe → yeniden kanca) + Shorts anlatıcısı + bölüm görselleri.

Bölüm videosundan kesilmez; senaryo kanal/ozel-shorts/<ad>.json'dan gelir, ses Gemini 2.5 ile (bölümlerin 3.1 kotasından ayrı).
Çıktı: kanal/ozel-shorts/cikti/<ad>.mp4 (YouTube son kartı), <ad>-ig.mp4 (Instagram/TikTok son kartı), <ad>.kapak.jpg

Senaryo dosyası:
  {"ad": "acik-kapi", "anlatici": "leyla", "baslik": "...", "hook": "...", "yt_baslik": "...", "ilgili": "12",
   "kapak": {"yazi": "AÇIK|*UNUTULAN KAPI", "gorsel": "bolumler/12-son-gece/gorseller/S34.jpg"},
   "satirlar": [{"metin": "...", "gorsel": "bolumler/12-son-gece/gorseller/S11.jpg"}, ...]}

Kullanım: python pipeline/ozel_shorts.py kanal/ozel-shorts/acik-kapi.json
"""
import difflib
import re
import shutil
import json
import os
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "pipeline"))
import montaj  # noqa: E402
import tts  # noqa: E402
from shorts import GH, GW, SON_KART, SON_KART_IG, SON_KART_SHORTS, ass_yaz, on_plan, secenek  # noqa: E402

CIKTI = KOK / "kanal" / "ozel-shorts" / "cikti"
# deneme (--cikti KLASOR): mp4/kapak, ara dosyalar ve görüntü önbelleği oraya; ses ve hizalama CIKTI'den okunur
DENEME = Path(secenek("--cikti")).resolve() if secenek("--cikti") else None
GECIS = 0.4
SON_BEKLE = 3.2   # anlatım bittikten sonra son kart için
HOOK_SURE = 2.6
MUZIK = KOK / "bolumler" / "12-son-gece" / "muzik.mp3"

# Shorts anlatıcıları (21-24 Ekim 2026, kullanıcı onayı): kadın ve erkek, hangisi tutarsa
ANLATICI = {
    "leyla": {"ad": "Kâtibe Leyla", "ses": "Sulafat",
              "stil": "Sen meddahın defterini tutan, olgun ve sıcak sesli bir kâtibesin. Bir sırrı paylaşır gibi, merak "
                      "uyandıran, akıcı ve canlı bir tonla anlat; soru cümlelerinde ve ters köşelerde kısa duraklar ver."},
    # Instagram "Tam Hikâye" Reels'leri (25 Ekim, kullanıcı: Instagram'da kanalın sesi Meddah Efendi olsun). Bölümlerle
    # aynı ses, aynı model ve aynı tarif: 2.5 aynı ses adıyla bile farklı tınlıyordu ("bizim meddah değil sanki").
    # 3.1 bölümlerle aynı günlük kotayı kullanır (her Reels 1 istek).
    "meddah": {"ad": "Meddah Efendi", "ses": "Rasalgethi", "model": tts.MODEL, "stil": tts.STIL["Meddah"].rstrip(":")},
    "necip": {"ad": "Sahaf Necip", "ses": "Charon",
              "stil": "Sen yaşını başını almış, tok ve derin sesli eski bir sahafsın. Eski bir kitapta bulduğun şaşırtıcı "
                      "bir şeyi anlatır gibi, sakin ama merak uyandıran, akıcı bir tonla, ara vermeden anlat."},
}


def ffmpeg(*a):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *a], check=True)


def sure(yol):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)],
                                capture_output=True, text=True).stdout.strip())


BIRLER = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
ONLAR = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]


def sayi_yazi(n):
    """0-9999 arası sayıyı Türkçe yazıya çevirir (1389 -> bin üç yüz seksen dokuz)."""
    if n == 0:
        return "sıfır"
    s = []
    b, n = divmod(n, 1000)
    if b:
        s.append("bin" if b == 1 else f"{BIRLER[b]} bin")
    y, n = divmod(n, 100)
    if y:
        s.append("yüz" if y == 1 else f"{BIRLER[y]} yüz")
    o, n = divmod(n, 10)
    s += [x for x in (ONLAR[o], BIRLER[n]) if x]
    return " ".join(s)


def bulunma_eki(n):
    """Sayının bulunma eki: 6'da, 7'de, 13'te, 40'ta (son okunan basamağa göre)."""
    birler = {1: "de", 2: "de", 3: "te", 4: "te", 5: "te", 6: "da", 7: "de", 8: "de", 9: "da"}
    onlar = {1: "da", 2: "de", 3: "da", 4: "ta", 5: "de", 6: "ta", 7: "te", 8: "de", 9: "da"}
    return birler[n % 10] if n % 10 else onlar.get(n // 10 % 10, "de")


def okunur(metin):
    """TTS için: rakamla yazılmış sayılar yazıya ("1389" bazen "389" okunuyordu, 25 Eki). Ekler korunur: 1453'te -> ...üç'te."""
    return re.sub(r"(?<![\d.,])\d{1,4}(?![\d.,]?\d)", lambda m: sayi_yazi(int(m.group())), metin)


def seslendir(cfg, wav):
    """2.5 bazen bozuk ses üretir (24 Ekim: 50 sn'lik metin için 11 dk, uzun sessizlikler). Süre beklenenin çok
    üstündeyse dosya bozuk/ altına alınır ve bir kez daha denenir."""
    a = ANLATICI[cfg["anlatici"]]
    metin = okunur(" ".join(s["metin"] for s in cfg["satirlar"]).replace("*", ""))
    ust_sinir = len(metin.split()) / 1.6 + 12  # Türkçe anlatım ~2-2.5 kelime/sn; bol pay
    if wav.exists() and sure(wav) <= ust_sinir:  # yeniden render (son kart vb.): kotayı harcama; sesi yenilemek için wav'ı sil
        print(f"  ses hazır: {wav.name}")
        return
    # ön kontrol (pipeline/on_kontrol.py): metin hatası ses kotası harcanmadan yakalansın (28 Eki)
    from on_kontrol import denetle
    bulgu = denetle(cfg)
    for s, m in bulgu:
        print(f"  ön kontrol [{s}] {m}")
    if any(s == "hata" for s, _ in bulgu):
        sys.exit(f"Ön kontrol hatası: {cfg['ad']} seslendirilmedi (kota harcanmadı). Senaryoyu düzelt.")
    from google import genai
    istemci = genai.Client(api_key=tts.anahtar())
    for deneme in range(2):
        tts.seslendir(istemci, metin, a["ses"], a["stil"] + tts.OLCU + " Anlat:", wav, model=a.get("model", tts.MODEL_KARAKTER))
        s = sure(wav)
        if s <= ust_sinir:
            return
        bozuk = wav.parent / "bozuk"
        bozuk.mkdir(exist_ok=True)
        wav.replace(bozuk / f"{wav.stem}-{deneme}.wav")
        print(f"  ses bozuk çıktı ({s:.0f} sn > {ust_sinir:.0f} sn), yeniden deneniyor")
    sys.exit("Ses iki denemede de bozuk çıktı; yarın ya da başka bir sesle dene.")


def hizala(cfg, wav):
    """Senaryo kelimelerinin zamanları (faster-whisper + difflib, montaj.py ile aynı yöntem)."""
    # Whisper sonucu sesin kendisine bağlı: ses değişmedikçe önbellekten (28 Eki; yeniden render hızlansın)
    st = wav.stat()
    hiza = CIKTI / "onbellek" / f"{wav.stem}.hiza.json"
    kayit = json.loads(hiza.read_text(encoding="utf-8")) if hiza.exists() else {}
    if kayit.get("imza") == [st.st_size, int(st.st_mtime)]:
        w = [tuple(x) for x in kayit["w"]]
    else:
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8")
        parcalar, _ = model.transcribe(str(wav), language="tr", word_timestamps=True)
        w = [(montaj.normal(x.word), x.start, x.end) for seg in parcalar for x in seg.words]
        hiza.parent.mkdir(exist_ok=True)
        hiza.write_text(json.dumps({"imza": [st.st_size, int(st.st_mtime)], "w": w}, ensure_ascii=False), encoding="utf-8")
    kelimeler = [(i, k) for i, s in enumerate(cfg["satirlar"]) for k in s["metin"].split()]
    a, b = [montaj.normal(k.replace("*", "")) for _, k in kelimeler], [x[0] for x in w]
    eslesme = {}
    for blok in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for j in range(blok.size):
            eslesme[blok.a + j] = blok.b + j
    print(f"Hizalama: {len(eslesme)}/{len(a)}")

    def zaman(i, uc):
        for d in range(len(a)):
            for k in ((i - d, i + d) if uc == 1 else (i + d, i - d)):
                if k in eslesme:
                    return w[eslesme[k]][uc]
        return 0.0
    return kelimeler, zaman


def main():
    import oncelik
    oncelik.dusuk()  # 30 Eki: render bilgisayarı kasmasın (işçiler ve ffmpeg de devralır)
    yol = KOK / sys.argv[1]
    cfg = json.loads(yol.read_text(encoding="utf-8"))
    ad = cfg["ad"]
    CIKTI.mkdir(parents=True, exist_ok=True)
    yer = DENEME or CIKTI  # çıktıların yazıldığı klasör
    gecici = yer / "gecici" / ad
    # ara klipler her seferinde sıfırdan: önbellek yalnız dosya adına bakıyordu; ses yeniden üretilince (süreler değişir)
    # ya da render yarıda kesilince eski/eksik klipler kullanılıp görüntü 11. sn'de bitti (26 Eki, tam-11)
    if gecici.exists():
        shutil.rmtree(gecici)
    gecici.mkdir(parents=True, exist_ok=True)
    wav = CIKTI / f"{ad}.wav"
    if DENEME:  # denemede seslendirme (kota) yok: hazır ses şart
        if not wav.exists():
            sys.exit(f"Deneme: hazır ses yok: {wav}")
    else:
        seslendir(cfg, wav)
    ses_sure = sure(wav)
    kelimeler, zaman = hizala(cfg, wav)

    # Altyazı satırları (en çok ~38 karakter, cümle sonunda kır) ve görsel geçiş zamanları
    satirlar, mevcut, acik = [], [], False
    for j, (_, k) in enumerate(kelimeler):
        mevcut.append(j)
        metin = " ".join(kelimeler[x][1] for x in mevcut)
        if len(metin.replace("*", "")) > 38 or k.rstrip("*")[-1:] in tuple(".?!:") or j == len(kelimeler) - 1:
            # iki satıra bölünen vurgu: bu satırda kapat, sonrakinde yeniden aç (yoksa "*" ekranda kalır)
            if acik:
                metin = "*" + metin
            acik = metin.count("*") % 2 == 1
            if acik:
                metin += "*"
            metin = re.sub(r"\*([^*]+)\*", r"⟦\1⟧", metin)  # vurgu: ass yazıldıktan sonra renge çevrilir
            satirlar.append({"metin": metin, "konusan": "Meddah", "bas": zaman(mevcut[0], 1), "son": zaman(mevcut[-1], 2)})
            mevcut = []
    satirlar = montaj.zamanlari_duzelt(satirlar)
    toplam = ses_sure + SON_BEKLE
    gruplar, satir_bas = [], []  # (görsel, başlangıç, efektler); her senaryo satırının başlangıcı
    for i, s in enumerate(cfg["satirlar"]):
        bas = 0.0 if i == 0 else zaman(next(j for j, (si, _) in enumerate(kelimeler) if si == i), 1) - 0.15
        satir_bas.append(max(0.0, bas))
        if not gruplar or gruplar[-1][0] != s["gorsel"]:
            gruplar.append((s["gorsel"], max(0.0, bas), tuple(s.get("efekt", []))))
    sureler = [(gruplar[i + 1][1] if i + 1 < len(gruplar) else toplam) - g[1] for i, g in enumerate(gruplar)]

    # Her görsel: bulanık tam ekran arka plan + ortada yavaşça yakınlaşan net görsel (Shorts düzeniyle aynı)
    # Kamera hareketi bölüm videolarıyla aynı (animasyon.render: alt piksel, akıcı). ffmpeg zoompan kareleri tam
    # piksele yuvarladığı için görüntü titriyordu (24 Ekim, kullanıcı fark etti).
    import animasyon
    # Görüntü katmanı önbelleği (28 Eki): yazı, son kart, müzik değişince görüntü yeniden basılmaz. Anahtar; görseller
    # (dosya boyutu/zamanı), efektler ve süreler: ses değişirse süreler de değişir, eski görüntü kullanılmaz.
    import hashlib

    import canlandir
    # "on1350": 11 Kas yeni dikey düzen; eski şerit düzenli önbellek kullanılmasın
    # 21 Kas: dikey kurgu (pipeline/dikey_kurgu.py): tam ekran, çekimlere bölünmüş, sallanmasız. KURGU=eski ile eski düzen.
    yeni_kurgu = os.environ.get("KURGU", "dikey") != "eski"
    import wan_klip  # 22 Kas: "hareket" tarifli satırların hazır Wan klipleri (gerçek hareket)
    wan = wan_klip.klipler(cfg) if yeni_kurgu else {}
    zincir = {}  # 22 Kas: devam eden tek çekim (SVI halkaları) kesitlerden önce gelir
    if yeni_kurgu:
        for (g, _, _), sr in zip(gruplar, sureler):
            satir = next(x for x in cfg["satirlar"] if x["gorsel"] == g)
            z = wan_klip.zincir_hazir(KOK / g, "d", sr, satir)
            if z:
                zincir[str(KOK / g)] = z
    imza = json.dumps([GW, GH, GECIS, round(toplam, 2), "kurgu2" if yeni_kurgu else "on1350",
                       [(g, list(e), round(s, 2), (KOK / g).stat().st_size, int((KOK / g).stat().st_mtime))
                        for (g, _, e), s in zip(gruplar, sureler)]])
    imza += "".join(canlandir.imza(KOK / g) for g, _, _ in gruplar)
    imza += "".join(sorted(p.name for p in wan.values())) + "".join(p.name for z in zincir.values() for p in z)  # 30 Eki: bölümde canlandırma açılınca yeniden basılır
    onbellek = yer / "onbellek" / f"{ad}-{hashlib.sha1(imza.encode()).hexdigest()[:12]}.mp4"
    hareketler = ["yakinlas", "sola_kay", "uzaklas", "saga_kay", "yukari_yakinlas"]
    klipler = []
    if yeni_kurgu and not onbellek.exists():
        import dikey_kurgu
        dikey_kurgu.render([(KOK / g, sr, e) for (g, _, e), sr in zip(gruplar, sureler)], gecici / "goruntu.mp4",
                           klipler=wan, zincirler=zincir)
    for i, ((gorsel, _, efekt), sr) in enumerate(zip(gruplar, sureler)):
        if onbellek.exists() or yeni_kurgu:
            break
        on = gecici / f"{i:02d}.on.mp4"
        if not on.exists():
            # 11 Kas: ön plan 1920x1080 basılır, sonra 1350'ye büyütülüp kaydırılır (shorts.on_plan; eskisi 1080x608 şeritti)
            animasyon.render(KOK / gorsel, on, sr + GECIS, hareketler[i % len(hareketler)], efekt, 1920, 1080,  # 1080x608: yükseklik çift olmalı (x264)
                             gecici / f"{i:02d}.derinlik.png", i, 0.3)
        klip = gecici / f"{i:02d}.mp4"
        t0 = gruplar[i][1] - GECIS / 2 if i else 0.0  # klibin birleşik videodaki başlangıcı: kaydırma kesintisiz
        ffmpeg("-loop", "1", "-i", str(KOK / gorsel), "-i", str(on), "-filter_complex",
               f"[0:v]scale={GW}:{GH}:force_original_aspect_ratio=increase,crop={GW}:{GH},gblur=sigma=28,"
               f"eq=brightness=-0.18:saturation=0.8[arka];[1:v]{on_plan(max(0.0, t0))}[on];"
               f"[arka][on]overlay=0:(H-h)/2-40:shortest=1,setpts=PTS-STARTPTS[v]",
               "-map", "[v]", "-t", f"{sr + GECIS:.3f}", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
               "-crf", "18", "-pix_fmt", "yuv420p", str(klip))
        klipler.append(klip)
    birlesik = gecici / "goruntu.mp4"
    if onbellek.exists():
        birlesik = onbellek
        print(f"  görüntü önbellekten: {onbellek.name}")
    elif yeni_kurgu:
        pass  # goruntu.mp4 dikey_kurgu ile basıldı
    elif len(klipler) == 1:
        birlesik = klipler[0]
    else:
        girdiler, filtre, onceki, ofset = [], [], "[0:v]", 0.0
        for k in klipler:
            girdiler += ["-i", str(k)]
        for i in range(1, len(klipler)):
            ofset += sureler[i - 1]
            filtre.append(f"{onceki}[{i}:v]xfade=transition=fade:duration={GECIS}:offset={ofset - GECIS / 2:.3f}[x{i}]")
            onceki = f"[x{i}]"
        ffmpeg(*girdiler, "-filter_complex", ";".join(filtre), "-map", onceki, "-t", f"{toplam:.3f}",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(birlesik))
    if not onbellek.exists():
        onbellek.parent.mkdir(exist_ok=True)
        for eski in onbellek.parent.glob(f"{ad}-*.mp4"):  # bu Shorts'un eski görüntüleri
            eski.unlink()
        shutil.copy2(birlesik, onbellek)

    # Altyazı + başlık + kanca + son kart (YouTube ve Instagram sürümü), ses: anlatım + alçak müzik
    a = ANLATICI[cfg["anlatici"]]
    import animasyon
    # Damga: "Rivayet muhtelif" / "Kayıtlara göre" ile başlayan satırda kanalın kırmızı damgası (kapaklardaki gibi)
    def ass_t(x):
        return f"{int(x // 3600)}:{int(x % 3600 // 60):02d}:{x % 60:05.2f}"
    damgalar = []
    for i, s in enumerate(cfg["satirlar"]):
        sade = s["metin"].replace("*", "")
        # yalnız rivayet damgalanır; "Kayıtlara göre" damgası sık tekrarda tik gibi duruyordu (izleyici geri bildirimi, 24 Eki)
        etiket = "RİVAYET" if sade.startswith("Rivayet") else None
        if etiket:
            t0 = satir_bas[i] + 0.15
            damgalar.append(f"Dialogue: 6,{ass_t(t0)},{ass_t(t0 + 2.2)},Damga,,0,0,0,,"
                            r"{\pos(800,690)\frz12\fscx140\fscy140\t(0,160,\fscx100\fscy100)\fad(0,350)}" + etiket)
    # damga: parşömen kutu içinde bordo yazı (yalnız kırmızı yazı okunmuyordu, 25 Eki)
    damga_stil = ("Style: Damga,Impact,80,&H002B2BC8,&H000000FF,&H20BADEEC,&H00000000,0,0,0,0,100,100,4,0,3,16,0,5,0,0,0,1")
    # Ses efektleri: görsel değişiminde defter sayfası, satırda istenen efekt (top, kapı, kılıç...) · 0.25
    sfx = [(KOK / "kanal" / "sfx" / "sayfa.wav", g[1], 0.18) for g in gruplar[1:]]
    sfx += [(KOK / "kanal" / "sfx" / f"{s['sfx']}.wav", satir_bas[i], 0.25) for i, s in enumerate(cfg["satirlar"]) if s.get("sfx")]
    sfx = [x for x in sfx if x[0].exists()]
    # "tam" hikâye kendi içinde biter: Instagram son kartı eksiklik hissi vermesin
    # Instagram sürümü kendi içinde biter: YouTube'a yönlendirme yok, takip çağrısı (25 Eki)
    kart_ig = "Takipte kalın · Meddahın Defteri"
    # YouTube'daki Tam Hikâye: uzun bölüme yönlendirir (28 Eki, kullanıcı: "uzun hikâye defterde")
    kart_yt = SON_KART.replace("Tam bölüm:", "Uzun hikâye defterde:") if cfg.get("tur") == "tam" else SON_KART
    # 8 Kas (kullanıcı onayı): Leyla özeli bölümünü adıyla göstersin ("İlgili video" bağlantısı o bölüm)
    if cfg.get("tur") != "tam" and cfg.get("ilgili"):
        from durum import YAYIN_SIRASI
        if cfg["ilgili"] in YAYIN_SIRASI:
            rozet = YAYIN_SIRASI.index(cfg["ilgili"]) + 1
            kart_yt = SON_KART.replace("Tam bölüm: alttaki bağlantıda", f"Tamamı Bölüm {rozet}'{bulunma_eki(rozet)}\\Nalttaki bağlantıda")
    # 7 Ara: ilgili bölümün uzun videosu yayınlanmayacaksa (durum.uzun_var) bölüme yönlendirme yok
    from durum import uzun_var
    if cfg.get("ilgili") and not uzun_var(cfg["ilgili"]):
        kart_yt = SON_KART_SHORTS
    # 9 Ara: YouTube'da artık yalnız kendi içinde biten hikâyeler; "tamamı bölümde" eksiklik hissi verir (kullanıcı:
    # "ne anlatıyor anlamadım"). Fragman dışında hepsi abone çağrısıyla biter.
    if cfg.get("tur") != "fragman":
        kart_yt = SON_KART_SHORTS
    for sonek, kart in (("", kart_yt), ("-ig", kart_ig)):
        ass = gecici / f"alt{sonek}.ass"
        ass_yaz(ass, cfg["baslik"], satirlar, toplam, {}, cfg.get("hook"), HOOK_SURE)
        icerik = ass.read_text(encoding="utf-8").replace(",Meddahın Defteri", f",{a['ad']} anlatıyor · Meddahın Defteri")
        # vurgu kelimeleri: bordo-kırmızı (üst katmanda); alt (kenar) katmanında işaretsiz
        icerik = "\n".join(re.sub(r"⟦([^⟧]+)⟧", r"{\\c&H2B2BC8&}\1{\\c}", l) if ",Alt,," in l else l.replace("⟦", "").replace("⟧", "")
                           for l in icerik.splitlines())
        # splitlines/join sondaki satır sonunu yutar: damgalar son kart satırına yapışmasın diye önce "\n"
        icerik = icerik.replace("\n\n[Events]", f"\n{damga_stil}\n\n[Events]").rstrip("\n") + "\n" + "\n".join(damgalar) + "\n"
        ass.write_text(icerik.replace(SON_KART, kart), encoding="utf-8")
        ass_f = ass.as_posix().replace(":", "\\:")
        # müzik: senaryodaki "muzik" (kanal/muzik/<ad>.mp3) > ilgili bölümün müziği > eski ortak müzik
        mz = MUZIK
        if cfg.get("muzik"):
            mz = KOK / "kanal" / "muzik" / f"{cfg['muzik']}.mp3"
        elif cfg.get("ilgili"):
            b = next((KOK / "bolumler").glob(f"{cfg['ilgili']}-*"), None)
            if b:
                mz = (b / json.loads((b / "montaj.json").read_text(encoding="utf-8")).get("muzik", "muzik.mp3")).resolve()
        muzik = ["-stream_loop", "-1", "-i", str(mz)] if mz.exists() else []
        ek_girdi, ek_filtre, ek_etiket = [], [], []
        for k, (dosya, t0, ses) in enumerate(sfx):
            n = 2 + (1 if muzik else 0) + k
            ek_girdi += ["-i", str(dosya)]
            # en çok 2,5 sn, sonu yumuşak: 12 sn'lik ortam sesleri (kalabalık, rüzgâr) arkada yağmur gibi uğulduyordu (25 Eki)
            ek_filtre.append(f"[{n}:a]atrim=0:2.5,afade=t=out:st=1.7:d=0.8,volume={ses},"
                             f"adelay={int(t0 * 1000)}|{int(t0 * 1000)}[e{k}]")
            ek_etiket.append(f"[e{k}]")
        katman = ["[an]"] + (["[mz]"] if muzik else []) + ek_etiket
        ses_filtre = ";".join([f"[1:a]apad=pad_dur={SON_BEKLE}[an]"]
                              + ([f"[2:a]volume=0.12,afade=t=out:st={toplam - 1.5:.2f}:d=1.5[mz]"] if muzik else [])
                              + ek_filtre + [f"{''.join(katman)}amix=inputs={len(katman)}:duration=first:normalize=0[a]"])
        ffmpeg("-i", str(birlesik), "-i", str(wav), *muzik, *ek_girdi, "-filter_complex",
               f"[0:v]subtitles=filename='{ass_f}'[v];{ses_filtre}", "-map", "[v]", "-map", "[a]",
               "-t", f"{toplam:.3f}", *animasyon.kodlayici(), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
               str(yer / f"{ad}{sonek}.mp4"))
    import shorts_kapak
    # 11 Kas: kapak varsayılan "tam" dikey kalıp; eskisi KAPAK_STIL=defter. Yalnız kapak: shorts_kapak.py --ozel <json>
    shorts_kapak.ozel_kapak(cfg, yer / f"{ad}.kapak.jpg")
    print(f"{ad}: {toplam:.0f} sn · {a['ad']} · {yer}")


if __name__ == "__main__":
    main()
