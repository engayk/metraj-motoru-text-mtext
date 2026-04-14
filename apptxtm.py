# -*- coding: utf-8 -*-
import streamlit as st
import ezdxf
import pandas as pd
import re
import tempfile
import io
import os

# --- SAYFA AYARLARI ---
st.set_page_config(page_title="Dinamik Metraj Motoru", page_icon="🏗️", layout="wide")

st.title("🚀 Dinamik Metraj Motoru v2.0")
st.markdown("""
Bu araç, DXF formatındaki statik kalıp/donatı planlarından otomatik olarak demir metrajı ve icmali çıkarır.
* **Akıllı Temizlik:** Tam olarak üst üste binen mükerrer donatı yazıları (X,Y koordinatına göre) otomatik elenir.
* **Eleman Sınıflandırma:** Kolon, kiriş, perde ve döşemeler poze göre otomatik gruplanır.
* **Hata Ayıklama:** Her donatının AutoCAD koordinatları Excel raporuna eklenir.
""")

# --- YARDIMCI FONKSİYONLAR ---
def eleman_tipi_belirle(poz_no, ham_metin):
    poz_upper = str(poz_no).upper()
    metin_upper = str(ham_metin).upper()

    if "DAİRESEL" in metin_upper or "DAIRESEL" in metin_upper or "DK" in poz_upper:
        return "1 - Dairesel Kolon"
    elif "KOLON" in metin_upper or poz_upper.startswith("S"):
        return "2 - Dikdörtgen Kolon"
    elif "KİRİŞ" in metin_upper or "KIRIS" in metin_upper or poz_upper.startswith("K"):
        return "3 - Kiriş"
    elif "PERDE" in metin_upper or poz_upper.startswith("P"):
        return "4 - Perde Duvar"
    elif "DÖŞEME" in metin_upper or "DOSEME" in metin_upper or poz_upper.startswith("D"):
        return "5 - Döşeme"
    elif "RADYE" in metin_upper or "TEMEL" in metin_upper:
        return "6 - Temel / Radye"
    
    harf_ozeti = re.match(r"([A-ZÇĞİÖŞÜ]+)", poz_upper)
    if harf_ozeti and harf_ozeti.group(1) not in ["", "X", "Y"]:
        return f"7 - Özel Grup: {harf_ozeti.group(1)}"
    return "8 - Genel / Belirtilmemiş"

# --- ARAYÜZ VE İŞLEM BAŞLANGICI ---
uploaded_file = st.file_uploader("📂 DXF Dosyasını Yükleyin", type=['dxf'])

