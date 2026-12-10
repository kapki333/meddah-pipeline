#!/bin/bash
# Asıl kopya (29 Eki): yeniden başlatırken BUNU çalıştır. Kaydını kendisi kayitlar/gece6.log'a yazar
# (başlatma komutunda yönlendirme unutulunca sağlık kontrolü "bugün çalışmamış" diyordu).
# Her gün BASLA saatinde (aşağıda) ses hattı: yayın sırasıyla bölümleri üretir; kota dolunca ertesi güne bekler. Oturum kapanınca durur.
# 6 Kas 2026: Gemini kotası Pasifik gece yarısında sıfırlanır → ABD kış saatinde (Kasım başı–Mart ortası) 11:00 TR, yaz saatinde 10:00 TR.
# 10:05'te başlayınca kışın 429 alıp bütün günü kaçırıyordu. 6 Kas: BASLA artık her gün basla_hesapla ile
# kendiliğinden seçiliyor (yaz 1005 / kış 1105); Mart/Kasım'da elle değiştirmeye gerek yok.
# İlk iş Bölüm 3'ün (04) yeni Bayezid sesleri + yeniden montaj; onay için dinleme dosyası çıkarılır.
cd "$(dirname "$0")/.."  # repo root
mkdir -p kayitlar; exec >> kayitlar/gece6.log 2>&1
# 4 Ara: Windows oturum açılışında Zamanlanmış Görev (MeddahGece6 → pipeline/gece6_baslat.vbs) de başlatıyor;
# elle başlatılan kopyayla iki tane çalışmasın diye kilit.
KILIT=kayitlar/gece6.pid
if [ -f "$KILIT" ] && kill -0 "$(cat "$KILIT")" 2>/dev/null; then
  echo "=== $(date) gece6 zaten çalışıyor (PID $(cat "$KILIT")), bu kopya çıkıyor"; exit 0
fi
echo $$ > "$KILIT"
SIRA="04-kosova-1389 05-nigbolu-1396 06-ankara-1402 07-celebi-mehmed 08-iki-kez-tahttan-inen 09-fatihin-hocasi 10-surlardaki-bayrak 01-bir-ruyanin-bedeli 02-bursanin-kapilari 03-yeniceri-ocaginin-dogusu"
for n in $(seq 13 36); do SIRA="$SIRA $(basename bolumler/$n-*)"; done

