"""Gemini TTS ile bölüm seslendirmesi.

Kullanım:
  python pipeline/tts.py --test                 # Meddah için aday sesleri dener (ses-testi/)
  python pipeline/tts.py bolumler/12-son-gece   # senaryo.md'den tüm sesi üretir (ses/)

API anahtarı: osmanli-hikayeleri/.env dosyasında GEMINI_API_KEY=... satırı.
"""
import argparse
import json
import re
import sys
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

KOK = Path(__file__).resolve().parent.parent
MODEL = "gemini-3.1-flash-tts-preview"  # kullanıcı seçti; 2.5'ten daha iyi bulundu
# Kotalar model başına ayrı (19 Ekim 2026): yeni karakterlerin replikleri 2.5 ile üretilir, 3.1 kotası Meddah'a kalır.
# 2.5 ton tarifini okumaz (3.8 okur, kullanılmaz). Daha önce 3.1 ile seslendirilmiş karakterler sesleri değişmesin diye 3.1'de kalır.
MODEL_KARAKTER = "gemini-2.5-flash-preview-tts"
SABIT_31 = {"Meddah", "Fatih", "Mehmed (olgun)", "Halil Paşa", "Zağanos Paşa", "Konstantinos", "Baltaoğlu", "Giustiniani",
            "Murad", "Bayezid", "Lazar", "Sigismund", "Nevers"}


# Karakter tariflerinin sonuna eklenir: "heyecanlı/coşkulu" tarifler gülünç, karikatür gibi çıkabiliyor (Bayezid, 19 Ekim)
OLCU = " Doğal ve inandırıcı ol; abartma, gülme, karikatür gibi konuşma."
# Erkek karakterler: "genç" tarifleri ince/çocuksu sese kayıyordu (Bayezid). "Bu adamlar ağır adamlar" (kullanıcı, 19 Ekim)
# Ama herkes ağırbaşlı değil (kullanıcı, 19 Ekim): kişilik tonu profilden gelir, burada yalnız çocuksu sese karşı alt sınır var.
OLCU_ERKEK = " Yetişkin bir erkek sesi kullan; çocuksu ya da ince bir ses kullanma."
KADIN = {"Hürrem", "Florence Nightingale"}


def olcu(k):
    return OLCU + ("" if k in KADIN else OLCU_ERKEK)


def model_sec(kisiler):
    # 19 Ekim 2026: kullanıcı bütün seslerin 3.1 olmasını istedi; MODEL_KARAKTER yalnız yedek (takvim sıkışırsa)
    return MODEL

