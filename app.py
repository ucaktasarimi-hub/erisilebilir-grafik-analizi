import os, io, re, base64, asyncio
import streamlit as st
from PIL import Image
from gtts import gTTS
import edge_tts
from groq import Groq

st.set_page_config(page_title="Erişilebilir Grafik Analiz Asistanı", layout="centered")

SES_SECENEKLERI = {
    "Emel (Doğal Kadın Sesi)": "tr-TR-EmelNeural",
    "Ahmet (Doğal Erkek Sesi)": "tr-TR-AhmetNeural",
}

def get_groq_api_key() -> str:
    try:
        if "GROQ_API_KEY" in st.secrets:
            return str(st.secrets["GROQ_API_KEY"]).strip().strip('"').strip("'")
    except Exception:
        pass
    env_key = os.environ.get("GROQ_API_KEY", "").strip().strip('"').strip("'")
    if env_key:
        return env_key
    try:
        import gizli_anahtar
        key = getattr(gizli_anahtar, "GROQ_API_KEY", "") or getattr(gizli_anahtar, "API_KEY", "")
        temiz = str(key).strip().strip('"').strip("'")
        if temiz.startswith("gsk_"):
            return temiz
    except ImportError:
        pass
    return ""

def gorseli_base64_yap(dosya) -> str:
    img = Image.open(dosya).convert("RGB")
    img.thumbnail((1280, 1280))
    tampon = io.BytesIO()
    img.save(tampon, format="JPEG", quality=88)
    return base64.b64encode(tampon.getvalue()).decode("utf-8")

