"""Meddahın Defteri · sağlık kontrolü (28 Ekim 2026, kullanıcı isteği: "serüvenimiz kontrollü ve eksiksiz olsun").

Kullanım: python pipeline/saglik.py   → paylasim/saglik.json (+ ekrana özet)
Ajanda (pipeline/ajanda.py) bunu günde birkaç kez kendisi çalıştırır ve sonucu sayfanın üstünde gösterir.
Önce takvimi yeniler (ajanda/Excel güncel olsun), sonra üretim hattını, yakın günlerin dosyalarını, Tellal'ı ve Defter'i denetler.
Hiçbir şeyi değiştirmez, yayınlamaz; yalnız okur ve raporlar.
"""
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "pipeline"))
CIKTI = KOK / "paylasim" / "saglik.json"
BULUT = KOK / "tellal-bulut"
GECE6_LOG = [KOK / "kayitlar" / "gece6.log"]  # gece6 proje içine taşındıktan sonraki yer; eski yer aşağıda aranır
GIZLI = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def calistir(*arg, zaman=120):
    try:
        return subprocess.run(arg, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=zaman, creationflags=GIZLI)
    except Exception as e:  # noqa: BLE001
        return subprocess.CompletedProcess(arg, 1, "", str(e))


def surecler():
    """Çalışan süreçlerin komut satırları (gece6 bash döngüsü vb.)."""
    r = calistir("powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process | % { $_.CommandLine } | ? { $_ }")
    return r.stdout.splitlines()


