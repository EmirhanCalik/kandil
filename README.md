# Kandil

[![CI](https://github.com/EmirhanCalik/kandil/actions/workflows/ci.yml/badge.svg)](https://github.com/EmirhanCalik/kandil/actions/workflows/ci.yml)

A chat window for a large language model that runs on your own Windows computer. It reads files and pictures, draws, changes photos and, if you allow it, uses the internet, a folder, your Chrome, or the mouse and keyboard.

[Türkçe](README.tr.md)

*Kandil* is the Turkish word for an oil lamp. The logo lights up in a different colour for each permission you give.

**The interface is in Turkish only.** This is a personal project made for one computer. One command sets it up, with about 40 GB of downloads (55 GB with drawing).

![An answer with a formula](docs/sohbet.png)

![A picture drawn on this computer](docs/cizim.png)

## Features

- **Runs a 35B model on an 8 GB graphics card.** The engine keeps part of the model in main memory. Measured on an RTX 4070 Laptop (8 GB) with 64 GB RAM: 47 to 61 tokens per second, ready 14 to 23 seconds after start.
- **Files in the chat:** PDF, Word, Excel, PowerPoint, text and pictures.
- **Drawing and photo changes** on your own graphics card, with "draw again" in another shape.
- **Four permissions**, each with its own switch: internet, one folder, your own Chrome, mouse and keyboard.
- **Thinking levels:** off, low, normal, highest, or let the model choose.
- Edit a question, rewrite an answer, continue a cut answer, pin chats, search inside chats, save a chat as a file, standing wishes for every chat.
- Formulas, tables and highlighted code. Dark and light theme.
- The page loads nothing from the internet. Python standard library server and plain JavaScript, no build step.

## Read this before you switch on a permission

All four are off at first. Your choice stays on for the next chat and after a restart.

| Switch | What the model can do |
| --- | --- |
| İnternet | Search the web and open pages in a separate browser without your accounts. Search words go to [Exa](https://exa.ai) and [Context7](https://context7.com). |
| Klasör | Read, write, move and overwrite files in one folder (`Kandil` in your user folder). |
| Chrome | Use your own Chrome **with your signed-in accounts**. Chrome asks you to allow each connection. |
| Windows | Move the mouse, type and open programs. It does **not** ask before each click. `Esc` or the stop button ends it. |

A model makes mistakes, and a web page or file can contain text that tries to give it orders. The app tells the model to ignore such orders, but that is not a guarantee, least of all with several switches on. Do not leave the computer alone while Chrome or Windows is on, and close pages such as online banking first.

Chats, files and pictures stay on your computer in `data/`. Once a day the app also writes a copy of all chats to `Documents\Kandil yedek` and keeps the last 14, so a deleted chat stays in there for a while. `backup` in `chat\settings.json` changes the folder; without that line there are no copies. The server only listens on `127.0.0.1`.

## Requirements

| | Minimum | Recommended | Tested on |
| --- | --- | --- | --- |
| Graphics card | NVIDIA RTX 20, 30, 40 or 50 series with 8 GB, for example RTX 2070, 3060 Ti, 3070, 4060, 5060 | NVIDIA RTX with 12 GB or more, for example RTX 3060 12 GB, 4070, 5070, 3090, 4090 | RTX 4070 Laptop, 8 GB |
| NVIDIA driver | 580.65 | the latest | 617.42 |
| RAM | 32 GB (not tested) | 64 GB | 64 GB |
| Processor | 64-bit Intel or AMD with AVX2 | 16 threads or more | Core i9-13900HX |
| Free disk space | 45 GB, on an SSD | 61 GB with drawing, on an NVMe SSD | NVMe SSD |
| System | Windows 11 | Windows 11 | Windows 11 Pro |

- **Only the last column was tested with Kandil.** The card series and the driver come from the engine's own package. The rest of the first two columns is an estimate.
- **AMD and Intel graphics cards do not work** with this setup. NVIDIA cards with less than 8 GB were not tried.
- **Speed:** 47 to 61 tokens per second on the tested laptop. With less RAM, more of the model is read from the disk and answers get slower: the engine's authors [measured](https://github.com/AtomicBot-ai/atomic-engine/blob/8c8cc0af7e8c92f05922e3024f454c895c2de66e/README.md#benchmarks) 27 to 31 tokens per second on the same card with 16 GB RAM and a slightly smaller model file (36 GB, here 38 GB). With a smaller file still, an RTX 4070 with 12 GB was about twice as fast as the laptop card.
- **Fewer than 16 processor threads:** lower the number after `--threads` in `engine.json`, it is set to 15.
- Programs: [Python 3.13](https://www.python.org), [Node.js 24](https://nodejs.org) or later, [uv](https://docs.astral.sh/uv/), Git, and Chrome or Edge.

## Setup

Run the commands in PowerShell.

1. Install Python, Node.js, uv and Git, if you do not have them. Then open a **new** PowerShell window.

   ```powershell
   "Python.Python.3.13", "OpenJS.NodeJS.LTS", "astral-sh.uv", "Git.Git" | ForEach-Object { winget install -e --id $_ }
   ```

2. Get the code and start the setup:

   ```powershell
   git clone https://github.com/EmirhanCalik/kandil
   cd kandil
   python tools\install.py
   ```

   It asks whether you also want drawing, the mouse and keyboard tool and a desktop shortcut. Then it downloads the engines and the model, checks every file against its publisher's checksum, and puts everything in its place. If it stops, for example because the internet is gone, run the same command again: it goes on where it stopped.

3. Start Kandil with the shortcut, or with:

   ```powershell
   venv\Scripts\pythonw chat\app.py
   ```

The setup asks its questions in Turkish on a Turkish Windows, otherwise in English. `python tools\install.py --chat` installs only the chat, `--all` everything, both without questions. The Chrome switch needs one more step, see [Your own Chrome](#your-own-chrome).

Kandil was built and measured with another Q4_K_M build of the same model, so the numbers above can differ a little. Other models need changes in `engine.json` and `chat\settings.json`.

<details>
<summary><b>Setup by hand</b>, the same steps without the setup tool</summary>

1. Get the code, the text engine's server and the Python packages:

   ```powershell
   git clone https://github.com/EmirhanCalik/kandil
   cd kandil
   git clone --branch atomic-v0.1.66-r14 --depth 1 https://github.com/AtomicBot-ai/atomic-engine src
   python -m venv venv
   venv\Scripts\python -m pip install -r requirements.txt
   ```

2. Download the programs and unpack them so that the `.exe` files are at these places:

   | Program | Download | Place |
   | --- | --- | --- |
   | [Atomic Engine](https://github.com/AtomicBot-ai/atomic-engine/releases/tag/atomic-v0.1.66-r14) | `atomic-engine-0.1.66-windows-x86_64-cuda13.zip` | `engine\strata-poly.exe` |
   | [llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13708), reads pictures | `llama-b13708-bin-win-cuda-13.5-x64.zip` and `cudart-llama-bin-win-cuda-13.5-x64.zip` | `llamacpp\llama-server.exe` |

3. Download the model into `models\` from [AtomicChat/Qwen4-35B-A3B-GGUF](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-GGUF): `Qwen4-35B-A3B-AD-Q4_K_M-v2.gguf` and `mmproj-Qwen4-35B-A3B-BF16.gguf`. Then take the tokenizer out of it:

   ```powershell
   venv\Scripts\python src\terminal\tools\strata_tokenizer.py --gguf models\Qwen4-35B-A3B-AD-Q4_K_M-v2.gguf --out models
   ```

4. Write the settings. This also lists every file that is still missing:

   ```powershell
   venv\Scripts\python tools\prepare.py
   ```

5. Start it. For a desktop shortcut, use the same two paths in full.

   ```powershell
   venv\Scripts\pythonw chat\app.py
   ```

**Drawing (optional).** Unpack `sd-master-0a45f1e-bin-win-cuda12-x64.zip` and `cudart-sd-bin-win-cu12-x64.zip` from [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp/releases/tag/master-1307-0a45f1e) into `drawing\bin`, and put these files into `drawing\models`. Without them the app hides drawing.

| File | From |
| --- | --- |
| `z_image_turbo-Q6_K.gguf` | [leejet/Z-Image-Turbo-GGUF](https://huggingface.co/leejet/Z-Image-Turbo-GGUF) |
| `Qwen3-4B-Instruct-2507-Q6_K.gguf` | [unsloth/Qwen3-4B-Instruct-2507-GGUF](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF) |
| `ae.safetensors`, in the folder `split_files/vae` | [Comfy-Org/Z-Image-Turbo](https://huggingface.co/Comfy-Org/Z-Image-Turbo) |
| `flux-2-klein-4b-Q8_0.gguf` (photo changes) | [leejet/FLUX.2-klein-4B-GGUF](https://huggingface.co/leejet/FLUX.2-klein-4B-GGUF) |
| `flux2-vae.safetensors` (photo changes), in the folder `split_files/vae` | [Comfy-Org/Flux-2-Klein-4B](https://huggingface.co/Comfy-Org/Flux-2-Klein-4B) |

**Mouse and keyboard (optional).** [windows-mcp](https://github.com/CursorTouch/Windows-MCP) gets its own environment:

```powershell
python -m venv winmcp
winmcp\Scripts\python -m pip install windows-mcp==0.8.5
```

</details>

### Your own Chrome

Install the [Playwright Extension](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm) in Chrome's first profile. Do not set its token: without it, Chrome asks you every time.

The tool servers for internet, folder and Chrome are downloaded by `uvx` and `npx` at their first use.

## How it works

| Part | Task |
| --- | --- |
| `chat/app.py` | Starts the server, the model and the window |
| `chat/server.py`, `chat/agent.py` | The page's requests, and one answer with its tools |
| `chat/engine.py` | Runs one model program at a time: Atomic Engine for text, llama.cpp for pictures |
| `chat/computer.py`, `chat/pointer.py` | Mouse and keyboard, with a visible pointer and `Esc` |
| `chat/drawing.py` | Drawing. The chat model closes meanwhile, because both do not fit in memory |
| `tools/mcp_filter.py` | Lets only listed tools of an [MCP](https://modelcontextprotocol.io) server through |

## Limits

- Words inside drawn pictures are often misspelled, above all in Turkish.
- A chat with an attached picture stays on the slower engine.
- Changing photos can shift their colours. Requests to undress or sexualise people are refused.

## Tests

They use a fake model, so they need neither the model nor a graphics card.

```powershell
venv\Scripts\python -m pip install -r requirements-dev.txt
cd chat
npm ci
npm run verify   # lint and unit tests
npm run e2e      # browser tests, needs Chrome
```

## Licence

[MIT](LICENSE). Libraries and fonts in this repository keep their own licences: [THIRD-PARTY.md](THIRD-PARTY.md). Engines and models are not included and have their own licences too. Kandil is not connected with the makers of any of them.
