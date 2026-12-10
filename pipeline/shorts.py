"""Bölümden dikey Shorts üretir (1080x1920): önbellekteki sahne klipleri + bölümün son ses karışımı.

Kullanım: python pipeline/shorts.py bolumler/12-son-gece
montaj.json içinde:
  "shorts": [{"ad": "gemiler", "baslik": "Gemiler karadan nasıl yürüdü?", "sahneler": ["S13", "S14", "S15"]}]
Önce montaj.py çalışmış olmalı (klipler, zamanlama ve bölüm videosu hazır).
Çıktı: cikti/shorts/<ad>.mp4
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import montaj  # noqa: E402
from montaj import GECIS, ffmpeg, konusan_adi, tr_buyuk  # noqa: E402

GW, GH = 1080, 1920
# 11 Kas (kullanıcı onayı): görsel ortada dar şerit değil, 1350 yüksekliğe büyür ve yavaşça yatay kayar
# (eski şeritte izleyicinin %59'u kaydırıp geçiyordu). Bulanık arka plan ve overlay konumu aynı.
ON_H = 1350


def on_plan(t0=0.0):
    """Dikey ön plan filtresi (16:9 girdi): 1350'ye büyüt, 1080 genişlikte 16 sn'lik gidiş-dönüşle kaydır.
    t0: bu klibin videodaki başlangıcı (klip klip işlenen özel Shorts'ta kaydırma kesintisiz sürsün)."""
    t = f"(t+{t0:.3f})" if t0 else "t"
    return f"scale=-2:{ON_H},crop={GW}:{ON_H}:x='(iw-{GW})*(0.5-0.42*cos(2*PI*{t}/16))':y=0"


def dikey_goruntu(bolum, ayar, parcalar, cikis):
    """22 Kas: sallanan şerit (on_plan) yerine tam ekran dikey kurgu (dikey_kurgu). Görselin dört dikey Wan klibi
    hazırsa çekimler gerçek hareketli, değilse sabit kesitler. parcalar: [(sahne, saniye)].
    Dönen: Wan klibi eksik sahneler (KURGU=eski ile eski şerit düzeni)."""
    import dikey_kurgu
    import wan_klip
    gruplar, klipler, eksik = [], {}, []
    # 27 Kas, kullanıcı (Kayıp Kabir: "sadece bi adamın fotosu var"): hareket kalkınca tek görsel 10-50 sn duruyordu.
    # montaj.json "ek_gorsel": {"S21": [[0, "S21"], [7.3, "S21b"], ...]}: sahne içinde saniyeye göre ek görseller (Shorts).
    ek = ayar.get("ek_gorsel", {})
    acik = []
    for parca in parcalar:
        sahne, sn = parca[0], parca[1]
        # 1 Ara: kanca parçası sahnenin ortasından başlar (3. öğe: sahne içi başlangıç sn). Ofset yokken ek görsel
        # saniyeleri kanca süresini aşıyor, süre eksi çıkıp görüntü sesten kısa kalıyordu (kazan-ve-kasik, sultanin-ressami).
        of = parca[2] if len(parca) > 2 else 0.0
        if sahne not in ek:
            acik.append((sahne, sn, sahne))
            continue
        liste = ek[sahne]
        # henüz üretilmemiş ek görsel (Gemini sınırı) atlanır, süresi önceki görsele kalır
        liste = [x for x in liste if x[1] == sahne or (bolum / "gorseller" / f"{x[1]}.jpg").exists()] or [[0, sahne]]
        if liste[0][0] > 0:
            liste = [[0, sahne]] + liste
        for i, (t0, ad) in enumerate(liste):
            t1 = liste[i + 1][0] if i + 1 < len(liste) else of + sn
            a, b = max(t0, of), min(t1, of + sn)
            if b > a:
                acik.append((ad, b - a, sahne))
    for sahne, sn, ana in acik:
        g = bolum / "cikti" / "gecici" / "gorseller" / f"{sahne}.jpg"  # montajın yamalı kopyası
        asil = bolum / "gorseller" / f"{sahne}.jpg"
        if not g.exists() or (asil.exists() and asil.stat().st_mtime > g.stat().st_mtime):  # 26 Kas: düzeltilen görsel eski kopyaya yenilmesin
            g = asil
        if gruplar and gruplar[-1][0] == g:
            gruplar[-1][1] += sn
            continue
        gruplar.append([g, sn, tuple(ayar.get("efekt", {}).get(ana, []))])
    zincirler = {}
    for g, sn, _ in gruplar:
        z = wan_klip.zincir_hazir(g, "d", sn)  # 22 Kas: önce devam eden tek çekim
        if z:
            zincirler[str(g)] = z
            continue
        k = wan_klip.hazir(g, "d")
        klipler.update(k)
        if not k:
            eksik.append(g.stem)
    dikey_kurgu.render([tuple(x) for x in gruplar], cikis, klipler=klipler, zincirler=zincirler)
    return eksik


def yeni_kurgu():
    import os
    return os.environ.get("KURGU", "dikey") != "eski"


def secenek(ad):
    """Komut satırında '--ad DEGER' (yoksa None)."""
    return sys.argv[sys.argv.index(ad) + 1] if ad in sys.argv[:-1] else None


# 28 Eki: Shorts çok izleniyor ama aboneye dönmüyor (18 bin izlenme / 27 abone): son karta abonelik çağrısı
SON_KART = "Tam bölüm: alttaki bağlantıda\\NYeni sayfalar için abone olun"
SON_KART_IG = "Bölümün tamamı YouTube'da"
# 7 Ara: uzun videosu olmayan bölümlerin (durum.uzun_var) Shorts'u tam bölüme yönlendirmez
SON_KART_SHORTS = "Defterde her gün yeni sayfa\\NAbone olun"


def son_kart_duzelt(ass, no):
    """Uzun videosu yayınlanmayacak bölümde son karttaki 'Tam bölüm' yönlendirmesini kaldırır."""
    from durum import uzun_var
    if not uzun_var(no):
        ass.write_text(ass.read_text(encoding="utf-8").replace(SON_KART, SON_KART_SHORTS), encoding="utf-8")


def ass_yaz(yol, baslik, satirlar, sure, ayar, hook_yazi=None, hook_sure=0.0):
    parsomen, altin, kontur, bordo = (236, 222, 186), (201, 162, 39), (26, 20, 16), (122, 31, 43)
    r = montaj.ass_renk
    stil = ("Style: {ad},Georgia,{boyut},{yazi},&H000000FF,{kutu},&H00000000,-1,{italik},0,0,100,100,0,0,3,"
            "{kalinlik},0,{hiza},70,70,{v},1")
    # 11 Kas: başlık 250 -> 190, kanal adı 150 -> 120: büyüyen görselin üstü (y=245) ve başlar daha az örtülsün
    stiller = [
        stil.format(ad="BasC", boyut=60, yazi=r(altin), kutu=r(altin), kalinlik=15, hiza=8, v=190, italik=0),
        stil.format(ad="Bas", boyut=60, yazi=r(kontur), kutu=r(parsomen), kalinlik=11, hiza=8, v=190, italik=0),
        stil.format(ad="Kanal", boyut=36, yazi=r(parsomen), kutu="&HFF000000", kalinlik=0, hiza=8, v=120, italik=-1),
        stil.format(ad="AltC", boyut=58, yazi=r(altin), kutu=r(altin), kalinlik=14, hiza=2, v=470, italik=0),
        stil.format(ad="Alt", boyut=58, yazi=r(kontur), kutu=r(parsomen, 0x10), kalinlik=10, hiza=2, v=470, italik=0),
        stil.format(ad="KimC", boyut=38, yazi=r(altin), kutu=r(altin), kalinlik=11, hiza=2, v=590, italik=0),
        stil.format(ad="Kim", boyut=38, yazi=r(parsomen), kutu=r(bordo), kalinlik=8, hiza=2, v=590, italik=0),
        stil.format(ad="HookC", boyut=84, yazi=r(altin), kutu=r(altin), kalinlik=20, hiza=5, v=0, italik=0),
        stil.format(ad="Hook", boyut=84, yazi=r(kontur), kutu=r(parsomen), kalinlik=15, hiza=5, v=0, italik=0),
    ]

    def t(s):
        cs = int(round(max(0, s) * 100))
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"
    son = t(sure)
    hb = t(hook_sure)
    olay = [f"Dialogue: 0,{hb},{son},BasC,,0,0,0,,{baslik}", f"Dialogue: 1,{hb},{son},Bas,,0,0,0,,{baslik}",
            f"Dialogue: 0,0:00:00.00,{son},Kanal,,0,0,0,,Meddahın Defteri"]
    if hook_yazi:  # ilk saniyeler: ekranın ortasında iri, hafif büyüyerek giren hook
        efekt = "{\\fscx80\\fscy80\\t(0,250,\\fscx100\\fscy100)}"
        olay += [f"Dialogue: 4,0:00:00.00,{hb},HookC,,0,0,0,,{efekt}{hook_yazi}",
                 f"Dialogue: 5,0:00:00.00,{hb},Hook,,0,0,0,,{efekt}{hook_yazi}"]
    for s in satirlar:
        b, e = t(s["bas"]), t(s["son"])
        metin = s["metin"].replace("{", "(").replace("}", ")")
        olay += [f"Dialogue: 0,{b},{e},AltC,,0,0,0,,{metin}", f"Dialogue: 1,{b},{e},Alt,,0,0,0,,{metin}"]
        ad = konusan_adi(s["konusan"], ayar)
        if ad:
            etiket = tr_buyuk(ad) + "  ·  {\\i1}canlandırma"
            olay += [f"Dialogue: 0,{b},{e},KimC,,0,0,0,,{etiket}", f"Dialogue: 1,{b},{e},Kim,,0,0,0,,{etiket}"]
    # Son 3 saniye: tam bölüme yönlendirme. Shorts ekranında "İlgili video" bağlantısı altta çıkar;
    # izleyiciye nereye dokunacağını söyler (20 Ekim verisi: Shorts izleniyor ama uzun videoya geçiş çok az)
    son_kart = SON_KART
    olay += [f"Dialogue: 2,{t(sure - 3.0)},{son},AltC,,0,0,0,,{son_kart}",
             f"Dialogue: 3,{t(sure - 3.0)},{son},Alt,,0,0,0,,{son_kart}"]
    yol.write_text("\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {GW}", f"PlayResY: {GH}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding", *stiller, "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *olay, ""]),
        encoding="utf-8")


def main():
    kok = Path(__file__).resolve().parent.parent
    bolum = kok / sys.argv[1]
    ayar = json.loads((bolum / "montaj.json").read_text(encoding="utf-8"))
    zam = json.loads((bolum / "cikti" / "zamanlama.json").read_text(encoding="utf-8"))
    giris = montaj.giris_suresi(zam, ayar)  # 11 Kas: bölüm videosunun kendi açılışı (eski 5 / yeni 1,5 sn)
    bolum_video = bolum / "cikti" / f"{bolum.name}.mp4"
    isler = montaj.sahne_isleri(bolum, ayar, zam, False, ayar.get("bitis", True))
    sira = {s["sahne"]: i for i, s in enumerate(zam["sahneler"])}
    # --instagram: aynı Shorts, Instagram son kartıyla (orada "alttaki bağlantı" yok) -> cikti/shorts-ig/
    instagram = "--instagram" in sys.argv
    cikti = bolum / "cikti" / ("shorts-ig" if instagram else "shorts")
    if secenek("--cikti"):  # deneme: başka klasöre (--ad ile tek Shorts)
        cikti = Path(secenek("--cikti")).resolve()
    cikti.mkdir(parents=True, exist_ok=True)
    import animasyon

    tum = montaj.zamanlari_duzelt(zam["altyazi"])
    for sh in [x for x in ayar.get("shorts", []) if secenek("--ad") in (None, x["ad"])]:
        idx = [sira[s] for s in sh["sahneler"]]
        sahneler = [zam["sahneler"][i] for i in idx]
        sureler = [s["sure"] for s in sahneler]
        govde = sum(sureler)

        # Hook: bölümdeki çarpıcı bir cümle (ses + görüntüsü) en başa alınır
        hook = sh.get("hook")
        hook_sure, hook_satirlar, girdiler, filtre = 0.0, [], [], []
        if hook:
            hedef_n = montaj.normal(hook["cumle"].split()[0])
            ilk = next((k for k, s in enumerate(tum) if hook["cumle"].lower() in s["metin"].lower()
                        or montaj.normal(s["metin"].split()[0]) == hedef_n and hook["cumle"][:12].lower() in s["metin"].lower()), None)
            if ilk is None:  # 6 Kas: 16'da kanca "1929. Topkapı..." altyazıda iki satıra bölünmüştü ("1929." ayrı satır)
                birlesik = lambda k: " ".join(t["metin"] for t in tum[k:k + 3]).lower()
                ilk = next((k for k in range(len(tum)) if birlesik(k).startswith(hook["cumle"].lower())), None)
            if ilk is None:
                sys.exit(f"{sh.get('ad')}: kanca cümlesi altyazıda bulunamadı: {hook['cumle']!r}")
            son_i = ilk  # kanca birden çok satıra yayılıyorsa önce hepsini kapsa, sonra cümle sonuna kadar git
            while son_i < len(tum) - 1 and len(" ".join(t["metin"] for t in tum[ilk:son_i + 1])) < len(hook["cumle"]):
                son_i += 1
            while son_i < len(tum) - 1 and tum[son_i]["metin"][-1] not in ".?!":
                son_i += 1
            hb, he = tum[ilk]["bas"] - 0.1, tum[son_i]["son"] + 0.3
            hook_sure = he - hb
            sahne_i = max(i for i, s in enumerate(zam["sahneler"]) if s["baslangic"] <= hb + 0.1)
            klip_bas = hb - zam["sahneler"][sahne_i]["baslangic"]
            if not yeni_kurgu():
                girdiler += ["-ss", f"{max(0, klip_bas):.3f}", "-t", f"{hook_sure + GECIS:.3f}", "-i", str(isler[sahne_i][4])]
            hook_satirlar = [{**s, "bas": s["bas"] - hb, "son": s["son"] - hb} for s in tum[ilk:son_i + 1]]
        sure = govde + hook_sure

        # Görüntü: (hook) + sahne klipleri, çapraz geçişlerle
        bas_idx = len(girdiler) // 6
        onceki, ofset = f"[0:v]", 0.0
        if yeni_kurgu():  # 22 Kas: tam ekran dikey kurgu, Wan klipleriyle hareketli
            goruntu = bolum / "cikti" / "gecici" / f"shorts-{sh['ad']}.goruntu.mp4"
            parcalar = ([(zam["sahneler"][sahne_i]["sahne"], hook_sure, max(0.0, klip_bas))] if hook else []) + list(zip(sh["sahneler"], sureler))
            eksik = dikey_goruntu(bolum, ayar, parcalar, goruntu)
            if eksik:
                print(f"  {sh['ad']}: Wan klibi eksik sahneler (sabit kesit): {', '.join(eksik)}")
            girdiler = ["-i", str(goruntu)]
            bas_idx = 0
            idx_v = []
        else:
            idx_v = idx
        for k, i in enumerate(idx_v):
            if not isler[i][4].exists():
                sys.exit(f"Klip önbellekte yok: {isler[i][4].name} (önce montaj.py çalıştır)")  # yalnız eski kurgu
            girdiler += ["-i", str(isler[i][4])]
            n = bas_idx + k
            if n:
                ofset += hook_sure if (hook and k == 0) else sureler[k - 1]
                gecis = "fadewhite" if (hook and k == 0) else "fade"
                filtre.append(f"{onceki}[{n}:v]xfade=transition={gecis}:duration={GECIS}:offset={ofset:.3f}[x{n}]")
                onceki = f"[x{n}]"
        # Altyazı: her sahnenin kendi aralığından (sahneler bölümde ardışık olmayabilir)
        satirlar, kum = list(hook_satirlar), hook_sure
        for s_, sr in zip(sahneler, sureler):
            for s in tum:
                if s_["baslangic"] - 0.05 <= s["bas"] < s_["baslangic"] + sr - 0.2:
                    kayma = kum - s_["baslangic"]
                    satirlar.append({**s, "bas": s["bas"] + kayma, "son": min(s["son"] + kayma, kum + sr, sure - 2.3)})
            kum += sr
        # Dikey düzen: arkada bulanık büyütülmüş kopya, ortada asıl görüntü, üstte başlık, altta altyazı
        ass = cikti / f"{sh['ad']}.ass"
        ass_yaz(ass, sh["baslik"], satirlar, sure, ayar, hook and hook["yazi"], hook_sure)
        if instagram:
            ass.write_text(ass.read_text(encoding="utf-8").replace(SON_KART, SON_KART_IG), encoding="utf-8")
        else:
            son_kart_duzelt(ass, bolum.name[:2])
        ass_f = ass.as_posix().replace(":", "\\:")
        if yeni_kurgu():
            filtre.append(f"[0:v]subtitles=filename='{ass_f}'[v]")
        else:
            filtre.append(f"{onceki}split[a][b]")
            filtre.append(f"[a]scale={GW}:{GH}:force_original_aspect_ratio=increase,crop={GW}:{GH},"
                          f"gblur=sigma=28,eq=brightness=-0.18:saturation=0.8[arka]")
            filtre.append(f"[b]{on_plan()}[on]")  # eski: [b]scale={GW}:-2[on] (ortada dar şerit)
            filtre.append(f"[arka][on]overlay=0:(H-h)/2-40,subtitles=filename='{ass_f}'[v]")
        # Ses: (hook cümlesi) + her sahnenin kendi aralığı, bölümün son karışımından
        video_sayisi = 1 if yeni_kurgu() else bas_idx + len(idx)
        araliklar = ([(hb, hook_sure)] if hook else []) + [(s_["baslangic"], sr) for s_, sr in zip(sahneler, sureler)]
        ses_girdileri, ses_etiket = [], []
        for k, (b, sr) in enumerate(araliklar):
            ses_girdileri += ["-ss", f"{giris + b:.3f}", "-t", f"{sr:.3f}", "-i", str(bolum_video)]
            filtre.append(f"[{video_sayisi + k}:a]afade=t=in:d=0.08,afade=t=out:st={max(0, sr - 0.12):.3f}:d=0.12[s{k}]")
            ses_etiket.append(f"[s{k}]")
        filtre.append(f"{''.join(ses_etiket)}concat=n={len(ses_etiket)}:v=0:a=1,"
                      f"afade=t=in:d=0.2,afade=t=out:st={sure - 0.6:.2f}:d=0.6[ses]")
        filtre_yolu = cikti / f"{sh['ad']}.filtre.txt"
        filtre_yolu.write_text(";\n".join(filtre), encoding="utf-8")
        hedef = cikti / f"{sh['ad']}.mp4"
        ffmpeg(*girdiler, *ses_girdileri, "-/filter_complex", str(filtre_yolu), "-map", "[v]", "-map", "[ses]",
               *animasyon.kodlayici(), "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "160k", "-t", f"{sure:.3f}", str(hedef))
        print(f"  {hedef.name}: {sure:.0f} sn" + (f" (hook {hook_sure:.1f} sn)" if hook else ""))


if __name__ == "__main__":
    main()