def sure(yol, akim):
    r = calistir("ffprobe", "-v", "error", "-select_streams", f"{akim}:0", "-show_entries", "stream=duration",
                 "-of", "csv=p=0", str(yol), zaman=30)
    try:
        return float(r.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        return None


def normal(s):
    s = re.sub(r"#\w+", "", s.lower())
    s = re.sub(r"·\s*sayfa \d+", "", s)
    return re.sub(r"[^a-zçğıöşüâî0-9]", "", s)


def main():
    an = dt.datetime.now()
    bugun = an.date()
    bulgular = []

    def ekle(seviye, baslik, ayrinti=""):
        bulgular.append({"seviye": seviye, "baslik": baslik, "ayrinti": ayrinti})

    # 0) takvimi yenile (ajanda, Excel, BUGUN klasörü güncel olsun)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    t = subprocess.run([sys.executable, "-u", str(KOK / "pipeline" / "takvim.py")], cwd=KOK, env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=GIZLI)
    if t.returncode:
        ekle("hata", "Takvim yenilenemedi", (t.stderr or t.stdout)[-400:])

    import takvim
    yapildi = takvim.yapilanlar()
    rows, bol = takvim.satirlar_kur()

    # 1) ses/üretim hattı (gece6) çalışıyor mu, bugün koştu mu
    satirlar = surecler()
    gece6 = [s for s in satirlar if "gece6.sh" in s]
    if not gece6:
        ekle("hata", "Üretim hattı (gece6) çalışmıyor",
             "Bilgisayar yeniden başlamış olabilir. Claude'a 'gece6'yı başlat' de.")
    else:
        ekle("ok", "Üretim hattı (gece6) çalışıyor")
    loglar = GECE6_LOG + sorted(Path(os.environ.get("TEMP", "")).glob("claude/*/*/scratchpad/gece6.log"))
    # en yeni kayıt (29 Eki: ilk bulunan eski bir kopyaydı, yanlış "çalışmamış" uyarısı veriyordu)
    log = max((p for p in loglar if p.exists()), key=lambda p: p.stat().st_mtime, default=None)
    # gece6 Pasifik 00:05'te başlar (yaz 10:05 / kış 11:05 TR); denetim başlangıçtan 35 dk sonra (eski sabit 10:40 kışın erken uyarıyordu)
    try:
        from zoneinfo import ZoneInfo
        baslangic = dt.datetime.combine(an.date(), dt.time(0, 5), ZoneInfo("America/Los_Angeles")).astimezone(ZoneInfo("Europe/Istanbul"))
        esik = (baslangic + dt.timedelta(minutes=35)).time()
    except Exception:
        esik = dt.time(11, 40)
    if log and an.time() >= esik:
        metin = log.read_text(encoding="utf-8", errors="replace")
        gun_ad = an.strftime("%a %b %d").replace(" 0", "  ")  # bash date: "Wed Oct 28"
        bugun_basi = dt.datetime.combine(an.date(), dt.time(0)).timestamp()
        bugun_ses = any(w.stat().st_mtime >= bugun_basi for w in
                        list((KOK / "kanal" / "ozel-shorts" / "cikti").glob("*.wav")) + list(KOK.glob("bolumler/*/ses/*.wav")))
        # 7 Ara: bash date Türkçe yazmaya başladı ("===  7 Ara 2026 Pzt 12:04:19")
        ay_tr = "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split()[an.month - 1]
        tr_ad = re.search(rf"(?<!\d){an.day} {ay_tr} {an.year}", metin)
        if an.strftime("%a %b %d") not in metin and gun_ad not in metin and not tr_ad and not bugun_ses:
            ekle("uyari", "Üretim hattı bugün çalışmamış", f"{log.name} içinde bugünün başlangıcı yok, bugün ses de üretilmemiş.")
        # yalnız bugünkü çalışma; günlük kota dolması (beklenen) hata sayılmaz
        bugunku = metin[metin.rfind("gün başladı"):] if "gün başladı" in metin else metin[-20000:]
        bloklar = bugunku.split("Traceback (most recent call last):")[1:]
        hatalar = [b for b in bloklar if not re.search(r"GunlukKota|RESOURCE_EXHAUSTED|kota", b)]
        if hatalar:
            son_satir = [l for l in hatalar[-1].splitlines() if l.strip()][:40][-1]
            ekle("uyari", "Üretim kaydında hata var", son_satir[-200:])

    # 2) uzun video tamponu: yayına hazır bölümler kaç gün ileriyi kapsıyor
    uzun = sorted((r for r in rows if r["platform"] == "YouTube · Uzun video" and r["tarih"] >= bugun),
                  key=lambda r: r["tarih"])
    ilk_eksik = next((r for r in uzun if not r["hazir"]), None)
    if ilk_eksik:
        gun = (ilk_eksik["tarih"] - bugun).days
        seviye = "hata" if gun < 5 else "uyari" if gun < 10 else "ok"
        ekle(seviye, f"Uzun video tamponu: {gun} gün",
             f"Hazır olmayan ilk bölüm {ilk_eksik['tarih']:%d.%m} ({ilk_eksik['icerik'][:50]}).")

    # 2b) 7 Ara: kanal yalnız Shorts (günde 5). Planlı YouTube Shorts kaç gün ileriye var; bitmeden yeni içerik gerekir
    sh = [r["tarih"] for r in rows if r["platform"].startswith("YouTube · Shorts") and r["tarih"] >= bugun]
    if sh:
        gun = (max(sh) - bugun).days
        seviye = "hata" if gun < 7 else "uyari" if gun < 21 else "ok"
        ekle(seviye, f"Shorts stoğu: {gun} gün", f"Son planlı Shorts {max(sh):%d.%m}; ondan sonrası için yeni Shorts üretilmeli.")

    # 3) yakın günlerin paylaşımları: dosya hazır mı, video sağlam mı (görüntü/ses süresi)
    onbellek = {}
    if CIKTI.exists():
        try:
            onbellek = json.loads(CIKTI.read_text(encoding="utf-8")).get("_sure", {})
        except ValueError:
            pass
    yeni_onbellek = {}
    for r in sorted(rows, key=lambda r: (r["tarih"], r["saat"])):
        if not bugun <= r["tarih"] <= bugun + dt.timedelta(days=3) or r["anahtar"] in yapildi:
            continue
        if "Story" in r["platform"]:
            continue
        _, dosya, _ = takvim.dosya_bul(r, bol, yapildi)
        ad = f"{r['tarih']:%d.%m} {r['saat']} · {r['platform']} · {r['icerik'][:45]}"
        if not r["hazir"] or not dosya or not Path(dosya).exists():
            ekle("hata" if r["tarih"] <= bugun + dt.timedelta(days=1) else "uyari", "Dosya hazır değil", ad)
            continue
        if str(dosya).endswith(".mp4"):
            p = Path(dosya)
            anahtar = f"{p}|{p.stat().st_mtime:.0f}"
            v_a = onbellek.get(anahtar) or [sure(p, "v"), sure(p, "a")]
            yeni_onbellek[anahtar] = v_a
            v, a = v_a
            if v is None or a is None or abs(v - a) > 1.0:
                ekle("hata", "Video bozuk olabilir (görüntü/ses süresi tutmuyor)", f"{ad} · görüntü {v} sn, ses {a} sn")

    # 4) kaçırılanlar (son 7 gün, Story hariç)
    import paket
    kacan = [r for r in rows if bugun - dt.timedelta(days=7) <= r["tarih"] < bugun and r["anahtar"] not in yapildi
             and "Story" not in r["platform"]
             and not (r["platform"].startswith("YouTube") and r["tarih"] < paket.HIKAYE_BASI)]  # eski düzen telafi edilmez
    if kacan:
        ekle("uyari", f"Kaçırılan {len(kacan)} paylaşım (ajandada Kalanlar)",
             "; ".join(f"{r['tarih']:%d.%m} {r['icerik'][:35]}" for r in kacan[:5]))

    # 5) Instagram Reels tamponu: hazır Reels kesintisiz kaç gün ileriye var
    ig = {}
    for r in rows:
        if r["platform"].startswith("Instagram · Reels") and r["tarih"] >= bugun:
            ig.setdefault(r["tarih"], []).append(r["hazir"])
    g, gun = bugun, 0
    while any(ig.get(g, [])):
        gun += 1
        g += dt.timedelta(days=1)
    if ig:  # 19 Kas 2026: Instagram hesabı kapatıldı; takvimde IG satırı yoksa bu kontrol susar
        ekle("ok" if gun >= 7 else "uyari" if gun >= 3 else "hata", f"Instagram Reels tamponu: {gun} gün",
             f"{g:%d.%m} için hazır Reels yok. Yeni Tam Hikâye / Leyla Shorts yazılmalı.")

    # 6) başlık çakışması: bekleyen YouTube Shorts başlıkları yayındakilerle ya da birbiriyle aynı mı
    yayinda = []
    ytcsv = BULUT / "defter" / "youtube.csv"
    if ytcsv.exists():
        yayinda = list({x["video_id"]: x["baslik"] for x in csv.DictReader(ytcsv.open(encoding="utf-8"))}.values())
    gorulen = {normal(b)[:30]: f"yayında: {b[:50]}" for b in yayinda}
    for r in sorted(rows, key=lambda r: (r["tarih"], r["saat"])):
        if not r["platform"].startswith("YouTube · Shorts") or r["anahtar"] in yapildi:
            continue
        if not bugun <= r["tarih"] <= bugun + dt.timedelta(days=14):
            continue
        k = normal(r["icerik"])[:30]
        if k in gorulen:
            ekle("uyari", "Başlık çakışması", f"{r['tarih']:%d.%m} '{r['icerik'][:45]}' ↔ {gorulen[k]}")
        gorulen.setdefault(k, f"{r['tarih']:%d.%m} '{r['icerik'][:45]}'")

    # 7) Defter (bulut ölçüm) güncel mi
    st = BULUT / "defter" / "son-toplama.json"
    if st.exists():
        try:
            z = dt.datetime.fromisoformat(json.loads(st.read_text(encoding="utf-8"))["zaman"]).replace(tzinfo=None)
            saat = (an - z).total_seconds() / 3600
            ekle("uyari" if saat > 36 else "ok", f"Defter ölçümü {saat:.0f} saat önce",
                 "Sabah raporu gelmemiş olabilir." if saat > 36 else "")
        except (ValueError, KeyError):
            pass

    # 8) Tellal: hata veren ya da saati geçip paylaşılmamış gönderi
    for k, d in takvim.tellal_kuyrugu().items():
        if d == "hata" and k not in yapildi:  # 31 Eki: elle paylaşılıp tiklenince düşer
            ekle("hata", "Tellal bir gönderiyi paylaşamadı", f"{k} · elle paylaşıp ajandada tikle")
    try:
        stok = json.loads((BULUT / "stok" / "stok.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        stok = []
    durum = takvim.tellal_kuyrugu()
    for s in stok:
        if not s.get("zaman"):
            continue
        z = dt.datetime.fromisoformat(s["zaman"]).replace(tzinfo=None)
        if z + dt.timedelta(hours=1) < an and durum.get(s["id"]) != "yayinlandi" and s["id"] not in yapildi:
            ekle("uyari", "Tellal gönderisi saatinde paylaşılmamış",
                 f"{s['baslik']} ({z:%d.%m %H:%M}). Ajandada '🤖 Tellal'a paylaştır' düğmesine bas.")

    # 9) disk
    bos = shutil.disk_usage(str(KOK)).free / 1e9
    if bos < 30:
        ekle("uyari" if bos > 10 else "hata", f"Diskte {bos:.0f} GB boş yer kaldı")

    # 9b) seslendirilmeyi bekleyen kısa senaryoların ön kontrolü (hata kalırsa ertesi sabah seslendirilmez)
    try:
        import on_kontrol
        for p in on_kontrol.bekleyenler():
            bulgu = on_kontrol.denetle(json.loads(p.read_text(encoding="utf-8")))
            for s, m in bulgu:
                ekle("hata" if s == "hata" else "uyari", f"Ön kontrol · {p.stem}", m)
    except Exception as e:  # noqa: BLE001
        ekle("uyari", "Ön kontrol çalışmadı", str(e)[:200])

    # 10) sürüm takibi: metin/ayar/araç değişiklikleri günde birkaç kez kendiliğinden kaydedilir (geri alınabilsin)
    if (KOK / ".git").exists():
        calistir("git", "-C", str(KOK), "add", "-A")
        if calistir("git", "-C", str(KOK), "diff", "--cached", "--quiet").returncode:
            r = calistir("git", "-C", str(KOK), "commit", "-q", "-m", f"Otomatik kayıt {an:%Y-%m-%d %H:%M}")
            if r.returncode:
                ekle("uyari", "Sürüm kaydı yapılamadı", (r.stderr or r.stdout)[-200:])

    sira = {"hata": 0, "uyari": 1, "ok": 2}
    bulgular.sort(key=lambda b: sira[b["seviye"]])
    sonuc = {"zaman": an.isoformat(timespec="minutes"),
             "durum": "hata" if any(b["seviye"] == "hata" for b in bulgular)
             else "uyari" if any(b["seviye"] == "uyari" for b in bulgular) else "ok",
             "bulgular": bulgular, "_sure": yeni_onbellek}
    CIKTI.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Sağlık ({sonuc['zaman']}): {sonuc['durum']}")
    for b in bulgular:
        print(f"  [{b['seviye']}] {b['baslik']}" + (f" — {b['ayrinti']}" if b["ayrinti"] else ""))


if __name__ == "__main__":
    main()
