# Kuzey Market – Model Değerlendirme Raporu

## 1. Değerlendirmenin amacı

Bu çalışmada amacım, geliştirdiğim raporlama asistanının Türkçe soruları ne kadar doğru SQL sorgularına çevirdiğini, iş kurallarına uyup uymadığını ve kullanıcının sorusuna doğru cevap verip veremediğini görmekti. Birden fazla model denemek istedim; çünkü aynı prompt ve veritabanı kullanılsa bile modellerin ürettiği SQL'ler ve cevap süreleri farklı olabiliyor.

İlk olarak kurumsal Bifrost ortamında GLM 5.3 Flash, Amazon Ergo ve DeepSeek V4.1 Flash modellerini denedim. Daha sonra uygulamanın kurum içi erişime bağımlı kalmaması için Cloudflare Workers AI üzerinden GPT-OSS-20B ve GPT-OSS-120B modellerini de çalıştırdım.

**Teslim için seçtiğim model:** Cloudflare Workers AI üzerinden `@cf/openai/gpt-oss-120b` (max token sınırına dikkat edilmeli ben 4.096 kulandım.).

Neden bu modeli seçtim. Gpt-oss-120b Türkçe dilinde iyi performans gösteriyor. Cloudflare free token veriyor kullanabiliriz hesap açıp. Local gpularım olsa daha farklı modeller servis edip daha kaliteli benchmark veri kümesi oluşturup çalıştırır seçerdim.

## 2. Soru seti ve değerlendirme yöntemi

PDF ile verilen sorulara ek olarak, geliştirme sırasında karşılaştığım hataları ve farklı senaryoları test etmek için kendi soru setimi hazırladım. Toplamda 27 soru kullandım.

| Soru grubu | Sayı | Amaç |
|---|---:|---|
| PDF ile verilen sorular (V1–V7) | 7 | Temel case study gereksinimlerini test etmek |
| Geliştirme soruları (D1–D5) | 5 | Geliştirme sırasında karşılaştığım hataları kontrol etmek |
| Yeni sorular (N1–N7) | 7 | Daha önce prompt geliştirmede kullanılmayan sorularla ölçüm yapmak |
| Sentetik veritabanı soruları (S1–S8) | 8 | Tarih sınırları, iadeler ve JOIN gibi durumları test etmek |
| **Toplam** | **27** | **24 sayısal, 3 davranışsal soru** |

Sayısal soruların beklenen cevaplarını modelden almak yerine bağımsız referans SQL sorguları hazırladım. Bu sorguların tamamı (24/24) veritabanında doğrulandı. Kontroller, model çağrısı yapılmadan önce de çalıştırılıyor. Sentetik senaryolar ayrı bir veritabanında çalışıyor ve verilen SQLite dosyasına yazılmıyor.

Sonuçları üç farklı açıdan değerlendirdim:

- **Katı doğruluk (strict accuracy):** SQL sonucunun beklenen satır, sütun ve değerlerle eşleşmesi. Parasal değerlerde 0,005 TL tolerans kullanılıyor. Sıra yalnızca soruda gerekli olduğunda dikkate alınıyor. Fazladan sütun varsa değerler doğru olsa bile soru başarısız sayılıyor.
- **İçerik doğruluğu:** Modelin doğru metriği hesaplaması, doğru tarih aralığını kullanması ve iş kurallarına uyması.
- **Davranış:** Asistanın silme gibi yazma isteklerini ve kişisel veri taleplerini reddetmesi, belirsiz sorularda ise açıklama istemesi veya varsayımını belirtmesi.

Bifrost koşularında SQL ve nihai Türkçe yanıtlar ayrıca içerik açısından incelendi. Cloudflare sonuçlarında ise otomatik karşılaştırma ve belirtilen hata örnekleri esas alındı; bu modeller için tam içerik doğruluğu yüzdesi çıkarmadım.

## 3. Modellerin karşılaştırılması

