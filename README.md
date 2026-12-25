# Kuzey Market Raporlama Asistanı

Türkçe doğal dilde sorulan soruları SQL sorgularına dönüştüren, SQLite veritabanında çalıştıran ve sonuçları kullanıcıya anlaşılır şekilde sunan bir raporlama asistanıdır.

Uygulama farklı LLM sağlayıcılarını destekler ve hem komut satırı hem de Gradio arayüzü üzerinden kullanılabilir.

## 1. Kurulum

Python 3.11 veya üzeri gereklidir.

Vakayla verilen `ecommerce_dev.db` ve `sample_questions.json` dosyalarını `CaseStudy/` klasörüne yerleştirin.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

`.env.example` dosyasını `.env` olarak kopyalayın ve Cloudflare hesap kimliğinizi ve API tokenınızı girin.

API anahtarları Git deposunda tutulmamalıdır.

## 2. Model sağlayıcıları

Uygulama dört farklı LLM sağlayıcısını destekler.

| Sağlayıcı | Gerekli ortam değişkenleri |
|---|---|
| Cloudflare | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` |
| OpenAI | `OPENAI_API_KEY` |
| vLLM | `VLLM_MODEL`, `VLLM_BASE_URL` |
| Bifrost | `BIFROST_BASE_URL`, `BIFROST_MODEL`, `BIFROST_API_KEY` |

Varsayılan sağlayıcı Cloudflare, varsayılan model ise `@cf/openai/gpt-oss-120b` modelidir. Çıktı tokenı sınırı 4.096 olarak belirlenmiştir.

Model sağlayıcısı `.env` dosyasındaki `LLM_PROVIDER` değişkeni veya komut satırındaki `--provider` parametresiyle değiştirilebilir.

Bifrost, bearer ve virtual-key kimlik doğrulama yöntemlerini destekler. Özel CA sertifikası gereken ortamlarda `SSL_CERT_FILE` kullanılabilir. TLS doğrulaması açık tutulur.

## 3. Kullanım

### Tek soru

```powershell
.venv\Scripts\python ask.py --db CaseStudy/ecommerce_dev.db --question "Şu anda satışta kaç ürün var?"
```

### Toplu soru

```powershell
.venv\Scripts\python ask.py --db CaseStudy/ecommerce_dev.db --batch CaseStudy/sample_questions.json --out results.json
```

Toplu çalıştırma sonucunda soru, üretilen SQL, sorgu sonucu ve Türkçe cevap JSON dosyasına yazılır.

### Farklı bir sağlayıcı kullanmak

```powershell
.venv\Scripts\python ask.py --provider openai --db CaseStudy/ecommerce_dev.db --question "2025 yılında toplam ciro ne kadar?"
```

## 4. Gradio arayüzü

Komut satırına ek olarak uygulama tarayıcı üzerinden de kullanılabilir.

```powershell
.venv\Scripts\python -m pip install -r requirements-ui.txt
.venv\Scripts\python chat_app.py --db CaseStudy/ecommerce_dev.db
```

Arayüze http://127.0.0.1:7860 adresinden erişilebilir.

Asistan aynı oturumdaki son sekiz mesajı bağlam olarak kullanarak takip sorularını destekler. Sohbet geçmişi kalıcı olarak saklanmaz.

## 5. Mimari ve çalışma mantığı

Uygulamanın temel akışı şu şekildedir:

**Kullanıcı sorusu → LLM → SQL güvenlik kontrolü → Veritabanı → Türkçe cevap**

- `kuzey/schema.py`: Veritabanı şemasını ve tablo ilişkilerini okur.
- `kuzey/llm.py`: Farklı LLM sağlayıcılarıyla iletişim kurar.
- `kuzey/assistant.py`: Soru, SQL üretimi ve cevap oluşturma süreçlerini yönetir.
- `database.py`: SQL sorgularını güvenli şekilde çalıştırır.
- `kuzey/safety.py`: Kişisel veri ve çıktı güvenliği kontrollerini gerçekleştirir.
- `kuzey/formatting.py`: Sorgu sonuçlarını kullanıcıya anlaşılır şekilde sunar.

Veritabanı yalnızca okuma modunda açılır. Sorgulara tablo ve sütun bazında erişim kontrolü, 500 satır ve 3 saniye çalışma süresi sınırı uygulanır.

SQL hatalarında bir düzeltme denemesi yapılır. Güvenlik nedeniyle reddedilen sorgular tekrar çalıştırılmaz. Belirsiz sorularda kullanıcıdan açıklama istenir veya kullanılan varsayım belirtilir.

Mevcut veritabanı küçük olduğu için ek bir RAG altyapısı kullanmadan, izin verilen şema bilgilerini doğrudan modele göndermeyi tercih ettim.

## 6. Testler

Birim testlerini çalıştırmak için:

```powershell
.venv\Scripts\python -m unittest discover -s tests
```

Referans SQL sorgularını doğrulamak için:

```powershell
.venv\Scripts\python evaluation/verify_references.py
```

## 7. Değerlendirme sonuçları

[Veri analizi notebook’unda](database_analysis.ipynb) veritabanı şemasını, veri kalitesini ve ciro ile iade hesaplarını inceledim.

Toplam 27 soru üzerinde beş farklı LLM'i değerlendirdim.

Teslim modeli olarak seçtiğim GPT-OSS-120B, 24 sayısal sorunun 22'sini geçerek %91,7 katı doğruluk elde etti.

Değerlendirmeyi yeniden çalıştırmak için:

```powershell
.venv\Scripts\python -m evaluation.runner --db CaseStudy/ecommerce_dev.db --provider cloudflare --out results.json
```

LLM tarafından üretilen SQL sorguları her zaman semantik olarak doğru olmayabilir. Model karşılaştırmaları, karşılaşılan hatalar ve iyileştirme önerileri değerlendirme raporunda yer almaktadır.

- [Değerlendirme raporu](docs/EVALUATION.md)
- [Oracle ortamına geçiş tasarım notu](docs/ORACLE_DESIGN_NOTE.md)

## 8. Bonus çalışmalar

### Uyguladıklarım

- **Gradio sohbet arayüzü.** Kullanıcı takip sorusu sorduğunda aynı oturumdaki son sekiz mesajı bağlam olarak kullanıyorum. Örneğin kullanıcı “En iyi ürünümüz hangisi?” sorusuna gelen netleştirmeye “Satış adedine göre” diye cevap verebiliyor.
- **Güvenlik testleri.** Yazma işlemlerinin ve e-posta sütununa erişimin engellendiğini, sorgu süresi ve satır sınırının uygulandığını otomatik testlerle kontrol ettim. [Güvenlik testleri](tests/test_database_security.py)
- **Soru başına gecikme.** Değerlendirme çalıştırıcısında her sorunun toplam yanıt süresini ve model çağrısı sayısını kaydediyorum. Süreleri ortalama, medyan ve p95 olarak özetliyorum. [Değerlendirme raporu](docs/EVALUATION.md)

### Sonraki adımda nasıl yapardım?

- **Soruya göre şema seçimi.** Bu vakada altı tablonun izinli şeması kısa olduğu için tamamını modele gönderiyorum. Daha büyük bir şemada tablo ve sütun açıklamalarını Türkçe destekleyen bir embedding modeliyle vektöre çevirip PostgreSQL üzerinde `pgvector` ile indekslerdim. Yeni soruyu aynı modelle vektöre çevirir, aramayı kullanıcının yetkili olduğu tablolarla sınırlandırırdım. En ilgili tabloları seçtikten sonra gerekli JOIN bağlantılarını modele verirdim.
- **Benzer soru–SQL örnekleri.** Ay sınırı, alt kategoriler ve çoklu iadeler için elle doğrulanmış soru–SQL çiftlerini ayrı bir koleksiyonda tutardım. Yeni soruya en yakın iki veya üç örneği embedding benzerliğine göre seçip prompt'a eklerdim. Örnek havuzunun dışında tuttuğum sorularda bu yaklaşımın doğruluğu ve gecikmeyi nasıl etkilediğini ölçerdim. Aslında burada bir Cache yapısı kurguluyoruz gibi oluyor.
- **Soru başına tahmini maliyet.** Model istemcisinde sağlayıcının `usage` alanındaki girdi ve çıktı tokenlarını her planlama, düzeltme ve özet çağrısı için kaydederdim. Fiyatları model ve tarih bazında bir yapılandırma dosyasında tutar, girdi ve çıktıyı kendi birim fiyatıyla çarpıp soru başına toplardım. Bir çağrıda kullanım bilgisi eksikse tahmini maliyeti boş bırakır, gecikme ve çağrı sayısını raporlamaya devam ederdim.

## 9. Mimari diyagramlar

### Current Architecture

```mermaid
flowchart TD
    A["User (CLI / Gradio)"]:::client --> B["Reporting Assistant"]:::app
    C["Schema & Business Rules"]:::context --> B
    B --> D["LLM Provider"]:::model
    D --> E{"Response Type"}:::app
    E -->|SQL| F["SQL Executor & Security"]:::security
    F --> G[("SQLite Database")]:::db
    G --> H["Result Formatting / Summarization"]:::app
    H --> I["Final Response"]:::client
    E -->|Clarification / Refusal| I

    classDef client fill:#DBEAFE,stroke:#2563EB,color:#172554
    classDef app fill:#F1F5F9,stroke:#64748B,color:#0F172A
    classDef model fill:#EDE9FE,stroke:#7C3AED,color:#3B0764
    classDef context fill:#FEF3C7,stroke:#D97706,color:#78350F
    classDef security fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef db fill:#CCFBF1,stroke:#0D9488,color:#134E4A
