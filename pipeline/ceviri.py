"""Bölümün İngilizce başlık, açıklama ve CC altyazısını üretir (Gemini metin modeli, ücretsiz katman).

Kullanım: python pipeline/ceviri.py bolumler/<bolum> [--yeniden]
Çıktı: cikti/en/baslik.txt, cikti/en/aciklama.txt, cikti/en/altyazi.en.srt (montaj yapılmışsa)
Var olan çeviriler --yeniden verilmedikçe tekrar üretilmez. paket.py bunları pakete koyar.
"""
import argparse
import re
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "pipeline"))
import tts  # noqa: E402

MODELLER = ["gemini-2.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"]  # kota dolunca sıradakine geç
_dolu = set()
UYARI = ("🎧 Narrated in Turkish. English subtitles are available: turn on CC (captions) and choose English.")
REHBER = ("You translate content of the Turkish YouTube channel 'Meddahın Defteri' (Ottoman history stories told by an "
          "old storyteller called Meddah Efendi). Keep the channel name 'Meddahın Defteri' and the name 'Meddah Efendi' "
          "untranslated. Use natural, engaging English for an international history audience. Keep historical names in "
          "their common English forms (e.g. Mehmed II, Constantinople, Golden Horn, Janissaries). The phrases "
          "'Kayıtlara göre' = 'According to the records' and 'Rivayet muhtelif' = 'Accounts differ'.")


def sor(istemci, metin, deneme=4):
    for model in MODELLER:
        if model in _dolu:
            continue
        for i in range(deneme):
            try:
                return istemci.models.generate_content(model=model, contents=metin).text.strip()
            except Exception as e:  # geçici hata, dakikalık sınır ya da günlük kota
                s = str(e)
                if "PerDay" in s or ("RESOURCE_EXHAUSTED" in s and i >= 1):
                    print(f"  {model}: kota doldu, sıradaki modele geçiliyor")
                    _dolu.add(model)
                    break
                print(f"  {model} hata: {s[:100]}; {20 * (i + 1)} sn sonra tekrar")
                time.sleep(20 * (i + 1))
    sys.exit("Çeviri başarısız (bütün modellerin kotası dolu olabilir)")


def kod_blogu(t):
    m = re.search(r"```(?:\w+)?\n(.*?)```", t, re.S)
    return (m.group(1) if m else t).strip()


def srt_oku(t):
    bloklar = [b for b in re.split(r"\n\s*\n", t.strip()) if b.strip()]
    sonuc = []
    for b in bloklar:
        s = b.strip().split("\n")
        sonuc.append((s[0].strip(), s[1].strip(), " ".join(x.strip() for x in s[2:])))
    return sonuc


def srt_cevir(istemci, srt_yol):
    cue = srt_oku(srt_yol.read_text(encoding="utf-8"))
    cikti = []
    PARCA = 60
    for i in range(0, len(cue), PARCA):
        grup = cue[i:i + PARCA]
        girdi = "\n".join(f"{n}|{metin}" for n, _, metin in grup)
        onceki = " ".join(m for _, _, m in cue[max(0, i - 5):i])
        istem = (REHBER + "\nBelow are consecutive subtitle lines of the narration, one per line as NUMBER|TEXT. Sentences "
                 "may continue across lines. Translate into English so that each line keeps the same NUMBER and stays "
                 "short enough to read; distribute the English sentence naturally across the same lines. Return exactly "
                 f"{len(grup)} lines in the same NUMBER|TEXT format and nothing else."
                 + (f"\nPrevious context (do not translate): {onceki}" if onceki else "") + "\n\n" + girdi)
        for deneme in range(3):
            yanit = kod_blogu(sor(istemci, istem))
            satirlar = {}
            for s in yanit.splitlines():
                if "|" in s:
                    n, _, m = s.partition("|")
                    satirlar[n.strip()] = m.strip()
            if all(n in satirlar for n, _, _ in grup):
                break
            print(f"  satır sayısı tutmadı ({len(satirlar)}/{len(grup)}), tekrar")
        else:
            sys.exit("Altyazı çevirisi satır eşleşmesi başarısız")
        cikti += [(n, z, satirlar[n]) for n, z, _ in grup]
        time.sleep(4)
    return "\n\n".join(f"{n}\n{z}\n{m}" for n, z, m in cikti) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bolum")
    ap.add_argument("--yeniden", action="store_true")
    a = ap.parse_args()
    b = KOK / a.bolum
    sys.path.insert(0, str(KOK / "pipeline"))
    from paket import blok  # noqa: E402
    yayin = (b / "yayin.md").read_text(encoding="utf-8")
    uzun = yayin.split("## Shorts")[0].split("## ADIM 2")[0]
    baslik, aciklama = blok(uzun, "Başlık"), blok(uzun, "Açıklama")
    zaman = b / "cikti" / "youtube-bolumler.txt"
    if zaman.exists():
        aciklama = aciklama.replace("(montajdan sonra cikti/youtube-bolumler.txt içeriğini buraya yapıştır)",
                                    zaman.read_text(encoding="utf-8").strip())
    en = b / "cikti" / "en"
    en.mkdir(parents=True, exist_ok=True)
    istemci = tts.genai.Client(api_key=tts.anahtar())

    if a.yeniden or not (en / "baslik.txt").exists():
        t = kod_blogu(sor(istemci, REHBER + "\nTranslate this YouTube video title into an engaging English title "
                          "(max 95 characters). Reply with only the title.\n\n" + baslik))
        (en / "baslik.txt").write_text(t.strip().strip('"') + "\n", encoding="utf-8")
        print("başlık:", t.strip())
    hazir_zaman = "(montajdan sonra" not in aciklama
    if a.yeniden or not (en / "aciklama.txt").exists() or (hazir_zaman and "0:00" not in (en / "aciklama.txt").read_text(encoding="utf-8")):
        t = kod_blogu(sor(istemci, REHBER + "\nTranslate this YouTube video description into English. Keep the line "
                          "structure, emojis, timestamps and hashtags (translate hashtag words into English CamelCase, "
                          "keep #MeddahınDefteri). For book titles use the published English title if the work is well known in English (e.g. Gibbon), otherwise keep the original title. Reply with only the "
                          "translated description.\n\n" + aciklama))
        (en / "aciklama.txt").write_text(UYARI + "\n\n" + t.strip() + "\n", encoding="utf-8")
        print("açıklama çevrildi")
    srt = b / "cikti" / f"{b.name}.srt"
    if srt.exists() and (a.yeniden or not (en / "altyazi.en.srt").exists()):
        (en / "altyazi.en.srt").write_text(srt_cevir(istemci, srt), encoding="utf-8")
        print("altyazı çevrildi:", len(srt_oku(srt.read_text(encoding="utf-8"))), "satır")


if __name__ == "__main__":
    main()
