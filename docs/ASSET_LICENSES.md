# Third-Party Asset License Audit

Status: **updated for release gate (2026-12-20)**. Verified via working-tree file inspection, SHA-256 comparison, `importlib.metadata`, and built-wheel inspection. See root [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) for full license texts and Python/JS dependency metadata.

| Path | Used by app | License found | Evidence | Release status |
| --- | --- | --- | --- | --- |
| `assets/branding/paws-ai-logo.png` | Yes (official logo: README, dashboard nav rail, About card, window icon) | Owner-supplied official project branding (`Copyright 2026 Kiran Sindagi`) | Added verbatim from project owner (`1024×1024` RGB PNG, `340,405` B) | Bundled in wheel at `share/paws_ai/assets/branding/paws-ai-logo.png`. |
| `assets/pet/cat.glb` | Yes (production pet) | CC0 1.0 Universal | `assets/pet/LICENSE.txt`; byte-for-byte SHA-256 match with `vuena-free-sample/GLB/animal_cat.glb` (`958,452` B) | Cleared. Attribution not required. Keep `LICENSE.txt` with the asset. |
| `assets/monkey/monkey.glb` | Removed | **None found** | No longer tracked in Git or on disk | Removed from production repo. |
| `assets/monkey/monkey_idle.png` | Removed | **None found** | Deleted from Git and disk; obsolete test replaced | Removed from production repo. |
| `assets/pet_candidates/vuena-free-sample/` | No (candidate, `11` files, `3,696,808` B) | CC0 1.0 Universal (sample archive) | `LICENSE.txt`, `README.txt` | Cleared if shipped. Excluded from wheel. |
| `assets/pet_candidates/gobkit-vol8/` | No (candidate, `4` files, `117,820` B) | CC0 1.0 Universal | `LICENSE.txt`, `README.txt` (Gobkit — `https://gobkit.com`) | Cleared if shipped. Excluded from wheel. |
| `assets/pet_candidates/gobkit-vol6/Proboscismonkey.glb` | No (candidate, `1` file, `102,756` B) | **None found** | Only a GLB file present; no `LICENSE.txt` or `README.txt` | **Unverified.** Excluded from wheel. Do not ship or claim ownership. |
| `assets/pet_candidates/*.zip` (`2` files, `5,163,819` B) | No (backup archives) | Archive contents not extracted | `vuena-cute-pets-wildlife-v4.0.1-free-sample.zip` (`4,655,836` B), `gobkit-free-animal-pack-vol-8.zip` (`507,983` B) | **Unreviewed.** Excluded from wheel. Decide whether to keep in public Git repo. |
| `assets/pet_candidates/production-backup/` | No (backup, `5` files, `1,504,047` B) | Legacy backup (contains bundled Three.js) | Has its own `README.md` | Keep as local backup or relocate outside repo. Excluded from wheel. |
| `assets/pet_candidates/{comparison-report.md,evaluation.html,evaluation.js}` | No (evaluation harness, `3` files, `28,681` B) | Project-authored | Local comparison tools | Internal only. Excluded from wheel. |
| `src/paws_ai/pet/rendering/web/scene.bundle.js` | Yes | Three.js `0.187.0` (MIT License) | Bundled from `node_modules/three`; exact MIT license text copied into `THIRD_PARTY_NOTICES.md` | **Cleared.** Full MIT notice bundled in wheel `dist-info/licenses/THIRD_PARTY_NOTICES.md`. |

Total `assets/pet_candidates/`: **`26` files, `10,613,931` bytes (`10.12 MiB`)**, zero references in `src/`, **gitignored & removed from public Git history** (preserved locally and in external backup), excluded from built wheels.

## Resolved items

1. **Root project license:** Adopted **Apache License 2.0** (`Copyright 2026 Kiran Sindagi`) in root [LICENSE](../LICENSE), with PEP 639 `license = "Apache-2.0"` and `license-files` in `pyproject.toml`.
2. **Three.js MIT notice:** Verbatim MIT license text from `node_modules/three/LICENSE` (`Copyright © 2010-2026 three.js authors`) is included in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) and bundled into built wheels.
3. **Python & JS dependency licenses:** Verified from installed package metadata and documented in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) (with `types-setuptools` noted as not installed locally).

## Open items before public Git push / future binary bundles

1. `assets/pet_candidates/` (including `gobkit-vol6/Proboscismonkey.glb` with unverified provenance and the `2` unextracted `.zip` archives) and historical `assets/monkey/monkey_idle.png` are excluded from the public Git repository (`.gitignore` + history filtering) and preserved locally / in external backup.
2. Re-check `assets/pet/cat.glb` after any model change. The CC0 waiver covers the sample archive files only; the full *Cute Pets & Wildlife* pack is licensed separately.
3. If distributing a standalone frozen Windows executable (e.g., PyInstaller) rather than pip-installed packages, review `PySide6` (LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only) and `pynput` (LGPLv3) redistribution obligations.
4. System fonts and externally downloaded OCR/LLM models are not audited here.
