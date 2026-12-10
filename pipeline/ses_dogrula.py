"""Seslendirme parçalarını senaryoyla karşılaştırır: atlanan veya fazladan okunan bölümleri raporlar.

Kullanım: python pipeline/ses_dogrula.py bolumler/12-son-gece
"""
import difflib
import json
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from faster_whisper import WhisperModel  # noqa: E402
from montaj import normal  # noqa: E402

bolum = Path(__file__).resolve().parent.parent / sys.argv[1]
ses = bolum / "ses"
model = WhisperModel("small", device="cpu", compute_type="int8")
toplam = 0.0
for p in json.loads((ses / "manifest.json").read_text(encoding="utf-8")):
    wav = ses / p["dosya"]
    if not wav.exists():  # henüz üretilmemiş parça (kota): atla, raporda göster
        print(f"{p['dosya']:<24} henüz yok")
        continue
    with wave.open(str(wav)) as w:
        sure = w.getnframes() / w.getframerate()
    toplam += sure
    a = [normal(k) for k in p["metin"].split()]
    segs, _ = model.transcribe(str(wav), language="tr")
    b = [normal(k) for s in segs for k in s.text.split()]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    print(f"{p['dosya']:22s} {sure:6.1f} sn  senaryo {len(a):3d} / ses {len(b):3d} kelime  benzerlik {sm.ratio():.2f}")
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "equal" and max(i2 - i1, j2 - j1) >= 4:  # tek kelimelik yazım farklarını atla
            print(f"    {op}: senaryo='{' '.join(a[i1:i2])[:90]}' ses='{' '.join(b[j1:j2])[:90]}'")
print(f"Toplam ses: {toplam / 60:.1f} dk")