def metni_ses_icin_duzenle(metin: str) -> str:
    # Ekrandaki bilimsel yazıyı bozmadan YALNIZCA SES MOTORU için akıcı Türkçe düzenleme yapar
    d = metin.replace("*", "").replace("#", "").replace("`", "")

    # 1. Matematiksel koordinat çiftlerini virgül sesli okunacak şekilde dönüştür: (1, 2) -> "1 virgül 2"
    def koordinat_cevir(m):
        x_val = m.group(1).strip().replace("−", "-").replace("-", "eksi ")
        y_val = m.group(2).strip().replace("−", "-").replace("-", "eksi ")
        return f" {x_val} virgül {y_val} "

    d = re.sub(
        r"\(\s*([−-]?\d+(?:[.,]\d+)?)\s*[,;]\s*([−-]?\d+(?:[.,]\d+)?)\s*\)",
        koordinat_cevir,
        d,
    )

    # 2. Negatif sayılardaki eksi işaretini okunur yap: -3 veya −3 -> "eksi 3" (tarih aralıkları hariç)
    d = re.sub(r"(?<![0-9A-Za-zÇĞİÖŞÜçğıöşü])[−-](\d+)", r"eksi \1", d)

    # 3. Yinelenen birim ve parantez içi sembol tekrarlarını temizle ("yüzde (%)" -> "yüzde", "binde (‰)" -> "binde")
    d = re.sub(r"\byüzde\s*\(\s*[%‰]+\s*\)", "yüzde", d, flags=re.IGNORECASE)
    d = re.sub(r"\bbinde\s*\(\s*[%‰]+\s*\)", "binde", d, flags=re.IGNORECASE)
    d = re.sub(r"\(\s*‰\s*\)", ", yani binde,", d)
    d = re.sub(r"\(\s*%\s*\)", ", yani yüzde,", d)
    d = re.sub(r"\(\s*°\s*C\s*\)", ", yani santigrat derece,", d, flags=re.IGNORECASE)

    # 4. Tek kalan sembol ve birimleri akıcı Türkçe okunuşuna çevir
    d = d.replace("‰", " binde ")
    d = d.replace("%", " yüzde ")
    d = re.sub(r"°\s*C\b", " santigrat derece ", d, flags=re.IGNORECASE)
    d = d.replace("°", " derece ")
    d = re.sub(r"\bcal\b", " kalori ", d, flags=re.IGNORECASE)
    d = re.sub(r"\bpH\b", " pe haş ", d, flags=re.IGNORECASE)

    # 5. Fonksiyon ifadelerini parantez kuralından ÖNCE Türkçe harf adlarıyla çevir:
    # f(x) -> "fe iks", g(x) -> "ge iks", h(x) -> "haş iks" ("if ex" okunmasını önler)
    d = re.sub(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])[fF]\s*\(\s*[xX]\s*\)", "fe iks", d)
    d = re.sub(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])[gG]\s*\(\s*[xX]\s*\)", "ge iks", d)
    d = re.sub(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])[hH]\s*\(\s*[xX]\s*\)", "haş iks", d)

    # 6. Birim veya kavramdan sonra gelen parantez içi açıklamaları "yani" bağlacıyla akıcı hale getir
    def parantez_cevir(m):
        ic = m.group(1).strip()
        if not ic:
            return " "
        yil_araligi = re.match(r"^(\d{4})\s*[-–]\s*(\d{4})$", ic)
        if yil_araligi:
            return f", {yil_araligi.group(1)} ile {yil_araligi.group(2)} yılları arası, "
        if re.match(r"^\d{4}$", ic):
            return f", {ic} yılı, "
        return f", yani {ic}, "

    d = re.sub(r"\s*\(([^()]+)\)", parantez_cevir, d)

    # 7. Eksen ve değişken harflerini saf Türkçe fonetik okunuşa çevir ("ex" / "if" okunmasını önler)
    d = re.sub(r"\b[Xx]\s*[-–]?\s*(eksen\w*)", r"iks \1", d, flags=re.IGNORECASE)
    d = re.sub(r"\b[Yy]\s*[-–]?\s*(eksen\w*)", r"ye \1", d, flags=re.IGNORECASE)
    d = re.sub(r"\b[Xx]\s+ve\s+[Yy]\b", "iks ve ye", d)
    d = re.sub(r"\b[Yy]\s+ve\s+[Xx]\b", "ye ve iks", d)
    d = re.sub(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])[fF](?![A-Za-zÇĞİÖŞÜçğıöşü])", "fe", d)
    d = re.sub(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])[Xx](?![A-Za-zÇĞİÖŞÜçğıöşü])", "iks", d)
    d = re.sub(r"(?<![A-Za-zÇĞİÖŞÜçğıöşü])[Yy](?![A-Za-zÇĞİÖŞÜçğıöşü])", "ye", d)
    d = d.replace("=", " eşittir ")

    # 8. Numaralı maddelerin "1. Grafikte" -> "birinci grafikte" gibi yanlış sıfat tamlaması olarak okunmasını önle
    d = re.sub(r"(?m)^\s*(\d+)\.\s*([^:\n]+):\s*", r"\1. adım, \2. ", d)
    d = re.sub(r"(?m)^\s*(\d+)\.\s+(?!adım\b)", r"\1. madde, ", d)
    d = d.replace(":", ". ")
    d = d.replace(";", ". ")
    d = re.sub(r"[—–]", ", ", d)

    satirlar = []
    for satir in d.splitlines():
        s = satir.strip()
        if not s:
            continue
        if s[-1] not in ".!?":
            s += "."
        satirlar.append(s)
    d = " ".join(satirlar)

    d = re.sub(r"\s+([.,!?])", r"\1", d)
    d = re.sub(r"([.,!?])([^\s\d])", r"\1 \2", d)
    d = re.sub(r",\s*,+", ",", d)
    d = re.sub(r"\.\s*\.+", ".", d)
    d = re.sub(r",\s*\.", ".", d)
    d = re.sub(r"\s+", " ", d).strip()
    return d

async def _edge_tts_stream(metin: str, ses_kodu: str) -> bytes:
    iletisim = edge_tts.Communicate(metin, ses_kodu)
    tampon = io.BytesIO()
    async for parca in iletisim.stream():
        if parca["type"] == "audio":
            tampon.write(parca["data"])
    tampon.seek(0)
    return tampon.read()