# Karakter -> Gemini sesi. Test sonrası seçilen sesler buraya yazılır.
SESLER = {
    "Meddah": "Rasalgethi",  # kullanıcı seçti
    "Halil Paşa": "Sadaltager",  # kullanıcı seçti
    "Zağanos Paşa": "Alnilam",  # kullanıcı seçti
    "Fatih": "Orus",  # kullanıcı seçti
    "Konstantinos": "Charon",  # kullanıcı seçti
    "Baltaoğlu": "Algenib",  # Bölüm 11; test edilmedi, kullanıcı onayı bekleniyor
    "Giustiniani": "Iapetus",  # Bölüm 11; test edilmedi, kullanıcı onayı bekleniyor
    "Murad": "Sadaltager",  # Bölüm 4; test edilmedi (Gacrux kadın sesi olabilir diye değiştirildi)
    "Bayezid": "Alnilam",  # 19 Ekim: Fenrir 'heyecanlı' sesi Joker gibi abartılı çıktı (kullanıcı, 19 Ekim)
    "Lazar": "Schedar",  # Bölüm 4; test edilmedi
    "Sigismund": "Umbriel",  # Bölüm 5; test edilmedi
    "Nevers": "Puck",  # Bölüm 5; test edilmedi
    "Timur": "Algenib",  # 19 Ekim: karaktere göre seçildi (yaşlı, soğuk, alaycı fatih: çatlak ve tehditkâr); test edilmedi
    "Stefan": "Iapetus",  # 19 Ekim: Bayezid Alnilam'a geçti, aynı bölümde çakışmasın
    "Mehmed": "Algieba",  # Bölüm 7; test edilmedi
    "Musa": "Orus",  # 19 Ekim: Fenrir abartılı
    "II. Murad": "Schedar",  # 19 Ekim: karaktere göre seçildi (yorgun, şefkatli olgun padişah: dengeli ve sakin); test edilmedi
    "Akşemseddin": "Schedar",  # Bölüm 9; test edilmedi (Lazar ile aynı ses)
    "Gürânî": "Alnilam",  # Bölüm 9; test edilmedi (Zağanos ile aynı ses)
    "Hasan": "Algenib",  # Bölüm 10; test edilmedi (Baltaoğlu ile aynı ses)
    "Edebali": "Schedar",  # Bölüm 1; test edilmedi (Lazar ile aynı ses)
    "Orhan": "Iapetus",  # Bölüm 2; test edilmedi (Giustiniani ile aynı ses)
    "Kara Rüstem": "Charon",  # 19 Ekim: karaktere göre seçildi (defter açıklayan âlim: bilgi veren ton); test edilmedi
    "Mehmed (olgun)": "Orus",  # Bölüm 13; test edilmedi
    "Selim": "Alnilam",  # 19 Ekim: karaktere göre seçildi (Yavuz: sert, korkutucu); test edilmedi
    "İsmail": "Iapetus",  # 19 Ekim: karaktere göre seçildi (genç, kendinden emin şair şah: net); test edilmedi
    "Tomanbay": "Iapetus",  # 19 Ekim: Fenrir abartılı
    "Piri Reis": "Charon",  # 19 Ekim: hafif/genç sesten tok sese (kullanıcı: "bu adamlar ağır adamlar")
    "Sinan Reis": "Schedar",  # 19 Ekim: hafif/genç sesten tok sese (kullanıcı: "bu adamlar ağır adamlar")
    "Barbaros": "Algenib",  # 19 Ekim: karaktere göre seçildi (rüzgâr yemiş, gülen kaptan: çatlak, gür); test edilmedi
    "Tomori": "Algenib",  # 19 Ekim: karaktere göre seçildi (sert başpiskopos-komutan: çatlak); test edilmedi
    "Süleyman": "Iapetus",  # Bölüm 18; test edilmedi
    "Hürrem": "Sulafat",  # Bölüm 19; test edilmedi
    "Mustafa": "Iapetus",  # 19 Ekim: karaktere göre seçildi (soylu, trajik şehzade: net); test edilmedi
    "Rüstem": "Algieba",  # 19 Ekim: karaktere göre seçildi (entrikacı vezir: kaygan, yumuşak); test edilmedi
    "Yahya": "Enceladus",  # 19 Ekim: karaktere göre seçildi (ağıt yakan şair: nefesli, hüzünlü); test edilmedi
    "Sokollu": "Sadaltager",  # 19 Ekim: karaktere göre seçildi (bilge, ağırbaşlı sadrazam); test edilmedi
    "Devlet Giray": "Umbriel",  # 19 Ekim: karaktere göre seçildi (ağır davranan, kaçamak han: rahat, kurnaz); test edilmedi
    "Genç Osman": "Iapetus",  # 19 Ekim: Puck fazla neşeli
    "Ağa": "Alnilam",  # Bölüm 26; test edilmedi
    "IV. Murad": "Alnilam",  # 19 Ekim: karaktere göre seçildi (sert, korkulan genç padişah); test edilmedi
    "Evliya": "Iapetus",  # 19 Ekim: hafif/genç sesten tok sese (kullanıcı: "bu adamlar ağır adamlar")
    "Derviş Mehmed": "Schedar",  # Bölüm 28; test edilmedi
    "Kara Mustafa": "Algenib",  # Bölüm 29; test edilmedi
    "Murad Giray": "Umbriel",  # 19 Ekim: karaktere göre seçildi (küskün, kaçamak han); test edilmedi
    "İbrahim Paşa": "Algieba",  # 19 Ekim: karaktere göre seçildi (zarif Lale Devri veziri: yumuşak); test edilmedi
    "Patrona Halil": "Algenib",  # 19 Ekim: karaktere göre seçildi (kaba, öfkeli isyancı: çatlak); test edilmedi
    "III. Selim": "Iapetus",  # 19 Ekim: karaktere göre seçildi (ince ruhlu, yenilikçi padişah: net); test edilmedi
    "Kabakçı Mustafa": "Algenib",  # 19 Ekim: karaktere göre seçildi (kaba isyancı: çatlak); test edilmedi
    "Alemdar": "Algenib",  # Bölüm 32; test edilmedi
    "II. Mahmud": "Orus",  # 19 Ekim: karaktere göre seçildi (genç, kararlı padişah: sert); test edilmedi
    "Ağa Hüseyin": "Alnilam",  # 19 Ekim: karaktere göre seçildi (sert ağa); test edilmedi
    "Tahir Paşa": "Alnilam",  # 19 Ekim: karaktere göre seçildi (kararlı amiral); test edilmedi
    "Codrington": "Iapetus",  # 19 Ekim: karaktere göre seçildi (resmî İngiliz amiral: net); test edilmedi
    "Mustafa Reşid": "Charon",  # 19 Ekim: karaktere göre seçildi (diplomat, açık anlatan); test edilmedi
    "Abdülmecid": "Iapetus",  # 19 Ekim: hafif/genç sesten tok sese (kullanıcı: "bu adamlar ağır adamlar")
    "Florence Nightingale": "Vindemiatrix",  # 19 Ekim: karaktere göre seçildi (şefkatli hemşire: nazik (kadın)); test edilmedi
    "Ömer Paşa": "Alnilam",  # 19 Ekim: karaktere göre seçildi (kararlı komutan); test edilmedi
}


