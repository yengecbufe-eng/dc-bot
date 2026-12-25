# Discord Okul ve Destek Botu

Bu bot üç demo özelliği birleştirir:

- Öğrenci haftalık ders programı ve ders yönetimi
- Teknik destek SSS, uzman yönlendirme ve SQLite talep kaydı
- Metin ve menü tabanlı kariyer önerileri
- Discord sesli mesajlarını Türkçe metne çevirme

## Kurulum

1. Python 3.10 veya üzerini yükleyin.
2. Sisteminizde `ffmpeg` kurulu olmalıdır.
3. Bağımlılıkları yükleyin:

```powershell
py -m pip install -r requirements.txt
```

4. Discord Developer Portal'da bir bot uygulaması oluşturun. Bot için `bot` kapsamını ve aşağıdaki izinleri kullanın:
   `View Channels`, `Send Messages`, `Read Message History`, `Embed Links`, `Attach Files`, `Use Application Commands`.
5. Proje klasöründe `.env.example` dosyasını `.env` olarak kopyalayın ve `.env` içindeki `DISCORD_BOT_TOKEN` değerini Discord Developer Portal'dan yeni oluşturduğunuz tokenla değiştirin. `.env` Git tarafından yok sayılır:

```powershell
Copy-Item .env.example .env
notepad .env
```

`GUILD_ID` ve kanal ID'leri isteğe bağlıdır. `.env` değerleri ortam değişkenleriyle geçersiz kılınabilir. Eğer yerel testte botun Discord'a bağlanmasını istemiyorsanız testler ayrı bir geçici veritabanı kullanır.
Tokenı paylaşmayın veya kaynak koda yazmayın; daha önce açığa çıktıysa Discord Developer Portal'dan sıfırlayın.

6. Çalıştırın:

```powershell
py main.py
```

## Öğrenci kullanımı

- `/ders-programi` komutu tüm dersleri gösterir.
- `/ders-paneli` komutu kanalınıza kalıcı ders programı butonu ekler.
- Kullanıcılar butona tıklayarak haftalık programı özel olarak görebilir.

## Teknik destek kullanımı

- `/sor sorun_metni` veya destek panelindeki `Soru Sor` butonu ile mesaj gönderin.
- SSS eşleşirse otomatik cevap gelir.
- Cevap yeterli değilse talep Programcılar veya Satış ekibine yönlendirilir ve SQLite `support_queries` tablosuna kaydedilir.
- Botun yanına sesli bir mesaj gönderildiğinde Whisper ile metne çevrilir ve normal destek akışına sokulur.

Admin komutları:

- `/talepler`: açık talepleri listeler
- `/talep-kapat talep_id:<ID>`: talebi kapatır
- `/destek-paneli`: kalıcı destek panelini gönderir

## Kariyer danışmanı

- `/kariyer-sor metin:<METIN>` metinle öneri alır.
- `/kariyer-paneli` iki seçim menülü kariyer sihirbazını açar.
- Veritabanındaki `career_catalog` tablosu JSON listeleri içeren `etiketler` ve `calisma_tarzi` alanlarını kullanır. Örnek kayıt:

```json
{
  "id": "veri_bilimci",
  "ad": "Veri Bilimci",
  "aciklama": "Verilerden içgörü çıkarır.",
  "etiketler": ["teknoloji", "bilim", "is"],
  "calisma_tarzi": ["planli", "bireysel"],
  "egitim": "İstatistik veya bilgisayar bilimleri"
}
```

Admin komutları:

- `/ders-ekle`
- `/ders-sil ders_id:<ID>`
- `/ders-paneli`
- `/destek-paneli`
- `/kariyer-paneli`

Bu komutlar Discord sunucu yönetme yetkisini gerektirir.

## Test

```powershell
py -m unittest -v testbot.py
```