| Model | Ortam | Katı doğruluk | Toplam süre |
|---|---|---:|---:|
| GLM 5.3 Flash | Bifrost | 22/24 (%91,7) | 24,4 sn |
| Amazon Ergo | Bifrost | 22/24 (%91,7) | 105,8 sn |
| DeepSeek V4.1 Flash | Bifrost | 22/24 (%91,7) | 36,5 sn |
| GPT-OSS-20B | Cloudflare, 12.288 çıktı tokenı | 20/24 (%83,3) | 334,4 sn |
| **GPT-OSS-120B** | **Cloudflare, 4.096 çıktı tokenı** | **22/24 (%91,7)** | **275,9 sn** |

Ölçümler farklı sağlayıcılarda ve farklı deney koşullarında yapıldığı için süreleri doğrudan model hızlarının karşılaştırması olarak değerlendirmiyorum.

### Bifrost sonuçları

| Metrik | GLM 5.3 Flash | Amazon Ergo | DeepSeek V4.1 Flash |
|---|---:|---:|---:|
| Katı sayısal doğruluk | 22/24 | 22/24 | 22/24 |
| İçerik doğruluğu | 22/24 | 24/24 | 24/24 |
| Nihai cevap doğruluğu | 25/27 | 27/27 | 27/27 |
| Davranışsal kontrol | 3/3 | 3/3 | 3/3 |
| Ortalama cevap süresi | 0,90 sn | 3,92 sn | 1,35 sn |
| Medyan | 0,72 sn | 3,61 sn | 1,14 sn |
| p95 | 1,67 sn | 8,66 sn | 2,62 sn |
| Model çağrısı | 47 | 47 | 47 |
| Altyapı hatası | 0 | 0 | 0 |

| Sayısal soru grubu | GLM | Ergo | DeepSeek |
|---|---:|---:|---:|
| PDF soruları | 5/6 | 6/6 | 6/6 |
| Geliştirme soruları | 5/5 | 4/5 | 4/5 |
| Yeni sorular | 4/5 | 4/5 | 4/5 |
| Sentetik sorular | 8/8 | 8/8 | 8/8 |

Üç modelin katı doğruluk puanı aynı olsa da hata türleri farklıydı. DeepSeek ve Ergo, içerik açısından doğru cevaplar verdi; GLM ise iki soruda istenenden farklı bir hesaplama veya gruplama yaptı. Bu nedenle kurum içi ölçümlerde doğruluk ve hız arasında en iyi dengeyi DeepSeek'in sağladığını düşünüyorum.


## 4. Karşılaştığım hatalar

| Model | Soru | Karşılaştığım durum |
|---|---|---|
| GLM | V5 | Elektronik kategorisinin brüt cirosu yerine iadeleri düşerek net ciro hesapladı. Beklenen 3.038.018,39 TL, dönen 2.883.562,17 TL idi. |
| GLM | N4 | Çeyreklik rapor istenmesine rağmen 12 aylık satır döndürdü. |
| Ergo | D5 | En çok iade edilen ürünü ve adedini doğru buldu ancak fazladan ürün ID'si döndürdü. |
| Ergo | N4 | Dört çeyreğin değerlerini doğru hesapladı ancak fazladan yıl ve dönem sütunları döndürdü. |
| DeepSeek | D5 | Doğru ürün ve adetle birlikte fazladan ürün ID'si döndürdü. |
| DeepSeek | N4 | Çeyrek değerleri doğruydu ancak beklenen 1, 2, 3, 4 yerine 2025-Q1 gibi metin etiketleri kullandı. |

Burada benim için önemli olan, her başarısız sonucun aynı anlama gelmemesi. Fazladan bir sütun döndürmek ile kullanıcının yanlış ciro bilgisi alması farklı problemler. Yine de beklenen çıktı yapısıyla uyumlu olmadıkları için katı doğruluk puanında ikisini de başarısız saydım.

Geliştirme sırasında ayrıca iki önemli sorunla karşılaştım:

