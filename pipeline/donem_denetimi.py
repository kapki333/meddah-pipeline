"""Görsellerde dönem/mantık hatası denetimi (Gemini görüntü okuma, API anahtarı .env'de).

Kullanım: python pipeline/donem_denetimi.py bolumler/<bolum> [bolumler/<bolum> ...] [--sahne S25,S26]
Her görsel; bölüm başlığı (yıl), senaryodaki "Görsel" tarifi ve anlatım metniyle birlikte sorulur.
Sonuç: bolumler/<bolum>/cikti/donem-denetimi.json (kaldığı yerden devam eder; sorunlu olanlar "sorun": true).

Çıkış noktası (24 Eki 2026): Bölüm 1'de Bizans sarayında ay-yıldızlı sancak, minareli silüet ve fetih öncesi
Ayasofya'da "Allah/Muhammed" levhaları izleyici tarafından fark edildi.
"""
import io
import json
import re
import sys
import time
from pathlib import Path

from google import genai
from google.genai import types
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tts import anahtar  # noqa: E402

KOK = Path(__file__).resolve().parent.parent
# günlük kota modele göre ayrı: biri dolunca sıradakine geç (2.5-flash sona: sabah raporu da onu kullanıyor)
MODELLER = ["gemini-3.5-flash", "gemini-3.6-flash", "gemini-3-flash-preview", "gemini-3.7-flash", "gemini-2.5-flash"]
mi = 0
BEKLE = 7  # sn; ücretsiz katmanda dakikada ~10 istek

KURALLAR = """You are a strict historical-accuracy reviewer for an animated documentary about Ottoman history.
Report ONLY clear, visible anachronisms or logical contradictions. Typical errors to look for:
- Constantinople/Istanbul before 29 May 1453 or any Byzantine scene: minarets anywhere (Hagia Sophia had NO minarets),
  Islamic calligraphy roundels (the big "Allah"/"Muhammad" discs in Hagia Sophia were added in 1849), mihrab, Ottoman-style mosques
  in the skyline, crescent or star symbols in Byzantine/Christian palaces, churches or banners.
- Sultan Ahmed (Blue) Mosque with six minarets before 1617; Süleymaniye before 1557.
- Crescent-and-star together (as on the modern Turkish flag) before about 1790; the modern Turkish flag at any time.
- Christian crosses or icons on the Ottoman side, Islamic symbols on the Christian/European side, unless the scene says so.
- Firearms or cannons where the period/scene makes them impossible; modern objects; glasses, clocks, printed books where impossible.
- Readable letters or words of any script, maps with labels.
- ANY writing-like marks, even illegible: pseudo-letters, scribbles or fake calligraphy on banners, flags, placards, signs,
  scrolls, papers, books, walls or clothing. (22 Nov: a viewer-facing video showed courtiers holding red placards covered
  with meaningless squiggles; the channel owner called it a glaring error.)
- People holding objects that make no sense in the scene (e.g. courtiers in a throne room holding signs/placards).
- Obvious logical contradictions with the scene description (wrong season/time of day, a character who should be old drawn young, etc.).
Do NOT report art style, ordinary simplification, plain red banners, plain crescents on Ottoman banners after 1453, or minor costume details.
For every problem give "ciddiyet": "yuksek" if an ordinary viewer would notice it and call it a mistake (wrong religion's symbols,
minarets/mosques/calligraphy before the conquest, crescent-and-star flags, modern objects, readable text, ANY fake/illegible writing marks, meaningless placards, obvious firearms in the wrong era);
otherwise "dusuk" (expert nitpicks: drum hardware, candle physics, small costume or weapon details, exact dates of a background event).
"sorun" is true only if at least one problem is "yuksek". "duzeltme" must fix only the "yuksek" problems.
Answer in JSON only."""

SEMA = types.Schema(type="OBJECT", required=["sorun", "sorunlar", "duzeltme"], properties={
    "sorun": types.Schema(type="BOOLEAN"),
    "sorunlar": types.Schema(type="ARRAY", items=types.Schema(type="OBJECT", required=["ne", "nerede", "ciddiyet"], properties={
        "ne": types.Schema(type="STRING", description="Türkçe kısa açıklama"),
        "nerede": types.Schema(type="STRING", description="görselin neresinde (Türkçe)"),
        "ciddiyet": types.Schema(type="STRING", enum=["yuksek", "dusuk"])}, )),
    "duzeltme": types.Schema(type="STRING", description="English image-edit instruction that fixes only these errors and keeps everything else identical; empty if no error"),
})


