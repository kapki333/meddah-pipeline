# Stil Rehberi (DEĞİŞTİRME - tüm videolar bunu kullanır)

## Görsel stil kilidi (her görsel prompt'unun başına eklenir)

```
STIL_KILIDI: 2D flat vector illustration inspired by Ottoman miniature painting (nakkaş style), bold dark brown outlines (#1A1410), limited warm palette, gold (#C9A227) ornamental accents, subtle aged parchment paper texture, slightly flattened perspective, rich patterned textiles, no photorealism, no 3D render, no gradients heavier than soft shading, 16:9 composition, characters in front or three-quarter view.
```

## Ortak palet

| Rol | Hex |
|---|---|
| Kontur / koyu | #1A1410 |
| Parşömen zemin | #F2E6CC |
| Bordo | #7A1F2B |
| Lacivert | #1F2F4D |
| Altın | #C9A227 |
| Turkuaz | #2A8C8C |
| Zeytin yeşili | #5B6B3A |
| Kızıl toprak | #A84B2A |

## Kurallar

- Her karakter kendi `karakterler/*.md` dosyasındaki "Görsel prompt (EN)" bloğuyla çizilir. Bloğu kelimesi kelimesine kopyala, değiştirme.
- Üretilen ilk onaylı görsel `referans/<karakter>/` klasörüne konur ve sonraki üretimlerde referans görsel olarak verilir.
- Kan, şiddet ve idam sahneleri dolaylı gösterilir (gölge, kapı, düşen bayrak). YouTube reklam uygunluğu için.
- Dini figür ve peygamber tasviri yok.
- Mekân sahneleri: sarı-altın gün ışığı (zafer/saray), lacivert gece (entrika/ölüm), kızıl gün batımı (savaş).

## Gemini görsel üretim notları (Bölüm 12'de öğrenildi)

- Promptta gerçek kişi adı yazma ("Constantine XI", "Mehmed II"): Gemini reddediyor. Yerine "the young sultan from the reference", "the Byzantine emperor from the reference" yaz ve referans sayfasını yükle.
- Bazı referans sayfaları (Halil Paşa) reddi tetikleyebiliyor. Reddedilirse referanssız, profildeki tarifle yaz.
- Stil cümlesine şunu ekle: "Full-bleed image, NO decorative border or frame." Yoksa yer yer çerçeve çiziyor; zoom/parallax'ı bozar.
- 1453 öncesi sahnelerde: "Byzantine buildings and Hagia Sophia have NO minarets", "no modern Turkish flag (plain red or green banners)".
- Her ~10 görselde yeni sohbet aç.

## Senaryo yazım kuralları (Bölüm 12 deneyiminden)