def metni_mp3_yap(metin: str, ses_kodu: str = "tr-TR-EmelNeural") -> bytes:
    d = metni_ses_icin_duzenle(metin)
    try:
        dongu = asyncio.new_event_loop()
        try:
            veri = dongu.run_until_complete(_edge_tts_stream(d, ses_kodu))
        finally:
            dongu.close()
        if veri:
            return veri
    except Exception:
        pass

    # Ağ kesintisi olursa yedek olarak gTTS devreye girer
    yedek_d = re.sub(r"\bEğilim(\w*)", r"Yönelim\1", d)
    yedek_d = re.sub(r"\beğilim(\w*)", r"yönelim\1", yedek_d)
    yedek_d = re.sub(r"\biks\b", "ikss", yedek_d)
    tampon = io.BytesIO()
    gTTS(text=yedek_d, lang="tr", slow=False).write_to_fp(tampon)
    tampon.seek(0)
    return tampon.read()

def aktif_modelleri_getir(client: Groq, haric: tuple) -> list[str]:
    try:
        return [
            m.id for m in client.models.list().data
            if getattr(m, "active", True) and not any(h in m.id.lower() for h in haric)
        ]
    except Exception:
        return []

def groq_metin_yanit_al(client: Groq, istem: str, max_tokens: int = 1200) -> str:
    tercih = ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "openai/gpt-oss-20b", "openai/gpt-oss-120b", "allam-2-7b"]
    aktif = aktif_modelleri_getir(client, ("whisper", "guard", "tts", "orpheus"))
    adaylar = []
    for m in tercih + aktif:
        if m not in adaylar and (not aktif or m in aktif):
            adaylar.append(m)
    son_hata = None
    for model_adi in adaylar:
        try:
            yanit = client.chat.completions.create(
                model=model_adi,
                messages=[{"role": "user", "content": istem}],
                temperature=0.1,
                max_tokens=max_tokens,
            )
            return yanit.choices[0].message.content
        except Exception as e:
            son_hata = e
    raise RuntimeError(f"Metin modelinden yanıt alınamadı: {son_hata}")

def yarim_cumleleri_tamamla(client: Groq, metin: str, dort_adim_mi: bool = False) -> str:
    temiz = metin.strip()
    if not temiz or "KAPSAM_DISI" in temiz.upper():
        return temiz

    satirlar = [s.strip() for s in temiz.splitlines() if s.strip()]
    yarim_satir_var = any(s[-1] not in ".!?:)" for s in satirlar)
    eksik_adim_var = dort_adim_mi and not all(f"{i}." in temiz for i in (1, 2, 3, 4))

    if yarim_satir_var or eksik_adim_var:
        if dort_adim_mi:
            tamamlama_istemi = (
                "Aşağıdaki Türkçe grafik analiz metnini kontrol et. Metinde yarım kalmış, yüklemi eksik, "
                "eksik bırakılmış veya nokta ile bitmemiş HİÇBİR cümle kalmasın; 1'den 4'e kadar tüm basamaklar "
                "(1. Görselin Tanımı, 2. Eksenler ve Bileşenler, 3. Veri Eğilimi ve Kritik Noktalar, 4. Temel Sonuç) "
                "mevcut bilgilere sadık kalınarak tam, kurallı ve nokta ile biten Türkçe cümlelerle tamamlansın. "
                "Sadece düzeltilmiş tam metni döndür, başka açıklama yazma:\n\n" + temiz
            )
        else:
            tamamlama_istemi = (
                "Aşağıdaki kısa grafik özetini kontrol et. Numaralı liste veya madde başlığı kullanmadan, "
                "mevcut bilgilere sadık kalarak yarım kalmış cümleleri 3-4 tam, akıcı ve nokta ile biten "
                "tek paragraf Türkçe cümleler hâlinde tamamla. Sadece düzeltilmiş metni döndür:\n\n" + temiz
            )
        try:
            duzeltilmis = groq_metin_yanit_al(client, tamamlama_istemi, max_tokens=1500).strip()
            if duzeltilmis:
                return duzeltilmis
        except Exception:
            pass
    return temiz