class GunlukKotaDoldu(Exception):
    pass

STIL = {
    "Meddah": "Sen bir Osmanlı kahvehanesinde hikâye anlatan yaşlı, sıcak sesli bir meddahsın. "
              "Aşağıdaki metni doğal Türkçe telaffuzla, tempolu ama acele etmeden, "
              "dramatik yerlerde kısa duraklarla anlat:",
    "Halil Paşa": "Yaşlı, temkinli bir devlet adamı gibi, ağır ve ölçülü bir tonla, endişeyle söyle:",
    "Zağanos Paşa": "Sert, kararlı bir komutan gibi, gür ve hızlı bir tonla söyle:",
    "Fatih": "Genç, kararlı bir sultan gibi, kısa ve net, otoriter bir tonla söyle:",
    "Konstantinos": "Yorgun ama onurlu bir imparator gibi, ağır ve vakur bir tonla söyle:",
    "Baltaoğlu": "Yenilmiş ama gururlu, tecrübeli bir denizci gibi, kalın ve gergin bir tonla söyle:",
    "Giustiniani": "Kararlı, gerçekçi bir askerî komutan gibi, net ve ciddi bir tonla söyle:",
    "Murad": "Yaşlı, bilge ve sakin bir sultan gibi, oğluna öğüt verir gibi derin ve sıcak bir tonla söyle:",
    "Bayezid": "Otuzlarında, savaşlarda pişmiş, gözü kara bir şehzade gibi; tok, gür ve kendinden emin, ağırbaşlı bir tonla söyle:",
    "Lazar": "Onurlu, dindar bir prens gibi, askerlerine seslenir gibi ağır ve yüce bir tonla söyle:",
    "Sigismund": "Kendinden emin, gururlu bir kral gibi, gür ve otoriter bir tonla söyle:",
    "Nevers": "Genç, kibirli bir şövalye gibi, kendinden emin ve meydan okuyan bir tonla söyle:",
    "Timur": "Yaşlı, soğukkanlı ve alaycı bir fatih gibi, yavaş, derin ve buyurgan bir tonla söyle:",
    "Stefan": "Sadık, cesur bir Sırp prensi gibi, savaşın ortasında aceleyle ama tok ve güçlü bir sesle söyle:",
    "Mehmed": "Ağırbaşlı, sabırlı bir hükümdar gibi, sakin, tok ve ikna edici bir tonla söyle:",
    "Musa": "Sert ve gururlu bir şehzade gibi, kararlı ve güçlü bir tonla söyle:",
    "II. Murad": "Yorgun ama şefkatli, olgun bir padişah gibi, oğluna sesleniyormuş gibi yumuşak ve ağır bir tonla söyle:",
    "Akşemseddin": "Yaşlı, bilge ve sakin bir mutasavvıf gibi, şefkatli ama kararlı, derin bir tonla söyle:",
    "Gürânî": "Sert ve otoriter bir hoca gibi, kısa, kesin ve azarlar gibi bir tonla söyle:",
    "Hasan": "İri yapılı, tok sesli bir yiğit gibi, savaşın ortasında arkadaşlarına güçlü ve kararlı bir sesle söyle:",
    "Edebali": "Yaşlı, bilge bir şeyh gibi, bir müjde verir gibi yavaş, sıcak ve derin bir tonla söyle:",
    "Orhan": "Sakin, güven veren bir bey gibi, halka seslenir gibi sıcak ve kararlı bir tonla söyle:",
    "Kara Rüstem": "Bilgili ve ikna edici bir âlim gibi, bir vezire akıl verir gibi ölçülü ve kendinden emin bir tonla söyle:",
    "Mehmed (olgun)": "Olgun ve meraklı bir sultan gibi, hafif alaycı ama nazik, ağır bir tonla söyle:",
    "Selim": "Sert, buyurgan ve sabırsız bir sultan gibi, kısa ve keskin bir tonla söyle:",
    "İsmail": "Kendinden emin, gururlu bir şah gibi, süvarilerine seslenir gibi tok ve güçlü bir tonla söyle:",
    "Tomanbay": "Gururlu ve meydan okuyan bir Memlük sultanı gibi, beylerine güven veren tok ve kararlı bir tonla söyle:",
    "Piri Reis": "Tecrübeli, gururlu bir denizci gibi, sultana bir hazine sunar gibi saygılı, tok ve ağırbaşlı bir tonla söyle:",
    "Sinan Reis": "Tecrübeli bir reis gibi, amirale saygıyla ama ısrarla öneri sunar gibi söyle:",
    "Barbaros": "Yaşlı, rüzgâr yemiş, tok sesli bir amiral gibi, reislerine güven veren gür ve sakin bir tonla söyle:",
    "Tomori": "Kararlı, sert bir savaşçı başpiskopos gibi, meclisi hücuma ikna etmeye çalışan tok ve gür bir tonla söyle:",
    "Süleyman": "Ağırbaşlı bir sultan gibi, hüzünlü ve vakur, tok ve yumuşak bir tonla söyle:",
    "Hürrem": "Sevdiği kocasına mektup yazan zarif ve zeki bir kadın gibi, özlem dolu, sıcak ve yumuşak bir tonla söyle:",
    "Mustafa": "Cesur, onurlu bir şehzade gibi, yakınlarına güven veren sakin ama kararlı bir tonla söyle:",
    "Rüstem": "Öfkeli ve kibirli bir sadrazam gibi, sert ve küçümseyen bir tonla söyle:",
    "Yahya": "Cesur bir şair gibi, başı dik, sakin ama keskin bir tonla söyle:",
    "Sokollu": "Soğukkanlı ve zeki bir sadrazam gibi, ölçülü, kendinden emin ve hafif ironik bir tonla söyle:",
    "Devlet Giray": "Gururlu ve kuşkulu bir bozkır hanı gibi, küçümseyen ve sert bir tonla söyle:",
    "Genç Osman": "Gururlu ve kararlı bir padişah gibi, sabırsız ama ağırbaşlı, tok bir tonla söyle:",
    "Ağa": "Kuşkulu ve sert bir yeniçeri ağası gibi, alçak sesle ama tehditkâr söyle:",
    "IV. Murad": "Sert, buyurgan ve öfkeli bir padişah gibi, alçak, derin ve kesin bir tonla söyle:",
    "Evliya": "Meraklı ve hayran ama ağırbaşlı bir gezgin gibi, tok ve sıcak bir tonla söyle:",
    "Derviş Mehmed": "Sevgi dolu, bilge, yaşlı bir baba gibi, yumuşak ve öğüt veren bir tonla söyle:",
    "Kara Mustafa": "Hırslı, kendinden emin ve gururlu bir sadrazam gibi, kararlı ve biraz kibirli bir tonla söyle:",
    "Murad Giray": "Kırgın ve alaycı bir bozkır hanı gibi, alçak sesle ve küçümseyerek söyle:",
    "İbrahim Paşa": "Zarif, ölçülü ve kültürlü bir sadrazam gibi, sakin ve ikna edici bir tonla söyle:",
    "Patrona Halil": "Öfkeli, kaba ama karizmatik bir halk önderi gibi, sert ve kışkırtıcı bir tonla söyle:",
    "III. Selim": "Yumuşak sesli, kültürlü, kararlı ama hüzünlü bir padişah gibi söyle:",
    "Kabakçı Mustafa": "Öfkeli, kaba ve kışkırtıcı bir isyancı gibi, sert ve gür bir sesle söyle:",
    "Alemdar": "Kaba sesli, sert ama sadık, yaşlı bir paşa gibi, kararlı ve tok bir sesle söyle:",
    "II. Mahmud": "Sarsılmış ama kararlı bir padişah gibi, ciddi, tok ve ölçülü söyle:",
    "Ağa Hüseyin": "Sert, kararlı, yaşlı bir komutan gibi, kısa ve net söyle:",
    "Tahir Paşa": "Gergin, gururlu ve temkinli bir amiral gibi, alçak ve kesin söyle:",
    "Codrington": "Sert ve kararlı bir İngiliz amiral gibi, kısa ve emir verir gibi söyle:",
    "Mustafa Reşid": "Sakin, ikna edici, ölçülü bir diplomat gibi söyle:",
    "Abdülmecid": "Yumuşak huylu ama kararlı bir padişah gibi, ağırbaşlı ve ölçülü söyle:",
    "Florence Nightingale": "Sakin, kararlı ve şefkatli bir hemşire gibi, net ve ciddi söyle:",
    "Ömer Paşa": "Sert, kararlı bir komutan gibi, askerlerini yüreklendirerek söyle:",
}

