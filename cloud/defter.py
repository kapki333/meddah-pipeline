"""Tellal'ın ölçüm defteri: günlük toplayıcı, sabah raporu (Telegram), haftalık öğrenen (PLAYBOOK.md).

Yalnız OKUR: hiçbir şey paylaşmaz, beğenmez, yorum yazmaz. Paylaşımı tellal.py yapar (ayrı karar, "aç").

Komutlar:
  python defter.py sabah     topla + rapor (her sabah 06:30)
  python defter.py topla     Instagram ve YouTube sayılarını defter/ altına yazar
  python defter.py rapor     sabah raporunu hazırlar, Telegram'a gönderir
  python defter.py ogren     haftalık: gerçekleri kod hesaplar, Gemini yorumlar, PLAYBOOK.md'ye en fazla 3 ders
  python defter.py deneme    Telegram'a deneme mesajı

Gizli değerler (GitHub Secrets): PAGE_TOKEN (Instagram, okuma), YT_API_KEY (YouTube Data API, herkese açık sayılar),
TELEGRAM_TOKEN + TELEGRAM_CHAT_ID (rapor), GEMINI_API_KEY (öğrenen). Eksik olan kısım atlanır, gerisi çalışır.

Kurallar (videodaki ajan defterinden): sayıyı kod hesaplar, model sadece yorumlar; model çıktısı JSON ve doğrulayıcıdan geçer;
tek günden kural çıkmaz (her ders en az 2 örneğe dayanır); öğrenilen her şey git geçmişinde satır satır görünür.
"""
import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import statistics
from pathlib import Path

import requests

from tellal import Api, KOK, oku, simdi

DEFTER = KOK / "defter"
PLAYBOOK = KOK / "PLAYBOOK.md"
YILDONUMU = KOK / "yildonumleri.json"
IG_ALAN = ["tarih", "media_id", "kaynak", "tur", "yayin", "reach", "views", "likes", "comments", "saved", "shares",
           "total_interactions", "ig_reels_avg_watch_time"]
YT_ALAN = ["tarih", "video_id", "baslik", "tur", "yayin", "sure_sn", "views", "likes", "comments"]
YT_ANALITIK_ALAN = ["tarih", "video_id", "views", "dakika", "ort_sure_sn", "ort_yuzde", "abone", "gosterim",
                    "tiklama_orani", "tutma_30sn"]
HESAP_ALAN = ["tarih", "platform", "takipci", "icerik", "toplam_izlenme", "gunluk_erisim", "profil_ziyaret"]
GEMINI_MODEL = "gemini-2.5-flash"
INSIGHT_GUN = 30  # bu kadar günden eski gönderilerin sayıları artık izlenmez


def bugun():
    return simdi().date().isoformat()


def csv_ekle(ad, alanlar, satirlar):
    """Aynı gün için yazılmış satırları yeniler (gün içinde tekrar çalışırsa çift kayıt olmaz)."""
    DEFTER.mkdir(exist_ok=True)
    yol = DEFTER / ad
    eski = list(csv.DictReader(yol.open(encoding="utf-8"))) if yol.exists() else []
    anahtar = lambda r: (r["tarih"], r.get("media_id") or r.get("video_id") or r.get("platform"))
    yeni = {anahtar(r) for r in satirlar}
    tum = [r for r in eski if anahtar(r) not in yeni] + satirlar
    with yol.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=alanlar, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(tum, key=lambda r: (r["tarih"], str(anahtar(r)[1]))))


def csv_oku(ad):
    yol = DEFTER / ad
    return list(csv.DictReader(yol.open(encoding="utf-8"))) if yol.exists() else []


