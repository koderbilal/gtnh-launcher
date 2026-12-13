"""Tiny Turkish/English string table. The language follows the OS locale unless overridden."""

from __future__ import annotations

import locale
import os
import sys

LANGUAGES = ("tr", "en")
_lang = "en"


def _windows_ui_language() -> str:
    try:
        import ctypes

        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "tr" if (lcid & 0x3FF) == 0x1F else "en"  # LANG_TURKISH
    except Exception:  # noqa: BLE001 - best effort only
        return ""


def detect_language() -> str:
    """'tr' when the user's language is Turkish, otherwise 'en'. $GTNH_LANG overrides everything."""
    override = os.environ.get("GTNH_LANG", "").lower()[:2]
    if override in LANGUAGES:
        return override
    candidates = [os.environ.get(v, "") for v in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG")]
    for value in candidates:
        value = value.lower()
        if value.startswith("tr"):
            return "tr"
        if value.startswith("en"):
            return "en"
    if sys.platform.startswith("win") and (found := _windows_ui_language()):
        return found
    try:
        return "tr" if (locale.getlocale()[0] or "").lower().startswith("tr") else "en"
    except (ValueError, TypeError):
        return "en"


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else "en"


def get_language() -> str:
    return _lang


_missing: set[str] = set()


def missing_keys() -> set[str]:
    """Keys that were looked up but have no translation (used by the tests)."""
    return set(_missing)


def bi(tr: str, en: str) -> str:
    """Pick the Turkish or English variant of an ad-hoc message."""
    return tr if _lang == "tr" else en


def t(key: str, **kwargs) -> str:
    """Look up a UI string by key (falls back to the key itself so a typo is visible, not fatal)."""
    pair = STRINGS.get(key)
    if pair is None:
        _missing.add(key)
    text = key if pair is None else pair[0 if _lang == "tr" else 1]
    return text.format(**kwargs) if kwargs else text


STRINGS: dict[str, tuple[str, str]] = {
    # key: (Türkçe, English)
    "app_name": ("GTNH Launcher", "GTNH Launcher"),
    # --- home ---
    "home_active": ("Şu Anda Aktif:", "Currently Active:"),
    "home_play": ("OYNA", "PLAY"),
    "home_install": ("KUR", "INSTALL"),
    "home_customize": ("ÖZELLEŞTİR", "CUSTOMIZE"),
    "home_mods": ("MOD LİSTESİ", "MOD LIST"),
    "home_no_account": ("Giriş yapılmadı", "Not signed in"),
    "home_not_installed": ("Henüz kurulu sürüm yok", "No version installed yet"),
    "home_running": ("OYUN AÇIK", "RUNNING"),
    "home_preparing": ("HAZIRLANIYOR…", "PREPARING…"),
    "home_update_available": ("Yeni sürüm: {v}", "New version: {v}"),
    "launcher_update": ("Launcher'ın yeni sürümü var: {v}", "A new launcher version is available: {v}"),
    # --- sidebar tooltips ---
    "tip_account": ("Hesap", "Account"),
    "tip_settings": ("Ayarlar", "Settings"),
    "tip_discord": ("Discord", "Discord"),
    "tip_youtube": ("YouTube", "YouTube"),
    "tip_kick": ("Kick", "Kick"),
    "tip_home": ("Ana sayfa", "Home"),
    # --- common ---
    "back": ("← Geri", "← Back"),
    "browse": ("Gözat…", "Browse…"),
    "cancel": ("İptal", "Cancel"),
    "close": ("Kapat", "Close"),
    "ok": ("Tamam", "OK"),
    "yes": ("Evet", "Yes"),
    "no": ("Hayır", "No"),
    "refresh": ("Yenile", "Refresh"),
    "search": ("Ara", "Search"),
    "save": ("Kaydet", "Save"),
    "error": ("Hata", "Error"),
    "warning": ("Uyarı", "Warning"),
    "open_folder": ("Klasörü aç", "Open folder"),
    "unknown": ("bilinmiyor", "unknown"),
    # --- account ---
    "acc_title": ("Hesap", "Account"),
    "acc_current": ("Aktif hesap", "Active account"),
    "acc_none": ("Henüz hesap eklenmedi.", "No account added yet."),
    "acc_ms_login": ("Microsoft ile giriş yap", "Sign in with Microsoft"),
    "acc_offline": ("Çevrimdışı hesap ekle", "Add offline account"),
    "acc_offline_name": ("Oyuncu adı:", "Player name:"),
    "acc_offline_hint": (
        "Çevrimdışı hesaplar yalnızca tek kişilik oyun ve çevrimdışı (offline-mode) sunucular içindir.",
        "Offline accounts only work in singleplayer and offline-mode servers.",
    ),
    "acc_remove": ("Hesabı kaldır", "Remove account"),
    "acc_use": ("Bu hesabı kullan", "Use this account"),
    "acc_type_msa": ("Microsoft", "Microsoft"),
    "acc_type_offline": ("Çevrimdışı", "Offline"),
    "acc_code_title": ("Microsoft girişi", "Microsoft sign-in"),
    "acc_code_help": (
        "Tarayıcıda şu adresi açın ve kodu girin:",
        "Open this address in your browser and enter the code:",
    ),
    "acc_code_waiting": ("Giriş bekleniyor…", "Waiting for you to sign in…"),
    "acc_copy_code": ("Kodu kopyala", "Copy code"),
    "acc_open_browser": ("Tarayıcıyı aç", "Open browser"),
    "acc_no_client_id": (
        "Microsoft girişi için bir Azure uygulama kimliği (client ID) gerekli. README'deki "
        "\"Microsoft girişi\" bölümüne bakın veya Ayarlar'dan girin.",
        "Microsoft sign-in needs an Azure application (client) ID. See \"Microsoft sign-in\" in the README "
        "or enter it in Settings.",
    ),
    "acc_signed_in": ("{name} olarak giriş yapıldı.", "Signed in as {name}."),
    "acc_invalid_name": (
        "Oyuncu adı 3-16 karakter olmalı; yalnızca harf, rakam ve _ kullanılabilir.",
        "Player names are 3-16 characters: letters, digits and _ only.",
    ),
    # --- app level ---
    "link_not_set": ("Bağlantı ayarlanmadı (branding.json)", "Link not set (branding.json)"),
    "java_custom": ("özel", "custom"),
    "java_auto": ("otomatik", "automatic"),
    "quit_while_playing": (
        "Oyun hâlâ açık. Launcher kapansa da oyun çalışmaya devam eder. Kapatılsın mı?",
        "The game is still running. It keeps running if you close the launcher. Close it anyway?",
    ),
    "need_account": ("Oynamak için önce bir hesap ekleyin.", "Add an account before playing."),
    "signing_in": ("Hesap doğrulanıyor…", "Verifying your account…"),
    "launching": ("{name} başlatılıyor…", "Launching {name}…"),
    "preparing_title": ("{name} hazırlanıyor", "Preparing {name}"),
    "game_crashed": (
        "Oyun beklenmedik şekilde kapandı (çıkış kodu {code}).\n\nKonsol kaydı açılsın mı?",
        "The game exited unexpectedly (exit code {code}).\n\nOpen the console log?",
    ),
    "cancelled": ("İptal edildi.", "Cancelled."),
    "daily_confirm": (
        "{v} bir günlük sürümdür. Kararsız olabilir ve dünyalarınıza zarar verebilir; önce yedek alın.\n\nDevam edilsin mi?",
        "{v} is a daily build. It may be unstable and damage your worlds; back them up first.\n\nContinue?",
    ),
    # --- common ---
    "info": ("Bilgi", "Info"),
    "saved": ("Kaydedildi.", "Saved."),
    "copied": ("Kopyalandı.", "Copied."),
    "download": ("İndir", "Download"),
    "recommended": ("Önerilen", "Recommended"),
    # --- account page ---
    "acc_list": ("Hesaplar", "Accounts"),
    "acc_col_name": ("Oyuncu adı", "Player name"),
    "acc_col_type": ("Tür", "Type"),
    "acc_ms_title": ("Microsoft hesabı", "Microsoft account"),
    "acc_ms_hint": (
        "Satın aldığınız Minecraft Java hesabıyla çevrimiçi sunucularda oynayın. Tarayıcıda kısa bir kod girmeniz "
        "yeterli; şifreniz launcher'a hiç girilmez.",
        "Play on online servers with your Minecraft Java account. You only type a short code in your browser; "
        "your password never reaches the launcher.",
    ),
    "acc_offline_add": ("Ekle", "Add"),
    "acc_remove_confirm": ("{name} hesabı listeden kaldırılsın mı?", "Remove the account {name} from the list?"),
    # --- customize page ---
    "cust_title": ("Özelleştir", "Customize"),
    "cust_instance": ("Kurulu sürüm:", "Installed version:"),
    "cust_versions": ("Sürüm kur / yükselt…", "Install / update a version…"),
    "cust_install_first": ("Sürüm kur…", "Install a version…"),
    "cust_delete": ("Sil", "Delete"),
    "cust_delete_confirm": (
        "{name} kalıcı olarak silinsin mi?\n\nDünyalarınız, ayarlarınız ve modlarınız dahil içindeki her şey silinir.",
        "Permanently delete {name}?\n\nEverything in it, including your worlds, settings and mods, will be removed.",
    ),
    "cust_deleting": ("{name} siliniyor…", "Deleting {name}…"),
    "cust_memory": ("Bellek (RAM)", "Memory (RAM)"),
    "cust_mem_max": ("En fazla:", "Maximum:"),
    "cust_mem_min": ("En az:", "Minimum:"),
    "cust_mem_hint": (
        "Bu bilgisayarda {ram} RAM var. GTNH için genelde 4-6 GB önerilir; fazlası oyunu yavaşlatabilir.",
        "This computer has {ram} of RAM. 4-6 GB is usually recommended for GTNH; more can slow the game down.",
    ),
    "cust_java_auto": (
        "Otomatik (Java {major}; gerekirse indirilir)",
        "Automatic (Java {major}; downloaded if needed)",
    ),
    "cust_java_custom": ("Kendi Java'm:", "My own Java:"),
    "cust_java_missing": ("Seçilen Java dosyası bulunamadı.", "The selected Java file does not exist."),
    "cust_jvm": ("Ek JVM argümanları", "Extra JVM arguments"),
    "cust_jvm_hint": (
        "Örn. -XX:+UseG1GC. Bellek için yukarıdaki alanları kullanın (-Xmx/-Xms yazmayın).",
        "E.g. -XX:+UseG1GC. Use the fields above for memory (do not add -Xmx/-Xms).",
    ),
    "cust_window": ("Pencere", "Window"),
    "cust_width": ("Genişlik:", "Width:"),
    "cust_height": ("Yükseklik:", "Height:"),
    "cust_fullscreen": ("Tam ekran", "Fullscreen"),
    "cust_window_hint": ("0 = oyunun varsayılanı.", "0 = the game's default."),
    "cust_reset": ("Varsayılanlara dön", "Reset to defaults"),
    "cust_bad_number": (
        "Bellek ve pencere alanlarına yalnızca sayı girin.",
        "Enter plain numbers in the memory and window fields.",
    ),
    "cust_min_gt_max": ("En az bellek, en fazla bellekten büyük olamaz.", "The minimum memory cannot exceed the maximum."),
    # --- Java pickers ---
    "java_detect": ("Algıla", "Detect"),
    "java_detect_title": ("Algılanan Java sürümleri", "Detected Java installations"),
    "java_detect_hint": (
        "Bir Java'ya tıklayın, konumu otomatik seçilir.",
        "Click a Java to select its location automatically.",
    ),
    "java_detect_none": (
        "Bilgisayarda Java bulunamadı. \"Java indir\" ile kurabilirsiniz.",
        "No Java found on this computer. Use \"Download Java\" to install one.",
    ),
    "java_col_major": ("Java", "Java"),
    "java_col_path": ("Konum", "Location"),
    "java_col_version": ("Sürüm", "Version"),
    "java_col_name": ("Java adı", "Java name"),
    "java_col_released": ("Yayınlanma", "Released"),
    "java_col_type": ("Tür", "Type"),
    "java_exe": ("Java çalıştırılabilir dosyası", "Java executable"),
    "java_download": ("Java indir…", "Download Java…"),
    "java_downloading": ("Java {v} indiriliyor", "Downloading Java {v}"),
    "java_test": ("Test et", "Test"),
    "java_test_ok": ("Java {major} çalışıyor:\n{line}", "Java {major} works:\n{line}"),
    "java_test_fail": ("Java çalıştırılamadı:\n{line}", "Could not run Java:\n{line}"),
    "java_dialog_title": ("Java'yı yükle", "Install Java"),
    "java_vendor_hdr": ("Sağlayıcı", "Vendor"),
    "java_major_hdr": ("Ana sürüm", "Major version"),
    "java_ready": ("Java hazır: {path}", "Java ready: {path}"),
    "no_builds": ("Bu platform için sürüm bulunamadı", "No builds for this platform"),
    # --- versions page ---
    "ver_title": ("Sürümler", "Versions"),
    "tab_install": ("Kur", "Install"),
    "tab_update": ("Yükselt", "Update"),
    "col_version": ("Sürüm", "Version"),
    "col_date": ("Tarih", "Date"),
    "col_channel": ("Kanal", "Channel"),
    "col_java": ("En yüksek Java", "Max Java"),
    "channel_stable": ("Kararlı", "Stable"),
    "channel_beta": ("Beta/Özel", "Beta/Special"),
    "channel_daily": ("Günlük", "Daily"),
    "show_beta": ("Beta ve özel sürümleri göster", "Show beta and special versions"),
    "show_daily": ("Günlük sürümleri göster", "Show daily builds"),
    "daily_unavailable": ("Günlük sürümler alınamadı:\n{err}", "Could not load daily builds:\n{err}"),
    "daily_warning": (
        "Günlük sürümler kararsızdır ve dünyalarınızı bozabilir. Yaklaşık 780 MB indirilir.",
        "Daily builds are unstable and may corrupt your worlds. The download is about 780 MB.",
    ),
    "changelog": ("Değişiklik günlüğü", "Changelog"),
    "versions_unavailable": (
        "Sürüm listesi alınamadı. Bağlantınızı kontrol edip Yenile'ye basın.",
        "Could not load the version list. Check your connection and press Refresh.",
    ),
    "variant": ("Paket türü:", "Pack type:"),
    "variant_modern": ("Java 17+ (önerilen)", "Java 17+ (recommended)"),
    "variant_java8": ("Java 8 (eski)", "Java 8 (legacy)"),
    "instance_name": ("Kurulum adı:", "Name:"),
    "install_btn": ("Kur", "Install"),
    "update_btn": ("Yükselt", "Update"),
    "installing_title": ("GTNH {v} kuruluyor", "Installing GTNH {v}"),
    "updating_title": ("GTNH {v} sürümüne yükseltiliyor", "Updating to GTNH {v}"),
    "update_instance": ("Yükseltilecek kurulum:", "Installation to update:"),
    "detected_version": ("Algılanan sürüm: {v}", "Detected version: {v}"),
    "target_version": ("Hedef sürüm:", "Target version:"),
    "skip_major_warning": (
        "Uyarı: GTNH, tek seferde yalnızca bir ana sürüm atlayarak (örn. 2.6 → 2.7) güncellemeyi öneriyor. "
        "Önce ara sürüme yükseltin.",
        "Warning: GTNH recommends updating one major version at a time (e.g. 2.6 → 2.7). "
        "Update to the intermediate version first.",
    ),
    "always_group": ("Her zaman aktarılır (varsa)", "Always migrated (if present)"),
    "always_text": (
        "saves, journeymap, visualprospecting, TCNodeTracker, resourcepacks, shaderpacks, schematics, screenshots, "
        "backups, ESM, options.txt, optionsnf.txt, servers.dat, localconfig.cfg, BotaniaVars.dat, "
        "vendingmachine favourites, shaders.properties",
        "saves, journeymap, visualprospecting, TCNodeTracker, resourcepacks, shaderpacks, schematics, screenshots, "
        "backups, ESM, options.txt, optionsnf.txt, servers.dat, localconfig.cfg, BotaniaVars.dat, "
        "vendingmachine favourites, shaders.properties",
    ),
    "optional_group": ("Opsiyonel (işaretleyin)", "Optional (tick what you want)"),
    "opt_ingameinfo": ("Oyun içi bilgi HUD ayarları (InGameInfoXML)", "In-game info HUD (InGameInfoXML)"),
    "opt_pollution": ("Kirlilik ayarı (GregTech/Pollution.cfg)", "Pollution setting (GregTech/Pollution.cfg)"),
    "opt_menu_music": ("Ana menü müziği ayarı (txloader sounds.json)", "Main menu music (txloader sounds.json)"),
    "opt_space_elevator": (
        "Uzay asansörü animasyonu (gtnhintergalactic.cfg)",
        "Space Elevator animation (gtnhintergalactic.cfg)",
    ),
    "opt_lwjgl3ify": ("Kenarlıksız tam ekran (lwjgl3ify.cfg)", "Borderless fullscreen (lwjgl3ify.cfg)"),
    "opt_tesla_tower": ("Tesla Kulesi animasyonu (tectech.cfg)", "Tesla Tower animation (tectech.cfg)"),
    "opt_tinkers_layout": (
        "Klasik Tinkers tezgâhı (TinkersConstruct.cfg)",
        "Classic Tinkers crafting station (TinkersConstruct.cfg)",
    ),
    "opt_serverutilities": (
        "ServerUtilities (rütbeler, evler, chunk yükleme) — riskli olabilir",
        "ServerUtilities (ranks, homes, chunk loading) — may be risky",
    ),
    "opt_mods": ("Ek olarak kurduğum modlar", "Additional mods I installed"),
    "opt_mods_choose": ("Seç…", "Choose…"),
    "opt_memory": ("Bellek (RAM) ayarlarını aktar", "Carry over memory (RAM) settings"),
    "opt_jvm_args": ("Özel JVM argümanlarını aktar", "Carry over custom JVM arguments"),
    "mods_dialog_title": ("Aktarılacak modlar", "Mods to carry over"),
    "mods_none": ("Yeni pakette olmayan ek mod bulunamadı.", "No extra mods found compared to the new pack."),
    "mods_hint": (
        "Eski kurulumda olup yeni paketin içermediği modlar. Aktarmak istediklerinizi seçin.",
        "Mods in the old installation that the new pack doesn't ship. Select the ones to carry over.",
    ),
    "mods_hint_all": (
        "Eski paketin mod listesi alınamadı; tüm modlar listeleniyor. Yalnızca kendi eklediklerinizi seçin.",
        "Could not read the stock mod list; showing all mods. Select only the ones you added yourself.",
    ),
    "no_instance": ("Yükseltilecek bir kurulum seçin.", "Select an installation to update."),
    "no_version": ("Bir sürüm seçin.", "Select a version."),
    "src_not_instance": (
        "Bu klasör bir Minecraft kurulumu gibi görünmüyor (.minecraft klasörü yok).",
        "This folder does not look like a Minecraft installation (no .minecraft folder).",
    ),
    "backup_notice": (
        "Eski kurulumunuz silinmez ve değiştirilmez; veriler yeni kuruluma kopyalanır. "
        "Yine de önemli dünyalarınızı yedekleyin.",
        "Your old installation is never deleted or modified; data is copied to the new one. "
        "Back up important worlds anyway.",
    ),
    "done_install": ("Kurulum tamamlandı:\n{name}", "Installation finished:\n{name}"),
    "done_update": (
        "Yükseltme tamamlandı:\n{name}\n\nDünyayı ilk açışınızda 'eksik blok/eşya' sorusuna Evet deyin "
        "(sunucuda /fml confirm). Onayladıktan sonra eski sürüme dönülemez.",
        "Update finished:\n{name}\n\nConfirm the 'missing blocks/items' prompt when first loading a world "
        "(servers: /fml confirm). After confirming you cannot go back to the old version.",
    ),
    # --- mods page ---
    "mods_title": ("Mod listesi", "Mod list"),
    "mods_col_name": ("Mod", "Mod"),
    "mods_col_version": ("Sürüm", "Version"),
    "mods_col_file": ("Dosya", "File"),
    "mods_col_size": ("Boyut", "Size"),
    "mods_scanning": ("Modlar taranıyor…", "Scanning mods…"),
    "mods_count": ("{n} / {total} mod", "{n} / {total} mods"),
    "mods_disabled": ("devre dışı", "disabled"),
    # --- settings page ---
    "set_title": ("Ayarlar", "Settings"),
    "set_general": ("Genel", "General"),
    "set_language": ("Dil:", "Language:"),
    "set_hide": ("Oyun açıkken launcher penceresini gizle", "Hide the launcher window while the game is running"),
    "set_updates": ("Launcher güncellemelerini denetle", "Check for launcher updates"),
    "set_join": ("Oyun açılınca sunucuya otomatik bağlan", "Join the server automatically when the game starts"),
    "set_server": ("Sunucu", "Server"),
    "set_host": ("Adres:", "Address:"),
    "set_port": ("Port:", "Port:"),
    "set_server_hint": (
        "Ana ekrandaki \"Şu Anda Aktif\" oyuncu sayısı bu sunucudan okunur. Adres boşsa sayaç gösterilmez.",
        "The \"Currently Active\" player count on the home screen is read from this server. It is hidden if empty.",
    ),
    "set_bad_port": ("Port 0 ile 65535 arasında bir sayı olmalı.", "The port must be a number between 0 and 65535."),
    "set_ms": ("Microsoft girişi (Azure uygulama kimliği)", "Microsoft sign-in (Azure application ID)"),
    "set_ms_hint": (
        "Boş bırakırsanız bu sürümle gelen kimlik kullanılır. Kendi kimliğinizi nasıl alacağınız README'de anlatılıyor.",
        "If empty, the ID built into this release is used. The README explains how to get your own.",
    ),
    "set_files": ("Klasörler ve kayıtlar", "Folders and logs"),
    "set_open_data": ("Veri klasörünü aç", "Open data folder"),
    "set_open_logs": ("Kayıt klasörünü aç", "Open logs folder"),
    "set_console": ("Konsolu aç", "Open console"),
    "set_about": ("Hakkında", "About"),
    # --- console page ---
    "con_title": ("Konsol", "Console"),
    "con_copy": ("Kopyala", "Copy"),
    "con_clear": ("Temizle", "Clear"),
    "con_logs": ("Kayıt klasörü", "Logs folder"),
    "con_stop": ("Oyunu durdur", "Stop game"),
}
