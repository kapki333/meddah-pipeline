"""Bir bölümün bütün sahne görsellerini 12'lik numaralı ızgaralara böler (Gemini web dönem denetimi için).
Kullanım: python pipeline/izgara_bolum.py bolumler/<b> <cikti_klasoru>  -> <klasor>/<b>__izgara<N>.jpg"""
import subprocess
import sys
from pathlib import Path

bolum, cikti = Path(sys.argv[1]), Path(sys.argv[2])
cikti.mkdir(parents=True, exist_ok=True)
gorseller = sorted(p for p in (bolum / "gorseller").glob("S*.jpg"))
for n in range(0, len(gorseller), 12):
    hedef = cikti / f"{bolum.name}__izgara{n // 12 + 1}.jpg"
    subprocess.run([sys.executable, str(Path(__file__).parent / "izgara.py"), str(hedef), *map(str, gorseller[n:n + 12])], check=True)
    print(hedef)