def groq_gorsel_yanit_al(client: Groq, b64: str, istem: str, max_tokens: int = 1500, dort_adim_mi: bool = False) -> str:
    yedek = ["meta-llama/llama-4-scout-17b-16e-instruct", "meta-llama/llama-4-maverick-17b-128e-instruct"]
    etiketler = ("vision", "scout", "maverick", "-vl", "vl-", "pixtral", "llava", "multimodal", "llama-4", "gemma-3", "qwen", "kimi")
    aktif = aktif_modelleri_getir(client, ("whisper", "guard", "tts", "orpheus", "distil"))
    oncelikli = [m for m in aktif if any(e in m.lower() for e in etiketler)]
    adaylar = []
    kayitli = st.session_state.get("calisan_gorsel_modeli")
    for m in ([kayitli] if kayitli else []) + oncelikli + yedek:
        if m and m not in adaylar and (not aktif or m in aktif):
            adaylar.append(m)
    hatalar = []
    for model_adi in (adaylar or aktif or yedek):
        try:
            yanit = client.chat.completions.create(
                model=model_adi,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": istem},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ]}],
                temperature=0.1,
                max_tokens=max_tokens,
            )
            st.session_state["calisan_gorsel_modeli"] = model_adi
            icerik = yanit.choices[0].message.content
            return yarim_cumleleri_tamamla(client, icerik, dort_adim_mi=dort_adim_mi)
        except Exception as e:
            hatalar.append(f"{model_adi}: {e}")
    raise RuntimeError("Aktif modellerden yanıt alınamadı:\n" + "\n".join(hatalar))

EKSEN_VE_YAZIM_KURALLARI = (
    "YAZIM, EKSEN OKUMA VE TAM CÜMLE KURALLARI:\n"
    "- Yatay eksenin altındaki veya sağındaki yazıyı yatay eksen adı, dikey eksenin solundaki 90 derece dik yazılmış yazıyı dikey eksen adı olarak BİREBİR oku; grafikte olmayan bir eksen adı tahmin etme ve eksenleri karıştırma.\n"
    "- Yazılı metinde matematiksel harfleri standart biçimiyle 'x ekseni', 'y ekseni', 'f(x)' olarak yaz; kesinlikle 'iks', 'ye' veya 'fe' diye harf okunuşu yazma.\n"
    "- Birimleri yazarken 'yüzde (%)' veya 'binde (‰)' şeklinde parantez içi sembol tekrarı yapma; yalnızca 'yüzde', 'binde', 'santigrat derece' kelimelerini kullan.\n"
    "- Tüm cümleleri kurallı, yüklemi tam ve nokta ile biten eksiksiz Türkçe ile kur; hiçbir cümleyi yarım, eksik veya kesik bırakma.\n"
)

def soruya_cevap_uret(client: Groq, b64: str, soru: str, gecmis: list[dict]) -> str:
    baglam = ""
    if gecmis:
        satirlar = [f"Önceki Soru: {k['soru']}\nÖnceki Yanıt: {k['cevap']}" for k in gecmis[-3:]]
        baglam = "Önceki konuşma bağlamı (devam sorusuysa dikkate al):\n" + "\n".join(satirlar) + "\n\n"
    temel = (
        "Selamlama veya rol yapma cümleleri kullanma; "
        "ilk cümleden itibaren doğrudan sorunun cevabını kısa, açık ve akıcı Türkçe ile eksiksiz ver.\n"
        + EKSEN_VE_YAZIM_KURALLARI + "\n"
    )
    try:
        return groq_gorsel_yanit_al(client, b64, "Yüklenen ders grafiğine bakarak soruyu yanıtla. " + temel + baglam + f"Yeni Soru: {soru}", max_tokens=700, dort_adim_mi=False)
    except Exception:
        analiz = st.session_state.get("analiz_sonucu", "")
        if not analiz:
            raise
        ham = groq_metin_yanit_al(client, "Aşağıdaki grafik analizine göre soruyu yanıtla. " + temel + f"Analiz:\n{analiz}\n\n" + baglam + f"Yeni Soru: {soru}", max_tokens=700)
        return yarim_cumleleri_tamamla(client, ham, dort_adim_mi=False)

def sesi_metne_cevir(client: Groq, ses_dosyasi) -> str:
    return client.audio.transcriptions.create(
        file=("soru.wav", ses_dosyasi.getvalue()), model="whisper-large-v3-turbo", language="tr"
    ).text

