# First Run

When you launch PAWS AI for the first time:

1. **The 3D desktop pet** appears in the lower-right area of your primary monitor.
   - Left-click and drag to move it anywhere across monitors.
   - Right-click the system tray icon to toggle visibility, pause roaming, open settings, or open the dashboard.
2. **Global shortcuts** (configurable via environment variables):
   - `Ctrl+Alt+P` — Toggle pet visibility.
   - `Ctrl+Alt+Q` — Quit PAWS AI cleanly.
3. **Monitoring starts disabled.**
   - No screenshots are captured and no activity is recorded until you explicitly enable monitoring from the tray menu or the dashboard header/Privacy page (both ask for confirmation).
   - If no system tray indicator is available, monitoring stays disabled for safety.
4. **AI inference starts disabled.**
   - Deterministic rule-based classification and productivity analytics work immediately with no AI provider or internet connection.
   - Open **Settings** from the dashboard header or tray menu to configure a local or cloud provider.
5. **Semantic memory starts disabled.**
   - Enable it later from the **Memory** page only if you want historical derived-summary retrieval.

## First-use notes for local monitoring & OCR

- On the first frame requiring OCR, **PaddleOCR** downloads its local inference models.
- OCR runs inside a dedicated background worker subprocess so the pet animation and dashboard remain responsive even during heavy CPU inference.
- Screenshots stay strictly in RAM and are never written to disk.