# Karakter profilleri (kanal/karakter-profilleri.json, 19 Ekim 2026): kişilik/ses araştırmasından çıkan kısa ses tarifi
# STIL'deki karakter satırlarını ezer; "durumlar" o bölümdeki/sahnedeki ruh hâlini ekler. Meddah STIL'de kalır.
PROFIL = {k: v for k, v in json.loads((KOK / "kanal" / "karakter-profilleri.json").read_text(encoding="utf-8")).items()
          if not k.startswith("_")}
for _k, _p in PROFIL.items():
    STIL[_k] = _p["tts_tarif"]
BOLUM_NO = ""  # main() bölüm klasörünün ilk iki hanesiyle doldurur


def durum(k, sahne=None):
    """Karakterin bu bölümdeki (varsa bu sahnedeki) ruh hâli; anahtar 'BB-Sxx' ya da 'BB'."""
    d = PROFIL.get(k, {}).get("durumlar", {})
    return (d.get(f"{BOLUM_NO}-{sahne}") or d.get(BOLUM_NO) or "").rstrip(".")


def karakter_stili(k, sahne=None):
    """Tek konuşmacı yönergesi: tarif + sahnedeki hâl + ölçü."""
    if k == "Meddah":
        return STIL[k]
    h = durum(k, sahne)
    return STIL[k].rstrip(":") + "." + (f" Bu sahnede: {h}." if h else "") + olcu(k) + " Söyle:"


