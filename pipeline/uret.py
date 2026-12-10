"""Bir bölümün tüm üretim hattı tek komutta: seslendirme -> ses doğrulama -> montaj -> Shorts -> thumbnail.

Kullanım:
  python pipeline/uret.py bolumler/12-son-gece
  python pipeline/uret.py bolumler/12-son-gece --atla ses        # seslendirmeyi atla (ses hazırsa)
  python pipeline/uret.py bolumler/12-son-gece --sadece montaj   # yalnızca bir adım

Her adım kaldığı yerden devam eder: üretilmiş ses parçaları, sahne klipleri ve zamanlama önbellekten gelir.
Seslendirme günlük kotaya takılırsa (ücretsiz katman: günde 10 istek) hat orada durur; ertesi gün aynı komut devam eder.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
ADIMLAR = ["ses", "dogrula", "montaj", "shorts", "thumbnail"]


def calistir(*args):
    print(f"\n=== {' '.join(args)}")
    return subprocess.run([sys.executable, "-u", *args], cwd=KOK).returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bolum")
    ap.add_argument("--atla", nargs="*", default=[], choices=ADIMLAR)
    ap.add_argument("--sadece", choices=ADIMLAR)
    a = ap.parse_args()
    bolum = KOK / a.bolum
    adimlar = [a.sadece] if a.sadece else [x for x in ADIMLAR if x not in a.atla]

    if "ses" in adimlar and calistir("pipeline/tts.py", a.bolum):
        sys.exit("Seslendirme tamamlanamadı (büyük ihtimalle günlük kota). Yarın aynı komutla devam et.")
    if "dogrula" in adimlar:
        calistir("pipeline/ses_dogrula.py", a.bolum)
    if "montaj" in adimlar and calistir("pipeline/montaj.py", a.bolum):
        sys.exit("Montaj hata verdi.")
    ayar = json.loads((bolum / "montaj.json").read_text(encoding="utf-8"))
    if "shorts" in adimlar and ayar.get("shorts"):
        calistir("pipeline/shorts.py", a.bolum)
        calistir("pipeline/shorts.py", a.bolum, "--instagram")  # Tellal stoğu için Instagram son kartı
    if "shorts" in adimlar and ayar.get("kesitler"):  # ek Reels/Shorts kesitleri: Instagram ve YouTube sürümü
        calistir("pipeline/kesit.py", a.bolum)
        calistir("pipeline/kesit.py", a.bolum, "--youtube")
    if "shorts" in adimlar and any(s.get("kapak") for s in ayar.get("shorts", []) + ayar.get("kesitler", [])):
        calistir("pipeline/shorts_kapak.py", a.bolum)
    th = ayar.get("thumbnail")
    if "thumbnail" in adimlar and th:
        gorsel, cikis = f"{a.bolum}/gorseller/{th['sahne']}.jpg", f"{a.bolum}/cikti/thumbnail.jpg"
        stil = th.get("stil", "defter")
        if stil in ("defter", "damga", "ferman"):
            # Kanal kalıbı: varsayılan defter; efsane/rivayet tartışılan bölümlerde damga
            calistir("pipeline/thumbnail_stil.py", stil, gorsel, cikis, th["baslik"], "--alt", th.get("alt", ""),
                     "--etiket", th.get("etiket", ""), "--odak", str(th.get("odak", 0.5)),
                     "--damga", th.get("damga", ""), "--yil", th.get("yil", ""))
        elif stil == "tam":
            # Tam kare kapak: sahne kareyi kaplar, en çok 3 kelime; ayarlar montaj.json "thumbnail" içinden
            ek = ["--odak", str(th.get("odak", 0.5)), "--odak-y", str(th.get("odak_y", 0.5)),
                  "--yakinlastir", str(th.get("yakinlastir", 1.0)), "--yazi-konum", th.get("yazi_konum", "sol"),
                  "--seri", th.get("seri", "kanal"), "--parlak", str(th.get("parlak", 0.0))]
            if th.get("ayna"):
                ek.append("--ayna")
            if calistir("pipeline/thumbnail_stil.py", "tam", gorsel, cikis, th["baslik"], *ek):
                print("UYARI: tam kapak üretilemedi; eski thumbnail.jpg yerinde kaldı")
        else:
            calistir("pipeline/thumbnail.py", gorsel, cikis, th["baslik"], th["alt"], "--odak", str(th.get("odak", 0.3)),
                     *(["--etiket", th["etiket"]] if th.get("etiket") else []))
    # Yükleme paketi: paylasim/Bolum-NN_.../ (video, Shorts, thumbnail, metinler)
    calistir("pipeline/ceviri.py", a.bolum)  # İngilizce başlık/açıklama/CC altyazı
    calistir("pipeline/paket.py", bolum.name[:2])
    if (bolum / "cikti" / f"{bolum.name}.mp4").exists():  # Instagram stoğu (Tellal, bulut): yeni Shorts/kesit/kaydırmalı
        calistir("pipeline/tellal.py", "stok")
        calistir("pipeline/takvim.py")  # bütün platformların takvimi: bölüm klasörlerine Instagram/TikTok + PAYLASIM-TAKVIMI.xlsx
    # Büyük ara dosyaları sil (klip önbelleği kalır; yayınlanan bölümlerde: temizle.py --klipler)
    if "montaj" in adimlar:
        calistir("pipeline/temizle.py", a.bolum)
    print(f"\nBitti. Çıktılar: {bolum / 'cikti'}")


if __name__ == "__main__":
    main()
