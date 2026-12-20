# SPDX-License-Identifier: AGPL-3.0-only

"""Manage independent floating desktop windows for each visible usage card."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from menubar.prefs import (
    _hide_agy_enabled,
    _hide_claude_enabled,
    _hide_codex_enabled,
    _hide_grok_enabled,
    _hide_muse_enabled,
)
from wintray.prefs import load_card_positions, save_card_position

if TYPE_CHECKING:
    from wintray.app import _WindowsTrayController

logger = logging.getLogger(__name__)

DETACHED_CARD_WIDTH = 380
_DEFAULT_CARD_HEIGHT = 240
_CASCADE_GAP = 12


def _isolate_card_script(card_id: str) -> str:
    selector = ".footer" if card_id == "footer" else f'[data-card="{card_id}"]'
    card_id_json = json.dumps(card_id)
    css = (
        f"html, body {{ height: auto !important; min-height: 0 !important; overflow: hidden !important; }}"
        f".wrap {{ height: auto !important; display: block !important; }}"
        f".wrap > :not({selector}) {{ display: none !important; }}"
        f"html.horizontal-layout .wrap {{ display: block !important; }}"
    )
    css_json = json.dumps(css)
    return (
        "(function(){"
        f"window.__usageCardId={card_id_json};"
        "if(typeof window.__usageSyncLockForCard==='function'){window.__usageSyncLockForCard();}"
        "var s=document.getElementById('usage-detached-style');"
        "if(!s){s=document.createElement('style');s.id='usage-detached-style';document.head.appendChild(s);}"
        f"s.textContent={css_json};"
        "document.documentElement.classList.remove('horizontal-layout');"
        "})();"
    )


def _measure_card_height_script(card_id: str) -> str:
    selector = ".footer" if card_id == "footer" else f'[data-card="{card_id}"]'
    return (
        "(function(){"
        f"var el=document.querySelector({json.dumps(selector)});"
        "if(!el)return 0;"
        "var r=el.getBoundingClientRect();"
        "var cs=getComputedStyle(document.body);"
        "var pt=parseFloat(cs.paddingTop)||0;"
        "var pb=parseFloat(cs.paddingBottom)||0;"
        "return Math.ceil(r.height+pt+pb+2);"
        "})();"
    )


class DetachedCardsManager:
    """Create, update, hide, and destroy per-card frameless WebView2 windows."""

    def __init__(
        self,
        controller: _WindowsTrayController,
        panel_url: Callable[[str], str],
        apply_widget_style: Callable[[Any], None],
        js_api_factory: Callable[[_WindowsTrayController], Any],
    ) -> None:
        self._controller = controller
        self._panel_url = panel_url
        self._apply_widget_style = apply_widget_style
        self._js_api_factory = js_api_factory
        self._lock = threading.RLock()
        self._windows: dict[str, Any] = {}
        self._ready: set[str] = set()
        self._visible = False
        self._save_timers: dict[str, threading.Timer] = {}
        self._last_encoded_state: str | None = None
        self._generation = 0

    @property
    def is_open(self) -> bool:
        with self._lock:
            return bool(self._windows)

    @property
    def is_visible(self) -> bool:
        with self._lock:
            return self._visible and bool(self._windows)

    def visible_card_ids(self) -> list[str]:
        cards: list[str] = []
        if not _hide_claude_enabled():
            cards.append("claude")
        if not _hide_codex_enabled():
            cards.append("codex")
        if not _hide_agy_enabled():
            cards.append("agy")
        if not _hide_grok_enabled():
            cards.append("grok")
        if not _hide_muse_enabled():
            cards.append("muse")
        cards.append("projects")
        cards.append("footer")
        return cards

    def open_all(self, latest_encoded_state: str | None = None) -> None:
        import webview

        with self._lock:
            if latest_encoded_state is not None:
                self._last_encoded_state = latest_encoded_state
            if self._windows:
                self.show_all()
                if latest_encoded_state is not None:
                    self.broadcast_state(latest_encoded_state)
                return
            self._generation += 1
            generation = self._generation
            self._visible = True
            card_ids = self.visible_card_ids()

        saved_positions = load_card_positions()
        base_x, base_y = self._default_origin()
        cursor_y = base_y
        url = self._panel_url(self._controller.panel_filename())

        for card_id in card_ids:
            with self._lock:
                if generation != self._generation or self._controller.stopping.is_set():
                    return
            saved = saved_positions.get(card_id)
            start_x = saved["x"] if saved is not None else base_x
            start_y = saved["y"] if saved is not None else cursor_y
            cursor_y += _DEFAULT_CARD_HEIGHT + _CASCADE_GAP

            try:
                win = webview.create_window(
                    f"usage-{card_id}",
                    url=url,
                    js_api=self._js_api_factory(self._controller),
                    width=DETACHED_CARD_WIDTH,
                    height=_DEFAULT_CARD_HEIGHT,
                    x=start_x,
                    y=start_y,
                    frameless=True,
                    easy_drag=False,
                    on_top=False,
                    hidden=True,
                    transparent=True,
                    shadow=False,
                )
            except Exception:
                logger.exception("Failed to create detached window for card %s", card_id)
                continue
            if win is None:
                continue

            with self._lock:
                if generation != self._generation:
                    try:
                        win.destroy()
                    except Exception:
                        pass
                    return
                self._windows[card_id] = win

            def _make_loaded_handler(cid: str, window: Any, gen: int) -> Callable[[], None]:
                def _on_loaded() -> None:
                    self._on_card_loaded(cid, window, gen)

                return _on_loaded

            def _make_moved_handler(cid: str, gen: int) -> Callable[..., None]:
                def _on_moved(x: int, y: int) -> None:
                    self._on_card_moved(cid, x, y, gen)

                return _on_moved

            win.events.loaded += _make_loaded_handler(card_id, win, generation)
            win.events.moved += _make_moved_handler(card_id, generation)

    def _default_origin(self) -> tuple[int, int]:
        try:
            native = self._controller.window.native if self._controller.window is not None else None
            if native is not None:
                return int(native.Left), int(native.Top)
        except Exception:
            pass
        return 120, 40

    def _on_card_loaded(self, card_id: str, win: Any, generation: int) -> None:
        with self._lock:
            if generation != self._generation or self._controller.stopping.is_set():
                return
            self._ready.add(card_id)
            encoded = self._last_encoded_state
            visible = self._visible
        try:
            win.evaluate_js(_isolate_card_script(card_id))
            if encoded is not None:
                win.evaluate_js(f"window.usageApplyState({encoded})")
            measured = win.evaluate_js(_measure_card_height_script(card_id))
            if isinstance(measured, (int, float)) and 48 <= measured <= 1400:
                win.resize(DETACHED_CARD_WIDTH, int(round(measured)))
        except Exception:
            logger.debug("Unable to configure detached card %s", card_id, exc_info=True)
        try:
            native = win.native
            self._apply_widget_style(native)
            if visible:
                win.show()
                self._apply_widget_style(native)
        except Exception:
            logger.debug("Unable to show detached card %s", card_id, exc_info=True)

    def _on_card_moved(self, card_id: str, x: int, y: int, generation: int) -> None:
        with self._lock:
            if generation != self._generation or card_id not in self._ready:
                return
            old = self._save_timers.pop(card_id, None)
            if old is not None:
                old.cancel()

            def _flush() -> None:
                save_card_position(card_id, int(x), int(y))

            timer = threading.Timer(0.25, _flush)
            timer.daemon = True
            self._save_timers[card_id] = timer
            timer.start()

    def _resize_card_to_content(self, card_id: str, win: Any) -> None:
        try:
            measured = win.evaluate_js(_measure_card_height_script(card_id))
            if isinstance(measured, (int, float)) and 48 <= measured <= 1400:
                win.resize(DETACHED_CARD_WIDTH, int(round(measured)))
        except Exception:
            logger.debug("Unable to resize detached card %s", card_id, exc_info=True)

    def broadcast_state(self, encoded: str) -> None:
        with self._lock:
            self._last_encoded_state = encoded
            targets = [(cid, self._windows[cid]) for cid in self._ready if cid in self._windows]
        for cid, win in targets:
            try:
                win.evaluate_js(f"window.usageApplyState({encoded})")
                if cid == "projects":
                    self._resize_card_to_content(cid, win)
            except Exception:
                logger.debug("Unable to update state for detached card %s", cid, exc_info=True)

    def show_all(self) -> None:
        with self._lock:
            self._visible = True
            targets = list(self._windows.values())
        for win in targets:
            try:
                native = win.native
                self._apply_widget_style(native)
                win.show()
                self._apply_widget_style(native)
            except Exception:
                logger.debug("Unable to show detached card window", exc_info=True)

    def hide_all(self) -> None:
        with self._lock:
            self._visible = False
            targets = list(self._windows.values())
        for win in targets:
            try:
                win.hide()
            except Exception:
                logger.debug("Unable to hide detached card window", exc_info=True)

    def reload_panel(self, url: str) -> None:
        with self._lock:
            self._ready.clear()
            targets = list(self._windows.values())
        for win in targets:
            try:
                win.load_url(url)
            except Exception:
                logger.debug("Unable to reload detached card window", exc_info=True)

    def sync_visible_cards(self, latest_encoded_state: str | None = None) -> None:
        with self._lock:
            was_open = bool(self._windows)
        if not was_open:
            return
        self.close_all()
        self.open_all(latest_encoded_state)

    def close_all(self) -> None:
        with self._lock:
            self._generation += 1
            self._visible = False
            self._ready.clear()
            timers = list(self._save_timers.values())
            self._save_timers.clear()
            windows = list(self._windows.values())
            self._windows.clear()
        for timer in timers:
            timer.cancel()
        for win in windows:
            try:
                win.destroy()
            except Exception:
                logger.debug("Unable to destroy detached card window", exc_info=True)
