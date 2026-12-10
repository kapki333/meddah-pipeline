"""Tellal Zeyno · bulutta çalışan Instagram ajanı (GitHub Actions, resmî Instagram Graph API).

Bilgisayar kapalıyken de çalışır. Stoktaki Reels ve kaydırmalı gönderilerden kuyruk kurar, saati gelenleri yayınlar,
haftada bir ölçüm yapıp paylaşım saatini ve etiketleri kendi verisine göre ayarlar.

Komutlar:
  python tellal.py calis            saatlik iş: gerekirse plan, yayınla, haftalık analiz
  python tellal.py plan             önümüzdeki 14 günü stoktan doldurur
  python tellal.py yayinla [--kuru] saati gelmiş gönderileri yayınlar
  python tellal.py analiz           istatistik, saat testi, etiket araştırması, rapor

Gizli değer: PAGE_TOKEN (GitHub Secrets). Medya: GitHub Release "stok". Durum: durum/*.json (her çalışmada depoya yazılır).
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

import requests

KOK = Path(__file__).resolve().parent
DURUM = KOK / "durum"
STOK = KOK / "stok" / "stok.json"
INDIRILEN = KOK / "indirilen"
TZ = dt.timezone(dt.timedelta(hours=3))  # Türkiye
PLAN_GUN = 14
BAYAT_SAAT = 6           # saatini bu kadar kaçırmış gönderi atılmaz, ileri kaydırılır
OLCUM_SAAT = 48          # erişim, yayından bu kadar sonra ölçülmüş sayılır
SAAT_TESTI_GUN = 21      # saat denemesinin süresi
ETIKET_ARASTIRMA = 5     # haftada araştırılan etiket (Meta sınırı: 7 günde 30 farklı etiket)


def simdi():
    return dt.datetime.now(TZ)


def oku(ad, bos):
    p = DURUM / ad
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else bos


def yaz(ad, veri):
    DURUM.mkdir(exist_ok=True)
    (DURUM / ad).write_text(json.dumps(veri, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def stok():
    return json.loads(STOK.read_text(encoding="utf-8")) if STOK.exists() else []


def bildir(baslik, govde):
    """Sorunları GitHub Issue olarak açar; GitHub sahibine e-posta ve telefon bildirimi gönderir. Aynı başlık açıksa tekrar açmaz."""
    if not os.environ.get("GITHUB_ACTIONS"):
        print(f"[bildirim] {baslik}: {govde}")
        return
    acik = subprocess.run(["gh", "issue", "list", "--state", "open", "--search", baslik, "--json", "title"],
                          capture_output=True, text=True).stdout
    if baslik in acik:
        return
    subprocess.run(["gh", "issue", "create", "--title", baslik, "--body", govde], check=False)


class Api:
    def __init__(self, a):
        self.a = a
        self.token = os.environ.get("PAGE_TOKEN")
        if not self.token:
            raise RuntimeError("PAGE_TOKEN yok (GitHub Secrets)")
        self.taban = f"https://graph.facebook.com/{a['api_surumu']}"

    def _cevap(self, r):
        try:
            j = r.json()
        except ValueError:
            r.raise_for_status()
            return {}
        if "error" in j:
            e = j["error"]
            if e.get("code") == 190:  # anahtar geçersiz ya da süresi dolmuş
                bildir("Tellal: Instagram anahtarı yenilenmeli",
                       "Meta anahtarı kabul etmedi. Bilgisayarda `python pipeline/tellal.py anahtar` komutunu çalıştır.\n\n" + e.get("message", ""))
            raise RuntimeError(f"{e.get('code')}: {e.get('message')}")
        return j

    def get(self, yol, **p):
        p.setdefault("access_token", self.token)
        return self._cevap(requests.get(f"{self.taban}/{yol}", params=p, timeout=60))

    def post(self, yol, files=None, **p):
        p.setdefault("access_token", self.token)
        return self._cevap(requests.post(f"{self.taban}/{yol}", data=p, files=files, timeout=300))


# ---------------- etiketler ----------------
def etiket_puanlari(a, olcum):
    """Her etiket için birleşik puan: kendi gönderilerimizdeki ortalama erişim (öncelikli) + araştırma puanı (küçük ağırlık)."""
    kendi = olcum.get("etiket_puani", {})
    arastirma = {k: v["puan"] for k, v in olcum.get("etiket_arastirma", {}).items()}
    en_kendi = max(kendi.values(), default=0) or 1
    en_ar = max(arastirma.values(), default=0) or 1
    return {t: kendi.get(t, 0) / en_kendi + 0.3 * arastirma.get(t, 0) / en_ar
            for t in set(kendi) | set(arastirma) | {x.lower() for x in a["etiketler"]["aday"] + a["etiketler"]["genis"]}}


def etiket_sec(a, olcum, ozel, sira=0):
    """Marka + en iyi 3 geniş + en iyi adaylar; son yuvaya keşif listesinden sırayla bir etiket girer (kendi erişimimizle ölçülsün diye)."""
    e = a["etiketler"]
    puan = etiket_puanlari(a, olcum)
    genis = sorted(e["genis"], key=lambda x: -puan.get(x.lower(), 0))[:3]
    aday = sorted(e["aday"] + ozel, key=lambda x: -puan.get(x.lower(), 0))
    kesif = e.get("kesif", [])
    gorulen, son = set(), []
    for t in e["marka"] + genis + aday:
        if t.lower() not in gorulen:
            gorulen.add(t.lower())
            son.append(t)
    son = son[: a["etiket_sayisi"] - (1 if kesif else 0)]
    if kesif:
        son.append(kesif[sira % len(kesif)])
    return son


# ---------------- plan ----------------
def reels_saati(a, gun):
    test = a.get("saat_testi", {})
    if test.get("aktif"):
        adaylar = test["adaylar"]
        return adaylar[(gun - dt.date.fromisoformat(test["baslangic"])).days % len(adaylar)]
    return a["saatler"]["reels"]


def sabit_plan(sabit):
    """28 Eki: takvim bilgisayardaki ajandadan gelir. Stok öğesinde "zaman" varsa o anda, hazır metniyle ("aciklama") yayınlanır;
    stokta olmayan bekleyen eski gönderiler kuyruktan çıkar."""
    kuyruk = oku("kuyruk.json", [])
    ids = {s["id"] for s in sabit}
    kuyruk = [k for k in kuyruk if k["durum"] != "bekliyor" or k["kaynak"] in ids]
    var = {k["kaynak"] for k in kuyruk}
    eklenen = 0
    for s in sabit:
        zaman = dt.datetime.fromisoformat(s["zaman"])
        if s["id"] in var or zaman < simdi() - dt.timedelta(hours=BAYAT_SAAT):
            continue
        kuyruk.append({"id": f"r-{s['id']}", "tur": s["tur"], "kaynak": s["id"], "medya": s["medya"],
                       "aciklama": s["aciklama"], "zaman": zaman.isoformat(), "durum": "bekliyor"})
        eklenen += 1
    kuyruk.sort(key=lambda k: k["zaman"])
    yaz("kuyruk.json", kuyruk)
    print(f"Plan (ajanda): {eklenen} gönderi eklendi, {sum(k['durum'] == 'bekliyor' for k in kuyruk)} bekliyor.")


def plan(_=None):
    sabit = [s for s in stok() if s.get("zaman")]
    if sabit:
        return sabit_plan(sabit)
    a = oku("ayar.json", {})
    olcum = oku("olcum.json", {})
    kuyruk = oku("kuyruk.json", [])
    kullanilan = {k["kaynak"] for k in kuyruk}
    havuz = [s for s in stok() if s["id"] not in kullanilan]
    yildonumu = json.loads((KOK / "yildonumleri.json").read_text(encoding="utf-8")) if (KOK / "yildonumleri.json").exists() else {}
    bugun = simdi().date()
    eklenen = 0
    for g in range(PLAN_GUN):
        gun = bugun + dt.timedelta(days=g)
        gunluk = [k for k in kuyruk if k["zaman"][:10] == gun.isoformat()]
        istenen = [("reels", reels_saati(a, gun))]
        if gun.weekday() in a["karusel_gunleri"]:
            istenen.append(("karusel", a["saatler"]["karusel"]))
        for tur, saat in istenen:
            if any(k["tur"] == tur for k in gunluk):
                continue
            zaman = dt.datetime.fromisoformat(f"{gun.isoformat()}T{saat}:00+03:00")
            if zaman < simdi():
                continue
            uygun = [s for s in havuz if s["tur"] == tur and s["en_erken"] <= gun.isoformat()]
            if not uygun:
                continue
            # yıl dönümü olan bölümün gönderisi öne alınır (yildonumleri.json)
            yd = {o["bolum"] for o in yildonumu.get(gun.strftime("%m-%d"), [])}
            s = next((x for x in uygun if x["id"][:2] in yd), uygun[0])
            havuz.remove(s)
            metin = f"{s['baslik']}\n\n{s['govde']}\n\n" + " ".join(etiket_sec(a, olcum, s.get("etiketler", []), len(kuyruk)))
            kuyruk.append({"id": f"{tur[0]}-{gun.isoformat()}", "tur": tur, "kaynak": s["id"], "medya": s["medya"],
                           "aciklama": metin, "zaman": zaman.isoformat(), "durum": "bekliyor"})
            eklenen += 1
    kuyruk.sort(key=lambda k: k["zaman"])
    yaz("kuyruk.json", kuyruk)
    bekleyen = [k for k in kuyruk if k["durum"] == "bekliyor"]
    kalan_reels = len([s for s in havuz if s["tur"] == "reels"])
    print(f"Plan: {eklenen} gönderi eklendi, {len(bekleyen)} bekliyor, stokta {kalan_reels} Reels kaldı.")
    if len([k for k in bekleyen if k["tur"] == "reels"]) < 5 and kalan_reels == 0:
        bildir("Tellal: Reels stoğu bitiyor",
               "Önümüzdeki 5 günden az Reels kaldı. Bilgisayarda yeni bölümlerin kesitlerini üretip "
               "`python pipeline/tellal.py stok` ile yükleyelim.")


# ---------------- yayınlama ----------------
def indir(ad):
    INDIRILEN.mkdir(exist_ok=True)
    hedef = INDIRILEN / ad
    if not hedef.exists():
        subprocess.run(["gh", "release", "download", "stok", "-p", ad, "-D", str(INDIRILEN), "--clobber"], check=True)
    return hedef


def bekle_hazir(api, kap_id, sure=900):
    for _ in range(sure // 10):
        s = api.get(kap_id, fields="status_code,status")
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram medyayı işleyemedi: {s}")
        time.sleep(10)
    raise RuntimeError("Medya işleme zaman aşımı")


def meta_url(api, a, ad):
    """Görseli Facebook Sayfası'na yayınlanmamış fotoğraf olarak yükler; Instagram'ın alabileceği Meta adresini döndürür."""
    with indir(ad).open("rb") as f:
        foto = api.post(f"{a['page_id']}/photos", files={"source": f}, published="false")
    return api.get(foto["id"], fields="images")["images"][0]["source"]


def reels_yukle(api, a, k, dosya, ek):
    kap = api.post(f"{a['ig_user_id']}/media", media_type="REELS", upload_type="resumable",
                   caption=k["aciklama"], share_to_feed="true", **ek)
    govde = dosya.read_bytes()
    r = requests.post(kap["uri"], data=govde, timeout=900, headers={
        "Authorization": f"OAuth {api.token}", "offset": "0", "file_size": str(len(govde)),
        "Content-Type": "application/octet-stream"})
    if not r.ok or not r.json().get("success"):
        # 31 Eki: ~40 sn'den uzun Reels'te rupload "400 ProcessingFailedError" dönüyor ama kap yine de işlenip
        # FINISHED oluyor (44 sn deneme). Hemen vazgeçme: kabın kesin durumunu bekle; ERROR/EXPIRED ise hata.
        if "ProcessingFailedError" not in r.text:
            raise RuntimeError(f"Video yüklenemedi: HTTP {r.status_code} {r.text[:200]}")
        print(f"rupload {r.status_code} ProcessingFailedError; kabın durumu bekleniyor ({kap['id']})")
    bekle_hazir(api, kap["id"])
    return kap["id"]


def dene(args):
    """Yayınlamadan Reels yükleme denemesi: kap açar, videoyu yükler, işlenmesini bekler; media_publish YOK (kap 24 saatte düşer)."""
    a = oku("ayar.json", {})
    api = Api(a)
    k = {"aciklama": "deneme"}
    print("kap:", reels_yukle(api, a, k, indir(args.medya), {"thumb_offset": "1200"}), "hazır, yayınlanmadı")


def reels_yayinla(api, a, k):
    dosya = indir(k["medya"][0])
    kapak = next((s.get("kapak") for s in stok() if s["id"] == k["kaynak"]), None)
    if kapak:  # kanca kapağı (pipeline/shorts_kapak.py)
        ek = {"cover_url": meta_url(api, a, kapak)}
    else:  # kapak yoksa videonun ilk saniyelerindeki kanca yazılı kare
        ek = {"thumb_offset": "1200"}
    try:
        kap_id = reels_yukle(api, a, k, dosya, ek)
    except RuntimeError as e:
        print(f"İlk yükleme olmadı ({e}); kapaksız yeniden deneniyor.")
        time.sleep(60)
        kap_id = reels_yukle(api, a, k, dosya, {"thumb_offset": "1200"})
    return api.post(f"{a['ig_user_id']}/media_publish", creation_id=kap_id)["id"]


def karusel_yayinla(api, a, k):
    cocuklar = []
    for ad in k["medya"]:
        url = meta_url(api, a, ad)
        cocuklar.append(api.post(f"{a['ig_user_id']}/media", image_url=url, is_carousel_item="true")["id"])
    kap = api.post(f"{a['ig_user_id']}/media", media_type="CAROUSEL", children=",".join(cocuklar), caption=k["aciklama"])
    bekle_hazir(api, kap["id"])
    return api.post(f"{a['ig_user_id']}/media_publish", creation_id=kap["id"])["id"]


def yayinla(args):
    a = oku("ayar.json", {})
    kuyruk = oku("kuyruk.json", [])
    an = simdi()
    bayat = [k for k in kuyruk if k["durum"] == "bekliyor"
             and dt.datetime.fromisoformat(k["zaman"]) < an - dt.timedelta(hours=BAYAT_SAAT)]
    zamani = [k for k in kuyruk if k["durum"] == "bekliyor" and k not in bayat
              and dt.datetime.fromisoformat(k["zaman"]) <= an]
    if args.kuru:
        for k in zamani:
            print(f"[kuru] {k['tur']} {k['kaynak']} · {len(k['medya'])} dosya · {k['aciklama'][:60]!r}")
        print(f"[kuru] {len(bayat)} bayat gönderi ileri kaydırılacak.")
        return
    if bayat:
        # kaynağı stoğa döner; bir sonraki plan ilk boş güne yerleştirir
        kuyruk = [k for k in kuyruk if k not in bayat]
        yaz("kuyruk.json", kuyruk)
        print(f"{len(bayat)} bayat gönderi ileri kaydırıldı.")
    if not zamani:
        print("Saati gelmiş gönderi yok.")
        return
    api = Api(a)
    for k in zamani[:2]:  # bir çalışmada en fazla 2 gönderi: hesap spam gibi görünmesin
        try:
            mid = (reels_yayinla if k["tur"] == "reels" else karusel_yayinla)(api, a, k)
            k.update(durum="yayinlandi", media_id=mid, yayin_zamani=simdi().isoformat(),
                     permalink=api.get(mid, fields="permalink").get("permalink"))
            print(f"Yayınlandı: {k['kaynak']} {k['permalink']}")
        except Exception as e:
            k.update(durum="hata", hata=str(e)[:300])
            print(f"Hata: {k['kaynak']}: {e}")
            bildir(f"Tellal: gönderi yayınlanamadı ({k['kaynak']})", str(e)[:1000])
        yaz("kuyruk.json", kuyruk)


# ---------------- analiz ----------------
def etiket_arastir(api, a, olcum):
    """Sıradaki etiketlerin en iyi gönderilerindeki ortalama etkileşimi ölçer."""
    gecmis = olcum.setdefault("etiket_arastirma", {})
    esik = (simdi() - dt.timedelta(days=28)).date().isoformat()
    havuz = a["etiketler"]["aday"] + a["etiketler"].get("kesif", []) + a["etiketler"]["genis"]
    sira = [t for t in havuz if gecmis.get(t.lower(), {}).get("tarih", "") < esik][:ETIKET_ARASTIRMA]
    if a.get("etiket_arastirma_kapali"):
        sira = []  # Meta "Instagram Public Content Access" incelemesi olmadan etiket araması kapalı; yalnız kendi erişimimizle ölçülür
    for t in sira:
        try:
            hid = api.get("ig_hashtag_search", user_id=a["ig_user_id"], q=t.lstrip("#"))["data"][0]["id"]
            top = api.get(f"{hid}/top_media", user_id=a["ig_user_id"], fields="like_count,comments_count", limit=50)["data"]
            ort = sum((m.get("like_count") or 0) + (m.get("comments_count") or 0) for m in top) / max(1, len(top))
            gecmis[t.lower()] = {"puan": round(ort, 1), "tarih": simdi().date().isoformat()}
        except Exception as e:
            print("Etiket araştırılamadı:", t, e)
            if str(e).startswith("10:"):
                a["etiket_arastirma_kapali"] = True
                break
    # Keşif listesinden iyi çıkanlar adaya terfi eder; kendi gönderilerimizde zayıf kalan aday keşfe döner
    e = a["etiketler"]
    puan = etiket_puanlari(a, olcum)
    if e["aday"]:
        orta = statistics.median(puan.get(t.lower(), 0) for t in e["aday"])
        adet = olcum.get("etiket_adet", {})
        for t in list(e.get("kesif", [])):
            if adet.get(t.lower(), 0) >= 2 and puan.get(t.lower(), 0) > orta:
                e["kesif"].remove(t)
                e["aday"].append(t)
    kendi, adet = olcum.get("etiket_puani", {}), olcum.get("etiket_adet", {})
    if kendi:
        genel = statistics.mean(kendi.values())
        for t in list(e["aday"]):
            if adet.get(t.lower(), 0) >= 4 and kendi.get(t.lower(), 0) < genel * 0.5 and len(e["aday"]) > 3:
                e["aday"].remove(t)
                e.setdefault("kesif", []).append(t)


def saat_testi(a, kuyruk, olcum):
    """4 haftalık sabit dönemden sonra 3 haftalık saat denemesi; en yüksek ortalama erişimi veren saat kalıcı olur."""
    yayinlar = sorted(k["yayin_zamani"] for k in kuyruk if k.get("yayin_zamani"))
    if not yayinlar:
        return None
    ilk = dt.datetime.fromisoformat(yayinlar[0])
    test = a.setdefault("saat_testi", {"aktif": False})
    if not test.get("aktif") and not test.get("sonuc") and simdi() - ilk > dt.timedelta(days=28):
        test.update(aktif=True, baslangic=simdi().date().isoformat(), adaylar=a["saat_adaylari"])
        return f"Saat denemesi başladı: {', '.join(a['saat_adaylari'])} sırayla denenecek ({SAAT_TESTI_GUN} gün)."
    if test.get("aktif") and simdi().date() - dt.date.fromisoformat(test["baslangic"]) > dt.timedelta(days=SAAT_TESTI_GUN + 2):
        erisim = {}
        for k in kuyruk:
            g = olcum["gonderiler"].get(k.get("media_id") or "")
            if k["tur"] == "reels" and g and g.get("reach") is not None and k["zaman"][:10] >= test["baslangic"]:
                erisim.setdefault(k["zaman"][11:16], []).append(g["reach"])
        if erisim:
            sonuc = {s: round(statistics.mean(v)) for s, v in erisim.items()}
            en = max(sonuc, key=sonuc.get)
            a["saatler"]["reels"] = en
            test.update(aktif=False, sonuc=sonuc, bitis=simdi().date().isoformat())
            return f"Saat denemesi bitti: ortalama erişim {sonuc}. Yeni Reels saati {en}."
    return None


def analiz(_=None):
    a = oku("ayar.json", {})
    api = Api(a)
    kuyruk = oku("kuyruk.json", [])
    olcum = oku("olcum.json", {"gonderiler": {}, "hesap": [], "etiket_puani": {}})
    olcum.setdefault("gonderiler", {})
    hesap = api.get(a["ig_user_id"], fields="followers_count,media_count")
    olcum.setdefault("hesap", []).append({"zaman": simdi().isoformat(), **hesap})
    for k in kuyruk:
        if not k.get("media_id"):
            continue
        yas = simdi() - dt.datetime.fromisoformat(k["yayin_zamani"])
        eski = olcum["gonderiler"].get(k["media_id"], {})
        if eski.get("kesin") or yas < dt.timedelta(hours=6):
            continue
        metrik = "reach,saved,shares,total_interactions" + (",views" if k["tur"] == "reels" else "")
        try:
            m = api.get(f"{k['media_id']}/insights", metric=metrik)
            olcum["gonderiler"][k["media_id"]] = {
                "kaynak": k["kaynak"], "tur": k["tur"], "zaman": k["yayin_zamani"], "kesin": yas > dt.timedelta(hours=OLCUM_SAAT * 3),
                **{d["name"]: d["values"][0]["value"] for d in m["data"]}}
        except Exception as e:
            print("İstatistik alınamadı:", k["kaynak"], e)
    toplam, adet = {}, {}
    for k in kuyruk:
        g = olcum["gonderiler"].get(k.get("media_id") or "")
        if g and g.get("reach") is not None:
            for t in re.findall(r"#\w+", k["aciklama"]):
                toplam[t.lower()] = toplam.get(t.lower(), 0) + g["reach"]
                adet[t.lower()] = adet.get(t.lower(), 0) + 1
    olcum["etiket_puani"] = {t: round(toplam[t] / adet[t], 1) for t in toplam}
    olcum["etiket_adet"] = adet
    etiket_arastir(api, a, olcum)
    saat_notu = saat_testi(a, kuyruk, olcum)
    yaz("olcum.json", olcum)
    yaz("ayar.json", a)
    rapor(a, olcum, kuyruk, saat_notu)


def rapor(a, olcum, kuyruk, saat_notu):
    h = olcum["hesap"]
    onceki = next((x for x in reversed(h[:-1]) if simdi() - dt.datetime.fromisoformat(x["zaman"]) > dt.timedelta(days=6)), None)
    artis = h[-1].get("followers_count", 0) - onceki.get("followers_count", 0) if onceki else None
    test = a.get("saat_testi", {})
    s = [f"# Tellal raporu · {simdi():%d.%m.%Y %H:%M}", "",
         f"- Takipçi: {h[-1].get('followers_count')}" + (f" (son hafta {artis:+d})" if artis is not None else ""),
         f"- Yayınlanan gönderi: {sum(1 for k in kuyruk if k['durum'] == 'yayinlandi')} · bekleyen: {sum(1 for k in kuyruk if k['durum'] == 'bekliyor')}",
         f"- Reels saati: {a['saatler']['reels']}" + (f" (deneme sürüyor: {', '.join(test['adaylar'])})" if test.get("aktif") else ""),
         f"- Stokta kalan Reels: {len([x for x in stok() if x['tur'] == 'reels' and x['id'] not in {k['kaynak'] for k in kuyruk}])}"]
    if saat_notu:
        s.append(f"- {saat_notu}")
    s += ["", "## En çok erişen gönderiler"]
    for g in sorted(olcum["gonderiler"].values(), key=lambda g: -(g.get("reach") or 0))[:10]:
        s.append(f"- {g['kaynak']}: erişim {g.get('reach')}, kaydetme {g.get('saved')}, paylaşım {g.get('shares')}, izlenme {g.get('views', '-')}")
    s += ["", "## Etiketler (kendi gönderilerimizde ortalama erişim)"]
    s += [f"- {t}: {p}" for t, p in sorted(olcum["etiket_puani"].items(), key=lambda x: -x[1])[:15]]
    s += ["", f"Aday etiketler: {' '.join(a['etiketler']['aday'])}", f"Keşif listesi: {' '.join(a['etiketler'].get('kesif', []))}"]
    (DURUM / "rapor.md").write_text("\n".join(s) + "\n", encoding="utf-8")
    print("\n".join(s))


# ---------------- saatlik iş ----------------
def calis(_=None):
    a = oku("ayar.json", {})
    if not a.get("ig_user_id"):
        print("Kurulum bekleniyor: durum/ayar.json içinde ig_user_id yok.")
        return
    otomatik = a.setdefault("otomatik", {})
    an = simdi()
    adimlar = []
    # ajanda stoğunda (zamanlı öğeler) plan her çalışmada: yeni stok bir sonraki saatte kuyruğa girsin
    if any(s.get("zaman") for s in stok()) or otomatik.get("plan", "") < (an - dt.timedelta(hours=12)).isoformat():
        adimlar.append(("plan", plan))
    adimlar.append(("yayinla", lambda: yayinla(argparse.Namespace(kuru=False))))
    if otomatik.get("analiz", "") < (an - dt.timedelta(days=7)).isoformat():
        adimlar.append(("analiz", analiz))
    for ad, f in adimlar:
        try:
            f()
            a = oku("ayar.json", {})
            a.setdefault("otomatik", {})[ad] = an.isoformat()
            yaz("ayar.json", a)
        except Exception as e:
            print(f"{ad} hata: {e}")


def main():
    ap = argparse.ArgumentParser()
    alt = ap.add_subparsers(dest="komut", required=True)
    alt.add_parser("calis").set_defaults(f=calis)
    alt.add_parser("plan").set_defaults(f=plan)
    y = alt.add_parser("yayinla"); y.add_argument("--kuru", action="store_true"); y.set_defaults(f=yayinla)
    alt.add_parser("analiz").set_defaults(f=analiz)
    d = alt.add_parser("dene"); d.add_argument("medya"); d.set_defaults(f=dene)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