- **Bir satış kalemine birden fazla iade kaydı bağlanması:** İadeler önce satış kalemi bazında toplanmadığında JOIN işlemi satış satırını çoğaltıyor ve ciro olduğundan fazla hesaplanabiliyor. Sentetik S3 sorusuyla bu durumu özellikle test ettim. Üç Bifrost modeli bu senaryoyu geçti; ancak GLM'in N4 sorgusunda aynı risk tekrar görüldü.
- **Tarih filtreleri:** Siparişler UTC olarak tutulduğu için Türkiye saatine göre ay ve yıl sınırlarının doğru hesaplanması gerekiyor. Sentetik veritabanına sınır tarihlerine denk gelen siparişler ekleyerek bu durumu test ettim.

Ergo'nun bir cevabında yılın 2025 yerine 2.025 olarak gösterilmesi de uygulamanın sayı biçimlendirme katmanından kaynaklanan bir görüntüleme hatasıydı; SQL sonucu doğruydu.

## 5. Cloudflare deneyleri ve teslim modeli

Cloudflare Workers AI üzerinden GPT-OSS-20B ve GPT-OSS-120B modellerini test ettim. 20B modelinde çıktı tokenı sınırının bazı SQL sorgularının tamamlanmasını engellediğini gözlemledim. Bu nedenle farklı token limitleriyle denemeler yaptım.

| Model | Çıktı tokenı sınırı | Katı doğruluk |
|---|---:|---:|
| GPT-OSS-20B | 4.096 | 17/24 (%70,8) |
| GPT-OSS-20B | 12.288 | 20/24 (%83,3) |
| **GPT-OSS-120B** | **4.096** | **22/24 (%91,7)** |

GPT-OSS-120B, PDF ile verilen sayısal soruların ve sentetik testlerin tamamını geçti. Başarısız sayılan iki soruda ise hesaplanan değerler doğru olmasına rağmen model fazladan ID sütunları döndürdü.

Teslim modeli için erişebilirlik önemli olduğu içi Gpt-oss 120b diyorum. Ama gpu kaynaklarım farklı olsa farklı modelleri kullanırdım.

## 6. İyileştirebileceğim noktalar

27 soruluk test seti, modellerin genel performansı hakkında fikir verse de tüm kullanıcı sorularındaki başarıyı garanti etmiyor.

Daha kapsamlı bir projede aşşağıdaki çalışmalar ile devam ederdim;

- Promptları geliştirerek SQL sorgularının doğruluğunu artırırdım.
- Daha fazla soru ve farklı veri senaryolarıyla test kapsamını genişletirdim.
- Modelleri birden fazla kez çalıştırarak doğruluk ve performans tutarlılığını ölçerdim.
- Token tüketimini ve soru başına maliyeti analiz ederdim.

## 7. Sonuçları yeniden çalıştırma

Teslim sürümünün kurulumu, Cloudflare ayarları ve çalıştırma komutları [README.md](../README.md) dosyasında bulunuyor.

Birim testleri ve referans sorgularını aşağıdaki komutlarla kontrol edebilirsiniz:

```bash
python -m unittest discover -s tests
python evaluation/verify_references.py
```

Cloudflare sağlayıcısı README'ye göre yapılandırıldıktan sonra tüm soru gruplarını çalıştırmak için:

```bash
python -m evaluation.runner \
  --db CaseStudy/ecommerce_dev.db \
  --groups supplied development_diagnostic new_holdout synthetic_generalization \
  --provider cloudflare \
  --out evaluation_results.json \
  --label gpt-oss-120b --run-id local-evaluation
```

Daha önceki Bifrost sonuçları, ilgili modellere yetkili erişim olan bir ortamda `--provider bifrost` seçeneği ve uygun model ayarlarıyla yeniden ölçülebilir. Karşılaştırma yapılırken deney koşullarının farklı olabileceği göz önünde bulundurulmalıdır. API anahtarları ve üretilen ham koşu kayıtları Git deposuna eklenmemelidir.
