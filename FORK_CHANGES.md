# Fork Customizations (`Mynoush/usage`)

This fork tracks [`aqua5230/usage`](https://github.com/aqua5230/usage) on `main` (`upstream`) and keeps personal desktop-widget customizations isolated on the `custom/frosted-glass-widget` branch so rebasing on upstream releases stays simple.

## Changes on `custom/frosted-glass-widget`

### 1. Frosted Glass (Home Assistant) theme
- **`assets/panels/frosted_glass.html`**: New dark floating-card theme inspired by Home Assistant's *Frosted Glass Dark* palette (`rgba(7, 11, 17, 0.84)` card surface, `rgb(122, 162, 190)` steel-blue accent, `rgb(118, 214, 152)` project green, `rgb(255, 219, 117)` warning, `rgb(234, 114, 135)` critical), Bubble Card–style pill controls, transparent outer background, and per-card shadows with generous spacing (`padding: 28px 16px 16px`, `gap: 14px`).
- **Two-line project rows**: Shows `rank + project + tokens` on the top line and `$ USD / R$ BRL` right-aligned below so neither truncates.
- **`panels/catalog.py`** & **`i18n.json`**: Registers `frosted_glass` as `"Frosted Glass (HA)"`.

### 2. Persistent Windows desktop widget mode
- **`wintray/app.py`**:
  - `on_top=False`, `transparent=True`, `shadow=False` on `webview.create_window(...)`.
  - Auto-shows on startup (`_initial_desktop_show_done`) instead of staying hidden in the tray.
  - `_apply_desktop_widget_style()` sets `native.ShowInTaskbar = False`, applies `WS_EX_TOOLWINDOW` (and clears `WS_EX_APPWINDOW`), pushes the window to `HWND_BOTTOM`, and disables outer DWM backdrop/shadow/border (`DWMSBT_NONE`, `DWMNCRP_DISABLED`, `DWMWA_BORDER_COLOR = NONE`) while extending the frame into the client area for per-pixel alpha transparency.

### 3. Window position lock button
- **`wintray/app.py`**: Adds a lock/unlock toggle button next to the top drag handle (SVG icon, `aria-pressed`, persisted in `localStorage` under `usage.windowLocked`). When locked, both the top handle and card empty-area dragging are disabled.

### 4. Antigravity desktop app conversation logs
- **`loaders/agy_loader.py`** & **`adapters/agy.py`**: Scans `~/.gemini/antigravity/conversations` alongside `~/.gemini/antigravity-cli/conversations` so Antigravity desktop sessions appear in **Project Usage** and the HTML **Report**.
- Submitted upstream as PR: https://github.com/aqua5230/usage/pull/547 (`feat/antigravity-app-conversations`).

### 5. Live USD / BRL currency conversion
- **`usage_common/fx.py`**: Fetches live `USD -> BRL` rate (`economia.awesomeapi.com.br` with `open.er-api.com` fallback), caches for 6 hours in `~/.usage/usd_brl_cache.json`, and formats `$XX.XX / R$ YY,YY`.
- **`panels/payload.py`**, **`ui/html_report.py`**, **`ui/report_filter.py`**, **`ui/report_daily_chart.py`**: Displays both USD and BRL in the panel and throughout the interactive HTML report.

### 6. Default 7-day Project Usage range
- **`assets/panels/panel_core.js`**: Changes initial `projectRange` from `"1d"` to `"7d"`.

### 7. Horizontal layout & individual floating card windows
- **`wintray/prefs.py`**: Persists `usage.horizontalLayout`, `usage.detachedCards`, and per-card `usage.cardPositions`.
- **`wintray/menu.py`** & **`i18n.json`**: Adds **Horizontal Layout** and **Individual Card Windows** toggles to both the tray right-click menu and the panel Settings menu.
- **`wintray/detached_cards.py`**: Manages an independent, frameless, bottom-most WebView2 window per visible card (`claude`, `agy`, `projects`, `footer`, etc.), each with its own saved position and independent lock state (`usage.windowLocked.<card_id>`).
- **`wintray/app.py`**: Applies `html.horizontal-layout` (side-by-side flex row with dynamic window width) and coordinates live state broadcasts, theme reloads, and visibility toggles across detached windows.

## Syncing with upstream (`aqua5230/usage`)

```bash
git fetch upstream
git checkout main
git merge --ff-only upstream/main
git push origin main

git checkout custom/frosted-glass-widget
git rebase main
git push --force-with-lease origin custom/frosted-glass-widget
```

> Local runtime setup uses Python 3.13 via `uv sync --python 3.13 --extra windows`.
