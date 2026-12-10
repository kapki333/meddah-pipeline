"""Bir ses parçasındaki tek cümleyi yeniden okutup yerine yamalar (tüm parçayı yeniden üretmeden, 1 istek).

Kullanım:
  python pipeline/ses_yama.py bolumler/12-son-gece 01-meddah.wav "eski cümle (senaryodaki gibi)" "yeni cümle"

Orijinal dosya <ad>.orijinal.wav olarak saklanır; manifest.json'daki metin de güncellenir.
"""
import difflib
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tts  # noqa: E402
from montaj import normal  # noqa: E402

ORAN = 24000


def sessize_cek(ses, t, geri, ileri):
    """t (sn) civarındaki en yakın sessiz 100 ms'nin ortasını döndürür; yoksa yamayı durdurur (kota harcanmadan).
    2 Kas 2026: tahmini satır sonu sonraki kelimeye taşıp "Kudüs'ten" ve "Sizce"yi kesmişti;
    TTS'te cümle arası sessizlik neredeyse sıfır, kesim oraya oturunca kelime yenmez."""
    p = int(0.1 * ORAN)  # 100 ms: kelime içi kapanmalar (t, k) bundan kısa
    esik = max(60.0, float(np.percentile(np.abs(ses), 95)) * 0.01)
    adaylar = []
    for i in range(max(0, int((t - geri) * ORAN)), min(len(ses) - p, int((t + ileri) * ORAN)), p // 3):
        if np.sqrt(np.mean(ses[i:i + p] ** 2)) < esik:
            adaylar.append((i + p / 2) / ORAN)
    if not adaylar:
        # 4 Ara: cümle araları bazen 100 ms sessizlik bırakmıyor (22/04, 23/02 durdu). Yedek: aralıktaki en sessiz
        # 30 ms; yalnız gerçekten kısık sesse (p95'in %4'ü altı) kullanılır, yoksa yine durur.
        k = int(0.03 * ORAN)
        bas_i, son_i = max(0, int((t - geri) * ORAN)), min(len(ses) - k, int((t + ileri) * ORAN))
        enerji = [(float(np.sqrt(np.mean(ses[i:i + k] ** 2))), i) for i in range(bas_i, max(bas_i + 1, son_i), k // 3)]
        e, i = min(enerji) if enerji else (1e9, 0)
        if e < float(np.percentile(np.abs(ses), 95)) * 0.04:
            print(f"  uyarı: {t:.2f} sn civarında tam sessizlik yok; en kısık nokta kullanıldı ({(i + k / 2) / ORAN:.2f} sn)")
            return (i + k / 2) / ORAN
        sys.exit(f"{t:.2f} sn civarında kesim için sessizlik bulunamadı: yama yapılmadı.")
    return min(adaylar, key=lambda a: abs(a - t))


def sayi(n):
    """Rakamı yazıya (ozel_shorts.sayi_yazi 9999'a kadar; binlerle genişletildi)."""
    from ozel_shorts import sayi_yazi
    if n < 10000:
        return sayi_yazi(n)
    b, k = divmod(n, 1000)
    return f"{sayi(b)} bin" + (f" {sayi_yazi(k)}" if k else "")


def kelimeler_ac(metin):
    """4 Ara: Whisper rakam yazıyor ("25", "30.000"), senaryo yazıyla ("yirmi beş"); ikisi de yazıya çevrilip
    karşılaştırılır (18/03, 22/02 "cümle bulunamadı" diye durmuştu)."""
    metin = re.sub(r"(?<=\d)[.,](?=\d{3}(?!\d))", "", metin)
    metin = re.sub(r"\d{1,7}", lambda m: sayi(int(m.group())), metin)
    return [n for n in (normal(t) for t in metin.split()) if n]


def oku(yol):
    with wave.open(str(yol)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)


def main():
    bolum = Path(__file__).resolve().parent.parent / sys.argv[1]
    dosya, eski, yeni = sys.argv[2], sys.argv[3], sys.argv[4]
    ses = bolum / "ses"
    manifest_yolu = ses / "manifest.json"
    manifest = json.loads(manifest_yolu.read_text(encoding="utf-8"))
    parca = next(p for p in manifest if p["dosya"] == dosya)
    if eski not in parca["metin"]:
        sys.exit("Eski cümle manifest metninde birebir bulunamadı.")

    # 1) Eski cümlenin seste nerede olduğunu Whisper kelime zamanlarıyla bul
    from faster_whisper import WhisperModel
    yol = ses / dosya
    model = WhisperModel("small", device="cpu", compute_type="int8")
    kelimeler = [(n, w.start, w.end)
                 for s in model.transcribe(str(yol), language="tr", word_timestamps=True)[0] for w in s.words
                 for n in kelimeler_ac(w.word)]
    hedef = kelimeler_ac(eski)
    b = [k[0] for k in kelimeler]
    eslesme = difflib.SequenceMatcher(None, hedef, b, autojunk=False).get_matching_blocks()
    eslesen = [(m.b, m.b + m.size) for m in eslesme if m.size]
    if not eslesen or sum(m.size for m in eslesme) < len(hedef) * 0.7:
        sys.exit("Cümle seste güvenilir biçimde bulunamadı.")
    bas, son = kelimeler[eslesen[0][0]][1], kelimeler[eslesen[-1][1] - 1][2]
    print(f"Eski cümle: {bas:.2f}-{son:.2f} sn")
    eskises = oku(yol)  # kesim noktaları TTS'ten önce: sessizlik yoksa kota harcanmaz
    # 4 Ara: cümle dosyanın başındaysa (15/03, 16/02: "-0.05 sn civarında") baştan, sonundaysa sona kadar kesilir
    i0 = 0 if bas < 0.2 else int(sessize_cek(eskises, bas - 0.05, 0.4, 0.05) * ORAN)
    i1 = len(eskises) if son + 0.25 >= len(eskises) / ORAN else int(sessize_cek(eskises, son + 0.08, 0.8, 0.1) * ORAN)
    print(f"Kesim (sessizliğe çekildi): {i0 / ORAN:.2f}-{i1 / ORAN:.2f} sn")

    # 2) Yeni cümleyi aynı ses ve stille okut
    istemci = tts.genai.Client(api_key=tts.anahtar())
    yeni_yol = ses / f"_yama_{dosya}"
    tts.seslendir(istemci, yeni, parca["ses"], tts.STIL[parca["konusan"]], yeni_yol)

    # 3) Kes-yapıştır: kısa sessizlik payları ve 20 ms yumuşak geçişlerle
    yenises = oku(yeni_yol)
    pay = np.zeros(int(0.12 * ORAN), np.float32)
    g = int(0.02 * ORAN)
    yenises[:g] *= np.linspace(0, 1, g)
    yenises[-g:] *= np.linspace(1, 0, g)
    sonuc = np.concatenate([eskises[:i0], pay, yenises, pay, eskises[i1:]])
    yol.replace(yol.with_suffix(".orijinal.wav")) if not yol.with_suffix(".orijinal.wav").exists() else None
    tts.wav_yaz(yol, np.clip(sonuc, -32768, 32767).astype(np.int16).tobytes())
    yeni_yol.unlink()

    parca["metin"] = parca["metin"].replace(eski, yeni)
    manifest_yolu.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"OK: {dosya} yamalandı ({(len(sonuc) - len(eskises)) / ORAN:+.1f} sn)")


if __name__ == "__main__":
    main()