# BASLA = Pasifik 00:05'in TR karşılığı (TR = UTC+3 sabit). Git Bash'te zoneinfo yok (TZ=America/Los_Angeles
# sessizce GMT'ye düşer), bu yüzden ABD kuralı elle: yaz saati Mart'ın 2. Pazarı 02:00 – Kasım'ın 1. Pazarı 02:00.
# O günün Pasifik 00:05'i: Mart 2. Pazar hâlâ kış (1105), Kasım 1. Pazar hâlâ yaz (1005).
basla_hesapla() {
  local y md u mar nov
  y=$(date +%Y); md=$((10#$(date +%m%d)))
  u=$(date -d "$y-03-01" +%u); mar=$((301 + (7 - u) % 7 + 7))   # Mart 2. Pazar (AAGG)
  u=$(date -d "$y-11-01" +%u); nov=$((1101 + (7 - u) % 7))      # Kasım 1. Pazar (AAGG)
  if [ $md -gt $mar ] && [ $md -le $nov ]; then BASLA=1005; else BASLA=1105; fi
}
basla_hesapla
bekle() {  # ertesi gün BASLA saatine kadar bekle; BASLA her dakika o günün tarihine göre yeniden hesaplanır
  bugun=$(date +%d)
  until [ "$(date +%d)" != "$bugun" ] && basla_hesapla && [ "$(date +%H%M)" -ge $BASLA ]; do sleep 60; done
}

if [ "$1" = "bugun" ]; then until basla_hesapla && [ "$(date +%H%M)" -ge $BASLA ]; do sleep 60; done; elif [ "$1" != "hemen" ]; then bekle; fi
while true; do
  echo "=== $(date) gün başladı (BASLA=$BASLA)"
  PYTHONIOENCODING=utf-8 python -u pipeline/takvim.py  # paylasim/BUGUN günün listesiyle yenilensin (12:00'den önce)
  # 29 Eki: Tellal zamanlayıcısı açık; stok her sabah 14 günlük pencereyle yenilensin. Döngü sonunda değil burada:
  # öğleni geçince ajanda-stok o günün 12:30'unu "yetişmez" sayıp stoktan düşürürdü.
  PYTHONIOENCODING=utf-8 python -u pipeline/tellal.py ajanda-stok || echo "=== Tellal stoğu yenilenemedi"
  # 1 Ara: ses yama kuyruğu ("çok fazla kayıtlara göre" yorumu): Meddah kotası önce yamalara; bitince montaj/Shorts yeniden.
  PYTHONIOENCODING=utf-8 python -u pipeline/yama_kuyrugu.py || echo "=== yama kuyruğu hata verdi"
  # Instagram Tam Hikâye (Meddah Efendi, bölümlerle aynı 3.1 sesi): bölümlerden önce, günde en çok 3, yayın sırasıyla.
  # 11 ilk: 25 Eki akşamki 2.5 sesli hâli kalite için ertelendi (kullanıcı).
  n=0
  for no in 11 04 05 06 07 08 09 10 01 02 03 $(seq 13 36); do
    j=kanal/ozel-shorts/tam-$no.json
    [ -f "$j" ] || continue
    [ -f "kanal/ozel-shorts/cikti/tam-$no.wav" ] && continue
    [ $n -ge 3 ] && break
    echo "--- tam hikâye $no"
    PYTHONIOENCODING=utf-8 python -u pipeline/ozel_shorts.py "$j" || { echo "=== tam hikâye durdu (kota?)"; break; }
    n=$((n+1))
  done
  for b in $SIRA; do
    if [ "$b" = "04-kosova-1389" ] && [ -f kanal/ses-ornekleri/bayezid-yeni.mp3 ]; then continue; fi
    if [ "$b" != "04-kosova-1389" ] && [ -f "bolumler/$b/cikti/$b.mp4" ]; then continue; fi
    echo "--- $b"
    PYTHONIOENCODING=utf-8 python -u pipeline/uret.py bolumler/$b
    if [ "$b" = "04-kosova-1389" ] && [ -f bolumler/$b/ses/10-bayezid.wav ] && [ -f bolumler/$b/ses/04-bayezid-sohbet.wav ]; then
      ffmpeg -y -loglevel error -i bolumler/$b/ses/04-bayezid-sohbet.wav -i bolumler/$b/ses/10-bayezid.wav \
        -filter_complex "[0:a][1:a]concat=n=2:v=0:a=1" -b:a 128k kanal/ses-ornekleri/bayezid-yeni.mp3 && echo "=== Bayezid örneği hazır"
    fi
    if [ ! -f "bolumler/$b/cikti/$b.mp4" ]; then echo "=== $(date) $b tamamlanamadı (kota?), yarın devam"; break; fi
    echo "=== $(date) $b BİTTİ"
  done
  # Özel Shorts (Kâtibe Leyla, Gemini 2.5: bölümlerden ayrı kota): sırada bekleyen senaryolar
  for j in kanal/ozel-shorts/*.json; do
    a=$(basename "$j" .json)
    [ -f "kanal/ozel-shorts/cikti/$a.mp4" ] && continue
    echo "--- özel shorts $a"
    PYTHONIOENCODING=utf-8 python -u pipeline/ozel_shorts.py "$j" || { echo "=== özel shorts durdu (kota?)"; break; }
  done
  PYTHONIOENCODING=utf-8 python -u pipeline/takvim.py
  bekle
done
