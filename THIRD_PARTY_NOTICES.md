# Third-Party Notices

## Project License

Original PAWS AI source code is licensed under the **Apache License, Version 2.0** (see [LICENSE](LICENSE)), `Copyright 2026 Kiran Sindagi`.

Apache License 2.0 applies only to material owned by or appropriately licensed for distribution by the PAWS AI project. It does **not** relicense third-party libraries, models, textures, or other assets listed below. Each third-party component retains its original license and notices.

---

## 1. Bundled Third-Party Libraries (Shipped in Distribution)

### Three.js (`0.187.0`)

- **Bundled artifact:** `src/paws_ai/pet/rendering/web/scene.bundle.js` (IIFE bundle built from `src/paws_ai/pet/rendering/web/scene.js`)
- **Declared in:** `src/paws_ai/pet/rendering/package.json`
- **License:** MIT License
- **Source notice:** `src/paws_ai/pet/rendering/node_modules/three/LICENSE`

```text
The MIT License

Copyright © 2010-2026 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

---

## 2. Bundled Third-Party Assets (Shipped in Distribution)

### 3D Cat Model (`assets/pet/cat.glb`)

- **Wheel location:** `share/paws_ai/assets/pet/cat.glb` (with `share/paws_ai/assets/pet/LICENSE.txt`)
- **Origin:** *Cute Pets & Wildlife FREE Sample* by **Vuena** (byte-for-byte identical to `assets/pet_candidates/vuena-free-sample/GLB/animal_cat.glb`, `958,452` bytes, SHA-256 `f7fd289ba4c23159a1aff9714afb675b4b36a88623034525a6955853c17db045`)
- **License:** CC0 1.0 Universal (Public Domain Dedication)
- **Full notice:** preserved verbatim in [assets/pet/LICENSE.txt](assets/pet/LICENSE.txt)

> **Scope note:** Vuena's CC0 1.0 waiver applies **only** to the files in the *Cute Pets & Wildlife FREE Sample* archive (cat, fox, owl). The full commercial pack *Cute Pets & Wildlife* is licensed separately.

---

## 3. Project Branding Assets (Shipped in Distribution)

### Official PAWS AI Logo (`assets/branding/paws-ai-logo.png`)

- **Wheel location:** `share/paws_ai/assets/branding/paws-ai-logo.png`
- **Details:** `1024×1024` RGB PNG (`340,405` bytes, SHA-256 `b96d69a1a8981f5a3c6f5108d8b4a89733ee09666eed8d2e7896dbbd2502542b`)
- **Origin:** Supplied directly by the project owner (`Copyright 2026 Kiran Sindagi`)
- **Usage note:** Distributed as part of the PAWS AI project repository and application branding. This logo identifies the PAWS AI project and should not be used to imply endorsement of derivative or unrelated products.

---

## 4. Non-Distributed Local Candidate & Backup Files (`assets/pet_candidates/` — Excluded from Public Git & Wheels)

These files are kept **only locally on disk** (ignored via `.gitignore` and backed up externally outside the repository) for historical comparison. They are **not referenced by production source code**, **removed from the public Git history**, and **excluded from built wheels** (`26` files, `10,613,931` bytes / `10.12 MiB` total).

| Subpath | Files | Bytes | Provenance / License Status | Notes |
| --- | ---: | ---: | --- | --- |
| `vuena-free-sample/` | 11 | 3,696,808 | **CC0 1.0 Universal** (`LICENSE.txt` present) | Sample archive by Vuena (`animal_cat.glb`, `animal_fox.glb`, `animal_owl.glb` + textures). Source of production `assets/pet/cat.glb`. |
| `vuena-cute-pets-wildlife-v4.0.1-free-sample.zip` | 1 | 4,655,836 | **Unreviewed archive** | Original sample zip; not extracted during audit to verify whether extra files exist beyond `vuena-free-sample/`. |
| `gobkit-vol8/` | 4 | 117,820 | **CC0 1.0 Universal** (`LICENSE.txt`, `README.txt` present) | Gobkit Free Animal Pack Vol. 8 (`https://gobkit.com`: `Chimpanzee.glb`, `Texture001.png`). |
| `gobkit-free-animal-pack-vol-8.zip` | 1 | 507,983 | **Unreviewed archive** | Original Vol. 8 zip; not extracted during audit. |
| `gobkit-vol6/Proboscismonkey.glb` | 1 | 102,756 | **Unverified provenance** | No `LICENSE.txt` or `README.txt` alongside the GLB. Do not ship or claim ownership. |
| `production-backup/` | 5 | 1,504,047 | **Historical backup** | Legacy `pet_widget.py`, `renderer.py`, `scene.js`, `README.md`, and older `scene.bundle.js` (contains bundled Three.js). Not shipped. |
| `comparison-report.md`, `evaluation.html`, `evaluation.js` | 3 | 28,681 | **Project-authored evaluation files** | Local pet comparison harness. Not shipped. |

---

## 5. Runtime, Optional & Build Dependencies (Not Vendored in Wheel)

The following license metadata was verified directly from installed package metadata (`importlib.metadata` / `node_modules`) in the local Python 3.12 development environment on 2026-12-20. These dependencies are installed separately by users or developers and are not vendored inside the PAWS AI wheel.

### Core Runtime Dependencies

| Package | Installed Version | Verified License Metadata | Notes |
| --- | --- | --- | --- |
| `PySide6` (`PySide6-Essentials`, `PySide6-Addons`, `shiboken6`) | `6.12.1` | `LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only` | Installed dynamically via pip; subject to Qt for Python LGPL/GPL/commercial licensing obligations if redistributed in a standalone bundle. |
| `pynput` | `1.8.2` | `LGPLv3` | Installed dynamically via pip; subject to LGPLv3 obligations if redistributed in a standalone bundle. |
| `numpy` | `1.26.4` | BSD License (`Copyright (c) 2005-2023, NumPy Developers.`) | Installed via pip. |

### Optional `[monitoring]` Dependencies

| Package | Installed Version | Verified License Metadata | Notes |
| --- | --- | --- | --- |
| `mss` | `10.2.0` | MIT License | Optional screen capture dependency. |
| `opencv-contrib-python` | `4.10.0.84` | Apache 2.0 | Optional image processing dependency. |
| `paddlepaddle` | `3.3.1` | Apache Software License | Optional OCR runtime dependency. |
| `paddleocr` | `3.8.0` | Apache License 2.0 | Optional OCR dependency; downloads PaddleOCR models separately on first use. |
| `pywin32` | `312` | PSF (`Python Software Foundation License`) | Windows-only optional monitoring dependency. |

### Development & Build Tools (Not Shipped)

| Tool | Installed Version | Verified License Metadata | Notes |
| --- | --- | --- | --- |
| `pytest` | `9.2.0` | `MIT` | Test runner only. |
| `pytest-qt` | `4.5.0` | `MIT` | Qt test plugin only. |
| `ruff` | `0.17.8` | `MIT` | Linter/formatter only. |
| `mypy` | `2.5.0` | `MIT` | Type checker only. |
| `types-setuptools` | *(not installed in local venv)* | Verify upstream (`pyproject.toml` lists `types-setuptools>=75,<76` under `[dev]`) | Dev-only type stubs. |
| `esbuild` | `0.28.2` | `MIT` | JS bundler used to generate `scene.bundle.js`; not shipped. |

> **Note:** PaddleOCR and any user-selected local/cloud AI models (Ollama, LM Studio, llama.cpp, OpenAI, NVIDIA NIM, Google Gemini) are downloaded or accessed independently by the user and are governed by their respective publishers' licenses and terms of service.
