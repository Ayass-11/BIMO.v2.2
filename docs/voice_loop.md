# Sesli konuşma döngüsünü sınama

İlk hedef, cümlenin sonundan BIMO'nun ilk ses parçasını oynatıcıya gönderdiği ana kadar geçen süreyi ölçmek. Bu aşamada İngilizce ses hattı, mevcut model seçimi ve "Hey BIMO" / "Bye BIMO" komutları korunuyor. Mikrofon, BIMO yanıt verirken kapanıyor. Konuşmayı sesle bölme henüz desteklenmiyor.

## Ayrı bir klasörde dene

Aşağıdaki komutları mevcut deponun kökünde çalıştır. Yeni bir çalışma klasörü ve sanal ortam oluşturulur. Mevcut dal, yerel kayıtlar ve sanal ortam yerinde kalır.

```bash
git fetch origin dev/voice-loop
git worktree add --detach ../BIMO-voice-test FETCH_HEAD
cd ../BIMO-voice-test
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install numpy webrtcvad-wheels==2.0.14.post1
python3 -m unittest discover -s tests -v
```

Birim testleri için Python 3.10+ ve NumPy yeterli. Bu dalda WebRTC algılayıcısını `webrtcvad-wheels` paketi sağlıyor. Eski `webrtcvad` paketini aynı ortama kurma. İki paket de aynı modül adıyla yükleniyor.

## Mikrofon kullanmadan karşılaştır

FFmpeg'in `flite` filtresi varsa aşağıdaki komutlar bilgisayarın kendi ürettiği seslerle çalışır. Dosya oluşturmaz, ağ bağlantısı kurmaz ve BIMO modellerini yüklemez.

```bash
ffmpeg -hide_banner -filters | grep flite
python3 -m tools.compare_turns
python3 -m tools.check_onsets
```

Dört yapay ses, üç konuşma biçimi ve dört başlangıç konumu toplam 48 örnek verir. Örnekler kısa bir yanıt, uzun bir cümle ve ortasında 600 ms duraklama olan bir istektir. Son testte 60 saniyelik dijital sessizlik kullanılır.