if uploaded_file is not None:
    # Geçici dosya oluşturma
    with tempfile.NamedTemporaryFile(delete=False, suffix=".dxf") as tmp:
        tmp.write(uploaded_file.getvalue())
        dxf_yolu = tmp.name

    # Layer Keşfi
    try:
        doc = ezdxf.readfile(dxf_yolu)
        tum_layerlar = [layer.dxf.name for layer in doc.layers]
        olasi_layerlar = [l for l in tum_layerlar if any(k in l.upper() for k in ["POZ", "DONATI", "YAZI", "METRAJ"])]
    except Exception as e:
        st.error(f"❌ DXF okuma hatası: {e}")
        st.stop()

    col1, col2 = st.columns(2)
    
    with col1:
        gosterilecek_layerlar = olasi_layerlar + [l for l in tum_layerlar if l not in olasi_layerlar]
        hedef_layer = st.selectbox("🔍 Poz Yazılarının Bulunduğu Layer", options=gosterilecek_layerlar)
        
    with col2:
        birim_secim = st.selectbox("📏 Çizim Birimi (Ölçek)", 
                                   ["Santimetre (cm)", "Milimetre (mm)", "Metre (m)"])
        
        if "mm" in birim_secim:
            birim_carpani = 0.1
        elif "m" in birim_secim and "cm" not in birim_secim and "mm" not in birim_secim:
            birim_carpani = 100.0
        else:
            birim_carpani = 1.0

    # Metraj Çıkar Butonu
    if st.button("⚙️ Metrajı Hesapla ve Excel Oluştur", type="primary"):
        with st.spinner("Donatılar analiz ediliyor, lütfen bekleyin..."):
            msp = doc.modelspace()
            blok_verileri = []
            okunamayan_metinler = []
            sembol_havuzu = r"(?:Ø|∅|fi|fı|Fİ|FI|ƒ|f)"
            cap_regex_kalibi = rf"(\d+[xX]\d*|\d+)\s*{sembol_havuzu}\s*(\d+)"

            for e in msp:
                if hasattr(e.dxf, 'layer') and str(e.dxf.layer).upper() == hedef_layer.upper():
                    ham_metin = ""
                    poz_no = "-"
                    x_koor = 0.0
                    y_koor = 0.0
                    
                    # Sadece saf metinleri (TEXT/MTEXT) okuyarak gizli blok tekrarlarını eliyoruz
                    if e.dxftype() in ['TEXT', 'MTEXT']:
                        ham_metin = e.dxf.text if e.dxftype() == 'TEXT' else e.plain_text()
                        try:
                            # Koordinat verilerini çekiyoruz
                            x_koor = round(e.dxf.insert.x, 3)
                            y_koor = round(e.dxf.insert.y, 3)
                        except:
                            pass
                    else:
                        continue 
                            
                    ham_metin = ham_metin.strip()
                    
                    if ham_metin:
                        match_cap = re.search(cap_regex_kalibi, ham_metin)
                        if match_cap:
                            adet_str = match_cap.group(1).lower()
                            cap = int(match_cap.group(2))
                            
                            if 'x' in adet_str:
                                parts = adet_str.split('x')
                                c1 = int(parts[0]) if parts[0].strip() else 1
                                c2 = int(parts[1]) if parts[1].strip() else 1
                                adet = c1 * c2
                            else:
                                adet = int(adet_str)
                            
                            # Poz numarasını metnin içinden ayıkla
                            if poz_no == "-" or poz_no == "":
                                start_idx = match_cap.start()
                                onceki_metin = ham_metin[:start_idx]
                                poz_bul = re.findall(r"\d+", onceki_metin)
                                if poz_bul:
                                    poz_no = poz_bul[-1] 
                            
                            # Boy bilgisini ayıkla (L=...)
                            match_boy = re.search(r"[lL]\s*=?\s*(\d+\.?\d*)", ham_metin)
                            if match_boy:
                                okunan_deger = float(match_boy.group(1))
                                boy_cm = okunan_deger * birim_carpani
                                kural = f"L={okunan_deger} okundu"
                            else:
                                # L yazmıyorsa şantiye kuralı devrede
                                cap_cm = cap / 10.0
                                boy_cm = 130.0 + (60.0 * cap_cm)
                                kural = "130+60Ø Formülü"
                            
                            boy_m = boy_cm / 100.0
                            agirlik = ((cap**2) / 162.2) * boy_m * adet if boy_m > 0 else 0.0
                            eleman_tipi = eleman_tipi_belirle(poz_no, ham_metin)
                            
                            blok_verileri.append({
                                "Eleman Tipi": eleman_tipi,
                                "Poz": poz_no,
                                "Çap (Φ)": cap,
                                "Adet": adet,
                                "Boy (m)": round(boy_m, 2),
                                "Ağırlık (kg)": round(agirlik, 2),
                                "X Koordinatı": x_koor,
                                "Y Koordinatı": y_koor,
                                "Hesap Kaynağı": kural,
                                "Ham Metin": ham_metin
                            })
                        else:
                            okunamayan_metinler.append({
                                "Hatalı Format": ham_metin,
                                "X Koordinatı": x_koor,
                                "Y Koordinatı": y_koor
                            })

            # Analiz Sonrası Temizlik ve Raporlama
            if blok_verileri:
                df = pd.DataFrame(blok_verileri)
                
                # --- KRİTİK ADIM: KOORDİNAT BAZLI TEKRAR SİLME ---
                onceki_sayi = len(df)
                # Metni ve Konumu (X,Y) birebir aynı olanları temizle
                df = df.drop_duplicates(subset=['Ham Metin', 'X Koordinatı', 'Y Koordinatı'])
                silinen = onceki_sayi - len(df)
                
                if silinen > 0:
                    st.warning(f"🧹 Çizimde üst üste binmiş {silinen} adet mükerrer yazı tespit edildi ve elendi.")
                
                st.success(f"🎉 İşlem Tamamlandı! Toplam {len(df)} adet özgün donatı kalemi işlendi.")

                try:
                    df['Poz_Siralama'] = pd.to_numeric(df['Poz'], errors='coerce')
                    df = df.sort_values(by=['Eleman Tipi', 'Poz_Siralama']).drop(columns=['Poz_Siralama'])
                except:
                    df = df.sort_values(by=['Eleman Tipi', 'Poz'])

                # İcmal Tablosu (Pivot)
                pivot_icmal = df.pivot_table(
                    values='Ağırlık (kg)', 
                    index='Eleman Tipi', 
                    columns='Çap (Φ)', 
                    aggfunc='sum', 
                    margins=True, 
                    margins_name='GENEL TOPLAM'
                ).fillna(0).round(2)

                tab1, tab2 = st.tabs(["📊 Eleman Bazlı İcmal (Pivot)", "📋 Tüm Poz Kayıtları"])
                with tab1:
                    st.dataframe(pivot_icmal, use_container_width=True)
                with tab2:
                    st.dataframe(df, use_container_width=True)

                # Excel Hazırlama
                excel_buffer = io.BytesIO()
                with pd.ExcelWriter(excel_buffer, engine='xlsxwriter') as writer:
                    df.to_excel(writer, sheet_name="TUM_KAYITLAR", index=False)
                    pivot_icmal.to_excel(writer, sheet_name="ELEMAN_BAZLI_ICMAL")
                    if okunamayan_metinler:
                        pd.DataFrame(okunamayan_metinler).to_excel(writer, sheet_name="KAYIP_VERILER", index=False)
                
                dosya_adi = uploaded_file.name.replace(".dxf", "_Metraj_Sonuc.xlsx")
                st.download_button(
                    label="⬇️ Excel İcmal Raporunu İndir",
                    data=excel_buffer.getvalue(),
                    file_name=dosya_adi,
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary"
                )
            else:
                st.warning("Seçilen layer'da donatı formatına uygun metin bulunamadı.")

    # Geçici dosyayı temizle
    try:
        os.remove(dxf_yolu)
    except:
        pass