api_key = get_groq_api_key()
if not api_key:
    st.error("GROQ_API_KEY bulunamadı. Lütfen Streamlit Secrets ayarlarına anahtarınızı ekleyin.")
    st.stop()

client = Groq(api_key=api_key)
st.title("Erişilebilir Grafik Analiz Asistanı")
st.write("Görme yetersizliği olan öğrenciler için sesli ve etkileşimli teknik grafik yorumlama asistanı")

secilen_ses_adi = st.radio("Seslendirme sesini seçin:", list(SES_SECENEKLERI.keys()), horizontal=True)
secilen_ses_kodu = SES_SECENEKLERI[secilen_ses_adi]

if st.button("Uygulama Kullanım Rehberini Sesli Dinle"):
    rehber = (
        "Erişilebilir Grafik Analiz Asistanına hoş geldiniz. "
        "Birinci adımda cihazınızdan bir ders grafiği seçebilir veya kamerayla fotoğraf çekebilirsiniz. "
        "İkinci adımda anlatım modunu seçip Grafiği Analiz Et düğmesine basın; açıklama otomatik okunmaya başlar. "
        "Üçüncü adımda mikrofona dokunup sorunuzu söyleyip durdurduğunuzda yanıt otomatik seslendirilir."
    )
    rehber_mp3 = metni_mp3_yap(rehber, secilen_ses_kodu)
    st.audio(rehber_mp3, format="audio/mp3", autoplay=True)
    st.download_button("Kullanım Rehberini MP3 İndir", rehber_mp3, "kullanim_rehberi.mp3", "audio/mp3")

st.divider()
st.header("1. Adım: İncelenecek Grafiği Ekleyin")
yontem = st.radio("Görsel ekleme yöntemini seçin:", ["Cihazdan Dosya Yükle", "Kamera ile Fotoğraf Çek"], horizontal=True)
if yontem == "Cihazdan Dosya Yükle":
    gorsel = st.file_uploader("Analiz edilecek ders grafiği veya şekil fotoğrafını seçin", type=["jpg", "jpeg", "png"])
else:
    gorsel = st.camera_input("Ders kitabındaki veya kağıttaki grafiğin fotoğrafını çekin")