TEST_METNI = ("Buyurun efendim, defterimizi açıyoruz. Bugün size bir şehrin son gecesini anlatacağım. "
              "Rivayet muhtelif, ama biz bildiğimizi anlatalım.")
TEST_SESLERI = ["Charon", "Rasalgethi", "Gacrux", "Algenib", "Orus", "Sadaltager"]

# Karakter testi: kendi repliği + aday sesler (Rasalgethi Meddah'a ayrıldı)
KARAKTER_TEST = {
    "Zağanos Paşa": ("Şimdi çekilirsek bu fırsat bir daha gelmez. Surlar yaralı. Vakit tam vakittir.",
                     ["Alnilam", "Fenrir"]),
    "Konstantinos": ("Bu şehir bizden önce bin yıl ayakta kaldı. Bu gece de ayakta kalacak. Ya onunla yaşarız, ya onunla ölürüz.",
                     ["Charon", "Gacrux"]),
}


def anahtar():
    env = KOK / ".env"
    if env.exists():
        for satir in env.read_text(encoding="utf-8").splitlines():
            if satir.strip().startswith("GEMINI_API_KEY="):
                return satir.split("=", 1)[1].strip().strip('"')
    sys.exit("GEMINI_API_KEY bulunamadı: osmanli-hikayeleri/.env dosyasına ekle.")


def wav_yaz(yol, pcm, oran=24000):
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(oran)
        w.writeframes(pcm)


class BosYanit(Exception):
    pass


