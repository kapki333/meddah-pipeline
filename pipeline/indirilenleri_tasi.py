"""Gemini'den indirilen 'Gemini_Generated_Image_<ad>.jpg' dosyalarını hedef klasöre '<ad>.jpg' olarak taşır.
Aynı adın birden fazla indirmesi varsa (ör. 'S05 (1).jpg') en yenisi kalır.

Kullanım: python pipeline/indirilenleri_tasi.py bolumler/11-gemiler-karadan/gorseller
"""
import re
import sys
from pathlib import Path

INDIRILENLER = Path.home() / "Downloads"
hedef = Path(__file__).resolve().parent.parent / sys.argv[1]
hedef.mkdir(parents=True, exist_ok=True)
gruplar = {}
for f in INDIRILENLER.glob("Gemini_Generated_Image_*.jpg"):
    ad = f.stem.removeprefix("Gemini_Generated_Image_").split(" (")[0]
    if re.fullmatch(r"[a-z0-9]{16}", ad):  # Gemini'nin kendi rastgele adı: bizim adlandırdığımız dosya değil, dokunma
        continue
    gruplar.setdefault(ad, []).append(f)
for ad, dosyalar in sorted(gruplar.items()):
    dosyalar.sort(key=lambda x: x.stat().st_mtime)
    dosyalar[-1].replace(hedef / f"{ad}.jpg")
    for eski in dosyalar[:-1]:
        eski.unlink()
    print(f"OK {ad}.jpg")
print(f"Klasörde {len(list(hedef.glob('*.jpg')))} görsel")