if gorsel is not None:
    kimlik = f"{getattr(gorsel, 'name', 'gorsel')}_{getattr(gorsel, 'size', 0)}"
    if st.session_state.get("son_dosya") != kimlik:
        st.session_state["son_dosya"] = kimlik
        for k in ("analiz_sonucu", "analiz_mp3", "analiz_ses_kodu", "kapsam_disi", "uyari_mp3", "son_islenen_ses", "soru_gecmisi", "otomatik_cal"):
            st.session_state.pop(k, None)

    st.image(gorsel, caption="Seçilen Görsel", use_container_width=True)
    b64_gorsel = gorseli_base64_yap(gorsel)

    st.header("2. Adım: Anlatım Modunu Seçin ve Yorumlayın")
    mod = st.radio("Anlatım derinliğini belirleyin:", ["Detaylı Öğretim Modu (4 Adımlı Analiz)", "Hızlı Özet Modu (Kısa ve Net)"])
    kapsam = (
        "ÖNCE GÖRSELİN KAPSAMINI KONTROL ET:\n"
        "- Bu görsel bir ders materyali mi? (Matematik/fen/sosyal bilimler grafiği, veri tablosu, geometrik şekil, teknik şema, devre, harita veya şekilli sınav sorusu)\n"
        "- Eğer ders materyali DEĞİLSE (insan, özçekim, manzara, eşya, hayvan, yiyecek vb.) başka HİÇBİR ŞEY YAZMA ve yalnızca şu kelimeyi döndür: KAPSAM_DISI\n\n"
        "EĞER DERS MATERYALİ İSE:\n"
        "- 'Merhaba', 'Hoş geldin', 'Ben senin öğretmeninim' gibi selamlama veya rol yapma cümleleri KULLANMA.\n"
        "- İlk cümlede doğrudan bu görselin ne grafiği, tablosu veya şekli olduğunu söyle.\n"
        + EKSEN_VE_YAZIM_KURALLARI + "\n"
    )

    if st.button("Grafiği Analiz Et"):
        if mod.startswith("Detaylı"):
            istem = kapsam + (
                "Ardından akıcı ve anlaşılır Türkçe ile tam olarak şu 4 başlık altında (her bir basamakta 2-3 tam cümle kurarak ve HİÇBİR basamakta cümleyi yarım bırakmadan) detaylandır:\n"
                "1. Görselin Tanımı: Grafiğin, tablonun veya şeklin ne olduğunu ve konusunu tam cümlelerle belirt.\n"
                "2. Eksenler ve Bileşenler: Yatay x ekseni ile dikey y ekseninin grafik üzerinde yazan tam adlarını ve birimlerini (veya geometrik elemanları) tam cümlelerle birebir açıkla.\n"
                "3. Veri Eğilimi ve Kritik Noktalar: Artış, azalış, tepe, dip, açı, kenar ve kesişimleri sayısal değerleriyle ve tam cümlelerle aktar.\n"
                "4. Temel Sonuç: Bu görselden çıkarılması gereken ana bilgiyi tam ve bitmiş bir sonuç cümlesiyle özetle."
            )
            dort_adim = True
        else:
            istem = kapsam + (
                "KESİNLİKLE numaralı liste (1., 2., 3., 4.), madde işareti veya ayrı alt başlıklar KULLANMA. "
                "Görselin konusunu, yatay ve dikey eksenlerini, en önemli sayısal değerlerini ve ana sonucunu "
                "tek bir akıcı paragraf hâlinde toplam 3-4 tam Türkçe cümleyle kısa ve net biçimde özetle."
            )
            dort_adim = False

        with st.spinner("Görsel kontrol ediliyor ve analiz hazırlanıyor..."):
            try:
                yanit = groq_gorsel_yanit_al(client, b64_gorsel, istem, max_tokens=1500, dort_adim_mi=dort_adim)
                if "KAPSAM_DISI" in yanit.strip().upper():
                    st.session_state["kapsam_disi"] = True
                    st.session_state.pop("analiz_sonucu", None)
                    uyari = "Bu görsel bir ders grafiği, veri tablosu, harita veya geometrik şekil olarak algılanmadı. Lütfen bir eğitim materyali yükleyin."
                    st.session_state["uyari_mp3"] = metni_mp3_yap(uyari, secilen_ses_kodu)
                    st.session_state["otomatik_cal"] = "uyari"
                else:
                    st.session_state["kapsam_disi"] = False
                    st.session_state["analiz_sonucu"] = yanit
                    st.session_state["analiz_mp3"] = metni_mp3_yap(yanit, secilen_ses_kodu)
                    st.session_state["analiz_ses_kodu"] = secilen_ses_kodu
                    st.session_state["otomatik_cal"] = "analiz"
            except Exception as hata:
                st.error(f"Analiz sırasında bir sorun oluştu: {hata}")

    if st.session_state.get("kapsam_disi"):
        st.warning("Bu görsel bir ders grafiği, veri tablosu, harita veya geometrik şekil olarak algılanmadı. Lütfen bir eğitim materyali yükleyin.")
        oto = st.session_state.get("otomatik_cal") == "uyari"
        if oto:
            st.session_state.pop("otomatik_cal", None)
        st.audio(st.session_state["uyari_mp3"], format="audio/mp3", autoplay=oto)

    elif "analiz_sonucu" in st.session_state:
        if st.session_state.get("analiz_ses_kodu") != secilen_ses_kodu:
            st.session_state["analiz_mp3"] = metni_mp3_yap(st.session_state["analiz_sonucu"], secilen_ses_kodu)
            st.session_state["analiz_ses_kodu"] = secilen_ses_kodu

        st.subheader("Grafik Açıklaması")
        st.write(st.session_state["analiz_sonucu"])
        oto = st.session_state.get("otomatik_cal") == "analiz"
        if oto:
            st.session_state.pop("otomatik_cal", None)
        st.audio(st.session_state["analiz_mp3"], format="audio/mp3", autoplay=oto)
        st.download_button("Analizi MP3 Olarak İndir", st.session_state["analiz_mp3"], "grafik_analizi.mp3", "audio/mp3")

        st.divider()
        st.header("3. Adım: Grafik Hakkında Soru Sorun")
        sesli_soru = st.audio_input("Mikrofona dokunun, sorunuzu söyleyin ve kaydı durdurun (otomatik yanıtlanır ve okunur)")

        if sesli_soru is not None:
            ses_id = hash(sesli_soru.getvalue())
            if st.session_state.get("son_islenen_ses") != ses_id:
                with st.spinner("Sesli sorunuz algılanıyor ve yanıt hazırlanıyor..."):
                    try:
                        soru = sesi_metne_cevir(client, sesli_soru).strip()
                        if soru:
                            gecmis = st.session_state.setdefault("soru_gecmisi", [])
                            cevap = soruya_cevap_uret(client, b64_gorsel, soru, gecmis)
                            gecmis.append({
                                "soru": soru,
                                "cevap": cevap,
                                "mp3": metni_mp3_yap(cevap, secilen_ses_kodu),
                                "ses_kodu": secilen_ses_kodu,
                            })
                            st.session_state["son_islenen_ses"] = ses_id
                            st.session_state["otomatik_cal"] = "cevap"
                    except Exception as hata:
                        st.error(f"Sesli soru yanıtlanırken bir sorun oluştu: {hata}")

        with st.expander("Mikrofon yerine yazılı soru sormak için tıklayın"):
            yazili = st.text_input("Sorunuzu buraya yazın:")
            if st.button("Yazılı Soruyu Yanıtla"):
                if not yazili.strip():
                    st.warning("Lütfen bir soru yazın.")
                else:
                    with st.spinner("Sorunuz yanıtlanıyor..."):
                        try:
                            gecmis = st.session_state.setdefault("soru_gecmisi", [])
                            cevap = soruya_cevap_uret(client, b64_gorsel, yazili.strip(), gecmis)
                            gecmis.append({
                                "soru": yazili.strip(),
                                "cevap": cevap,
                                "mp3": metni_mp3_yap(cevap, secilen_ses_kodu),
                                "ses_kodu": secilen_ses_kodu,
                            })
                            st.session_state["otomatik_cal"] = "cevap"
                        except Exception as hata:
                            st.error(f"Soru yanıtlanırken bir sorun oluştu: {hata}")

        gecmis = st.session_state.get("soru_gecmisi", [])
        if gecmis:
            guncel = gecmis[-1]
            if guncel.get("ses_kodu") != secilen_ses_kodu:
                guncel["mp3"] = metni_mp3_yap(guncel["cevap"], secilen_ses_kodu)
                guncel["ses_kodu"] = secilen_ses_kodu

            st.info(f"Son Soru: {guncel['soru']}")
            st.write(guncel["cevap"])
            oto = st.session_state.get("otomatik_cal") == "cevap"
            if oto:
                st.session_state.pop("otomatik_cal", None)
            st.audio(guncel["mp3"], format="audio/mp3", autoplay=oto)
            st.download_button("Son Yanıtı MP3 İndir", guncel["mp3"], "son_yanit.mp3", "audio/mp3", key="son_yanit_mp3")

            if len(gecmis) > 1:
                oncekiler = gecmis[:-1]
                with st.expander(f"Önceki Sorular ve Yanıtlar ({len(oncekiler)})"):
                    for idx, kayit in enumerate(oncekiler, start=1):
                        st.markdown(f"**{idx}. Soru:** {kayit['soru']}")
                        st.write(kayit["cevap"])
                        st.audio(kayit["mp3"], format="audio/mp3", autoplay=False)
                        st.download_button(
                            f"{idx}. Yanıtı MP3 İndir",
                            kayit["mp3"],
                            f"soru_yaniti_{idx}.mp3",
                            "audio/mp3",
                            key=f"gecmis_mp3_{idx}",
                        )
                        if idx < len(oncekiler):
                            st.divider()
