import json
import random
import re
import sqlite3
import tempfile
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

from config import (
    GUILD_ID,
    PROGRAMCI_KANAL_ID,
    SATIS_KANAL_ID,
    TOKEN,
    WHISPER_MODEL,
)

# ============================================================
# AYARLAR
# ============================================================
DB_PATH = "bot.db"

# ============================================================
# VERİTABANI (SQLite)
# ============================================================
@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS support_queries (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                username    TEXT NOT NULL,
                question    TEXT NOT NULL,
                faq_id      TEXT,
                department  TEXT NOT NULL,                  -- 'programci' veya 'satis'
                status      TEXT NOT NULL DEFAULT 'acik',   -- 'acik' veya 'kapali'
                closed_by   TEXT,
                closed_at   TEXT,
                created_at  TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS career_sessions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                interests   TEXT,
                work_style  TEXT,
                results     TEXT,
                created_at  TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS career_catalog (
                id            TEXT PRIMARY KEY,
                ad            TEXT NOT NULL,
                aciklama      TEXT NOT NULL,
                etiketler     TEXT NOT NULL,
                calisma_tarzi TEXT NOT NULL,
                egitim        TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS courses (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                name    TEXT NOT NULL,
                teacher TEXT NOT NULL,
                day     TEXT NOT NULL,
                time    TEXT NOT NULL,
                room    TEXT NOT NULL
            );
            """
        )


def seed_data_if_empty():
    with db() as conn:
        c_count = conn.execute("SELECT COUNT(*) AS cnt FROM career_catalog").fetchone()["cnt"]
        if c_count == 0:
            for c in DEFAULT_CAREERS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO career_catalog
                        (id, ad, aciklama, etiketler, calisma_tarzi, egitim)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c["id"],
                        c["ad"],
                        c["aciklama"],
                        json.dumps(c["etiketler"], ensure_ascii=False),
                        json.dumps(c["calisma_tarzi"], ensure_ascii=False),
                        c["egitim"],
                    ),
                )

        d_count = conn.execute("SELECT COUNT(*) AS cnt FROM courses").fetchone()["cnt"]
        if d_count == 0:
            for d in COURSES:
                conn.execute(
                    "INSERT INTO courses (name, teacher, day, time, room) VALUES (?, ?, ?, ?, ?)",
                    (d["name"], d["teacher"], d["day"], d["time"], d["room"]),
                )


def load_courses() -> list[dict]:
    with db() as conn:
        rows = conn.execute("SELECT id, name, teacher, day, time, room FROM courses").fetchall()
    return [dict(r) for r in rows]


def load_careers() -> list[dict]:
    with db() as conn:
        rows = conn.execute("SELECT * FROM career_catalog ORDER BY ad ASC").fetchall()
    if not rows:
        return DEFAULT_CAREERS
    return [
        {
            "id": r["id"],
            "ad": r["ad"],
            "aciklama": r["aciklama"],
            "etiketler": json.loads(r["etiketler"]),
            "calisma_tarzi": json.loads(r["calisma_tarzi"]),
            "egitim": r["egitim"],
        }
        for r in rows
    ]

# ============================================================
# YARDIMCI FONKSİYONLAR (Türkçe metin işleme)
# ============================================================
_TR_MAP = {
    "\u0307": "", "ı": "i", "ş": "s", "ğ": "g", "ü": "u",
    "ö": "o", "ç": "c", "â": "a", "î": "i", "û": "u",
}


def normalize(text: str) -> str:
    text = text.lower()
    for src, dst in _TR_MAP.items():
        text = text.replace(src, dst)
    return text


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normalize(text))


def word_matches(keyword: str, tokens: list[str]) -> bool:
    k = normalize(keyword)
    return any(t.startswith(k) for t in tokens)


def is_voice_attachment(attachment: discord.Attachment) -> bool:
    content_type = (attachment.content_type or "").lower()
    name = attachment.filename.lower()
    return (
        content_type.startswith("audio/")
        or name.endswith((".ogg", ".mp3", ".wav", ".m4a", ".mp4", ".webm"))
    )


async def transcribe_voice_attachment(attachment: discord.Attachment) -> str:
    suffix = Path(attachment.filename).suffix.lower() or ".ogg"
    with tempfile.TemporaryDirectory() as temp_dir:
        voice_path = Path(temp_dir) / f"voice{suffix}"
        await attachment.save(voice_path)

        try:
            import whisper
        except ImportError as exc:
            raise RuntimeError("openai-whisper paketi yüklü değil.") from exc

        model = whisper.load_model(WHISPER_MODEL)
        result = model.transcribe(str(voice_path), language="tr", fp16=False)
        return str(result.get("text", "")).strip()

# ============================================================
# VERİLER (düzenlenebilir)
# ============================================================
DAY_ORDER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

COURSES = [
    {"name": "Matematik", "teacher": "Ayşe Yılmaz", "day": "Pazartesi", "time": "09:00-10:00", "room": "Zoom - Sınıf 1"},
    {"name": "İngilizce", "teacher": "John Miller", "day": "Pazartesi", "time": "11:00-12:00", "room": "Zoom - Sınıf 2"},
    {"name": "Fizik", "teacher": "Mehmet Kaya", "day": "Salı", "time": "10:00-11:00", "room": "Zoom - Sınıf 1"},
    {"name": "Türkçe", "teacher": "Elif Demir", "day": "Çarşamba", "time": "09:00-10:00", "room": "Zoom - Sınıf 3"},
    {"name": "Kodlama", "teacher": "Can Özer", "day": "Perşembe", "time": "13:00-14:30", "room": "Lab - Online"},
    {"name": "Tarih", "teacher": "Zeynep Arslan", "day": "Cuma", "time": "10:00-11:00", "room": "Zoom - Sınıf 2"},
]

FAQS = [
    {
        "id": "alisveris",
        "question": "Nasıl alışveriş yapabilirim?",
        "keywords": ["alisveris", "sepet", "satin"],
        "answer": "İlgilendiğiniz ürünü seçip \"Alışveriş Sepetine Ekle\" butonuna tıklayın. Ardından sepete gidip satın alma adımlarını takip edin.",
    },
    {
        "id": "siparis_durumu",
        "question": "Siparişimin durumunu nasıl öğrenebilirim?",
        "keywords": ["siparis", "durum", "kargo", "takip"],
        "answer": "Hesabınızdaki 'Siparişlerim' bölümünden kargo takip numarasını görüntüleyebilirsiniz.",
    },
    {
        "id": "odeme_sorunu",
        "question": "Ödeme sırasında hata alıyorum",
        "keywords": ["odeme", "kart", "basarisiz", "hata"],
        "answer": "Kart limitini, 3D Secure onayını ve son kullanma tarihini kontrol edin; sorun sürerse Programcılar ekibine iletin.",
    },
    {
        "id": "giris_sorunu",
        "question": "Hesabıma giriş yapamıyorum",
        "keywords": ["giris", "sifre", "hesap"],
        "answer": "Şifremi Unuttum adımıyla sıfırlama bağlantısı isteyin; e-posta ulaşmazsa spam klasörünü kontrol edin.",
    },
]

DEFAULT_CAREERS = [
    {
        "id": "yazilim_gelistirici",
        "ad": "Yazılım Geliştirici",
        "aciklama": "Uygulama ve web siteleri geliştirerek fikirleri çalışan ürünlere dönüştürürsün.",
        "etiketler": ["teknoloji", "bilim"],
        "calisma_tarzi": ["bireysel", "planli"],
        "egitim": "Bilgisayar mühendisliği veya kodlama programları, ardından küçük projelerle portföy",
    },
    {
        "id": "oyun_gelistirici",
        "ad": "Oyun Geliştirici",
        "aciklama": "Oyun mekaniklerini, hikayeleri ve görselleri bir araya getirip oyuncuların keyif alacağı dünyalar kurarsın.",
        "etiketler": ["teknoloji", "sanat", "spor"],
        "calisma_tarzi": ["takim", "yaratici"],
        "egitim": "Bilgisayar bilimleri veya oyun tasarımı, motorlarla küçük prototipler",
    },
    {
        "id": "grafik_tasarimci",
        "ad": "Grafik / UI Tasarımcı",
        "aciklama": "Markalar ve uygulamalar için hem güzel hem kullanışlı görsel dünyalar tasarlarsın.",
        "etiketler": ["sanat", "teknoloji"],
        "calisma_tarzi": ["yaratici", "bireysel"],
        "egitim": "Grafik tasarım eğitimi, arayüz ve marka araçlarında portföy",
    },
    {
        "id": "veri_bilimci",
        "ad": "Veri Bilimci",
        "aciklama": "Büyük veri kümelerinden anlamlı içgörüler çıkarıp kararları veriyle desteklersin.",
        "etiketler": ["teknoloji", "bilim", "is"],
        "calisma_tarzi": ["planli", "bireysel"],
        "egitim": "İstatistik, matematik veya bilgisayar mühendisliği; veri analizi projeleri",
    },
    {
        "id": "psikolog",
        "ad": "Psikolog",
        "aciklama": "İnsanların duygularını ve davranışlarını anlamalarına destek olup zihinsel sağlıklarını güçlendirirsin.",
        "etiketler": ["insan", "saglik"],
        "calisma_tarzi": ["bireysel", "planli"],
        "egitim": "Psikoloji lisans programı ve ardından uzmanlık eğitimleri",
    },
    {
        "id": "ogretmen",
        "ad": "Öğretmen / Eğitim Koçu",
        "aciklama": "Öğrencilere bilgi aktarmanın yanında onların potansiyelini keşfetmelerine yardımcı olursun.",
        "etiketler": ["egitim", "insan"],
        "calisma_tarzi": ["takim", "planli"],
        "egitim": "İlgili alanda lisans ve pedagojik formasyon",
    },
]

TAGS = {
    "teknoloji": ["bilgisayar", "kod", "yazilim", "program", "teknoloji", "robot", "uygulama", "web"],
    "sanat": ["resim", "cizim", "tasarim", "sanat", "muzik", "film", "fotograf", "oyun"],
    "iletisim": ["yazi", "yazmak", "video", "gazete", "medya", "konusmak", "anlatmak", "podcast"],
    "insan": ["insan", "yardim", "takim", "ogrenci", "dinlemek", "cocuk"],
    "saglik": ["saglik", "hasta", "psikoloji", "doktor", "tibbi", "beslenme", "zihin"],
    "bilim": ["bilim", "arastirma", "deney", "laboratuvar", "matematik", "analiz", "veri"],
    "is": ["is", "girisim", "para", "satis", "pazarlama", "yonetim", "sirket"],
    "egitim": ["egitim", "ogretmek", "ogretmen", "okul", "ders", "ogrenmek"],
    "doga": ["doga", "cevre", "hayvan", "bitki", "iklim", "ekoloji"],
    "spor": ["spor", "antrenman", "kosu", "futbol", "fitness", "yuzme"],
}

MOTIVATION = [
    "Bugün de öğrenmek için harika bir gün! ✨",
    "Küçük adımlar büyük başarılara götürür 🚀",
    "Bir ders daha, bir adım daha! 📚",
    "Kendine inan, sen bunu yapabilirsin 💪",
]

INTEREST_OPTIONS = [
    discord.SelectOption(label="Teknoloji", value="teknoloji", emoji="💻"),
    discord.SelectOption(label="Sanat & Tasarım", value="sanat", emoji="🎨"),
    discord.SelectOption(label="Yazarlık & Medya", value="iletisim", emoji="✍️"),
    discord.SelectOption(label="İnsanlarla Çalışmak", value="insan", emoji="🤝"),
    discord.SelectOption(label="Sağlık", value="saglik", emoji="🩺"),
    discord.SelectOption(label="Bilim & Araştırma", value="bilim", emoji="🔬"),
    discord.SelectOption(label="İş & Girişimcilik", value="is", emoji="📈"),
    discord.SelectOption(label="Eğitim", value="egitim", emoji="🎓"),
    discord.SelectOption(label="Doğa & Çevre", value="doga", emoji="🌱"),
    discord.SelectOption(label="Spor", value="spor", emoji="⚽"),
]

STYLE_OPTIONS = [
    discord.SelectOption(label="Yalnız çalışmayı severim", value="bireysel", emoji="🧘"),
    discord.SelectOption(label="Takımla çalışmayı severim", value="takim", emoji="👥"),
    discord.SelectOption(label="Yaratıcı serbestlik isterim", value="yaratici", emoji="✨"),
    discord.SelectOption(label="Planlı, düzenli işleri tercih ederim", value="planli", emoji="🗂️"),
]

MEDALS = ["🥇", "🥈", "🥉"]

# ============================================================
# 📅 DERS PROGRAMI
# ============================================================
def build_schedule_embed() -> discord.Embed:
    courses = load_courses()
    embed = discord.Embed(
        title="📚 Haftalık Ders Programı",
        description="Tüm derslerin listesi aşağıda. Kaçırma! 👀",
        color=0x5865F2,
    )
    for day in DAY_ORDER:
        day_courses = sorted((c for c in courses if c["day"] == day), key=lambda c: c["time"])
        if not day_courses:
            continue
        lines = [
            f"⏰ **{c['time']}** • {c['name']} ({c['teacher']}) `#{c['id']}`\n🏫 {c['room']}"
            for c in day_courses
        ]
        embed.add_field(name=f"📅 {day}", value="\n\n".join(lines), inline=False)
    embed.set_footer(text=random.choice(MOTIVATION))
    return embed


class SchedulePanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Ders Programımı Göster",
        emoji="📅",
        style=discord.ButtonStyle.primary,
        custom_id="schedule:show",
    )
    async def show_schedule(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(embed=build_schedule_embed(), ephemeral=True)

# ============================================================
# 🛟 TEKNİK DESTEK
# ============================================================
def match_faq(question: str) -> dict | None:
    tokens = tokenize(question)
    best, best_score = None, 0
    for faq in FAQS:
        score = sum(1 for kw in faq["keywords"] if word_matches(kw, tokens))
        if score > best_score:
            best, best_score = faq, score
    return best


async def forward_to_team(interaction: discord.Interaction, question: str, faq_id: str | None, dept: str):
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO support_queries (user_id, username, question, faq_id, department) VALUES (?, ?, ?, ?, ?)",
            (interaction.user.id, str(interaction.user), question, faq_id, dept),
        )
        ticket_id = cur.lastrowid

    channel_id = PROGRAMCI_KANAL_ID if dept == "programci" else SATIS_KANAL_ID
    delivery_note = ""

    if not channel_id:
        delivery_note = "\n⚠️ Kanal ID ayarlanmamış (`PROGRAMCI_KANAL_ID` / `SATIS_KANAL_ID`)."
    else:
        embed = discord.Embed(
            title=f"🎫 Yeni Talep #{ticket_id}",
            description=question,
            color=0xED4245 if dept == "programci" else 0xFEE75C,
        )
        embed.add_field(name="Müşteri", value=interaction.user.mention)
        embed.add_field(name="Ekip", value="👨‍💻 Programcılar" if dept == "programci" else "🛍️ Satış")
        try:
            channel = interaction.client.get_channel(channel_id) or await interaction.client.fetch_channel(channel_id)
            await channel.send(embed=embed)
        except Exception as exc:
            print(f"[DESTEK İLETİM HATASI] dept={dept} channel_id={channel_id} err={exc!r}")
            delivery_note = f"\n⚠️ Kanala iletilemedi (`{type(exc).__name__}`). Botun kanal iznini kontrol et."

    team = "Programcılarımız" if dept == "programci" else "Satış ekibimiz"
    await interaction.response.edit_message(
        content=f"✅ Talebiniz **#{ticket_id}** numarasıyla kaydedildi. {team} en kısa sürede dönüş yapacak! 🙌{delivery_note}",
        embed=None,
        view=None,
    )


class DepartmentView(discord.ui.View):
    def __init__(self, question: str, faq_id: str | None):
        super().__init__(timeout=300)
        self.question = question
        self.faq_id = faq_id

    @discord.ui.button(label="Programcılara İlet", emoji="👨‍💻", style=discord.ButtonStyle.danger)
    async def to_dev(self, interaction: discord.Interaction, button: discord.ui.Button):
        await forward_to_team(interaction, self.question, self.faq_id, "programci")

    @discord.ui.button(label="Satış Ekibine İlet", emoji="🛍️", style=discord.ButtonStyle.success)
    async def to_sales(self, interaction: discord.Interaction, button: discord.ui.Button):
        await forward_to_team(interaction, self.question, self.faq_id, "satis")


async def answer_question(interaction: discord.Interaction, question: str):
    faq = match_faq(question)
    if faq is not None:
        embed = discord.Embed(title=f"💡 {faq['question']}", description=faq["answer"], color=0x57F287)
        embed.set_footer(text="Cevap işine yaramadıysa aşağıdaki butonlardan bir uzmana ulaşabilirsin.")
        faq_id = faq["id"]
    else:
        embed = discord.Embed(
            title="🤔 Bu soruyu hemen yanıtlayamadım",
            description="Ama merak etme! Sorunu hangi uzmanımıza iletmemi istersin?",
            color=0xFEE75C,
        )
        faq_id = None
    await interaction.response.send_message(embed=embed, view=DepartmentView(question, faq_id), ephemeral=True)


class QuestionModal(discord.ui.Modal, title="Sorunu yaz, cevabı bulalım! 🔍"):
    soru = discord.ui.TextInput(
        label="Sorun nedir?",
        style=discord.TextStyle.paragraph,
        max_length=500,
        placeholder="Örn: Ödeme sayfasında kart hatası alıyorum.",
    )

    async def on_submit(self, interaction: discord.Interaction):
        await answer_question(interaction, self.soru.value)


class SupportPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Soru Sor", emoji="💬", style=discord.ButtonStyle.primary, custom_id="support:ask")
    async def ask(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(QuestionModal())

# ============================================================
# 🧭 KARİYER DANIŞMANI
# ============================================================
def recommend(interests: list[str], style: str | None = None, top: int = 3):
    careers = load_careers()
    scored = []
    for career in careers:
        common = set(interests) & set(career["etiketler"])
        score = len(common) * 2 + (2 if style and style in career["calisma_tarzi"] else 0)
        if score > 0:
            scored.append((score, common, career))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[:top]


def text_to_tags(text: str) -> list[str]:
    tokens = tokenize(text)
    return [tag for tag, words in TAGS.items() if any(word_matches(w, tokens) for w in words)]


def build_result_embed(results, title="🔮 Sana Uygun Kariyer Yolları", source_note: str = "") -> discord.Embed:
    if not results:
        return discord.Embed(
            title="🤷 Henüz bir eşleşme bulamadım",
            description="Biraz daha ilgi alanı seçip tekrar dener misin?",
            color=0xFEE75C,
        )
    embed = discord.Embed(title=title, description=source_note or "Sonuçlar seçimlerine göre hazırlandı ✨", color=0xEB459E)
    for idx, (score, common, career) in enumerate(results):
        ilgi = ", ".join(sorted(common)) if common else "çalışma tarzın"
        embed.add_field(
            name=f"{MEDALS[idx]} {career['ad']}",
            value=(
                f"{career['aciklama']}\n"
                f"💡 **Neden?** İlgi alanlarınla uyumlu: {ilgi}\n"
                f"🎓 **Yol haritası:** {career['egitim']}"
            ),
            inline=False,
        )
    embed.set_footer(text="Bu öneriler bir başlangıç noktasıdır. Kendi hayalini keşfetmeye devam et! 🌟")
    return embed


class CareerQuiz(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=600)
        self.interests: list[str] = []
        self.style: str | None = None

    @discord.ui.select(
        placeholder="1️⃣ İlgi alanlarını seç (en fazla 4)",
        min_values=1,
        max_values=4,
        options=INTEREST_OPTIONS,
    )
    async def pick_interest(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.interests = list(select.values)
        await interaction.response.defer()

    @discord.ui.select(placeholder="2️⃣ Çalışma tarzın nasıl?", options=STYLE_OPTIONS)
    async def pick_style(self, interaction: discord.Interaction, select: discord.ui.Select):
        self.style = select.values[0]
        await interaction.response.defer()

    @discord.ui.button(label="Önerilerimi Göster", emoji="🔮", style=discord.ButtonStyle.success)
    async def show(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.interests or not self.style:
            await interaction.response.send_message("Önce bir ilgi alanı ve çalışma tarzı seçmelisin 🙂", ephemeral=True)
            return
        results = recommend(self.interests, self.style)
        with db() as conn:
            conn.execute(
                "INSERT INTO career_sessions (user_id, interests, work_style, results) VALUES (?, ?, ?, ?)",
                (
                    interaction.user.id,
                    ",".join(self.interests),
                    self.style,
                    json.dumps([c["id"] for _, _, c in results], ensure_ascii=False),
                ),
            )
        await interaction.response.send_message(embed=build_result_embed(results), ephemeral=True)


class CareerPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(
        label="Kariyer Önerisi Al",
        emoji="🧭",
        style=discord.ButtonStyle.primary,
        custom_id="career:start",
    )
    async def start(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            title="🧭 Kariyer Keşif Sihirbazı",
            description="İki kısa soruyu yanıtla, sana özel kariyer yolları önereyim!",
            color=0xEB459E,
        )
        await interaction.response.send_message(embed=embed, view=CareerQuiz(), ephemeral=True)

# ============================================================
# YAZILI KOMUT YÖNLENDİRİCİSİ
# ============================================================
INTENT_KEYWORDS = {
    "schedule": ["ders programi", "program", "dersler", "ders"],
    "career": ["kariyer", "meslek", "is onerisi", "ne olmali"],
    "support": ["sorun", "hata", "destek", "siparis", "odeme", "iade", "kargo", "giris", "urun"],
}

HELP_TEXT = (
    "Şunları yazabilirsin:\n"
    "📅 **ders programı** → haftalık dersler\n"
    "🛟 **sorun / destek** → sorunu anlatırsın, cevabı bulurum\n"
    "🧭 **kariyer** → sana uygun meslekleri öneririm\n"
    "Ayrıca `/` ile başlayan komutları da kullanabilirsin."
)


def detect_intent(text: str) -> str | None:
    normalized = normalize(text)
    for intent, keywords in INTENT_KEYWORDS.items():
        if any(k in normalized for k in keywords):
            return intent
    return None


async def respond_with_intent(message: discord.Message, text: str):
    intent = detect_intent(text)

    if intent == "schedule":
        await message.reply(embed=build_schedule_embed())

    elif intent == "career":
        tags = text_to_tags(text)
        results = recommend(tags)
        note = (
            f"Yazdıklarından şu ilgi alanlarını çıkardım: **{', '.join(tags)}**"
            if tags else "Net bir ilgi alanı bulamadım, biraz daha anlatır mısın?"
        )
        await message.reply(embed=build_result_embed(results, source_note=note))

    elif intent == "support":
        faq = match_faq(text)
        if faq is not None:
            embed = discord.Embed(title=f"💡 {faq['question']}", description=faq["answer"], color=0x57F287)
            embed.set_footer(text="Cevap yetmediyse `/sor` ile bir uzmana ulaşabilirsin.")
            await message.reply(embed=embed)
        else:
            await message.reply("🤔 Bu konuyu hemen yanıtlayamadım. Uzmanlarımıza iletmek için `/sor` komutunu kullanabilirsin.")

    else:
        await message.reply(HELP_TEXT)

# ============================================================
# BOT SINIFI
# ============================================================
class SchoolBot(commands.Bot):
    async def setup_hook(self):
        init_db()
        seed_data_if_empty()
        self.add_view(SchedulePanel())
        self.add_view(SupportPanel())
        self.add_view(CareerPanel())

        if GUILD_ID:
            guild = discord.Object(id=GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            try:
                await self.tree.sync(guild=guild)
            except discord.Forbidden:
                print(f"⚠️ GUILD_ID={GUILD_ID} için sunucu sync yetkisi yok (403 Missing Access); global sync deneniyor.")
                try:
                    await self.tree.sync()
                except Exception as exc:
                    print(f"⚠️ Global sync de başarısız: {exc!r}")
        else:
            try:
                await self.tree.sync()
            except Exception as exc:
                print(f"⚠️ Global sync başarısız: {exc!r}")

    async def on_ready(self):
        print(f"✅ {self.user} olarak giriş yapıldı. Hazırım! 🚀")

    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        voice_attachment = next(
            (attachment for attachment in message.attachments if is_voice_attachment(attachment)),
            None,
        )
        if voice_attachment is not None:
            await message.reply("🎙️ Sesli mesajı çözümlüyorum...")
            try:
                text = await transcribe_voice_attachment(voice_attachment)
            except Exception as exc:
                await message.reply(
                    "Sesli mesaj çözümlenemedi. "
                    f"Yazarak veya `/` komutlarıyla devam edebilirsin. ({type(exc).__name__})"
                )
                return

            if not text:
                await message.reply("Sesli mesajdan anlaşılır metin çıkaramadım. Tekrar veya metin olarak yazar mısın?")
                return

            await message.reply(f"**Çözümlenen mesaj:** {text}")
            await respond_with_intent(message, text)
            return

        is_dm = message.guild is None
        mentioned = self.user in message.mentions
        if is_dm or mentioned:
            text = re.sub(r"<@!?\d+>", "", message.content).strip()
            if text:
                await respond_with_intent(message, text)
            else:
                await message.reply(HELP_TEXT)
            return

        await self.process_commands(message)


intents = discord.Intents.default()
intents.message_content = True
bot = SchoolBot(command_prefix="!", intents=intents)

# ============================================================
# SLASH KOMUTLARI
# ============================================================
@bot.tree.command(name="ders-programi", description="Tüm derslerin programını gösterir")
async def ders_programi(interaction: discord.Interaction):
    await interaction.response.send_message(embed=build_schedule_embed(), ephemeral=True)


@bot.tree.command(name="ders-ekle", description="(Admin) Ders programına yeni ders ekler")
@app_commands.describe(
    ad="Ders adı",
    ogretmen="Öğretmen adı",
    gun="Pazartesi, Salı, Çarşamba, Perşembe, Cuma, Cumartesi, Pazar",
    saat="Örn: 15:00-16:00",
    oda="Örn: Zoom - Sınıf 4",
)
@app_commands.default_permissions(manage_guild=True)
async def ders_ekle(interaction: discord.Interaction, ad: str, ogretmen: str, gun: str, saat: str, oda: str):
    if gun not in DAY_ORDER:
        await interaction.response.send_message(
            f"❌ Geçersiz gün. Şunlardan biri olmalı: {', '.join(DAY_ORDER)}",
            ephemeral=True,
        )
        return
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO courses (name, teacher, day, time, room) VALUES (?, ?, ?, ?, ?)",
            (ad, ogretmen, gun, saat, oda),
        )
        course_id = cur.lastrowid
    await interaction.response.send_message(f"✅ Ders eklendi (**#{course_id}**): {gun} {saat} • {ad}", ephemeral=True)


@bot.tree.command(name="ders-sil", description="(Admin) ID ile ders siler")
@app_commands.describe(ders_id="Ders programındaki #numara")
@app_commands.default_permissions(manage_guild=True)
async def ders_sil(interaction: discord.Interaction, ders_id: int):
    with db() as conn:
        cur = conn.execute("DELETE FROM courses WHERE id = ?", (ders_id,))
    msg = f"✅ Ders #{ders_id} silindi." if cur.rowcount else f"❌ #{ders_id} numaralı ders bulunamadı."
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="ders-paneli", description="(Admin) Ders programı butonunu bu kanala gönderir")
@app_commands.default_permissions(manage_guild=True)
async def ders_paneli(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🎓 Ders Programı Merkezi",
        description="Aşağıdaki butona tıkla, tüm ders programını anında gör!\nSadece sen göreceksin 🤫",
        color=0x5865F2,
    )
    await interaction.channel.send(embed=embed, view=SchedulePanel())
    await interaction.response.send_message("✅ Panel kanala gönderildi.", ephemeral=True)


@bot.tree.command(name="sor", description="Bir sorunu yaz, cevabını bulalım")
@app_commands.describe(soru="Sorunu kısaca yaz")
async def sor(interaction: discord.Interaction, soru: str):
    await answer_question(interaction, soru)


@bot.tree.command(name="destek-paneli", description="(Admin) Destek butonunu bu kanala gönderir")
@app_commands.default_permissions(manage_guild=True)
async def destek_paneli(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🛟 Teknik Destek & Ürün Danışmanlığı",
        description="Siparişin, ödemen ya da bir ürünle ilgili sorun mu var?\nButona tıkla, sorunu yaz; hemen yardımcı olalım! ⚡",
        color=0x57F287,
    )
    await interaction.channel.send(embed=embed, view=SupportPanel())
    await interaction.response.send_message("✅ Destek paneli gönderildi.", ephemeral=True)


@bot.tree.command(name="talepler", description="(Admin) Açık destek taleplerini listeler")
@app_commands.default_permissions(manage_guild=True)
async def talepler(interaction: discord.Interaction):
    with db() as conn:
        rows = conn.execute(
            "SELECT id, username, question, department FROM support_queries "
            "WHERE status = 'acik' ORDER BY id DESC LIMIT 10"
        ).fetchall()
    if not rows:
        await interaction.response.send_message("🎉 Açık talep yok!", ephemeral=True)
        return
    lines = [
        f"**#{r['id']}** • {r['username']} • {'👨‍💻' if r['department'] == 'programci' else '🛍️'} {r['question'][:80]}"
        for r in rows
    ]
    await interaction.response.send_message("\n".join(lines), ephemeral=True)


@bot.tree.command(name="talep-kapat", description="(Admin) Bir talebi kapatır")
@app_commands.describe(talep_id="Kapatılacak talep numarası")
@app_commands.default_permissions(manage_guild=True)
async def talep_kapat(interaction: discord.Interaction, talep_id: int):
    now_iso = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        cur = conn.execute(
            "UPDATE support_queries SET status = 'kapali', closed_by = ?, closed_at = ? WHERE id = ?",
            (str(interaction.user), now_iso, talep_id),
        )
    msg = f"✅ Talep #{talep_id} kapatıldı." if cur.rowcount else f"❌ #{talep_id} numaralı talep bulunamadı."
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="kariyer-sor", description="Kendini birkaç kelimeyle anlat, sana uygun meslekleri bulalım")
@app_commands.describe(metin="Örn: Bilgisayarla uğraşmayı ve insanlara yardım etmeyi seviyorum")
async def kariyer_sor(interaction: discord.Interaction, metin: str):
    tags = text_to_tags(metin)
    results = recommend(tags)
    note = (
        f"Yazdıklarından şu ilgi alanlarını çıkardım: **{', '.join(tags)}**"
        if tags else "Yazdıklarında net bir ilgi alanı bulamadım, biraz daha anlatır mısın?"
    )
    await interaction.response.send_message(embed=build_result_embed(results, source_note=note), ephemeral=True)


@bot.tree.command(name="kariyer-paneli", description="(Admin) Kariyer butonunu bu kanala gönderir")
@app_commands.default_permissions(manage_guild=True)
async def kariyer_paneli(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🚀 Kariyer Danışmanın Hazır!",
        description=(
            "Ne yapmak istediğini bilmiyor musun? Sorun değil!\n"
            "Butona tıkla, birkaç soruyla sana uygun kariyer yollarını keşfedelim. 🌈"
        ),
        color=0xEB459E,
    )
    await interaction.channel.send(embed=embed, view=CareerPanel())
    await interaction.response.send_message("✅ Kariyer paneli gönderildi.", ephemeral=True)


if __name__ == "__main__":
    if not TOKEN.strip():
        raise SystemExit(
            "DISCORD_BOT_TOKEN tanımlı değil. PowerShell'de tokenı ayarlayıp botu yeniden başlatın."
        )
    bot.run(TOKEN)