def ikiye_bol(metin):
    """Metni ortaya en yakın cümle sonundan ikiye böler."""
    cumleler = re.split(r"(?<=[.!?])\s+", metin)
    hedef, toplam = len(metin) / 2, 0
    for i, c in enumerate(cumleler[:-1]):
        toplam += len(c) + 1
        if toplam >= hedef:
            return " ".join(cumleler[: i + 1]), " ".join(cumleler[i + 1:])
    return metin[: len(metin) // 2], metin[len(metin) // 2:]


def seslendir(istemci, metin, ses, stil, yol, deneme=5, model=MODEL):
    """Boş yanıt (ses yok) gelirse aynı isteği tekrarlamaz; metni ikiye bölüp parçaları birleştirir.
    Her başarısız istek de günlük kotadan düştüğü için tekrar sayısı sınırlı tutulur."""
    if yol.exists():
        print(f"  var, atlandı: {yol.name}")
        return
    try:
        _seslendir(istemci, metin, ses, stil, yol, deneme, model)
    except BosYanit as e:
        if len(metin.split()) < 40:
            # 15 Kas 2026: 3.1 kısa ve zararsız bir repliği (26/S17 Ağa) SAFETY ile hep reddetti, 2.5 sorunsuz okudu.
            # Bölmek kısa metinde işe yaramıyor; bir kez öteki modelle dene, o da reddederse dur.
            if model != MODEL_KARAKTER:
                print(f"  boş yanıt ({e}), {MODEL_KARAKTER} ile bir kez deneniyor")
                return seslendir(istemci, metin, ses, stil, yol, deneme=2, model=MODEL_KARAKTER)
            sys.exit(f"Kısa metin için bile boş yanıt: {yol.name} ({e})")
        print(f"  boş yanıt ({e}), metin ikiye bölünüyor")
        a, b = ikiye_bol(metin)
        ya, yb = yol.with_suffix(".a.wav"), yol.with_suffix(".b.wav")
        seslendir(istemci, a, ses, stil, ya, model=model)
        time.sleep(7)
        seslendir(istemci, b, ses, stil, yb, model=model)
        with wave.open(str(ya)) as w1, wave.open(str(yb)) as w2:
            pcm = w1.readframes(w1.getnframes()) + w2.readframes(w2.getnframes())
        wav_yaz(yol, pcm)
        ya.unlink()
        yb.unlink()
        print(f"  OK {yol.name} (iki parçadan birleştirildi)")


def ascii_ad(kim):
    tablo = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return kim.split()[0].translate(tablo)


def seslendir_sohbet(istemci, satirlar, yol, deneme=5, model=MODEL, sahneler=None):
    """İki konuşmacılı diyaloğu tek istekte üretir (Gemini çok konuşmacılı TTS). satirlar: [(kim, metin), ...]"""
    if yol.exists():
        print(f"  var, atlandı: {yol.name}")
        return
    kisiler = list(dict.fromkeys(k for k, _ in satirlar))
    # Ton tarifleri "Ad: ..." biçiminde yazılırsa model onları da replik sanıp okuyor (2026-10-19, Bölüm 4).
    # Bu yüzden tarifler diyalog biçiminden ayrı, düz cümle olarak ve "okuma" uyarısıyla verilir.
    sahne = dict(zip((k for k, _ in satirlar), sahneler or []))
    tonlar = "; ".join(f"{ascii_ad(k)} karakterinin tonu: {STIL[k].rstrip(':').removesuffix(' söyle').lower()}"
                       + (f" (bu sahnede: {durum(k, sahne.get(k)).lower()})" if durum(k, sahne.get(k)) else "") for k in kisiler) + "." + "".join(dict.fromkeys(olcu(k) for k in kisiler))
    talimat = ("Aşağıdaki kısa konuşmayı doğal Türkçe telaffuzla seslendir. Bu talimat cümlelerini KESİNLİKLE sesli okuma; "
               f"yalnızca KONUŞMA bölümündeki replikleri seslendir. {tonlar}.")
    metin = talimat + "\n\nKONUŞMA:\n" + "\n".join(f"{ascii_ad(k)}: {m}" for k, m in satirlar)
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
            speaker_voice_configs=[types.SpeakerVoiceConfig(
                speaker=ascii_ad(k),
                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=SESLER[k])))
                for k in kisiler])))
    for i in range(deneme):
        try:
            yanit = istemci.models.generate_content(model=model, contents=metin, config=config)
            aday = yanit.candidates[0] if yanit.candidates else None
            if not aday or not aday.content or not aday.content.parts:
                raise BosYanit(f"finish_reason={getattr(aday, 'finish_reason', None)}")
            wav_yaz(yol, aday.content.parts[0].inline_data.data)
            print(f"  OK {yol.name} (sohbet: {', '.join(kisiler)}, {model})")
            return
        except BosYanit:
            raise
        except Exception as e:
            if "PerDay" in str(e):
                raise GunlukKotaDoldu(model)
            print(f"  hata ({e.__class__.__name__}: {str(e)[:160]}), {20 * (i + 1)} sn sonra tekrar")
            time.sleep(20 * (i + 1))
    sys.exit(f"Başarısız: {yol.name}")