Aynı örnekler önce [eski döngünün](https://github.com/Ayass-11/BIMO.v2.2/blob/f78c55794ddc2d232900f4d1f782d3db56cf0fde/app/session.py) karar kuralından, ardından yeni kayıt tamponundan geçer. Gecikme, sentetik sesin sonuyla kaydın kapanması arasındaki örnek sayısından hesaplanır. Başlangıç veya bitişi kesilen yeni kayıtlar başarısız sayılır.

| Ölçüm | V2.2 kuralı | Yeni döngü |
| --- | ---: | ---: |
| Tek parçada tamamlanan örnek | 48/48 | 48/48 |
| Kaydın kapanmasına kadar ortanca süre | 2,62 sn | 0,89 sn |

Referans koşusu Python 3.12, FFmpeg 7.1.6 ve webrtcvad-wheels 2.0.14.post1 (mod 1) ile yapıldı. Yeni döngü sessizlikte hiç tetiklenmedi. Gerçek mikrofon, ortam gürültüsü ve model çıkarım süreleri bu deneyin dışında. Özellikle uzun düşünme araları ve hoparlör yankısı için gerçek cihaz testi gerekir.

`check_onsets` kısa tıkırtıları, aralıklı çift tıklamaları, sabit gürültüyü ve farklı seviyelerde kısa İngilizce yanıtları dener. Referans koşusunda 247 gürültü örneğinin hiçbiri Whisper'a gönderilecek bir kayıt üretmedi. 528 konuşma örneğinin her biri tek kayıt üretti. Bu test yalnızca kayıt sayısını ölçer. Sözcüklerin doğru yazıya döküldüğünü veya gerçek mikrofonun aynı sonucu vereceğini göstermez.

## Gerçek cihazda ölç

İlk kurulum, [README](../README.md) içindeki sistem bağımlılıklarını, çalışan Ollama hizmetini ve model indirmelerini gerektirir. Proje kökünde, etkin sanal ortamda çalıştır.

```bash
python3 -m pip install -r requirements.txt
python3 -m pip check
python3 -m unittest tests.test_wake_word tests.test_startup -v
python3 -m app.main --warmup
```

openWakeWord 0.4.0 gereken ONNX özellik çıkarıcılarını içerir. "Hey BIMO" ve "Bye BIMO" modelleri depodadır. Önceki kurulum `download_models` hatasında durduysa dalı güncelle ve yukarıdaki komutları mevcut sanal ortamda çalıştır.

`--warmup` mikrofon açılmadan Whisper'ı yükler ve Kokoro ile kısa bir ses kontrolü yapar. Bu cümle sohbet geçmişine ve süre ölçümlerine girmez. `[BIMO] Ready.` yazısını bekle. Başlangıçta `torch.jit` modülünde `script` bulunamadığına dair bir hata görürsen etkin sanal ortamda yukarıdaki kurulum komutlarını yeniden çalıştır. Python 3.11 ve 3.12 için bu dal PyTorch 2.15 kullanır.

1. "Hey BIMO" dedikten hemen sonra "What is two plus two?" de. İlk yanıt model yükleme süresini içerebilir.
2. Yanıt bittiğinde beklemeden "Add one to that" de. Önceki sonucu hatırlayıp hatırlamadığını ve ilk kelimeyi duyup duymadığını kontrol et.
3. Birkaç tur kısa cevap, doğal duraklama ve bir dakikalık sessizlik dene. Ardından "Bye BIMO" de. Yeniden uyandırdığında önceki konuşma taşınmamalı.
4. SPACE'e kısa dokun. Sonra basılı tutup konuş ve bırak. Yeni bir basışa ihtiyaç duymadan kaydın kapanması gerekir.
5. Kulaklıkla ve hoparlörle en az onar tur karşılaştır. BIMO kendi sesine cevap verirse, kelime kaçırırsa veya cümleyi bölerse sürelerin yanına bunu da not et.
6. Ctrl+C ile çık. İlk başarılı turun ve sonraki en fazla 100 turun süreleri ayrı gösterilir. Kısa denemelerden kesin performans sonucu çıkarma.

### Sohbet tonunu dene

Sesli oturumda "What would you do if I gave you tiny robot arms?" diye sor. Yanıt eğlenceliyse "That was funny" de ve "I just spent an hour fixing a typo" diye devam et. BIMO'nun şakalaşabileceği bir ortam oluşur. Sonra "I'm tired. I just need a quiet minute" de. Beklenen davranış kısa bir yanıtla sana alan tanımasıdır.

- "No jokes" tek başına söylendiğinde BIMO şakaları kapatır. "Jokes are fine" ile tekrar açabilirsin. Bu iki komutun kısa yanıtları yereldir, Ollama'ya istek göndermez. Hız karşılaştırmasına bu turları dahil etme.
- “That was funny” dedikten sonra “I had a rough day. I just need you to listen” de. Bu turda şakalaşma ve eski üslup tercihleri geri çekilir. Kısa, tavsiyesiz bir karşılık bekle. Ardından “Be honest, is this worth building?” diye sor. Somut bir değerlendirme bekle. Bunlar modele verilen yönlendirmelerdir. Yanıtın tonunu gerçek modelde ayrıca değerlendir. Ruh hâli kaydedilmez.
- "Bye BIMO" ile oturum bittiğinde sohbet geçmişi, bekleyen kayıt sorusu ve geçici şaka ayarı sıfırlanır. Kayıtlı notlar ve genel üslup eğilimleri kalır.

### Kendi notlarını kullanmadan dene

Etkin sanal ortamda Ollama çalışırken aşağıdaki komutu proje klasöründen çalıştır.

```bash
python3 -m tools.check_memory
```

Bu deneme yalnızca yerel dil modelini kullanır. Test metinleriyle geçici bir SQLite dosyası açar, oturumu birkaç kez yeniler ve bitince dosyayı kaldırır. Mikrofonu ve kendi hafızanı açmaz. Sesli döngüdeki başarılı oynatma adımını metinle taklit eder. Yanıt süresini veya ses kalitesini ölçmez.

**OK** satırı ilgili kontrolün geçtiğini, **CHECK** ise gözden geçirmen gerektiğini gösterir. İki yanıt kontrolü anahtar kelime arar. Model doğru cevabı farklı kelimelerle verebilir. Son üç cevabı mizah, sakinlik ve dürüst geri bildirim açısından kendin değerlendir. Çıkış kodu tüm kontroller geçtiğinde 0, incelenecek sonuç varsa 1, çalıştırma hatasında 2 olur.

### Yerel hafızayı sına

1. BIMO'yu `python3 -m app.main --memory-debug` ile başlat. Başlangıçta `Memory: auto` yazdığını kontrol et. İkinci bir terminalde aynı proje klasörü ve sanal ortamı kullanarak `python3 -m app.main --review` çalıştır. Panel mikrofonu açmaz.
2. "Hey BIMO" ile konuşmaya başla. "I'm making a game in Godot, and I want to add multiplayer" de. Yanıtın sesi bittikten sonra **Çalışma** satırında Godot ile oyun yaptığın, **Plan** satırında çok oyunculu özellik eklemek istediğin görünmeli. BIMO "What are you working on?" diye sorduysa "A game in Godot" gibi kısa bir cevap da yeterli olabilir.
3. "Bye BIMO" ile oturumu bitir. Yeni bir oturumda "What am I working on?" ve "What are my plans?" diye sor. Çalışma ve plan notlarının uygun soruda kullanıldığını kontrol et.
4. Panelde ↑ ve ↓ ile notu seç. D tuşuna bas. Esc ile vazgeçebilir, Enter ile silebilirsin. Q paneli kapatır. Silme sırasında başlamış bir yanıt tamamlanabilir. BIMO bir sonraki model isteğinden önce açık sohbetin geçmişini temizler. Başka bir konuşmada aynı ilgiden tekrar söz edersen yeniden öğrenebilir.

#### Panel boş görünüyorsa

`--memory-debug` konuşma metnini göstermeden sayıları yazdırır. `notes` kayıtlı not sayısı, `recalled` o turda modele iletilen not sayısıdır. `candidates` olası notları sayar. Yanıt seslendirildikten sonra `selected=2 saved=2` iki not seçilip yazıldığını gösterir. `selected=0` ise cümleden kayda uygun bir not çıkmamıştır. `selected=1 saved=0` aynı not zaten varsa, onaylı bir not korunuyorsa, hafıza doluysa veya o turda bir not silindiyse görülebilir. Ses tanıma ya da oynatma başarısız olduğunda not yazılmaz. Daha önceki konuşmalar saklanmadığından güncelleme geçmişi taramaz.

### Bir projeyi birkaç oturumda takip et

| İngilizce deneme cümlesi | Beklenen davranış |
| --- | --- |
| I'm thinking of making a cooking game with my friends. | **Fikir** satırı oluşur. BIMO bunu kesin plan olarak sunmaz. |
| What was that game idea I mentioned? | Yeni bir oturumda da yemek oyununu hatırlar. |
| We started building it in Godot. | Satır değişmeden **Çalışma** durumuna geçer. |
| We've switched from Godot to Unity for the cooking game. | Aynı notta araç Unity olur. |
| We put it on hold. | **Beklemede** görünür. Aktif işler arasında çıkmaz. |
| Which project did I put on hold? | Ara verilen oyunu geri çağırır. |
| We finished the cooking game. | **Bitti** olarak görünür. Vazgeçilen projeler için ayrı bir **Vazgeçildi** durumu vardır. |

“It” yalnızca hemen önceki tamamlanmış turdaki tek bir projeye bağlanabilir. Yeni oturumda önce projeden söz et. Birden fazla oyun varsa türünü belirt. Aynı tarifteki projeler karışabilir. Durum değişikliği notu silmez. Panelden silme veya temizleme işlemi önceden başlamış otomatik kayıtları geçersiz kılar.

Standart proje türleri, araçlar, öğrenme hedefleri ve ilgi alanları sınırlı bir sözlükle otomatik kaydedilir. Bazı dolaylı anlatımlarda yerel model aynı yanıtta uygun durumu seçebilir veya kaydı atlayabilir. Otomatik kayıtlarda kişi adı, proje başlığı ve serbest model metni kullanılmaz. Plan kaydı hatırlatıcı oluşturmaz.

### Yeni bir proje ifadesine izin ver

Eller serbest modunda “I'm building a weather station” gibi bir cümleyi dene. Model bunu bir proje olarak tanırsa BIMO duyduğu kısa ifadeyi kullanmak için sorar. Sadece o anki cümlede aynen geçen, küçük harfli, en fazla dört sözcüklük İngilizce bir ifade önerilebilir. Bu kontrol bütün özel bilgileri tanıyamaz. Yanlış duyduysa veya saklamak istemiyorsan “No” de.

Onay sorusu oynatıldıktan sonra bir sonraki cevap 60 saniye içinde “Yes” veya “Yes, please” olursa **Onaylı** kaydı oluşur. Onaylı proje durumunu değiştirmek için BIMO yeniden sorar. Araya başka bir cevap girmesi veya oturumun kapanması öneriyi iptal eder. SPACE ile yeni bir ifade için izin sorulmaz. Başkaları mikrofonu kullanabiliyorsa `--private` seç.

"My favorite color is blue" deyip ardından "Actually, my favorite color is green" dediğinde otomatik renk notu güncellenir. Eski sürümde onayladığın notlar korunur. Otomatik kayıt onların üzerine yazamaz. `--memories` notları ve numaralarını bir kez listeler. `--forget 3` örneğin 3 numaralı notu siler. BIMO en fazla üç ilgili notu yerel modele verir.

Eski onay akışını istersen `python3 -m app.main --confirm-memory` ile başlat. Yalnızca bu modda, sesli oturum sırasında bir not önerildiğinde 60 saniye içinde "Save it" diyerek onaylayabilir veya "Cancel" diyerek vazgeçebilirsin.

BIMO konuşma uzunluğunu, gündelik ifadeleri ve şakalara açık tepkileri üç sayısal puanla izler. Birkaç kısa cümle veya "I prefer short answers" gibi açık bir istek tercihleri etkileyebilir. Ham ses ve tam konuşma dökümü bu veritabanına yazılmaz. `--reset-style` sadece puanları sıfırlar. `--clear-memory` notları da silmek için terminalde `DELETE` onayı ister.

Veri dosyası Linux kullanıcı hesabının altında `~/.local/share/bimo/memory.sqlite3` konumundadır. Dosya şifrelenmez. Ses sahibi doğrulanmadığından yakınındaki kişiler de notları etkileyebilir veya yanıtları duyabilir. Başkaları varken `python3 -m app.main --private` ile başlat. Bu mod profil dosyasını okumaz ve değiştirmez. `--show-text` açılırsa konuşmalar terminal geçmişinde görünebilir.

### İsteğe bağlı model karşılaştırması

Llama varsayılan olarak kalır. İstersen `ollama pull qwen3.5:4b` ile ikinci modeli bir kez indir. `python3 -m tools.compare_models` iki modele de aynı örnek sohbeti gönderir. Kişisel notlarını ve mikrofonu kullanmaz. Model yükleme süresini dışarıda bırakır, metin yanıtlarının süresini ölçer. Yanıtları doğruluk, üslup ve bağlam açısından da karşılaştır. Alternatifi sesli denemek için `python3 -m app.main --model qwen3.5:4b --warmup` kullan. Seçim yalnızca o çalıştırmada geçerlidir.

### Süreleri oku

| Alan | Ne ölçüyor? |
| --- | --- |
| `capture_tail` | Son konuşma karesinin tahmini bitişinden veya SPACE'i bırakmandan metne dönüştürme başlayana kadar geçen süre |
| `stt` | Konuşmayı metne dönüştürme |
| `llm` | Yanıtın tamamını üretme |
| `tts_to_first_play` | Ses sentezinin başlangıcından ilk başarılı oynatma isteğine kadar geçen süre |
| `end_to_first_play` | Konuşmanın tahmini bitişinden ilk başarılı oynatma isteğine kadar toplam süre |
| `end_to_finish` | Aynı başlangıçtan yanıtın seslendirilmesi bitene kadar toplam süre |

Oynatma isteğinin kabul edilmesi ile fiziksel hoparlörden ses gelmesi arasında cihaz tamponundan kaynaklanan ek süre olabilir. Ölçümler yalnızca başarılı turları kapsar. Elle ve sesle başlatılan turları ayrı ölçmek için uygulamayı iki deneme arasında yeniden başlat.

### Ayarlar ve sınırlar

- WebRTC, 80 ms'lik her bloğu dört adet 20 ms'lik kareye ayırarak tarar. Konuşma öncesindeki son 240 ms ve konuşma sonrasındaki 160 ms korunur.
- WebRTC'nin konuşma olarak işaretlediği süre 220 ms'ye ulaşmadan 120 ms sessizlik olursa sayaç sıfırlanır. Böylece ayrı tıkırtılar birikmez. Çok kısa yanıtlar kaçıyorsa `SPEECH_MIN_VOICED_MS` değerini 20 ms adımlarla düşürüp tekrar dene. SPACE ile kayıt bu eşikten bağımsızdır.
- Kesilme olursa `config/settings.py` içindeki `SPEECH_END_SILENCE_MS` değerini 720'den 900'e çıkarıp aynı örnekleri dene. 20'nin katlarını kullan. Eşik arttıkça bekleme süresi de artar.
- Kesintisiz kayıt tamponu varsayılan olarak 30 saniyeyle sınırlı. Süre sınırında veya mikrofon taşmasında eksik istek işlenmez. Yeniden uyandırıp daha kısa bir istek ver.
- Whisper ve Kokoro ilk kullanımda yüklenir, çıkışa kadar bellekte kalır. Oturum geçmişi yalnızca başarıyla seslendirilen çiftleri içerir. "Bye BIMO" ile çıkışta ve tek seferlik SPACE isteği sonrasında temizlenir.
- Terminalde konuşma metni varsayılan olarak gizlidir. Metni görmek için `--show-text` kullan. Teşhis amacıyla yalnızca `[TIMING]` satırlarını paylaş. Kişisel ses kayıtlarını depoya ekleme.