**Seslendirme filtresi için:**
- Ölüm, idam, yaralanma **dolaylı** anlatılır: "hayatını kaybetti", "görevinden alındı ve kısa süre sonra öldürüldü" gibi. Kan, kesme, işkence, cesedin durumu ayrıntısı yazılmaz. (Bölüm 12'de son parça "SAFETY" filtresine takıldı.)
- Savaş anlatımı hareket ve gerilim üzerinden kurulur (dalgalar, surlar, sancaklar), yaralar üzerinden değil.

**Süre ve ritim:**
- Meddah (Rasalgethi, 3.1 TTS) dakikada ~103 kelime okur. 10 dk bölüm için **1.050-1.100 kelime** anlatım + diyalog.
- Sahne başına 1-3 cümle; bir sahne 5-30 sn arası kalsın (çok kısa sahne göz yorar, çok uzun sahne sıkar).
- Cümleler kısa ve tek fikirli; altyazı satırı ~40 karakterde kırılır.

**Biçim (araçlar bu biçimi okur):**
- `## BÖLÜM ADI (süre)` başlıkları YouTube bölüm listesi olur.
- `### S01` sahne; `> metin` Meddah anlatımı; `**Ad (canlandırma):** metin` diyalog.
- Diyaloğu olan karakterin adı `montaj.json` → `konusan_adlari` içine, sesi `pipeline/tts.py` → `SESLER` içine eklenir.

**Bilgi doğruluğu:**
- Rakam ve tarih veren her "Kayıtlara göre" cümlesi yayından önce kaynakla doğrulanır; doğrulanınca "Kaynak notları"na tarih düşülür.
- Eser/kaynak adı verirken sahte veya geç dönem metinlere dikkat (örn. Sfrancis'in "Chronicon Maius"u 16. yy sahtesidir).

## Üretim hattı

```
python pipeline/uret.py bolumler/<bolum>
```
Sırayla: seslendirme → ses doğrulama → montaj (giriş, sahneler, haritalar, efektler, altyazı, bitiş) → Shorts → thumbnail.
Ayarların hepsi `bolumler/<bolum>/montaj.json` içinde: hareket, efekt, grafik, sfx, konusan_adlari, shorts, siradaki, thumbnail.

## Anlatıcı kuralı: "Rivayet" / "Kayıtlara göre"

Meddah Efendi her bilgiyi etiketler:
- **"Kayıtlara göre"**: çağdaş kaynakla desteklenen bilgi.
- **"Rivayet muhtelif"**: efsane veya sonradan eklenmiş anlatı (örn. Osman Bey'in rüyası, Ulubatlı Hasan'ın ayrıntıları).
- Kurgusal diyaloglar her videoda "canlandırma" olarak belirtilir. Repliklerimiz tarihî alıntı değildir.

## Video iskeleti (10 dk)

| Süre | Bölüm |
|---|---|
| 0:00-0:20 | Kanca: en çarpıcı an, soru veya ters köşe |
| 0:20-0:40 | Meddah girişi + bölümün sözü |
| 0:40-2:00 | Bağlam (kim, nerede, ne zaman) |
| 2:00-7:30 | Ana hikâye, 3 perde, her perdede küçük gerilim |
| 7:30-9:15 | Doruk + sonuç |
| 9:15-10:00 | "Peki sonra?" bağı + sonraki bölüm teaser + abone çağrısı |

Hedef: ~1.450-1.600 kelime anlatım, ~45-60 sahne.

## Thumbnail kalıbı (2026-10-18, kullanıcı kararı: KARMA)
- **Varsayılan: defter** (`pipeline/thumbnail_stil.py defter`): açık eski defter, sol sayfada Impact kanca (mürekkep + kırmızı), sağ sayfada bantla yapıştırılmış sahne, kırmızı mürekkeple "Bölüm N", Meddah madalyonu.
- **Efsane/rivayet bölümleri: damga** (`thumbnail_stil.py damga`): sahne + altta beyaz/kırmızı kanca + çapraz kırmızı "RİVAYET?"/"EFSANE Mİ?" damgası.
- `montaj.json` → `thumbnail.stil` ("defter"/"damga"), `damga`, `etiket` ("Bölüm N" = yayın sırası).

### Eski kalıp (yırtık parşömen, `pipeline/thumbnail.py`)
- Her bölüm aynı kalıp: solda yırtık parşömen üstünde Impact ile dev kanca yazısı (siyah + kırmızı satırlar, soru biçimi), sağda sahne görseli, sağ üstte kırmızı "BÖLÜM N" etiketi, sağ altta Meddah madalyonu, sol altta siyah şeritte yer/tarih.
- `montaj.json` → `thumbnail`: `{"sahne": "S12", "baslik": "SATIR|*KIRMIZI SATIR|*SORU?", "alt": "YER YIL", "odak": 0.5}`. `*` kırmızı satır; `odak` < 0.4 ise sahne aynalanır (ana figür sağa gelir).
- Kanca 3-4 kısa satır, merak uyandıran soru ya da çarpıcı iddia; videonun ilk cümlesiyle aynı vaadi verir.
