# GTNH Launcher

[English](README.md) | **Türkçe**

**GregTech: New Horizons (GTNH)** için Windows ve Linux'ta çalışan bağımsız bir launcher. GTNH'yi kurar, güncellerken
dünyalarınızı taşır, oturum açtırır ve oyunu kendisi başlatır; yani **Prism Launcher'a gerek kalmaz**.

![GTNH Launcher](docs/screenshot.png)

## Özellikler
- Resmî GTNH sürüm listesinden herhangi bir sürümü **kurar** (kararlı, beta/özel, günlük); Java 17+ paketi veya eski Java 8 paketi.
- **Oynatır**: kütüphaneleri, varlıkları ve uygun Java'yı (Adoptium) kendisi indirir, oyunu paketin kendi ayarlarıyla
  (lwjgl3ify dahil) başlatır; paketi Prism/MultiMC'nin yaptığı gibi çözümler.
- **Hesaplar**: Microsoft (cihaz kodu, şifre launcher'a girilmez) ve çevrimdışı hesaplar; ana ekranda oyuncunun kafası.
- Kurulum başına **özelleştirme**: bellek, Java (otomatik, kendi Java'nız, algılanan veya indirilen), JVM argümanları, pencere boyutu.
- **Yükseltme**: verilerinizi yeni sürüme taşır (dünyalar, JourneyMap, ayarlar, isteğe bağlı config dosyaları, kendi modlarınız).
  Kaynak bu launcher'ın bir kurulumu ya da herhangi bir **Prism / MultiMC** örneği olabilir. Eski olan asla değiştirilmez.
- Ana ekranda sunucunuzdaki oyuncu sayısı (isteğe bağlı), sosyal bağlantılar, **mod listesi**, canlı **konsol**.
- Türkçe ve İngilizce arayüz. Betik ve tanılama için komut satırı.

## İndirme
Dosyaları [Releases](../../releases) sayfasından alın:

| Dosya | Kime |
|---|---|
| `GTNH-Launcher-windows-x64.exe` | Windows 10/11, doğrudan çalıştırın |
| `GTNH-Launcher-linux-x64.tar.gz` | Linux x86-64: `tar xzf …` sonra `./GTNH-Launcher/GTNH-Launcher` |
| `GTNH-Launcher-cli-windows-x64.exe` | Windows komut satırı sürümü (aşağıya bakın) |
| `*.sha256` | sağlama toplamları |

Çalıştırılabilir dosyalar kod imzalı değildir; Windows SmartScreen "bilinmeyen yayıncı" diyebilir: *Daha fazla bilgi → Yine de çalıştır*.
Linux'ta aynı dosya terminalden başlatılınca komut satırı aracı olarak da çalışır.

## İlk adımlar
1. Ana ekranda **KUR**'a basın (veya **Özelleştir → Sürüm kur / yükselt…**), bir sürüm seçip **Kur**'a basın
   (yaklaşık 780 MB).
2. Kişi simgesine tıklayın: **çevrimdışı hesap** ekleyin veya **Microsoft** ile giriş yapın (aşağıya bakın).
3. **OYNA**'ya basın. İlk açılışta Java, kütüphaneler ve varlıklar indirilir.

Eski dünyanızı yeni GTNH sürümüne taşımak için: **Özelleştir → Sürüm kur / yükselt… → Yükselt**, eski kurulumu (veya bir
Prism örnek klasörünü) ve hedef sürümü seçin. Önemli dünyalarınızı yine de yedekleyin.

## Microsoft girişi
Mojang sunucularında oturum açmak için **kendi kaydettiğiniz ve Mojang'ın onayladığı bir Azure uygulama (client) kimliği** gerekir
(Prism'in kimliği kullanılmamalıdır). O zamana kadar **çevrimdışı hesaplar** çalışır: tek kişilik oyun ve çevrimdışı (offline-mode) sunucular.

1. Azure portal → *Microsoft Entra ID* → *App registrations* → *New registration*. Desteklenen hesap türü:
   **Personal Microsoft accounts only**. Yönlendirme (redirect) URI'si gerekmez.
2. *Authentication* → *Advanced settings* → **Allow public client flows: Yes**. Kaydedin.
3. **Application (client) ID** değerini kopyalayın.
4. Mojang'dan uygulamanın Minecraft API için onaylanmasını isteyin (bkz. <https://aka.ms/AppRegInfo>). Onaydan önce giriş genellikle
   *"Invalid app registration"* (HTTP 403) ile biter; launcher bunu açıkça söyler.
5. Kimliği launcher'a verin: **Ayarlar → Microsoft girişi** veya `GTNH_MS_CLIENT_ID` ortam değişkeni. Sürüm derlemelerinde
   `MS_CLIENT_ID` depo değişkenini ayarlayın (bkz. *Sürüm yayınlama*); indirilen her dosyada hazır gelir.

Anahtarlar veri klasöründeki `accounts.json` içinde saklanır (Linux'ta yalnızca sahibi okuyabilir). Bu dosyayı kimseyle paylaşmayın.

## Kendinize göre ayarlayın (`branding.json`)
Derlemeden önce `gtnh_launcher/branding.py` içindeki varsayılanları düzenleyin ya da çalıştırılabilir dosyanın yanına (veya veri
klasörüne) bir `branding.json` koyun. Yalnızca yazdığınız anahtarlar değişir:

```json
{
  "pack_title": "GT NEW HORIZONS",
  "tags": ["MINECRAFT 1.7.10", "GREGTECH"],
  "tagline": { "tr": "…", "en": "…" },
  "server": { "host": "oyna.ornek.com", "port": 25565 },
  "links": { "discord": "https://discord.gg/…", "youtube": "https://…", "kick": "https://…" },
  "repo": "kullanici-adi/launcher-deposu",
  "background": "C:/yol/duvar-kagidi.jpg",
  "logo": "C:/yol/logo.png"
}
```
- `server.host` **Şu Anda Aktif** oyuncu sayısını gösterir (ve "sunucuya otomatik bağlan" seçeneğini açar); boşsa gizlenir.
- Bağlantısı olmayan simgeler soluk görünür. `repo`, "yeni sürüm var" bildirimi ve Hakkında bağlantısı için kullanılır.
- `background` / `logo` hazır görselleri değiştirir (duvar kâğıdı pencereyi kaplayacak şekilde ölçeklenir).

## Dosyalar nerede
| | |
|---|---|
| Windows | `%APPDATA%\GTNH-Launcher` |
| Linux | `~/.local/share/gtnh-launcher` |
| Taşınabilir | çalıştırılabilir dosyanın yanına boş bir `portable.txt` koyun: veriler `./data` içine gider |
| Her yerde | `GTNH_LAUNCHER_HOME` ayarlayın |

İçinde: `instances/`, `libraries/`, `assets/`, `java/`, `logs/` (son oyunların çıktısı), `config.json`, `accounts.json`.

## Komut satırı
```
GTNH-Launcher list [--all|--daily]          GTNH-Launcher accounts add-offline ISIM
GTNH-Launcher install 2.8.4 [--java8]       GTNH-Launcher accounts login      (Microsoft, terminalde)
GTNH-Launcher update 2.9.2 --from "GT New Horizons 2.8.4" --optional pollution,menu_music --extra-mods
GTNH-Launcher launch [AD] [--dry-run]       GTNH-Launcher selftest | paths | java-list adoptium 25
```
Windows'ta `GTNH-Launcher-cli-windows-x64.exe` kullanın (pencereli sürümün konsolu yoktur). `--optional` değerleri:
`ingameinfo, pollution, menu_music, space_elevator, lwjgl3ify, tesla_tower, tinkers_layout, serverutilities` veya `all`.

## Sürüm yayınlama
Bir release yayınlamak Windows ve Linux sürümlerini **ayrı ayrı** derler ve o release'e ekler:

1. `main`'in yeşil olduğundan emin olun (`ci` iş akışı testleri Linux ve Windows'ta çalıştırır, iki çalıştırılabilir dosyayı da deneme olarak derler).
2. GitHub → *Releases* → *Draft a new release* → **`v1.0.0`** gibi bir etiket (tag) oluşturun (`vMAJOR.MINOR.PATCH`, isteğe bağlı
   `-beta.1`) → **Publish release**. Launcher'da görünen sürüm numarası etiketten gelir.
3. `release` iş akışı kendiliğinden başlar: `windows-x64` ve `linux-x64` kendi çalıştırıcılarında derlenir, biten dosyaları
   test eder ve hazır olur olmaz yükler. Bir platformun hata vermesi diğerini engellemez.
4. Bir iş başarısız mı oldu? Düzeltin, sonra *Actions → release → Run workflow* ile aynı etiketi girin: dosyalar yenilenir.

İsteğe bağlı: *Settings → Secrets and variables → Actions → Variables → `MS_CLIENT_ID`* Azure kimliğinizi derlemelere gömer.

## Geliştirme
```
pip install -r requirements-dev.txt
python -m pytest -q                       # arayüz testleri ekran ister: Linux'ta xvfb-run -a python -m pytest -q
python -m gtnh_launcher                   # arayüz;  python -m gtnh_launcher --help  komut satırı için
python -m gtnh_launcher selftest          # çevrimdışı öz-kontrol (derlenen dosyalara karşı da çalıştırılır)
python packaging/make_icon.py             # gtnh_launcher/assets/logo.png değişince ikonları yeniden üretir
```
Yapı: `gtnh_launcher/mc` (bileşenler, kütüphaneler, varlıklar, native'ler, başlatma), `auth`, `ui`, `instances.py` / `update.py`
(kurulum ve taşıma), `cli.py`, `.github/` (CI ve release).

## Notlar
- Hazır gelen duvar kâğıdı ([wallhere.com #207467](https://wallhere.com)) ve GTNH logosu kendi sahiplerine ve GTNH projesine aittir.
  Dağıtmadan önce izniniz olduğundan emin olun ya da `gtnh_launcher/assets/*` dosyalarını değiştirin / `branding.json` kullanın.
- Başlatma davranışı belgelenmiş MultiMC/Prism bileşen biçimini izler; Prism'den kod kopyalanmamıştır.
  `tests/fixtures/lwjgl3ify`, [lwjgl3ify](https://github.com/GTNewHorizons/lwjgl3ify) projesinden bileşen dosyaları içerir (LGPL-3.0).
- Mojang, Microsoft veya GTNH ekibiyle bağlantılı değildir. Paket için [GTNH ekibine](https://www.gtnewhorizons.com/) teşekkürler.
