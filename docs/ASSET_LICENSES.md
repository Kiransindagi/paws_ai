# Third-Party Asset License Audit

Status: **partial**. Audited from files in the working tree only, on 2026-12-16.
No Python, Git, or Node command was run, so nothing here is checked by tooling.

| Path | Used by app | License found | Evidence | Release status |
| --- | --- | --- | --- | --- |
| `assets/branding/paws-ai-logo.png` | Yes (official logo: README, dashboard nav rail, About card, window icon) | Owner-supplied official project branding | Added verbatim from project owner (`1024×1024` RGB PNG) | Bundled in wheel at `share/paws_ai/assets/branding/paws-ai-logo.png`. |
| `assets/pet/cat.glb` | Yes (production pet) | CC0 1.0 | `assets/pet/LICENSE.txt` says Vuena waived rights to the cat, fox, and owl sample models | Cleared. Attribution not required. Keep the LICENSE file with the asset. |
| `assets/monkey/monkey.glb` | Removed | **None found** | No longer tracked in Git or on disk | Removed from production repo. |
| `assets/monkey/monkey_idle.png` | Removed | **None found** | Deleted from Git and disk; obsolete test replaced | Removed from production repo. |
| `assets/pet_candidates/vuena-free-sample/` | No (candidate) | CC0 1.0 (sample archive) | `LICENSE.txt` | Cleared if shipped. Not needed for release. |
| `assets/pet_candidates/gobkit-vol8/` | No (candidate) | CC0 1.0 | `LICENSE.txt`, `README.txt` (Gobkit Free Animal Pack Vol.8) | Cleared if shipped. Not needed for release. |
| `assets/pet_candidates/gobkit-vol6/` | No (candidate) | **Not checked** | Only a GLB found | Unverified. |
| `assets/pet_candidates/*.zip` (3 files) | No | Vendor licenses inside archives not reviewed | Zip contents not extracted | Unverified. Do not extract into the repo without review. |
| `assets/pet_candidates/production-backup/` | No (backup) | Not checked | Has its own `README.md` | Keep as backup. Do not ship. |
| `assets/pet_candidates/comparison-report.md` | No | — | — | Internal note. |
| `src/paws_ai/pet/rendering/web/scene.bundle.js` | Yes | Three.js (MIT), included in the bundle | Bundled from `node_modules/three` | Confirm the MIT notice is carried in the release. |

## Open items before release

1. Review `assets/pet_candidates/gobkit-vol6/` and the three `.zip` archives. They are excluded from wheels, but decide whether to keep them in the public Git repository.
2. Confirm the Three.js MIT notice is included in the distribution.
3. Choose the project's own root license. This is a decision for the project owner. No `LICENSE` file has been added, and `pyproject.toml` does not claim MIT.
4. Re-check `cat.glb` after any model change. The CC0 waiver covers the sample archive files only; the full "Cute Pets & Wildlife" pack is licensed separately.

## Not audited

- Python dependencies (PySide6, pynput, MSS, OpenCV, PaddleOCR, and others) and their licenses.
- Fonts and any other non-model assets.