def sahne_bilgisi(bolum):
    """senaryo.md -> {sahne: (görsel tarifi, anlatım)} ; başlık satırı (yıl/dönem)"""
    metin = (bolum / "senaryo.md").read_text(encoding="utf-8")
    baslik = metin.splitlines()[0].lstrip("# ").strip()
    bilgi = {}
    for parca in re.split(r"^### ", metin, flags=re.M)[1:]:
        ad = parca.split("\n", 1)[0].strip()
        gorsel = re.search(r"\*\*Görsel:\*\*\s*(.+)", parca)
        anlatim = " ".join(l[2:] for l in parca.splitlines() if l.startswith("> "))
        bilgi[ad] = (gorsel.group(1).strip() if gorsel else "", anlatim[:600])
    return baslik, bilgi


def kucult(yol):
    im = Image.open(yol).convert("RGB")
    im.thumbnail((1280, 1280))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return b.getvalue()


def sor(istemci, istem, veri):
    global mi
    for deneme in range(8):
        try:
            y = istemci.models.generate_content(
                model=MODELLER[mi], contents=[types.Part.from_bytes(data=veri, mime_type="image/jpeg"), istem],
                config=types.GenerateContentConfig(system_instruction=KURALLAR, response_mime_type="application/json",
                                                   response_schema=SEMA, temperature=0.1))
            return json.loads(y.text)
        except Exception as e:  # kota / geçici hata: bekle, tekrar dene
            m = str(e)
            if "RESOURCE_EXHAUSTED" in m and "PerDay" in m or "NOT_FOUND" in m:
                mi += 1
                if mi == len(MODELLER):
                    sys.exit("Bütün modellerin günlük sınırı doldu; yarın aynı komutla devam et.")
                print(f"  model değişti -> {MODELLER[mi]}", flush=True)
                continue
            time.sleep(60 if "RESOURCE_EXHAUSTED" in m or "429" in m else 15)
    return None


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    secili = None
    if "--sahne" in sys.argv:
        secili = set(sys.argv[sys.argv.index("--sahne") + 1].split(","))
        argv = [a for a in argv if a not in (sys.argv[sys.argv.index("--sahne") + 1],)]
    istemci = genai.Client(api_key=anahtar(), http_options=types.HttpOptions(timeout=90000))  # 22 Kas: zaman aşımı yoksa takılıyordu
    for b in argv:
        bolum = KOK / b
        baslik, bilgi = sahne_bilgisi(bolum)
        cikti = bolum / "cikti" / "donem-denetimi.json"
        sonuc = json.loads(cikti.read_text(encoding="utf-8")) if cikti.exists() else {}
        gorseller = sorted((bolum / "gorseller").glob("*.jpg"))
        for g in gorseller:
            ad = g.stem
            if secili and ad not in secili:
                continue
            if ad in sonuc and not secili and sonuc[ad].get("boyut") == g.stat().st_size and sonuc[ad].get("surum") == 3:
                continue
            tarif, anlatim = bilgi.get(ad, ("", ""))
            istem = (f"Episode: {baslik}\nScene {ad} description (Turkish): {tarif}\nNarration (Turkish): {anlatim}\n"
                     "List the anachronisms/logical errors visible in this image.")
            c = sor(istemci, istem, kucult(g))
            if c is None:
                print(f"{bolum.name}/{ad}: cevap yok", flush=True)
                continue
            c["boyut"] = g.stat().st_size
            c["surum"] = 3  # 2: ciddiyet ayrımı (yalnız "yuksek" düzeltilir); 3: sahte/okunmaz yazı ve anlamsız pankart (22 Kas)
            sonuc[ad] = c
            cikti.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
            if c["sorun"]:
                print(f"{bolum.name}/{ad}: " + " | ".join(f"{s['ne']} ({s['nerede']})" for s in c["sorunlar"]
                                                         if s.get("ciddiyet") == "yuksek"), flush=True)
            time.sleep(BEKLE)
        n = sum(1 for v in sonuc.values() if v.get("sorun"))
        print(f"=== {bolum.name}: {len(sonuc)} görsel, {n} sorunlu", flush=True)


if __name__ == "__main__":
    main()
