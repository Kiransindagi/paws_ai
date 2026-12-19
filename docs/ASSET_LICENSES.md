# Third-Party Asset License Audit

Status: **partial**. Audited from files in the working tree only, on 2026-12-16.
No Python, Git, or Node command was run, so nothing here is checked by tooling.

| Path | Used by app | License found | Evidence | Release status |
| --- | --- | --- | --- | --- |
| `assets/pet/cat.glb` | Yes (production pet) | CC0 1.0 | `assets/pet/LICENSE.txt` says Vuena waived rights to the cat, fox, and owl sample models | Cleared. Attribution not required. Keep the LICENSE file with the asset. |
| `assets/monkey/monkey.glb` | No (retired per README) | **None found** | No license file next to it | Do not ship without provenance. Remove, or confirm its source and license. |
| `assets/monkey/monkey_idle.png` | No (reference image) | **None found** | — | Same as above. |
| `assets/pet_candidates/vuena-free-sample/` | No (candidate) | CC0 1.0 (sample archive) | `LICENSE.txt` | Cleared if shipped. Not needed for release. |
| `assets/pet_candidates/gobkit-vol8/` | No (candidate) | CC0 1.0 | `LICENSE.txt`, `README.txt` (Gobkit Free Animal Pack Vol.8) | Cleared if shipped. Not needed for release. |
| `assets/pet_candidates/gobkit-vol6/` | No (candidate) | **Not checked** | Only a GLB found | Unverified. |
| `assets/pet_candidates/*.zip` (3 files) | No | Vendor licenses inside archives not reviewed | Zip contents not extracted | Unverified. Do not extract into the repo without review. |
| `assets/pet_candidates/production-backup/` | No (backup) | Not checked | Has its own `README.md` | Keep as backup. Do not ship. |
| `assets/pet_candidates/comparison-report.md` | No | — | — | Internal note. |
| `paws_ai/rendering/web/scene.bundle.js` | Yes | Three.js (MIT), included in the bundle | Bundled from `node_modules/three` | Confirm the MIT notice is carried in the release. |

## Open items before release

1. Determine the source and license of `assets/monkey/monkey.glb` and `monkey_idle.png`. If they can't be verified, remove them from the release.
2. Check `assets/pet_candidates/gobkit-vol6/` and the three archives. Decide whether candidates ship at all. They are not needed for the current product.
3. Confirm the Three.js MIT notice is included in the distribution.
4. Choose the project's own license. This is a decision for the project owner. No `LICENSE` file has been added.
5. Re-check `cat.glb` after any model change. The CC0 waiver covers the sample archive files only; the full "Cute Pets & Wildlife" pack is licensed separately.

## Not audited

- Python dependencies (PySide6, pynput, MSS, OpenCV, PaddleOCR, and others) and their licenses.
- Fonts and any other non-model assets.