def sohbetleri_birlestir(parcalar):
    """Art arda gelen iki farklı konuşmacının diyaloğunu tek parçada birleştir (istek sayısını azaltır)."""
    sonuc = []
    for p in parcalar:
        son = sonuc[-1] if sonuc else None
        if (p["konusan"] != "Meddah" and son and son["konusan"] != "Meddah"
                and len(son.get("satirlar", [(son["konusan"], son["metin"])])) == 1
                and son["konusan"] != p["konusan"]):
            son["satirlar"] = [(son["konusan"], son["metin"]), (p["konusan"], p["metin"])]
            son["konusan"] = f"{son['konusan']}+{p['konusan']}"
            son["metin"] += " " + p["metin"]
            son["sahneler"] += p["sahneler"]
        else:
            sonuc.append(p)
    return sonuc


def _seslendir(istemci, metin, ses, stil, yol, deneme, model=MODEL):
    # rakamla yazılmış yıllar yazıya: "1389" bir kez "389" okundu (25 Eki, özel Shorts); bölümler için de aynı önlem
    from ozel_shorts import okunur
    metin = okunur(metin)
    for i in range(deneme):
        try:
            yanit = istemci.models.generate_content(
                model=model,
                contents=f"{stil}\n\n{metin}",
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=ses)
                        )
                    ),
                ),
            )
            aday = yanit.candidates[0] if yanit.candidates else None
            if not aday or not aday.content or not aday.content.parts:
                raise BosYanit(f"finish_reason={getattr(aday, 'finish_reason', None)}")
            wav_yaz(yol, aday.content.parts[0].inline_data.data)
            print(f"  OK {yol.name} ({model})")
            return
        except BosYanit:
            raise
        except Exception as e:
            if "PerDay" in str(e):
                raise GunlukKotaDoldu(model)
            bekle = 20 * (i + 1)
            print(f"  hata ({e.__class__.__name__}: {str(e)[:160]}), {bekle} sn sonra tekrar")
            time.sleep(bekle)
    sys.exit(f"Başarısız: {yol.name}")


AZAMI_KELIME = 150  # uzun ve savaş içerikli parçalar SAFETY filtresine takılıp kota yiyor; kısa parça daha güvenli  # ücretsiz katman günde 10 istek: anlatımı büyük parçalara birleştir