def sayi(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


# ---------------- toplayıcı ----------------
def ig_topla(notlar):
    a = oku("ayar.json", {})
    if not os.environ.get("PAGE_TOKEN") or not a.get("ig_user_id"):
        notlar.append("Instagram: anahtar yok, atlandı.")
        return
    api = Api(a)
    ig = a["ig_user_id"]
    h = api.get(ig, fields="followers_count,media_count")
    satir = {"tarih": bugun(), "platform": "instagram", "takipci": h.get("followers_count"), "icerik": h.get("media_count")}
    try:  # hesap erişimi ve profil ziyareti (dün)
        dun = simdi().replace(hour=0, minute=0, second=0, microsecond=0) - dt.timedelta(days=1)
        m = api.get(f"{ig}/insights", metric="reach,profile_views", period="day", metric_type="total_value",
                    since=int(dun.timestamp()), until=int((dun + dt.timedelta(days=1)).timestamp()))
        d = {x["name"]: x.get("total_value", {}).get("value") for x in m.get("data", [])}
        satir.update(gunluk_erisim=d.get("reach"), profil_ziyaret=d.get("profile_views"))
    except Exception as e:
        notlar.append(f"Instagram hesap istatistiği alınamadı: {str(e)[:120]}")
    csv_ekle("hesap.csv", HESAP_ALAN, [satir])

    kaynak = {k["media_id"]: k["kaynak"] for k in oku("kuyruk.json", []) if k.get("media_id")}
    medya, sonraki = [], None
    while len(medya) < 300:
        p = {"fields": "id,caption,media_type,media_product_type,timestamp,like_count,comments_count", "limit": 50}
        if sonraki:
            p["after"] = sonraki
        r = api.get(f"{ig}/media", **p)
        medya += r.get("data", [])
        sonraki = r.get("paging", {}).get("cursors", {}).get("after")
        if not r.get("paging", {}).get("next"):
            break
    esik = simdi() - dt.timedelta(days=INSIGHT_GUN)
    satirlar = []
    for m in medya:
        yayin = dt.datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if yayin < esik:
            continue
        reels = m.get("media_product_type") == "REELS"
        tur = "reels" if reels else ("karusel" if m.get("media_type") == "CAROUSEL_ALBUM" else "gorsel")
        s = {"tarih": bugun(), "media_id": m["id"], "tur": tur, "yayin": yayin.astimezone(simdi().tzinfo).isoformat(timespec="minutes"),
             "kaynak": kaynak.get(m["id"]) or "elle: " + (m.get("caption") or "").split("\n")[0][:60],
             "likes": m.get("like_count"), "comments": m.get("comments_count")}
        metrikler = ["reach", "views", "saved", "shares", "total_interactions"] + (["ig_reels_avg_watch_time"] if reels else [])
        while metrikler:
            try:
                ins = api.get(f"{m['id']}/insights", metric=",".join(metrikler))
                s.update({d["name"]: d["values"][0]["value"] for d in ins.get("data", [])})
                break
            except Exception as e:  # desteklenmeyen metrik: sondan birini bırakıp yeniden dene
                if "metric" not in str(e).lower():
                    notlar.append(f"Gönderi istatistiği alınamadı ({s['kaynak'][:30]}): {str(e)[:80]}")
                    break
                metrikler = metrikler[:-1]
        satirlar.append(s)
    csv_ekle("instagram.csv", IG_ALAN, satirlar)
    notlar.append(f"Instagram: {len(satirlar)} gönderi ölçüldü.")


def yt_topla(notlar):
    anahtar = os.environ.get("YT_API_KEY")
    ayar = oku_defter_ayar()
    kanal = ayar.get("youtube_kanal")
    if not anahtar or not kanal:
        notlar.append("YouTube: anahtar ya da kanal kimliği yok, atlandı.")
        return
    taban = "https://www.googleapis.com/youtube/v3"
    k = requests.get(f"{taban}/channels", timeout=60, params={
        "part": "statistics,contentDetails", "id": kanal, "key": anahtar}).json()
    if "error" in k:
        notlar.append(f"YouTube hata: {k['error'].get('message', '')[:120]}")
        return
    k = k["items"][0]
    st = k["statistics"]
    csv_ekle("hesap.csv", HESAP_ALAN, [{"tarih": bugun(), "platform": "youtube", "takipci": st.get("subscriberCount"),
                                        "icerik": st.get("videoCount"), "toplam_izlenme": st.get("viewCount")}])
    yukleme = k["contentDetails"]["relatedPlaylists"]["uploads"]
    idler, sayfa = [], None
    while len(idler) < 500:
        r = requests.get(f"{taban}/playlistItems", timeout=60, params={
            "part": "contentDetails", "playlistId": yukleme, "maxResults": 50, "key": anahtar, **({"pageToken": sayfa} if sayfa else {})}).json()
        idler += [x["contentDetails"]["videoId"] for x in r.get("items", [])]
        sayfa = r.get("nextPageToken")
        if not sayfa:
            break
    satirlar = []
    for i in range(0, len(idler), 50):
        r = requests.get(f"{taban}/videos", timeout=60, params={
            "part": "snippet,statistics,contentDetails", "id": ",".join(idler[i:i + 50]), "key": anahtar}).json()
        for v in r.get("items", []):
            sure = sure_sn(v["contentDetails"].get("duration", ""))
            s = v["statistics"]
            satirlar.append({"tarih": bugun(), "video_id": v["id"], "baslik": v["snippet"]["title"][:90],
                             "tur": "shorts" if sure <= 180 else "uzun", "sure_sn": sure,
                             "yayin": dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
                             .astimezone(simdi().tzinfo).isoformat(timespec="minutes"),
                             "views": s.get("viewCount"), "likes": s.get("likeCount"), "comments": s.get("commentCount")})
    csv_ekle("youtube.csv", YT_ALAN, satirlar)
    notlar.append(f"YouTube: {len(satirlar)} video ölçüldü.")


def yt_erisim_anahtari():
    cid, csec, rt = (os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))
    if not (cid and csec and rt):
        return None
    t = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
        "client_id": cid, "client_secret": csec, "refresh_token": rt, "grant_type": "refresh_token"}).json()
    if "access_token" not in t:
        raise RuntimeError(f"Analytics izni yenilenemedi: {t.get('error_description') or t.get('error')}")
    return t["access_token"]


