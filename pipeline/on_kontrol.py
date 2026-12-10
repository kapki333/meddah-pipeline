"""Seslendirmeden ÖNCE metin denetimi (28 Ekim 2026): hata ses kotası harcanmadan yakalansın.

Kullanım:
  python pipeline/on_kontrol.py                 bekleyen (sesi üretilmemiş) bütün kısa senaryolar
  python pipeline/on_kontrol.py kanal/ozel-shorts/tam-16.json ...

ozel_shorts.py seslendirmeden önce bunu çağırır; "hata" varsa seslendirmez (kota harcanmaz).
saglik.py de bekleyenleri denetleyip ajandada gösterir.

Kurallar (kanal/kaynaklar/dopamin-dongusu-x.md + kullanıcı kararları, 28 Eki):
- rakamlar yazıya doğru çevriliyor mu (1389 → "bin üç yüz seksen dokuz"); çevrilemeyen sayı kalmasın
- metindeki yıllar ilgili bölümün senaryosunda geçiyor mu (yazım hatası: 1398 / 1389)
- anlatıcı soru sormaz: soru işareti yalnız son satırda (yorum sorusu)
- "Kayıtlara göre" en çok bir kez; "herkes ... sanıyordu" gibi uydurma kanaat yok
- görsel/sfx dosyaları var mı, yasaklı sfx yok mu, vurgu (*) çiftleri kapalı mı
- Tam Hikâye ~60 sn: 150 kelimeyi geçmesin
"""
import json
import re
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "pipeline"))
YASAK_SFX = {"kapi"}  # 27 Eki: "osuruk gibi" (kullanıcı)
EFEKTLER = {"sis", "duman", "isik_titreme", "ates_isigi", "kivilcim", "yagmur"}  # animasyon.Efektler


def bolum_dizini(no):
    return next((KOK / "bolumler").glob(f"{no}-*"), None)


def denetle(cfg):
    """[(seviye, mesaj)] — seviye: hata (seslendirme durur) | uyari."""
    from ozel_shorts import okunur
    sonuc = []
    satirlar = cfg.get("satirlar", [])
    metinler = [s.get("metin", "") for s in satirlar]
    tum = " ".join(metinler)
    tur = cfg.get("tur", "ozel")

    # rakamlar: okunur() sonrası rakam kalmamalı
    kalan = re.findall(r"\d[\d.,]*", okunur(tum.replace("*", "")))
    if kalan:
        sonuc.append(("hata", f"Yazıya çevrilemeyen sayı: {', '.join(sorted(set(kalan)))} (yazıyla yaz ya da sadeleştir)"))

    # yıllar senaryoda geçiyor mu
    b = bolum_dizini(cfg.get("ilgili", "")) if cfg.get("ilgili") else None
    if b and (b / "senaryo.md").exists():
        senaryo = (b / "senaryo.md").read_text(encoding="utf-8")
        for yil in sorted(set(re.findall(r"(?<!\d)(1[0-9]{3})(?!\d)", tum))):
            if yil not in senaryo and yil not in cfg.get("yil_onay", []):  # yil_onay: kaynaktan doğrulanmış, senaryoda geçmeyen yıl
                sonuc.append(("uyari", f"{yil} yılı {b.name} senaryosunda geçmiyor (yazım hatası olabilir)"))

    # anlatıcı soru sormaz (yalnız son satır)
    for i, m in enumerate(metinler[:-1]):
        if "?" in m and tur in ("tam", "ozel"):
            sonuc.append(("uyari", f"{i + 1}. satırda soru var; soruyu anlatıcı sormasın, bilgiyi eksik ver: {m[:60]}"))
    if len(re.findall(r"[Kk]ayıtlara göre", tum)) > 1:
        sonuc.append(("uyari", "'Kayıtlara göre' birden fazla geçiyor"))
    if re.search(r"\bherkes\b[^.]*\b(sanı|düşün)", tum, re.I):
        sonuc.append(("uyari", "'Herkes ... sanıyordu' kalıbı: uydurma kanaat olmasın ('kâğıt üzerinde', 'ilk bakışta' kullan)"))

    # uzunluk
    kelime = len(tum.split())
    if tur == "tam" and kelime > 150:
        sonuc.append(("uyari", f"{kelime} kelime: Tam Hikâye ~60 sn için 150'yi geçmesin"))

    # dosyalar, efekt, vurgu
    for i, s in enumerate(satirlar):
        g = s.get("gorsel")
        if g and not (KOK / g).exists():
            sonuc.append(("hata", f"{i + 1}. satırın görseli yok: {g}"))
        sfx = s.get("sfx")
        if sfx in YASAK_SFX:
            sonuc.append(("hata", f"{i + 1}. satırda yasaklı ses efekti: {sfx}"))
        elif sfx and not (KOK / "kanal" / "sfx" / f"{sfx}.wav").exists():
            sonuc.append(("hata", f"{i + 1}. satırın ses efekti yok: {sfx}"))
        for e in s.get("efekt", []):
            if e not in EFEKTLER:
                sonuc.append(("uyari", f"{i + 1}. satırda bilinmeyen efekt: {e}"))
        if s.get("metin", "").count("*") % 2:
            sonuc.append(("hata", f"{i + 1}. satırda vurgu (*) kapanmamış"))
    k = cfg.get("kapak", {}).get("gorsel")
    if k and not (KOK / k).exists():
        sonuc.append(("hata", f"Kapak görseli yok: {k}"))
    return sonuc


def bekleyenler():
    d = KOK / "kanal" / "ozel-shorts"
    return [p for p in sorted(d.glob("*.json")) if not (d / "cikti" / f"{p.stem}.wav").exists()]


def main():
    yollar = [Path(a) for a in sys.argv[1:]] or bekleyenler()
    toplam_hata = 0
    for p in yollar:
        p = p if p.is_absolute() else KOK / p
        cfg = json.loads(p.read_text(encoding="utf-8"))
        bulgu = denetle(cfg)
        toplam_hata += sum(1 for s, _ in bulgu if s == "hata")
        print(f"{'✗' if any(s == 'hata' for s, _ in bulgu) else '⚠' if bulgu else '✓'} {p.stem}")
        for s, m in bulgu:
            print(f"    [{s}] {m}")
    sys.exit(1 if toplam_hata else 0)


if __name__ == "__main__":
    main()
