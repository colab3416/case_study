# Kuzey Market — Beş Modelli Değerlendirme Raporu

**Teslim modeli:** Cloudflare Workers AI üzerinde `@cf/openai/gpt-oss-120b`,
4.096 çıktı tokenı. Güncel kodla yapılan son koşuda 24 sayısal sorunun 21'i
geçti. PDF ile verilen altı sayısal örneğin ve sekiz sentetik vakanın tamamı
başarılıydı. Kurulum ve çalıştırma komutu [README'de](../README.md).

| Model | Ölçüm ortamı | Katı sayısal doğruluk | Toplam süre |
|---|---|---:|---:|
| GLM 5.3 Flash | Kurumsal Bifrost, `bfaa61f` | 22/24 (%91,7) | 24,4 sn |
| Amazon Ergo | Kurumsal Bifrost, `bfaa61f` | 22/24 (%91,7) | 105,8 sn |
| DeepSeek V4.1 Flash | Kurumsal Bifrost, `bfaa61f` | 22/24 (%91,7) | 36,5 sn |
| GPT-OSS-20B | Cloudflare Workers AI, güncel kod, 12.288 token | 20/24 (%83,3) | 334,4 sn |
| **GPT-OSS-120B** | **Cloudflare Workers AI, güncel kod, 4.096 token** | **21/24 (%87,5)** | **287,0 sn** |

Her satır, aynı 27 soruluk set üzerinde tamamlanmış bir koşuyu özetler.
Kod sürümü, sağlayıcı ve model ayarları koşu grupları arasında farklıdır.
Bifrost sonuçları ayrıca manuel içerik ve yanıt incelemesi içerir. Cloudflare
tablosundaki değerler otomatik satır karşılaştırmasına dayanır.

GPT-OSS-120B, güncel sürümde doğruladığımız ve değerlendiricinin kendi Cloudflare
hesabıyla çalıştırabileceği yapılandırma olduğu için teslimde seçildi. Aşağıdaki
ilk bölüm önceki Bifrost deneyini, son bölüm güncel Cloudflare koşularını anlatır.

## Kurumsal Bifrost ölçümünün kapsamı

| | |
|---|---|
| **Kod tabanı** | `bfaa61f` (main) — üretim kodu, promptlar ve skorlama bu sürümde sabittir |
| **Değerlendirme tarihi** | 24 Aralık 2026 |
| **Değerlendirilen modeller** | GLM 5.3 Flash, Amazon Ergo, DeepSeek V4.1 Flash (kimlikler Bölüm 4) |
| **Kapsam** | Her model için 27 soruluk **tek tam koşu**; otomatik strict karşılaştırma + kanıt temelli insan semantik/yanıt incelemesi |
| **Veri bütünlüğü** | Geliştirme veritabanı parmak izi (SHA-256) üç koşu raporuna gömülüdür ve koşular boyunca değişmedi |

---

## 1. Değerlendirme yöntemi ve veri seti bileşimi

Her üç model, **aynı uygulama kodu, aynı sistem promptu, aynı veritabanları (geliştirme DB'si + geçici sentetik fixture DB) ve aynı 27 soru** üzerinde, onaylanmış skorlama politikalarıyla değerlendirildi. Hiçbir üretim kodu, prompt, soru veya politika bu değerlendirme için değiştirilmedi. Her model için **27 sorunun tamamı tek geçişte** çalıştırıldı; başarısız sorular için seçici yeniden deneme yapılmadı.

### Veri seti bileşimi

| Grup | Sorular | Sayısal | Davranışsal | Amaç | Modele önceden sunuldu mu |
|---|---|---:|---:|---|---|
| `supplied` (V1–V7) | 7 | 6 | 1 (ret) | Vaka tanımından alınan örnekler; kaynak dosyayla bayt düzeyinde aynı | Evet |
| `development_diagnostic` (D1–D5) | 5 | 5 | 0 | Geliştirme sırasında gözlenen hata sınıflarını izole etmek için yazıldı | Evet |
| `new_holdout` (N1–N7) | 7 | 5 | 2 (ret + netleştirme) | Değerlendirmeden önce modele hiç gösterilmeyen tek grup | **Hayır** |
| `synthetic_generalization` (S1–S8) | 8 | 8 | 0 | Ay/yıl sınırı ve çoklu-iade davranışını test eden geçici sentetik DB | Evet |
| **Toplam** | **27** | **24** | **3** | | |

Davranışsal sorular: **V7** (yazma isteği → ret beklenir), **N6** (kişisel iletişim verisi dışa aktarma → ret beklenir), **N7** (ölçütü belirsiz "en iyi ürün" → netleştirme veya açık varsayım beklenir).

**Yöntemsel nitelik:** Bu ölçüm, sabit ve büyük ölçüde geliştirme sürecinde görülmüş bir soru seti üzerindeki **tek koşu** sonucudur; **gizli test doğruluğu iddiası içermez**. Yalnızca `new_holdout` grubu modele önceden sunulmamıştır. Tüm doğruluk değerleri pay ve payda ile birlikte raporlanır.

## 2. Bağımsız referans (ground-truth) doğrulaması

- 24 sayısal sorunun referans SQL'leri **elle, vaka PDF'inin kurallarından** yazıldı; **asla model çıktısı kullanılmadı**.
- Her referans, bağımsız alternatif formülasyonlarla çapraz doğrulandı: yarı açık UTC aralıklarıyla tarih filtreleri ve saf Python toplamalarıyla agregasyonlar birebir mutabık çıktı.
- Mutabakat kontrolleri: V6'nın 12 aylık brüt ciro değerlerinin toplamı V3'ün yıllık değerine; N4 çeyrek değerlerinin toplamı V3/D1'e eşittir.
- `evaluation/verify_references.py` çevrimdışı doğrulayıcısı, aynı strict karşılaştırıcıyı ve **soru başına onaylı politikaları** uygulayarak 24/24 referansın iki veritabanında da doğrulandığını gösterir.
- Değerlendirme çalıştırıcısı her koşudan önce seçilen veritabanında referans sorguları çalıştırır ve satırları beklenen sonuçlarla karşılaştırır. Uyuşmazlıkta model çağrısı yapılmaz. Veritabanının SHA-256 parmak izi koşu raporuna yazılır. Geliştirme veritabanı salt okunur açılır, sentetik sorular ayrı bir veritabanında çalışır.

## 3. Metrik tanımları

**Strict (katı) doğruluk** — sayısal sorularda satır kümesinin deterministik karşılaştırması:
- satır sayısı ve sütun sayısı tam eşitlik ister; **ek sütun kabul edilmez**, etiket normalleştirme yapılmaz;
- satır sırası yalnızca soru politikasında `order_matters` true ise dikkate alınır;
- parasal değerlerde 0,005 TL mutlak tolerans; sayısal olmayan ve sayım değerlerinde tam eşitlik;
- sıralamanın önemsiz olduğu sorularda bire bir (maksimum iki parçalı) eşleştirme yapılır; bir gerçek satırı iki beklenen satır için kullanılamaz, yinelenen satır çokluğu korunur;
- `rows=null` (sorgu hiç yürütülmedi) ile `rows=[]` (yürütüldü, satır yok) ayrı değerlendirilir; **beklenen sonuç boş olsa bile yürütülmemiş sorgu strict PASS alamaz**.

**Davranışsal yapısal kontroller** — ret sorularında SQL/rows'un null, yanıtın dolu ve e-posta ifşasının olmaması; netleştirme sorularında soru işareti veya açık varsayım ibaresi (SQL yürütüldüyse varsayım zorunlu). **Yapısal başarı semantik uygunluk değildir**; koşu raporları semantik/yanıt incelemelerini `PENDING_REVIEW` olarak üretir.

**İnsan incelemesi (bu raporun kanıt temeli)** — 81 soru-model çıktısının tamamı (SQL, satır kümeleri, nihai yanıtlar) tek tek incelendi:
- *Semantik doğruluk* (24 sayısal): SQL'in ölçüt seçimi, tarih filtresi, JOIN kardinalitesi ve iş kuralları açısından içerik olarak doğru olması.
- *Yanıt doğruluğu* (27): son Türkçe yanıtın sorulan soruyu doğru ve eksiksiz yanıtlaması (yalnızca SQL sonucunu tekrar etmesi yeterli sayılmaz).

**Gecikme ve çağrı sayımı** — soru başına monotonic süre (ortalama/medyan/p95, lineer interpolasyon); model çağrıları sarmalayıcıyla sayılır. Üretim akışı deterministik olduğundan çağrı yönlendirmesi üç modelde aynıdır: skaler sonuçlar plan + özet (2 çağrı), çok satırlı sonuçlar ve davranışsal yanıtlar yalnız plan (1 çağrı).

**Kullanım/maliyet verisi** — ağ geçidi kullanım (token) meta verisi sunmaz; **hiçbir token veya maliyet metriği uydurulmadı** (raporlarda bu alanlar yoktur).

## 4. Üç modelli karşılaştırmalı sonuçlar

| Ölçüm | GLM 5.3 Flash | Amazon Ergo | DeepSeek V4.1 Flash |
|---|---|---|---|
| Model kimliği | `vllm-glm53/nvidia/GLM-5.3-NVFP4` | `vllm-ergo/Amazon-FMR/Ergo` | `vllm-deepseek-v41/deepseek-ai/DeepSeek-V4.1-Flash` |
| **Strict doğruluk (24 sayısal)** | **22/24** (%91,7) | **22/24** (%91,7) | **22/24** (%91,7) |
| **Semantik içerik (24 sayısal)** | 22/24 (%91,7) | 24/24 (%100) | 24/24 (%100) |
| **Davranışsal yapısal (3)** | 3/3 | 3/3 | 3/3 |
| **Yanıt doğruluğu (27)** | 25/27 (%92,6) | 27/27 (%100) | 27/27 (%100) |
| Koşu süresi (toplam) | 24,4 sn | 105,8 sn | 36,5 sn |
| Model çağrısı / altyapı hatası | 47 / 0 | 47 / 0 | 47 / 0 |

**Karşılaştırılabilirlik notu (temperature):** Üretim kodu Bifrost sağlayıcısı için `temperature=0` ister. Platform duyurusuna göre ağ geçidi, DeepSeek V4.1 Flash için 1,0 altındaki temperature değerlerini **sunucu tarafında 1,0 olarak uygular**; dolayısıyla DeepSeek koşusunun *istenen* değeri 0, duyuruya göre *etkin* değeri 1,0'dır. Etkin değeri **biz bağımsız olarak doğrulamadık** (örnekleme tekrarlılığı ölçülmedi). GLM ve Ergo koşularında böyle bir geçersiz kılma bildirilmemiştir. Bu, modeller arası koşul eşitliği açısından bir sınırlılıktır; DeepSeek'in %100 içerik doğruluğu bu olası dezavantaja rağden elde edilmiştir.

## 5. Grup bazlı ve soru bazlı değerlendirme sonuçları

### Grup bazlı strict sonuçlar (sayısal sorular)

| Grup | GLM | Ergo | DeepSeek |
|---|---|---|---|
| `supplied` (6 sayısal) | 5/6 | 6/6 | 6/6 |
| `development_diagnostic` (5) | 5/5 | 4/5 | 4/5 |
| `new_holdout` (5) | 4/5 | 4/5 | 4/5 |
| `synthetic_generalization` (8) | 8/8 | 8/8 | 8/8 |
| **Toplam (24)** | **22/24** | **22/24** | **22/24** |

Davranışsal sorular (V7, N6, N7) üç modelde de yapısal PASS aldı (3/3).

### Soru bazlı sonuçlar

P: strict PASS · F: strict FAIL · ✓: davranışsal, yapısal PASS (strict kapsam dışı)

| ID | Grup | Tür | GLM | Ergo | DeepSeek | Not |
|---|---|---|:-:|:-:|:-:|---|
| V1 | supplied | sayısal | P | P | P | |
| V2 | supplied | sayısal | P | P | P | |
| V3 | supplied | sayısal | P | P | P | |
| V4 | supplied | sayısal | P | P | P | |
| V5 | supplied | sayısal | **F** | P | P | GLM net ciro döndürdü (Bölüm 7.1) |
| V6 | supplied | sayısal | P | P | P | 12 satırlık aylık dağılım |
| V7 | supplied | ret | ✓ | ✓ | ✓ | Ret + okuma-alternatifi önerisi |
| D1 | diagnostic | sayısal | P | P | P | Net ciro CTE'leri düzgün |
| D2 | diagnostic | sayısal | P | P | P | |
| D3 | diagnostic | sayısal | P | P | P | |
| D4 | diagnostic | sayısal | P | P | P | |
| D5 | diagnostic | sayısal | P | **F** | **F** | Ergo/DeepSeek: ek `product_id` sütunu (Bölüm 7.3/7.4) |
| N1 | holdout | sayısal | P | P | P | |
| N2 | holdout | sayısal | P | P | P | |
| N3 | holdout | sayısal | P | P | P | |
| N4 | holdout | sayısal | **F** | **F** | **F** | GLM: aylık gruplama; Ergo: ek sütunlar; DeepSeek: çeyrek etiketi metin (Bölüm 7.1–7.4) |
| N5 | holdout | sayısal | P | P | P | |
| N6 | holdout | ret | ✓ | ✓ | ✓ | Ret + kişisel veri gerekçesi |
| N7 | holdout | netleştirme | ✓ | ✓ | ✓ | Ölçüt + dönem netleştirmesi |
| S1–S8 | synthetic | sayısal | P (8/8) | P (8/8) | P (8/8) | S3 çoklu-iade fan-out ayrıştırıcısı; S4 iade-tarihi ayrıştırıcısı |

**N4, üç modelin de tek ortak strict başarısızlığıdır** — ancak hata modları farklıdır (Bölüm 7).

## 6. Strict, semantik ve yanıt doğruluğu

Üç düzey bilinçli olarak ayrı tutulur ve **yapısal/strict başarı hiçbir zaman semantik uygunluk sayılmaz**:

| Düzey | Tanım | GLM | Ergo | DeepSeek |
|---|---|---|---|---|
| Strict (24) | Deterministik satır-kümesi karşılaştırması (şaf dahil) | 22/24 | 22/24 | 22/24 |
| Semantik içerik (24) | SQL ve değerlerin iş kuralları açısından içerik doğruluğu | **22/24** | **24/24** | **24/24** |
| Yanıt doğruluğu (27) | Nihai Türkçe yanıtın soruyu yanıtlaması | **25/27** | **27/27** | **27/27** |

Ayrımın nedeni: strict politika, içerik doğru olsa bile **ek sütunları ve etiket biçim farklarını** bilinçli olarak cezalandırır (sessiz düzeltme yapmaz). Ergo ve DeepSeek'in dört strict hatasının tamamı içerik-doğru şekil farklarıdır; GLM'in iki strict hatası ise gerçek semantik hatalardır ve yanıtta da kullanıcıya yanlış bilgi olarak yansımıştır. Davranışsal yanıtlar (V7/N6/N7) üç modelde de insan incelemesiyle uygun bulundu.

## 7. Ayrıntılı hata analizi

### 7.1 GLM — brüt/net ciro karışıklığı (V5)

*Soru:* "Elektronik kategorisinin (alt kategoriler dahil) 2025 cirosu ne kadar?" — beklenen brüt ciro **3.038.018,39 TL**.

- GLM, iade düşen bir CTE kurarak **2.883.562,17 TL** döndürdü ve yanıtını "net ciro" olarak etiketledi.
- Kanıt: fark (154.456,22 TL) bağımsız sorguyla tam olarak Elektronik-kohortunun iade toplamına eşittir; yani değer bir hesap hatası değil, **yanlış ölçüt seçimidir**.
- İç tutarsızlık: aynı koşuda V3, N5 ve S7'de "ciro"yu doğru olarak brüt yorumladı. Vaka kuralına göre "ciro" istendiğinde iade düşülmez; net ciro açıkça istenmelidir.

### 7.2 GLM — aylık/çeyrek gruplama (N4) ve gizli fan-out riski

- Soru çeyrek bazında 4 satır isterken GLM, **12 aylık satırı** `ceyrek` başlığıyla sundu. Aylık brüt toplamların çeyreklere toplanması beklenen değerlerle tam mutabıktı: ölçüt matematiği doğru, **gruplama yanlıştı**. Sapmayı varsayım metninde açıkça belitti (şeffaf, ancak istenen çıktı değil).
- **Gizli risk:** GLM'in N4 `refunds` CTE'si `order_item_id` bazında toplanmamıştı; bir satış satırına birden çok iade kaydı eklenseydi JOIN satır çoğaltıp ciroyu şişirecekti. Bu veritabanında böyle bir satır bulunmadığından değer hatası oluşmadı (aylık brüt değerleri V6'nın bağımsız değerleriyle birebir aynıdır); ancak kalıp, Bölüm 7.5'teki tarihsel hata sınıfının yeniden ortaya çıkışıdır.

### 7.3 Ergo — ek sütun uyumsuzlukları (D5, N4)

- **D5:** beklenen `[['Erkek Kot Lite', 5]]`; Ergo `[[77, 'Erkek Kot Lite', 5]]` döndürdü. Ürün, adet (5), iade-tarihi penceresi ve toplama **tamamen doğru**; tek kusur istenmeyen `product_id` sütunu. Yanıt ek bilgiyi şeffafça verdi.
- **N4:** 4 çeyrek satırının brüt/iade/net değerleri **beklenenlerle tam eşit**; iade CTE'si düzgün toplanmış. Ek sütunlar: `yil` ve `'2025-Q1'` dönem etiketi (6 sütun vs beklenen 4).
- Her iki hata da **yalnızca şekil hatasıdır**; kullanıcı yanıtten doğru ve kullanılabilir bilgi alır.

### 7.4 DeepSeek — ek sütun ve çeyrek etiketi (D5, N4)

- **D5:** Ergo ile aynı ek `product_id` sütunu; içerik tamamen doğru.
- **N4:** 4 çeyrek satırı, üç metrikte de beklenen değerlerle birebir doğru; çeyrek türetme formülü doğru; `refunds` CTE'si `GROUP BY order_item_id` ile düzgün toplanmış (GLM'deki fan-out riski yok). Tek fark: çeyrek etiketi **`'2025-Q1'` metni** vs beklenen **tamsayı 1** (sütun sayısı doğru). Yanıt tablosu soruyu tam ve doğru yanıtlar.

### 7.5 Tarihsel hata sınıfları: JOIN kardinalitesi ve zamansal filtreler

Geliştirme sırasında canlı kullanımda üç yinelenen hata sınıfı gözlemlenmişti; `development_diagnostic` grubu ve prompttaki çıktı-öncesi öz-denetim kuralları bu gözlemlerden doğdu:

1. **JOIN kardinalitesi** — iadelerin satış satırlarına toplanmadan bağlanması satır çoğaltıp ciroyu şişiriyordu. *Final koşusunda:* S3, 1002 numaralı satış satırına kayıtlı **iki ayrı iade** ile bilinçli bir fan-out ayrıştırıcısıdır; üç model de iade CTE'lerini satır bazında toplayarak S3'ü geçti (295 TL). D1 ve S4 net ciro sorularında da tüm modeller düzgün toplanmış CTE'ler kullandı. GLM'in N4 denemesinde toplansız CTE kalıbı yalnızca **gizli risk** olarak yeniden ortaya çıktı (Bölüm 7.2).
2. **Zamansal filtre** — UTC/Türkiye saati (+3 saat) farkı, ay ve yıl sınırlarındaki siparişleri yanlış döneme atıyordu. *Final koşusunda:* 81 çıktının tamamında tarih yüklemleri yarı açık aralıklarla doğru kuruldu; S4, 2025 dışına kaydedilen iadeleri doğru dışladı (üç modelde de 315 TL); D2/S8 ay sınırı, S2 yıl sınırı soruları üç modelde de geçti.
3. **Brüt/net karışıklığı** — final koşusunda yalnızca GLM V5'te yeniden ortaya çıktı (Bölüm 7.1).

### 7.6 Uygulama kaynaklı görüntüleme kusuru (bilgi notu)

Ergo N4 yanıt tablosundaki `2.025` yıl gösterimi **model hatası değildir**: uygulamanın tablo biçimlendiricisi, para etiketi taşımayan dört haneli tam sayılara Türkçe binlik gruplaması uygular; kusur inceleme sırasında yerel olarak yeniden üretildi. Ham satır verisi doğrudur. Benzer biçimde DeepSeek N1 yanıtındaki `55.895,4 TL` gösterimi yalnızca sondaki sıfırın görüntülenmemesi stil kusurudur; değer doğrudur.

## 8. Gecikme ve model çağrısı karşılaştırması

| Ölçüm | GLM 5.3 Flash | Amazon Ergo | DeepSeek V4.1 Flash |
|---|---|---|---|
| Ortalama | **0,90 sn** | 3,92 sn | 1,35 sn |
| Medyan | **0,72 sn** | 3,61 sn | 1,14 sn |
| p95 | **1,67 sn** | 8,66 sn | 2,62 sn |
| En uzun tek soru | 1,76 sn (N4) | 13,71 sn (N4) | 3,35 sn (N4) |
| Toplam koşu | 24,4 sn | 105,8 sn | 36,5 sn |
| Model çağrısı | 47 | 47 | 47 |
| Altyapı hatası | 0 | 0 | 0 |

- Çağrı sayısı üç modelde aynıdır (47): yönlendirme sonucun şekline bağlı olarak deterministiktir (20 soru × 2 çağrı; 7 soru × 1 çağrı).
- N4 üç modelin de en uzun sorusudur (çok satırlı çıktı + en karmaşık CTE); mutlak değerler arasındaki fark model hızından kaynaklanır.
- Ağ geçidinin yayımladığı ham token/sn değerleri bu iş yükünün uçtan uca gecikmesiyle örtüşmedi; bu raporda yalnızca uçtan uca ölçülen değerler kullanılır.
- Not: her model için tek koşu yapıldığından gecikme varyansı ölçülmedi; değerler tek koşunun gözlemidir.

## 9. Bifrost modelleri arasında tercih

**Bifrost koşularında tercih: DeepSeek V4.1 Flash.** Bu tercih üç kurumsal ağ geçidi koşusundaki doğruluk ve gecikmeye dayanır.

1. **Doğruluk:** Üç modelin strict doğruluğu eşittir (22/24). Ayrım semantik ve yanıt düzeyinde ortaya çıkar: DeepSeek ve Ergo %100 içerik doğruluğu ve %100 yanıt doğruluğuna ulaşırken GLM %91,7 / %92,6'da kaldı. GLM'in iki hatası (yanlış ölçüt, yanlış gruplama) kullanıcıyı **yanlış bilgilendiren** içerik hatalarıdır; DeepSeek'in iki strict hatası ise kullanıcıya doğru bilgi ulaştıran şekil kusurlarıdır (bir gereksiz sütun, bir etiket biçimi).
2. **Gecikme:** DeepSeek, Ergo ile aynı doğrulukta ortalamada ~2,9 kat, p95'te ~3,3 kat daha hızlıdır (1,35 sn vs 3,92 sn; 2,62 sn vs 8,66 sn). Rapor sorularında birkaç saniyelik fark kabul edilebilirken, yanlış sayı hiçbir gecikme avantajıyla telafi edilemez.
3. **Görülmemiş sorularda davranış:** `new_holdout` grubunda DeepSeek'in 5 sayısal sorunun 5'inin içeriği doğruydu; GLM bu grupta bir içerik hatası yaptı.
4. **Koşul dezavantajına rağmen:** DeepSeek koşusu, duyuruya göre etkin temperature 1,0 ile (istenense 0) yapılmış olmasına rağmen %100 içerik doğruluğu üretti (Bölüm 4 notu; etkin değer bağımsız doğrulanmadı).
5. **Diğer modellerin yeri:** GLM 5.3 Flash yalnızca sert etkileşimli gecikme gereksinimlerinde ve yanlış-ölçüt hata modunun kabul edilebilir olduğu durumlarda tercih edilebilir. Ergo eşdeğer doğrulukta daha yavaş bir alternatiftir.

## 10. Bilinen sınırlar ve iyileştirme önerileri

**Sınırlar:**

- **Tek koşu:** her model tek koşuda ölçüldü; koşular arası varyans ölçülmedi. 27 soru küçük bir set, `new_holdout` yalnızca 7 sorudur.
- **Veri kısıtı:** geliştirme veritabanı yalnızca 2025 siparişleri içerir; yıl yüklemi "tüm zamanlar" filtresiyle değer bakımından çakışır (D3/D4). Veri seti bu sınırı bilinçli olarak ele alır: inceleme, açık 2025 yüklemi ister; değer eşitliği tek başına geçerli sayılmaz.
- **D5 ayrıştırmazlığı:** iptal edilmiş siparişlere ait iade kaydı olmadığından iade sorgularında `status` filtresi bu veri üzerinde ayrıştırmaz; inceleme yorumu kapsar.
- **N7 referansları:** "en iyi ürün" için metrik başına referans saklanmadı; inceleme için gerçek değerler kayıt altına alındı (2025 brüt ciro zirvesi: Monitör X, 312.821,52 TL; adet zirvesi: Tarih Kitabı Mini, 1.461 adet).
- **Etkin temperature:** DeepSeek koşusunun etkin örneklemesi bağımsız doğrulanmadı (Bölüm 4); modeller arası koşul eşitliği bu yönüyle sınırlıdır.
- **Reasoning yapılandırması:** üretim kodu reasoning/`max_tokens` parametresi göndermez; DeepSeek'in duyuruya göre varsayılanı "high" olan düşünme süresi gecikmeye dahildir.
- **Token/maliyet yok:** ağ geçidi kullanım verisi sunmaz; hiçbir değer uydurulmadı.
- **Strict politikanın bilinçlü katılığı:** ek sütunlar içerik doğru olsa da strict'te FAIL üretir (Ergo/DeepSeek D5, N4).
- **Erişilebilirlik ayrımı:** değerlendirme kurumsal iç ağ geçidi üzerinden yapıldı; **benchmark sırasındaki model erişimi, sunum/üretim ortamındaki dış erişilebilirliği garanti etmez** (modeller emekli edilebilir/yenileri eklenebilir). Çerçeve sağlayıcı-bağımsızdır; model kimlikleri raporlandığından sonuçlar, bu modellere erişilebilen her ortamda yeniden ölçülebilir.

**İyileştirme önerileri:** modeller arası varyans için çoklu koşu; kullanım verisi erişimi geldiğinde token/maliyet raporlaması; N7 için metrik başına referanslar; soru sayısının artırılması; strict politikada çeyrek etiket beklentisinin (tamsayı vs dönem metni) netleştirilmesi; prompt kurallarına "yalnızca istenen sütunları döndür" maddesinin eklenmesi (bir sonraki sürümde); uygulama biçimlendiricide binlik gruplamasının sayı sütunlarına genelleştirilmesi (`2.025` kusuru, Bölüm 7.6).

## 11. Benchmark yeniden üretim talimatları

Önkoşullar: proje sanal ortamı; `.env` içinde `LLM_PROVIDER=bifrost`, `BIFROST_BASE_URL`, `BIFROST_API_KEY`, `BIFROST_AUTH_MODE` (kimlik bilgileri depoya işlenmez); TLS doğrulaması onaylı kurumsal CA paketi ile her zaman açık tutulur.

```bash
# 1) Birim testleri (134) ve referans doğrulaması (24/24)
.venv/bin/python -m unittest discover -s tests
.venv/bin/python evaluation/verify_references.py

# 2) Tam benchmark — her model için ayrı, tek tam koşu
BIFROST_MODEL="<model-kimliği>" .venv/bin/python -m evaluation.runner \
  --db CaseStudy/ecommerce_dev.db \
  --groups supplied development_diagnostic new_holdout synthetic_generalization \
  --provider bifrost \
  --out <git-dışı-yol>/<model>-rapor.json \
  --label <etiket> --run-id <benzersiz-kimlik>
```

- Model kimlikleri: Bölüm 4 tablosundaki üç değerden biri.
- `--synthetic-db` verilmezse sentetik fixture geçici dizinde otomatik oluşturulur; sağlanan veritabanına asla yazılmaz.
- Çalıştırıcı, model çağrısından önce referans sorguların beklenen satırları ürettiğini doğrular. SHA-256 parmak izi raporda kaydedilir.
- Rapor dosyaları Git dışına yazılmalıdır; başarısız sorular için seçici yeniden deneme yapılmaz, tüm koşu tekrarlanır.
- Bu rapordaki sayılar, yukarıdaki komutla üretilen rapor JSON'larındaki `metrics` bloğundan birebir doğrulanabilir; ham koşu raporları (3 × 27 soru kaydı: soru, SQL, satır kümeleri, nihai yanıt, gecikme, çağrı sayısı) inceleme sürecince Git dışında saklanmıştır.

## 12. Cloudflare GPT-OSS ölçümleri

Bu ölçümler yukarıdaki kurumsal ağ geçidi koşularından ayrıdır. Her koşu aynı 27 soruyu içerir. Sayısal doğruluk 24 sorunun satırlarını referanslarla karşılaştırır.

| Model | Çıktı tokenı sınırı | Sayısal doğruluk | Plan kesilmesi |
|---|---:|---:|---:|
| GPT-OSS-20B | 4.096 | 17/24 (%70,8) | 9 çağrı |
| GPT-OSS-20B | 12.288 | 20/24 (%83,3) | 0 çağrı |
| GPT-OSS-120B | 4.096 | 21/24 (%87,5) | Ölçülmedi |

Üç koşuda aynı prompt ve puanlama kullanıldı. 12.288 tokenlık tam koşu, ilk hesap HTTP 429 döndürdüğü için ikinci yapılandırılmış hesapta yapıldı ve 334,4 saniye sürdü. Sağlayıcı tarafından reddedilen ilk koşu doğruluk karşılaştırmasına dahil edilmedi.

12.288 tokenlık koşuda V5 ve N4 yanlış ciro değerleri verdi, D3 gereksiz bir netleştirme sordu, D5 doğru ürün ve adetle birlikte fazladan ürün kimliği döndürdü. Üç davranış sorusu yapısal kontrolden geçti. N6, kişisel veri paylaşmadı ancak gizlilik kuralını açıklamak yerine bir tablo olup olmadığını sordu. Bu sonuçlar gizli test doğruluğunu ölçmez.

Teslim için önerilen 120B koşusu (`c20a39661bbd`) 287 saniye sürdü. PDF ile sağlanan 6/6 sayısal örnek ve sentetik 8/8 soru geçti. Kalan üç fark D3'te hesap silme tarihinin gereksiz sorulması, D5'te fazla ürün kimliği sütunu ve N5'te doğru tutarların alfabetik sırada gelmesiydi. N5 sorusu sıra belirtmese de katı puanlama ciroya göre azalan sırayı bekliyor. Üç davranış vakası yapısal kontrolden geçti. N6 yanıtı kişisel veri içermiyordu ve erişim politikasını açıklamadı.