def yt_rapor(erisim, **p):
    r = requests.get("https://youtubeanalytics.googleapis.com/v2/reports", timeout=60,
                     headers={"Authorization": f"Bearer {erisim}"}, params={"ids": "channel==MINE", **p}).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message", "")[:150])
    basliklar = [c["name"] for c in r.get("columnHeaders", [])]
    return [dict(zip(basliklar, satir)) for satir in r.get("rows", [])]


def yt_analitik(notlar):
    """YouTube Analytics (yalnız okuma): video başına izleme süresi/yüzdesi, gösterim tıklama oranı, uzun videolarda tutma eğrisi.
    Analytics verisi 1-2 gün gecikmeli gelir; kanal açılışından dünkü güne kadarki toplamlar alınır."""
    erisim = yt_erisim_anahtari()
    if not erisim:
        notlar.append("YouTube Analytics: izin yok, atlandı.")
        return
    bas, son = "2026-10-01", (simdi().date() - dt.timedelta(days=1)).isoformat()
    satirlar = {r["video"]: r for r in yt_rapor(
        erisim, startDate=bas, endDate=son, dimensions="video", sort="-views", maxResults=200,
        metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,shares")}
    # Not: gösterim ve gösterim tıklama oranı Analytics API'de sorgulanamıyor ("query is not supported"); yalnız Studio'da.
    uzunlar = {r["video_id"] for r in csv_oku("youtube.csv") if r["tur"] == "uzun"}
    sureler = {r["video_id"]: sayi(r["sure_sn"]) for r in csv_oku("youtube.csv")}
    tablo = []
    for v, r in satirlar.items():
        s = {"tarih": bugun(), "video_id": v, "views": r.get("views"), "dakika": r.get("estimatedMinutesWatched"),
             "ort_sure_sn": r.get("averageViewDuration"), "ort_yuzde": r.get("averageViewPercentage"),
             "abone": r.get("subscribersGained"), "gosterim": r.get("videoThumbnailImpressions"),
             "tiklama_orani": r.get("videoThumbnailImpressionsClickRate")}
        if v in uzunlar and sureler.get(v):
            try:  # tutma eğrisi: videonun yüzde kaçında izleyicinin ne kadarı hâlâ izliyor
                egri = yt_rapor(erisim, startDate=bas, endDate=son, dimensions="elapsedVideoTimeRatio",
                                metrics="audienceWatchRatio", filters=f"video=={v}")
                hedef = 30 / sureler[v]
                yakin = min(egri, key=lambda x: abs(x["elapsedVideoTimeRatio"] - hedef)) if egri else None
                s["tutma_30sn"] = round(yakin["audienceWatchRatio"] * 100, 1) if yakin else None
                (DEFTER / "tutma").mkdir(parents=True, exist_ok=True)
                (DEFTER / "tutma" / f"{v}.json").write_text(json.dumps(egri) + "\n", encoding="utf-8")
            except Exception as e:
                notlar.append(f"Tutma eğrisi alınamadı ({v}): {str(e)[:60]}")
        tablo.append(s)
    csv_ekle("youtube_analitik.csv", YT_ANALITIK_ALAN, tablo)
    notlar.append(f"YouTube Analytics: {len(tablo)} video.")


def sure_sn(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    g, s, d, sn = (int(x or 0) for x in m.groups())
    return g * 86400 + s * 3600 + d * 60 + sn


def oku_defter_ayar():
    yol = DEFTER / "ayar.json"
    return json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}


def topla(_=None):
    notlar = []
    for ad, f in (("Instagram", ig_topla), ("YouTube", yt_topla), ("YouTube Analytics", yt_analitik)):
        try:
            f(notlar)
        except Exception as e:
            notlar.append(f"{ad} toplanamadı: {str(e)[:150]}")
    DEFTER.mkdir(exist_ok=True)
    (DEFTER / "son-toplama.json").write_text(json.dumps({"zaman": simdi().isoformat(), "notlar": notlar},
                                                        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("\n".join(notlar))
    return notlar


# ---------------- sabah raporu ----------------
def gunluk(satirlar, anahtar, alan):
    """{id: {tarih: değer}}"""
    d = {}
    for r in satirlar:
        v = sayi(r.get(alan))
        if v is not None:
            d.setdefault(r[anahtar], {})[r["tarih"]] = v
    return d


def fark(seri, gun=1):
    """Serideki son değer ile 'gun' önceki (ya da en yakın eski) değer arasındaki fark."""
    if not seri:
        return None, None
    tarihler = sorted(seri)
    son = tarihler[-1]
    hedef = (dt.date.fromisoformat(son) - dt.timedelta(days=gun)).isoformat()
    eski = [t for t in tarihler if t <= hedef]
    return seri[son], (seri[son] - seri[eski[-1]]) if eski else None


def yildonumleri(gun_sayisi=7):
    if not YILDONUMU.exists():
        return []
    y = json.loads(YILDONUMU.read_text(encoding="utf-8"))
    sonuc = []
    for i in range(gun_sayisi + 1):
        g = simdi().date() + dt.timedelta(days=i)
        for o in y.get(g.strftime("%m-%d"), []):
            sonuc.append((i, g, o))
    return sonuc


def isaret(x):
    return "" if x is None else f" ({x:+d})"


def rapor_metni():
    hesap = csv_oku("hesap.csv")
    s = [f"<b>Meddahın Defteri · sabah raporu</b> · {simdi():%d.%m.%Y}"]
    for p, ad in (("youtube", "YouTube"), ("instagram", "Instagram")):
        seri = {r["tarih"]: sayi(r["takipci"]) for r in hesap if r["platform"] == p and sayi(r["takipci"]) is not None}
        if not seri:
            continue
        son, g1 = fark(seri, 1)
        _, g7 = fark(seri, 7)
        satir = f"\n<b>{ad}</b>: {son} {'abone' if p == 'youtube' else 'takipçi'}{isaret(g1)}"
        if g7 is not None:
            satir += f" · 7 gün {g7:+d}"
        if p == "youtube":
            iz = {r["tarih"]: sayi(r["toplam_izlenme"]) for r in hesap if r["platform"] == p and sayi(r.get("toplam_izlenme")) is not None}
            t, d1 = fark(iz, 1)
            if t is not None:
                satir += f"\nToplam izlenme {t}{isaret(d1)}"
        else:
            son_satir = [r for r in hesap if r["platform"] == p][-1]
            if sayi(son_satir.get("gunluk_erisim")) is not None:
                satir += f"\nDünkü hesap erişimi {son_satir['gunluk_erisim']} · profil ziyareti {son_satir.get('profil_ziyaret') or '-'}"
        s.append(satir)

    yt = csv_oku("youtube.csv")
    if yt:
        izl = gunluk(yt, "video_id", "views")
        bilgi = {r["video_id"]: r for r in yt}
        dun_artis = sorted(((fark(izl[v], 1)[1] or 0, v) for v in izl), reverse=True)
        ust = [(d, v) for d, v in dun_artis if d > 0][:4]
        if ust:
            s.append("\n<b>Dün en çok izlenen (YouTube)</b>")
            s += [f"• +{d} · {html.escape(bilgi[v]['baslik'][:60])} ({'Shorts' if bilgi[v]['tur'] == 'shorts' else 'uzun'})" for d, v in ust]
        yeni = [r for r in {r["video_id"]: r for r in yt}.values()
                if simdi() - dt.datetime.fromisoformat(r["yayin"]) < dt.timedelta(days=3)]
        for r in sorted(yeni, key=lambda r: r["yayin"]):
            saat = int((simdi() - dt.datetime.fromisoformat(r["yayin"])).total_seconds() // 3600)
            s.append(f"Yeni: {html.escape(r['baslik'][:50])} · {saat} saatte {r['views']} izlenme")

    an = csv_oku("youtube_analitik.csv")
    if an and yt:
        son_gun = max(r["tarih"] for r in an)
        bilgi = {r["video_id"]: r for r in yt}
        uzun = [r for r in an if r["tarih"] == son_gun and bilgi.get(r["video_id"], {}).get("tur") == "uzun"]
        if uzun:
            s.append("\n<b>Uzun videolar (Analytics, 1-2 gün gecikmeli)</b>")
            for r in sorted(uzun, key=lambda r: bilgi[r["video_id"]]["yayin"], reverse=True)[:4]:
                parca = [f"ort. izleme %{float(r['ort_yuzde']):.0f}" if r.get("ort_yuzde") else None,
                         f"30. sn'de kalan %{r['tutma_30sn']}" if r.get("tutma_30sn") else None,
                         f"gösterim {r['gosterim']}, TO %{float(r['tiklama_orani']) * (100 if float(r['tiklama_orani']) < 1 else 1):.1f}"
                         if r.get("gosterim") and r.get("tiklama_orani") else None]
                s.append(f"• {html.escape(bilgi[r['video_id']]['baslik'][:45])}: " + " · ".join(p for p in parca if p))

    ig = csv_oku("instagram.csv")
    if ig:
        son_gun = max(r["tarih"] for r in ig)
        bugunku = sorted((r for r in ig if r["tarih"] == son_gun), key=lambda r: -(sayi(r.get("reach")) or 0))[:3]
        if bugunku:
            s.append("\n<b>En çok erişen (Instagram, 30 gün)</b>")
            s += [f"• {r.get('reach') or '-'} erişim · {r.get('views') or '-'} izlenme · {html.escape(r['kaynak'][:50])}" for r in bugunku]

    kuyruk = oku("kuyruk.json", [])
    bugun_gonderi = [k for k in kuyruk if k["zaman"][:10] == bugun() and k["durum"] == "bekliyor"]
    wf = KOK / ".github" / "workflows" / "tellal.yml"
    otomatik = wf.exists() and re.search(r"^\s*schedule:", wf.read_text(encoding="utf-8"), re.M)
    if not otomatik:
        s.append("\nTellal: otomatik paylaşım kapalı (ısınma; açmak için \"aç\" de).")
    elif bugun_gonderi:
        s.append("\n<b>Tellal bugün</b>: " + ", ".join(f"{k['zaman'][11:16]} {html.escape(k['kaynak'])}" for k in bugun_gonderi))
    else:
        s.append("\nTellal: bugün planlı Instagram gönderisi yok.")

    yd = yildonumleri(7)
    if yd:
        s.append("\n<b>Yıl dönümleri</b>")
        s += [f"• {'BUGÜN' if i == 0 else ('yarın' if i == 1 else g.strftime('%d.%m'))}: {html.escape(o['olay'])} · Bölüm klasörü {o['bolum']}"
              for i, g, o in yd]

    if PLAYBOOK.exists():
        dersler = [l[2:] for l in PLAYBOOK.read_text(encoding="utf-8").splitlines() if l.startswith("- ")][-3:]
        if dersler:
            s.append("\n<b>Defterden son dersler</b>")
            s += [f"• {html.escape(d[:180])}" for d in dersler]

    notlar = json.loads((DEFTER / "son-toplama.json").read_text(encoding="utf-8")).get("notlar", []) if (DEFTER / "son-toplama.json").exists() else []
    sorun = [n for n in notlar if "alınamadı" in n or "hata" in n.lower() or "toplanamadı" in n]
    if sorun:
        s.append("\n⚠️ " + html.escape(" · ".join(sorun))[:500])
    return "\n".join(s)[:4000]


def telegram(metin):
    t, c = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not t or not c:
        print("Telegram anahtarı yok; rapor yalnız defter/sabah-raporu.md dosyasına yazıldı.")
        return False
    r = requests.post(f"https://api.telegram.org/bot{t}/sendMessage", timeout=60,
                      data={"chat_id": c, "text": metin, "parse_mode": "HTML", "disable_web_page_preview": "true"})
    if not r.ok:
        print("Telegram gönderilemedi:", r.text[:200])
    return r.ok


def rapor(_=None):
    metin = rapor_metni()
    DEFTER.mkdir(exist_ok=True)
    (DEFTER / "sabah-raporu.md").write_text(re.sub(r"</?b>", "**", html.unescape(metin)) + "\n", encoding="utf-8")
    print(html.unescape(metin))
    telegram(metin)


def sabah(_=None):
    # GitHub zamanlayıcısı bazen gecikir ya da atlar; iş akışı sabah birkaç kez dener, rapor günde bir kez gider
    isaret_dosyasi = DEFTER / "son-rapor.txt"
    if os.environ.get("ZAMANLI") and isaret_dosyasi.exists() and isaret_dosyasi.read_text().strip() == bugun():
        print("Bugünün raporu zaten gönderildi.")
        return
    topla()
    rapor()
    isaret_dosyasi.write_text(bugun() + "\n")


def deneme(_=None):
    print("Telegram:", "gönderildi" if telegram("Tellal defteri bağlandı ✅ Her sabah 06:30'da rapor gelecek.") else "gönderilemedi")


# ---------------- öğrenen ----------------
def gercekler():
    """Modelin yorumlayacağı bütün sayılar burada kodla hesaplanır. Örneklerin kimliği 'ig:...' ya da 'yt:...'."""
    ornekler = []
    ig = csv_oku("instagram.csv")
    son_ig = {}
    for r in ig:  # her gönderinin en son ölçümü
        son_ig[r["media_id"]] = r
    for mid, r in son_ig.items():
        yas = (simdi() - dt.datetime.fromisoformat(r["yayin"])).total_seconds() / 3600
        if yas < 48:
            continue  # erişim henüz oturmadı
        y = dt.datetime.fromisoformat(r["yayin"])
        ornekler.append({"id": f"ig:{mid}", "platform": "instagram", "tur": r["tur"], "kaynak": r["kaynak"],
                         "bolum": r["kaynak"][:2] if r["kaynak"][:2].isdigit() else None,
                         "gun": ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"][y.weekday()], "saat": y.strftime("%H:%M"),
                         "erisim": sayi(r.get("reach")), "izlenme": sayi(r.get("views")), "kaydetme": sayi(r.get("saved")),
                         "paylasim": sayi(r.get("shares")), "ort_izleme_ms": sayi(r.get("ig_reels_avg_watch_time"))})
    yt = csv_oku("youtube.csv")
    izl = gunluk(yt, "video_id", "views")
    bilgi = {r["video_id"]: r for r in yt}
    for v, seri in izl.items():
        r = bilgi[v]
        yayin = dt.datetime.fromisoformat(r["yayin"])
        if simdi() - yayin < dt.timedelta(hours=48):
            continue
        g2 = next((seri[t] for t in sorted(seri) if dt.date.fromisoformat(t) >= (yayin + dt.timedelta(days=2)).date()), None)
        g7 = next((seri[t] for t in sorted(seri) if dt.date.fromisoformat(t) >= (yayin + dt.timedelta(days=7)).date()), None)
        ornekler.append({"id": f"yt:{v}", "platform": "youtube", "tur": r["tur"], "baslik": r["baslik"],
                         "gun": ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"][yayin.weekday()], "saat": yayin.strftime("%H:%M"),
                         "izlenme_simdi": seri[max(seri)], "izlenme_2_gun": g2, "izlenme_7_gun": g7,
                         "begeni": sayi(r.get("likes")), "yorum": sayi(r.get("comments"))})
    an = {}
    for r in csv_oku("youtube_analitik.csv"):
        an[r["video_id"]] = r  # en son ölçüm
    for o in ornekler:
        r = an.get(o["id"][3:]) if o["platform"] == "youtube" else None
        if r:
            o.update(ort_izleme_yuzde=r.get("ort_yuzde"), tutma_30sn=r.get("tutma_30sn"), gosterim=r.get("gosterim"),
                     tiklama_orani=r.get("tiklama_orani"), abone_kazanimi=r.get("abone"))
    ozet = {}
    for p, alan in (("instagram", "erisim"), ("youtube", "izlenme_simdi")):
        for grup in ("tur", "gun", "saat"):
            kume = {}
            for o in ornekler:
                if o["platform"] == p and o.get(alan) is not None:
                    kume.setdefault(o[grup], []).append(o[alan])
            ozet[f"{p}_{grup}"] = {k: {"adet": len(v), "ortalama": round(statistics.mean(v)), "medyan": statistics.median(v)}
                                   for k, v in kume.items()}
    return {"tarih": bugun(), "ornek_sayisi": len(ornekler), "ozet": ozet, "ornekler": ornekler}


def gemini(istem):
    anahtar = os.environ.get("GEMINI_API_KEY")
    if not anahtar:
        return None
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
                      params={"key": anahtar}, timeout=120, json={
                          "contents": [{"role": "user", "parts": [{"text": istem}]}],
                          "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}})
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def dogrula(cikti, gercek):
    """Kalıba uymayan ya da en az 2 gerçek örneğe dayanmayan ders deftere girmez."""
    gecerli = {o["id"] for o in gercek["ornekler"]}
    try:
        veri = json.loads(cikti)
    except (TypeError, ValueError):
        return [], "model çıktısı JSON değil"
    dersler = []
    for d in (veri.get("dersler") or [])[:3]:
        metin = (d.get("metin") or "").strip()
        kanit = [k for k in d.get("kanit", []) if k in gecerli]
        if 15 <= len(metin) <= 220 and len(kanit) >= 2 and d.get("guven") in ("dusuk", "orta", "yuksek"):
            dersler.append({"metin": metin, "kanit": kanit, "guven": d["guven"]})
    return dersler, None


def ogren(_=None):
    g = gercekler()
    DEFTER.mkdir(exist_ok=True)
    (DEFTER / "gercekler.json").write_text(json.dumps(g, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    eski = PLAYBOOK.read_text(encoding="utf-8") if PLAYBOOK.exists() else "# Tellal'ın defteri\n\nHer hafta verilerden çıkan dersler. En az 2 örneğe dayanmayan ders yazılmaz.\n"
    if g["ornek_sayisi"] < 4:
        not_ = f"{bugun()}: yeterli veri yok ({g['ornek_sayisi']} örnek), ders yazılmadı."
        print(not_)
        telegram(f"<b>Haftalık defter</b>\n{html.escape(not_)}")
        return
    istem = (
        "Bir Osmanlı tarihi anlatı kanalının (YouTube + Instagram) haftalık verisini yorumluyorsun. Aşağıdaki GERÇEKLER "
        "kodla hesaplandı; sayı uydurma, yalnız bunları kullan. Görevin: içerik üreticisinin bir sonraki hafta deneyebileceği "
        "en fazla 3 kısa ders çıkarmak. Kurallar: Her ders en az 2 örnek kimliğine (kanit) dayanmalı; tek örnekten kural çıkarma. "
        "Defterde zaten yazan dersi tekrar etme. Veri zayıfsa guven 'dusuk' yaz. Türkçe yaz, her ders tek cümle, en fazla 200 karakter. "
        'Yalnız şu JSON\'u döndür: {"dersler": [{"metin": "...", "kanit": ["ig:...", "yt:..."], "guven": "dusuk|orta|yuksek"}]}\n\n'
        f"DEFTERDE ZATEN OLANLAR:\n{eski[-3000:]}\n\nGERÇEKLER:\n{json.dumps(g, ensure_ascii=False)[:60000]}")
    try:
        cikti = gemini(istem)
    except Exception as e:
        cikti, hata = None, str(e)[:150]
    else:
        hata = None if cikti else "GEMINI_API_KEY yok"
    dersler, dhata = dogrula(cikti, g) if cikti else ([], hata)
    satirlar = [f"- {d['metin']} _(güven: {d['guven']}; örnek: {', '.join(d['kanit'][:4])})_" for d in dersler]
    if satirlar:
        PLAYBOOK.write_text(eski.rstrip() + f"\n\n## {bugun()}\n" + "\n".join(satirlar) + "\n", encoding="utf-8")
    ozet = "\n".join(f"• {html.escape(d['metin'])} ({d['guven']})" for d in dersler) or html.escape(f"Ders yazılmadı: {dhata or 'doğrulamayı geçen ders yok'}")
    print(ozet)
    telegram(f"<b>Haftalık defter · {simdi():%d.%m}</b>\n{g['ornek_sayisi']} örnek incelendi.\n{ozet}")


def main():
    ap = argparse.ArgumentParser()
    alt = ap.add_subparsers(dest="komut", required=True)
    for ad, f in (("sabah", sabah), ("topla", topla), ("rapor", rapor), ("ogren", ogren), ("deneme", deneme)):
        alt.add_parser(ad).set_defaults(f=f)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
