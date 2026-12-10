"""Bir bölümün gorseller/ klasöründe birbirine çok benzeyen (Gemini'nin önceki görseli düzenleyip tekrar verdiği) görselleri bulur.

Kullanım: python pipeline/kopya_bul.py bolumler/<bolum> [--esik 6]
Fark puanı 64 bitlik dHash Hamming mesafesidir; 0-6 = büyük ihtimalle kopya, 7-15 = göz at
(2026-10-18 ölçümü: Gemini'nin düzenleyip tekrar verdiği görseller 0-15, normal sahne çiftleri genelde 12+).
"""
import argparse
from itertools import combinations
from pathlib import Path

from PIL import Image

KOK = Path(__file__).resolve().parent.parent


def dhash(yol, boyut=8):
    im = Image.open(yol).convert("L").resize((boyut + 1, boyut), Image.LANCZOS)
    p = list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
    bitler = 0
    for y in range(boyut):
        for x in range(boyut):
            bitler = (bitler << 1) | (p[y * (boyut + 1) + x] > p[y * (boyut + 1) + x + 1])
    return bitler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bolum", nargs="+")
    ap.add_argument("--esik", type=int, default=15)
    a = ap.parse_args()
    for b in a.bolum:
        klasor = KOK / b / "gorseller"
        dosyalar = sorted(klasor.glob("*.jpg"))
        h = {d.stem: dhash(d) for d in dosyalar}
        supheli = [(x, y, bin(h[x] ^ h[y]).count("1")) for x, y in combinations(h, 2)
                   if bin(h[x] ^ h[y]).count("1") <= a.esik]
        print(f"{Path(b).name}: {len(dosyalar)} görsel, {len(supheli)} şüpheli çift"
              + "".join(f"\n  {x} ~ {y} (fark {f})" for x, y, f in supheli))


if __name__ == "__main__":
    main()
