# Kuzey Market raporlama asistanı

CLI, Türkçe soruyu ve izin verilen SQLite şemasını seçtiğiniz modele gönderir. Model bir SQL sorgusu, netleştirme sorusu veya ret cevabı üretir. Sorgu seçilen veritabanında yerel olarak çalışır. Türkçe özet için sonuç satırları, soru ve SQL aynı sağlayıcıya gönderilir.

## Kurulum

Python 3.11 veya üzeriyle proje kökünde çalıştırın.
Vakayla verilen `ecommerce_dev.db` ve `sample_questions.json` dosyalarını
`CaseStudy/` klasörüne yerleştirin. Başka bir konum kullanırsanız komutlarda
`--db` ve `--batch` yollarını güncelleyin.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

### Model sağlayıcısı

İlk kurulumda `.env.example` dosyasını `.env` olarak kopyalayıp Cloudflare hesap
kimliğinizi ve API tokenınızı girin. Mevcut bir `.env` dosyanız varsa ayarları
o dosyada güncelleyin.

Projenin `.env` dosyasında veya ortamda `LLM_PROVIDER` ayarlanabilir. Öncelik sırası komut satırındaki `--provider`, ortam değişkeni, ardından `.env` değeridir. Seçim yapılmazsa Cloudflare kullanılır.

| Sağlayıcı | Gerekli ayarlar | Model ve adres |
|---|---|---|
| `cloudflare` | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | `CLOUDFLARE_MODEL` varsayılanı `@cf/zai-org/glm-4.7-flash` |
| `openai` | `OPENAI_API_KEY` | `OPENAI_MODEL` varsayılanı `gpt-4.1-mini` |
| `vllm` | `VLLM_MODEL` | `VLLM_BASE_URL` varsayılanı `http://127.0.0.1:8000/v1`. Sunucu anahtar istiyorsa `VLLM_API_KEY` kullanılır. |
| `bifrost` | `BIFROST_BASE_URL`, `BIFROST_MODEL`, `BIFROST_API_KEY` | `BIFROST_AUTH_MODE`: `bearer` (varsayılan) veya `virtual_key` |

Bifrost, OpenAI uyumlu bir ağ geçididir. `BIFROST_BASE_URL` değerine ağ geçidinin `/v1` adresini, `BIFROST_MODEL` değerine `/v1/models` listesindeki model kimliğini yazın. `bearer` modu `Authorization: Bearer` başlığı, `virtual_key` modu `x-bf-vk` başlığı kullanır. TLS doğrulaması kapatılmaz.

Ağ geçidi özel bir sertifika yetkilisi (CA) kullanıyorsa, onaylanmış CA paketini `SSL_CERT_FILE` ortam değişkeniyle belirtin. httpx bu değişkeni destekler ve doğrulama her zaman açık kalır. Paket, birleştirilmiş bir PEM dosyası olmalıdır: genel CA'ları içeren paketin sonuna kurumsal kök sertifikayı ekleyin. Sertifika dosyasını ve içeriğini depoya koymayın.

```dotenv
LLM_PROVIDER=bifrost
BIFROST_BASE_URL=https://<bifrost-host>/v1
BIFROST_MODEL=<model-kimligi>
BIFROST_API_KEY=<gizli-anahtar>
BIFROST_AUTH_MODE=bearer
```

vLLM için çalışan bir sohbet modeli sunucusu gerekir. `VLLM_MODEL` değerini sunucunun `/v1/models` listesindeki model kimliğine ayarlayın. Seçilen model ve sunucu, Chat Completions üzerinden `response_format={"type":"json_object"}` isteklerini desteklemelidir. [vLLM sunucu belgeleri](https://docs.vllm.ai/en/stable/serving/openai_compatible_server/) · [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat/create)

```powershell
.venv\Scripts\python ask.py --db CaseStudy/ecommerce_dev.db --question "Şu anda satışta kaç ürün var?"
.venv\Scripts\python ask.py --provider openai --db CaseStudy/ecommerce_dev.db --question "Şu anda satışta kaç ürün var?"
.venv\Scripts\python ask.py --provider vllm --db CaseStudy/ecommerce_dev.db --question "Şu anda satışta kaç ürün var?"
.venv\Scripts\python ask.py --provider bifrost --db CaseStudy/ecommerce_dev.db --question "Şu anda satışta kaç ürün var?"
.venv\Scripts\python ask.py --db CaseStudy/ecommerce_dev.db --batch CaseStudy/sample_questions.json --out results.json
```

## İstek nasıl işlenir?

Cloudflare çağrılarında çıktı tokenı sınırını değiştirmek için `CLOUDFLARE_MAX_TOKENS` ayarlanabilir. Örneğin PowerShell'de `$env:CLOUDFLARE_MAX_TOKENS = '4096'`. Değer boş bırakıldığında sağlayıcının varsayılanı kullanılır.

1. `kuzey/schema.py` seçilen SQLite dosyasındaki sütun ve yabancı anahtarları okur. Modele verilen alanlar, sorgu yürütücüsünün izin listesiyle sınırlıdır.
2. `kuzey/assistant.py` iş kurallarını ve şemayı soruyla birlikte modele iletir. Modelin JSON cevabı tek bir `sql` veya `answer` alanı içermelidir.
3. Netleştirme veya ret cevabı doğrudan gösterilir. SQL önerisi `database.run_report_query()` ile çalıştırılır. Varsayılan sınırlar 500 satır ve 3 saniyedir. SQL hatasında bir düzeltme denenir. Yetki reddinde işlem durur.
4. Tek soru ve toplu çalıştırma aynı akışı kullanır. Toplu çıktıda SQL ve satırlar yerel sorgudan alınır.

## Yerel doğrulama

```powershell
.venv\Scripts\python -m unittest discover -s tests
```

Testler yerel geliştirme veritabanını kullanır. Model cevapları sabittir. Toplu çalıştırmada `--out` için veritabanı ve soru dosyasından farklı bir yol kullanın.

## Değerlendirme

Gizli değerlendirme için önerilen yapılandırma Cloudflare Workers AI üzerinde
`@cf/openai/gpt-oss-120b` ve 4.096 çıktı tokenıdır. `.env.example` bu modeli ve
bütçeyi içerir. Aynı koşuyu tekrarlamak için:

```powershell
$env:CLOUDFLARE_MODEL = '@cf/openai/gpt-oss-120b'
$env:CLOUDFLARE_MAX_TOKENS = '4096'
.venv\Scripts\python -m evaluation.runner --db CaseStudy/ecommerce_dev.db --provider cloudflare --out gpt-oss-120b.results.json
```

Bu koşuda 24 sayısal sorudan 21'i geçti. PDF'deki altı sayısal örnek ve sekiz
sentetik vaka başarılıydı. Kalan farklar gereksiz bir netleştirme sorusu, fazladan
bir sonuç sütunu ve kategori listesinin sıralamasıydı. Sağlayıcı sınırları modeli
çalıştırmayı engellerse koşuyu ayrı değerlendirin.

[Değerlendirme raporu](docs/EVALUATION.md) · [Oracle tasarım notu](docs/ORACLE_DESIGN_NOTE.md)

[Workers AI model kartı](https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/) · [Model lisansı](https://huggingface.co/zai-org/GLM-4.7-Flash)