def senaryo_parcala(senaryo):
    """senaryo.md -> sıralı parçalar: anlatım blokları (Meddah) ve diyaloglar (karakter)."""
    parcalar, sahne, bolum = [], None, None
    diyalog = re.compile(r"^\*\*(.+?) \(canlandırma\):\*\*\s*(.+)$")
    for satir in senaryo.read_text(encoding="utf-8").splitlines():
        if satir.startswith("## Kaynak"):
            break
        if satir.startswith("## "):
            bolum = satir[3:].strip()
        elif satir.startswith("### "):
            sahne = satir[4:].strip()
        elif satir.startswith("> "):
            metin = satir[2:].strip()
            son = parcalar[-1] if parcalar else None
            # Ardışık anlatımlar (diyalogla bölünmedikçe) tek istekte birleşir; istek sayısını azaltır
            if (son and son["konusan"] == "Meddah"
                    and len(son["metin"].split()) + len(metin.split()) <= AZAMI_KELIME):
                son["metin"] += " " + metin
                son["sahneler"].append(sahne)
            else:
                parcalar.append({"konusan": "Meddah", "bolum": bolum, "sahneler": [sahne], "metin": metin})
        else:
            m = diyalog.match(satir)
            if m:
                parcalar.append({"konusan": m.group(1), "bolum": bolum, "sahneler": [sahne], "metin": m.group(2)})
    return parcalar


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bolum", nargs="?")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--karakter-test", action="store_true")
    ap.add_argument("--konusan", help="yalnızca bu konuşmacının parçalarını üret (ör. Meddah)")
    ap.add_argument("--sadece-model", help="yalnızca bu modelle üretilecek parçalar (ör. 2.5 kotasını ileriki bölümlere harcamak için)")
    a = ap.parse_args()
    istemci = genai.Client(api_key=anahtar())

    if a.karakter_test:
        klasor = KOK / "ses-testi"
        klasor.mkdir(exist_ok=True)
        for kim, (replik, adaylar) in KARAKTER_TEST.items():
            for ses in adaylar:
                ad = kim.split()[0].lower().replace("ğ", "g")
                seslendir(istemci, replik, ses, STIL[kim], klasor / f"{ad}-{ses}-{MODEL}.wav")
                time.sleep(7)
        return

    if a.test:
        klasor = KOK / "ses-testi"
        klasor.mkdir(exist_ok=True)
        for ses in TEST_SESLERI:
            seslendir(istemci, TEST_METNI, ses, STIL["Meddah"], klasor / f"meddah-{ses}.wav")
            time.sleep(7)
        return

    bolum = KOK / a.bolum
    global BOLUM_NO
    BOLUM_NO = bolum.name[:2]
    cikis = bolum / "ses"
    cikis.mkdir(exist_ok=True)
    manifest_yolu = cikis / "manifest.json"
    if manifest_yolu.exists():
        # Var olan bölünüş korunur: yarıda kalan üretim aynı dosya adlarıyla devam eder,
        # bitmiş bölümün sesleri yeni bölme kurallarıyla geçersiz kalmaz.
        parcalar = json.loads(manifest_yolu.read_text(encoding="utf-8"))
        if all((cikis / p["dosya"]).exists() for p in parcalar):
            print("Bütün ses parçaları zaten var.")
            return
        print("Var olan manifest'e göre devam ediliyor.")
    else:
        parcalar = sohbetleri_birlestir(senaryo_parcala(bolum / "senaryo.md"))
        # 1 Ara 2026 (izleyici yorumu "çok fazla kayıtlara göre diyorsun"): bölümde en çok bir kez; kota harcanmadan dur
        say = sum(json.dumps(p, ensure_ascii=False).lower().count("kayıtlara göre") for p in parcalar)
        if say > 1:
            sys.exit(f"'Kayıtlara göre' {say} kez geçiyor (en çok 1): senaryoyu düzelt, sonra seslendir.")
    for i, p in enumerate(parcalar, 1):
        if "dosya" in p:
            continue
        p["dosya"] = f"{i:02d}-{ascii_ad(p['konusan'].split('+')[0]).lower()}{'-sohbet' if 'satirlar' in p else ''}.wav"
        p["ses"] = "+".join(SESLER[k] for k, _ in p["satirlar"]) if "satirlar" in p else SESLER[p["konusan"]]
    (cikis / "manifest.json").write_text(json.dumps(parcalar, ensure_ascii=False, indent=2), encoding="utf-8")
    dolu = set()  # günlük kotası biten modeller: o modelin parçaları atlanır, diğer modelinkiler sürer
    for i, p in enumerate(parcalar, 1):
        if a.konusan and p["konusan"] != a.konusan:
            continue
        kisiler = [k for k, _ in p["satirlar"]] if "satirlar" in p else [p["konusan"]]
        model = p.get("model") or model_sec(kisiler)  # üretilmiş parçanın modeli manifest'te kalır
        if (cikis / p["dosya"]).exists():
            print(f"[{i}/{len(parcalar)}] {p['konusan']}: var, atlandı")
            continue
        if model in dolu or (a.sadece_model and model != a.sadece_model):
            continue
        print(f"[{i}/{len(parcalar)}] {p['konusan']} ({p['sahneler'][0]}-{p['sahneler'][-1]}) · {model}")
        try:
            if "satirlar" in p:
                seslendir_sohbet(istemci, p["satirlar"], cikis / p["dosya"], model=model, sahneler=p["sahneler"])
            else:
                stil = karakter_stili(p["konusan"], p["sahneler"][0])
                seslendir(istemci, p["metin"], p["ses"], stil, cikis / p["dosya"], model=model)
            p["model"] = model
            (cikis / "manifest.json").write_text(json.dumps(parcalar, ensure_ascii=False, indent=2), encoding="utf-8")
        except GunlukKotaDoldu:
            print(f"  günlük kota doldu ({model}); bu modelin kalan parçaları yarına")
            dolu.add(model)
        time.sleep(7)
    eksik = [p["dosya"] for p in parcalar if not (cikis / p["dosya"]).exists()]
    print(f"Bitti. Eksik: {eksik or 'yok'}")
    if eksik and dolu:
        raise GunlukKotaDoldu(", ".join(sorted(dolu)))


if __name__ == "__main__":
    try:
        main()
    except GunlukKotaDoldu as e:
        sys.exit(f"Günlük kota doldu ({e}); yarın kaldığı yerden devam et.")
