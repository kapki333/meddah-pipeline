"""gorsel-plani.json -> Gemini sayfasına yapıştırılacak window.__plan JS'i (bkz. pipeline/gemini_kuyruk.js).

Kullanım: python pipeline/plan_js.py bolumler/<bolum> [--eksik]
--eksik: yalnızca gorseller/ klasöründe henüz olmayan sahneleri ve referansı olmayan karakter sayfalarını yazar.
Çıktı: bolumler/<bolum>/cikti/plan.js (içeriği javascript aracına olduğu gibi verilir)
"""
import argparse
import json
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
# 2026-10-18: "Character reference sheet ... Ottoman prince" biçimi bazı karakterlerde reddedildi;
# "Character design sheet for an animated history documentary" + düz arka plan biçimi kabul edildi.
SAYFA = ("Character design sheet for an animated history documentary: full-body front view, three-quarter view, side profile, "
         "and three head close-ups ({ifade}). {tarif}. Plain light background. 16:9 landscape. No text, no labels.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bolum")
    ap.add_argument("--eksik", action="store_true")
    a = ap.parse_args()
    bolum = KOK / a.bolum
    plan = json.loads((bolum / "gorsel-plani.json").read_text(encoding="utf-8"))
    js = {}
    for ad, s in plan["sahneler"].items():
        if "kopya" in s:
            continue
        if a.eksik and (bolum / "gorseller" / f"{ad}.jpg").exists():
            continue
        js[ad] = {"p": s["prompt"], "refler": s.get("ref")}
    for ad, k in plan.get("karakter_sayfalari", {}).items():
        sheet = KOK / "referans" / k["klasor"] / "sheet-v1.jpg"
        if a.eksik and sheet.exists():
            continue
        tarif, _, ifade = k["prompt"].partition(". Expressions: ")
        js["sayfa-" + ad] = {"ham": True, "refler": None, "p": SAYFA.format(ifade=ifade or "calm, determined, thoughtful", tarif=tarif[:1].upper() + tarif[1:])}
    cikti = bolum / "cikti"
    cikti.mkdir(exist_ok=True)
    yol = cikti / "plan.js"
    yol.write_text("window.__plan=" + json.dumps(js, ensure_ascii=False) + ";Object.keys(window.__plan).length", encoding="utf-8")
    eksik_ref = sorted({r for s in js.values() for r in (s["refler"] or [])
                        if not (KOK / plan["ref_yollari"].get(r, "yok")).exists()})
    print(f"{yol}: {len(js)} öğe" + (f"; referansı henüz olmayan: {', '.join(eksik_ref)}" if eksik_ref else ""))


if __name__ == "__main__":
    main()
