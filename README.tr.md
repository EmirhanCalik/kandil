# Kandil

[![CI](https://github.com/EmirhanCalik/kandil/actions/workflows/ci.yml/badge.svg)](https://github.com/EmirhanCalik/kandil/actions/workflows/ci.yml)

Kendi Windows bilgisayarında çalışan büyük bir dil modeli için sohbet penceresi. Dosya ve resim okur, resim çizer, fotoğraf değiştirir. İzin verirsen interneti, bir klasörü, Chrome'unu ya da fare ve klavyeyi kullanır.

[English](README.md)

Logo, verdiğin her izin için başka bir renkte yanar. Adı da buradan geliyor.

Bu, tek bir bilgisayar için yapılmış kişisel bir proje. Tek komutla kurulur, yaklaşık 40 GB indirir (çizimle birlikte 55 GB).

![Formüllü bir cevap](docs/sohbet.png)

![Bu bilgisayarda çizilmiş bir resim](docs/cizim.png)

## Özellikler

- **35B'lik modeli 8 GB ekran kartında çalıştırır.** Motor, modelin bir kısmını RAM'de tutar. RTX 4070 Laptop (8 GB) ve 64 GB RAM ile ölçülen: saniyede 47-61 token, açılıştan 14-23 saniye sonra hazır.
- **Sohbete dosya ekleme:** PDF, Word, Excel, PowerPoint, metin ve resim.
- **Resim çizme ve fotoğraf değiştirme:** kendi ekran kartında, başka şekilde yeniden çizdirme ile.
- **Dört izin**, her birinin kendi düğmesi var: internet, tek bir klasör, kendi Chrome'un, fare ve klavye.
- **Düşünme seviyesi:** kapalı, az, normal, en yüksek ya da seçimi modele bırak.
- Soruyu düzenleme, cevabı yeniden yazdırma, yarım cevabı sürdürme, sohbet sabitleme, sohbetlerin içinde arama, sohbeti dosyaya kaydetme, her sohbette geçerli istekler.
- Formül, tablo ve renkli kod. Koyu ve açık tema.
- Sayfa internetten hiçbir şey yüklemez. Python standart kütüphanesiyle yazılmış sunucu ve sade JavaScript, derleme adımı yok.

## İzin açmadan önce oku

Dördü de başta kapalıdır. Seçimin sonraki sohbette ve yeniden açılışta da geçerli kalır.

| Düğme | Model ne yapabilir |
| --- | --- |
| İnternet | Web'de arar, sayfaları hesaplarının olmadığı ayrı bir tarayıcıda açar. Arama sözcükleri [Exa](https://exa.ai) ve [Context7](https://context7.com)'ye gider. |
| Klasör | Tek bir klasördeki dosyaları okur, yazar, taşır, üzerine yazar (kullanıcı klasöründeki `Kandil`). |
| Chrome | Kendi Chrome'unu **açık hesaplarınla** kullanır. Chrome her bağlantıda sana sorar. |
| Windows | Fareyi oynatır, yazı yazar, program açar. Her tıklamada **sormaz**. `Esc` ya da durdurma düğmesi bitirir. |

Model hata yapar. Bir web sayfasında ya da dosyada ona emir vermeye çalışan yazılar da olabilir. Uygulama modele bunlara uymamasını söyler, ama bu bir garanti değildir, özellikle birkaç düğme birden açıkken. Chrome ya da Windows açıkken bilgisayarın başından ayrılma, önce banka gibi sayfaları kapat.

Sohbetler, dosyalar ve resimler bilgisayarında, `data/` klasöründe kalır. Uygulama günde bir kez bütün sohbetlerin bir kopyasını `Documents\Kandil yedek` klasörüne yazar ve son 14 kopyayı saklar, yani sildiğin bir sohbet orada bir süre daha durur. Klasörü `chat\settings.json` içindeki `backup` satırı belirler, satır yoksa yedek alınmaz. Sunucu yalnızca `127.0.0.1` adresini dinler.

## Gerekenler

| | En az | Önerilen | Denenen |
| --- | --- | --- | --- |
| Ekran kartı | 8 GB bellekli NVIDIA RTX 20, 30, 40 veya 50 serisi, örneğin RTX 2070, 3060 Ti, 3070, 4060, 5060 | 12 GB veya daha çok bellekli NVIDIA RTX, örneğin RTX 3060 12 GB, 4070, 5070, 3090, 4090 | RTX 4070 Laptop, 8 GB |
| NVIDIA sürücüsü | 580.65 | en yenisi | 617.42 |
| RAM | 32 GB (denenmedi) | 64 GB | 64 GB |
| İşlemci | AVX2 destekli 64 bit Intel veya AMD | 16 veya daha çok iş parçacığı | Core i9-13900HX |
| Boş disk alanı | 45 GB, SSD üzerinde | çizimle birlikte 61 GB, NVMe SSD üzerinde | NVMe SSD |
| Sistem | Windows 11 | Windows 11 | Windows 11 Pro |

- **Kandil yalnızca son sütundaki bilgisayarda denendi.** Kart serileri ve sürücü sürümü motorun kendi paketinden alındı. İlk iki sütunun kalanı tahmindir.
- **AMD ve Intel ekran kartları** bu kurulumla **çalışmaz**. 8 GB'tan az bellekli NVIDIA kartlar denenmedi.
- **Hız:** denenen laptopta saniyede 47 ile 61 token. RAM azaldıkça modelin daha büyük kısmı diskten okunur ve cevaplar yavaşlar: motoru yapanlar aynı kartta, 16 GB RAM ve biraz daha küçük bir model dosyasıyla (36 GB, buradaki 38 GB) saniyede 27 ile 31 token [ölçtü](https://github.com/AtomicBot-ai/atomic-engine/blob/8c8cc0af7e8c92f05922e3024f454c895c2de66e/README.md#benchmarks). Daha da küçük bir dosyayla 12 GB bellekli RTX 4070, laptop kartından yaklaşık iki kat hızlıydı.
- **İşlemcide 16'dan az iş parçacığı varsa** `engine.json` içinde `--threads` satırından sonraki sayıyı düşür, 15 olarak ayarlı.
- Programlar: [Python 3.13](https://www.python.org), [Node.js 24](https://nodejs.org) veya üstü, [uv](https://docs.astral.sh/uv/), Git, Chrome ya da Edge.

## Kurulum

Komutları PowerShell'de çalıştır.

1. Sende yoksa Python, Node.js, uv ve Git'i kur. Sonra **yeni** bir PowerShell penceresi aç.

   ```powershell
   "Python.Python.3.13", "OpenJS.NodeJS.LTS", "astral-sh.uv", "Git.Git" | ForEach-Object { winget install -e --id $_ }
   ```

2. Kodu al ve kurulumu başlat:

   ```powershell
   git clone https://github.com/EmirhanCalik/kandil
   cd kandil
   python tools\install.py
   ```

   Çizim, fare ve klavye aracı ve masaüstü kısayolu isteyip istemediğini sorar. Sonra motorları ve modeli indirir, her dosyayı yayımcısının verdiği kontrol koduyla karşılaştırır ve yerine koyar. Yarıda kalırsa, örneğin internet koparsa, aynı komutu yeniden çalıştır: kaldığı yerden sürer.

3. Kandil'i kısayolla ya da şu komutla başlat:

   ```powershell
   venv\Scripts\pythonw chat\app.py
   ```

`python tools\install.py --chat` yalnızca sohbeti, `--all` her şeyi kurar, ikisi de soru sormaz. Chrome düğmesi için bir adım daha gerekir: [Kendi Chrome'un](#kendi-chromeun).

Kandil, aynı modelin başka bir Q4_K_M sürümüyle yapıldı ve ölçüldü, bu yüzden yukarıdaki sayılar biraz değişebilir. Başka modeller için `engine.json` ve `chat\settings.json` dosyalarını değiştirmek gerekir.

<details>
<summary><b>Elle kurulum</b>, kurulum aracı olmadan aynı adımlar</summary>

1. Kodu, metin motorunun sunucusunu ve Python paketlerini al:

   ```powershell
   git clone https://github.com/EmirhanCalik/kandil
   cd kandil
   git clone --branch atomic-v0.1.66-r14 --depth 1 https://github.com/AtomicBot-ai/atomic-engine src
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   ```

2. Programları indir ve `.exe` dosyaları şu yerlere gelecek şekilde aç:

   | Program | İndirilecek | Yeri |
   | --- | --- | --- |
   | [Atomic Engine](https://github.com/AtomicBot-ai/atomic-engine/releases/tag/atomic-v0.1.66-r14) | `atomic-engine-0.1.66-windows-x86_64-cuda13.zip` | `engine\strata-poly.exe` |
   | [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13708), resimleri okur | `llama-b13708-bin-win-cuda-13.5-x64.zip` ve `cudart-llama-bin-win-cuda-13.5-x64.zip` | `llamacpp\llama-server.exe` |

3. Modeli [AtomicChat/Qwen4-35B-A3B-GGUF](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-GGUF) sayfasından `models\` klasörüne indir: `Qwen4-35B-A3B-AD-Q4_K_M-v2.gguf` ve `mmproj-Qwen4-35B-A3B-BF16.gguf`. Sonra içinden sözcük tablosunu (tokenizer) çıkar:

   ```powershell
   venv\Scripts\python src\terminal\tools\strata_tokenizer.py --gguf models\Qwen4-35B-A3B-AD-Q4_K_M-v2.gguf --out models
   ```

4. Ayar dosyalarını yazdır. Bu adım eksik kalan dosyaları da listeler:

   ```powershell
   venv\Scripts\python tools\prepare.py
   ```

5. Başlat. Masaüstü kısayolu için aynı iki yolu tam haliyle kullan.

   ```powershell
   venv\Scripts\pythonw chat\app.py
   ```

**Çizim (isteğe bağlı).** [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp/releases/tag/master-1307-0a45f1e) sayfasındaki `sd-master-0a45f1e-bin-win-cuda12-x64.zip` ve `cudart-sd-bin-win-cu12-x64.zip` dosyalarını `drawing\bin` içine aç, şu dosyaları `drawing\models` içine koy. Bunlar yoksa uygulama çizimi gizler.

| Dosya | Kaynak |
| --- | --- |
| `z_image_turbo-Q6_K.gguf` | [leejet/Z-Image-Turbo-GGUF](https://huggingface.co/leejet/Z-Image-Turbo-GGUF) |
| `Qwen3-4B-Instruct-2507-Q6_K.gguf` | [unsloth/Qwen3-4B-Instruct-2507-GGUF](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF) |
| `ae.safetensors`, `split_files/vae` klasöründe | [Comfy-Org/Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo) |
| `flux-2-klein-4b-Q8_0.gguf` (fotoğraf değiştirme) | [leejet/FLUX.2-klein-4B-GGUF](https://huggingface.co/leejet/FLUX.2-klein-4B-GGUF) |
| `flux2-vae.safetensors` (fotoğraf değiştirme), `split_files/vae` klasöründe | [Comfy-Org/Flux-2-Klein-4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B) |

**Fare ve klavye (isteğe bağlı).** [windows-mcp](https://github.com/CursorTouch/Windows-MCP) kendi ortamına kurulur:

```powershell
python -m venv winmcp
winmcp\Scripts\python -m pip install windows-mcp==0.8.5
```

</details>

### Kendi Chrome'un

[Playwright Extension](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm) eklentisini Chrome'un ilk profiline kur. Token'ını ayarlama: token yokken Chrome her seferinde sana sorar.

İnternet, klasör ve Chrome araçları ilk kullanımda `uvx` ve `npx` ile indirilir.

## Nasıl çalışır

| Bölüm | Görevi |
| --- | --- |
| `chat/app.py` | Sunucuyu, modeli ve pencereyi başlatır |
| `chat/server.py`, `chat/agent.py` | Sayfanın istekleri, bir cevap ve kullandığı araçlar |
| `chat/engine.py` | Aynı anda tek model programı çalıştırır: metin için Atomic Engine, resim için llama.cpp |
| `chat/computer.py`, `chat/pointer.py` | Fare ve klavye, görünür imleç ve `Esc` |
| `chat/drawing.py` | Çizim. İkisi birden belleğe sığmadığı için sohbet modeli bu sırada kapanır |
| `tools/mcp_filter.py` | Bir [MCP](https://modelcontextprotocol.io) sunucusunun yalnızca listedeki araçlarını geçirir |

## Sınırlar

- Çizilen resimlerdeki yazılar, özellikle Türkçe olanlar, sık sık yanlış çıkar.
- Resim eklenmiş bir sohbet daha yavaş motorda kalır.
- Fotoğraf değiştirirken renkler kayabilir. İnsanları soymaya ya da cinselleştirmeye yönelik istekler reddedilir.

## Testler

Sahte bir modelle çalışırlar, gerçek model ya da ekran kartı gerekmez.

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
cd chat
npm ci
npm run verify   # kod denetimi ve birim testleri
npm run e2e      # tarayıcı testleri, Chrome gerekir
```

## Lisans

[MIT](LICENSE). Bu depodaki kütüphane ve yazı tipleri kendi lisanslarını korur: [THIRD-PARTY.md](THIRD-PARTY.md). Motorlar ve modeller depoda yoktur, onların da kendi lisansları var. Kandil'in bunları yapanlarla bir bağı yoktur.