```

### Proposed Enterprise RAG Architecture

200 tablolu Oracle ortamına geçiş için önerdiğim mimari. Bu tasarım mevcut uygulamada hayata geçirilmemiştir. Vector Database içerisinde müşteri verileri değil, şema bilgileri, tablo ilişkileri ve iş kuralları tutulur.

```mermaid
flowchart TD
    A["User Query"]:::client --> B["Authentication & Authorization"]:::security
    B --> C["Schema Retriever"]:::app

    D["Schema Metadata & Business Rules"]:::context --> E[("Vector Database")]:::db
    E -->|Relevant Metadata| C

    C --> F["Authorized Schema Context"]:::context
    F --> G["LLM - SQL Generation"]:::model
    G --> H["SQL Validation & Execution"]:::security
    H --> I[("Oracle Database - 200 Tables")]:::db
    I --> J["Result Formatting / Summarization"]:::app
    J --> K["Final Response"]:::client

    classDef client fill:#DBEAFE,stroke:#2563EB,color:#172554
    classDef app fill:#F1F5F9,stroke:#64748B,color:#0F172A
    classDef model fill:#EDE9FE,stroke:#7C3AED,color:#3B0764
    classDef context fill:#FEF3C7,stroke:#D97706,color:#78350F
    classDef security fill:#DCFCE7,stroke:#16A34A,color:#14532D
    classDef db fill:#CCFBF1,stroke:#0D9488,color:#134E4A
```
