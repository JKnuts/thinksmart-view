"""Local display-scale overlay for ThinkSmart Kiosk on HiDPI panels (e.g. SD-X701B 1200x1920).

Loaded via /etc/systemd/system/thinksmart-kiosk.service.d/local.conf
(PYTHONPATH=/etc/thinksmart-display/local). Both paths are protected across OTA updates by
thinksmart_ota.is_protected_user_path().

ThinkSmart View's web UIs (home themes, overlays, xiaozhi, music, monitor, tutor, welcome,
keyboard, screensavers) target a 1280x800 landscape / 800x1280 portrait CSS layout viewport.
On 1200x1920 panels (exact 1.5x of 800x1280), setting WebKit2.WebView full-page zoom to 1.5
delivers an exact 1280x800 (800x1280 portrait) CSS viewport while rendering native 1.5x HiDPI
text, SVGs, and imagery with exact WebKit touch coordinate mapping.
"""
from __future__ import annotations

import glob
import math
import os
import sys

BASE_LONG = 1280.0
BASE_SHORT = 800.0
MIN_ZOOM = 0.5
MAX_ZOOM = 3.0


def _is_kiosk_process() -> bool:
    return any(os.path.basename(arg) == 'thinksmart-kiosk.py' for arg in sys.argv[:3])


def _parse_zoom_env() -> tuple[str, float | None]:
    raw = (os.environ.get('THINKSMART_KIOSK_ZOOM') or '').strip().lower()
    if not raw or raw in ('off', '0', 'false', 'none'):
        return ('off', None)
    if raw == 'auto':
        return ('auto', None)
    try:
        val = float(raw)
        if math.isfinite(val) and MIN_ZOOM <= val <= MAX_ZOOM:
            return ('fixed', round(val, 4))
    except ValueError:
        pass
    return ('off', None)


def _calc_zoom(width: int, height: int) -> float:
    long_side = float(max(width, height))
    short_side = float(min(width, height))
    if long_side < BASE_SHORT or short_side < 480.0:
        return 1.0
    z = min(long_side / BASE_LONG, short_side / BASE_SHORT)
    if abs(z - 1.0) < 0.02:
        return 1.0
    return round(max(MIN_ZOOM, min(MAX_ZOOM, z)), 4)


def _read_conf_output() -> str:
    try:
        with open('/etc/thinksmart-kiosk.conf', encoding='utf-8') as f:
            for line in f:
                s = line.strip()
                if s.startswith('OUTPUT='):
                    val = s.split('=', 1)[1].strip().strip('"\'')
                    if val:
                        return val
    except OSError:
        pass
    return 'DSI-1'


def _detect_drm_zoom() -> float | None:
    out = _read_conf_output()
    patterns = [f'/sys/class/drm/card*-{out}/modes', '/sys/class/drm/card*-*/modes']
    for pat in patterns:
        for path in sorted(glob.glob(pat)):
            try:
                status_path = os.path.join(os.path.dirname(path), 'status')
                if os.path.isfile(status_path):
                    with open(status_path, encoding='utf-8') as sf:
                        if sf.read().strip() != 'connected':
                            continue
                with open(path, encoding='utf-8') as f:
                    first = f.readline().strip()
                if 'x' in first:
                    w_s, h_s = first.split('x', 1)
                    h_s = h_s.split('@', 1)[0].split('i', 1)[0]
                    w, h = int(w_s), int(h_s)
                    if w > 0 and h > 0:
                        return _calc_zoom(w, h)
            except (OSError, ValueError):
                continue
    return None


def _install() -> None:
    if not _is_kiosk_process():
        return
    mode, fixed_val = _parse_zoom_env()
    if mode == 'off':
        return

    import gi

    gi.require_version('Gdk', '3.0')
    gi.require_version('Gtk', '3.0')
    gi.require_version('WebKit2', '4.1')
    from gi.repository import Gdk, GLib, WebKit2

    OrigWebView = WebKit2.WebView
    if getattr(OrigWebView, '_ts_scaled_patched', False):
        return

    def _detect_initial_zoom() -> float:
        if mode == 'fixed' and fixed_val is not None:
            return fixed_val
        try:
            disp = Gdk.Display.get_default()
            if disp is not None:
                mon = disp.get_primary_monitor() or (
                    disp.get_monitor(0) if disp.get_n_monitors() > 0 else None
                )
                if mon is not None:
                    geo = mon.get_geometry()
                    if max(geo.width, geo.height) >= 800 and min(geo.width, geo.height) >= 480:
                        return _calc_zoom(geo.width, geo.height)
        except Exception:
            pass
        drm_z = _detect_drm_zoom()
        return drm_z if drm_z is not None else 1.0

    class _ScaledWebView(OrigWebView):
        __gtype_name__ = 'ThinkSmartScaledWebView'
        _ts_scaled_patched = True

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._ts_zoom_applying = False
            self._ts_zoom_logged = None
            self._ts_target_zoom = _detect_initial_zoom()
            self._ts_apply_zoom('init')
            self.connect('size-allocate', self._ts_on_size_allocate)
            self.connect('load-changed', self._ts_on_load_changed)
            self.connect('web-process-terminated', self._ts_on_terminated)
            self.connect('notify::zoom-level', self._ts_on_zoom_notify)

        def _ts_apply_zoom(self, reason: str = '') -> None:
            if self._ts_zoom_applying:
                return
            target = self._ts_target_zoom
            try:
                settings = self.get_settings()
                if settings is not None and settings.get_zoom_text_only():
                    settings.set_zoom_text_only(False)
                if abs(self.get_zoom_level() - target) > 1e-4:
                    self._ts_zoom_applying = True
                    try:
                        self.set_zoom_level(target)
                    finally:
                        self._ts_zoom_applying = False
                sig = (round(target, 4), reason if reason.startswith('alloc ') else '')
                if self._ts_zoom_logged != sig and (reason.startswith('alloc ') or reason == 'init'):
                    self._ts_zoom_logged = sig
                    print(f'<6>thinksmart-kiosk: display zoom={target:.4g} ({reason})', flush=True)
            except Exception as exc:
                print(
                    f'<4>thinksmart-kiosk: display zoom skipped: {type(exc).__name__}: {exc}',
                    flush=True,
                )

        def _ts_reapply_idle(self) -> bool:
            self._ts_apply_zoom('notify')
            return False

        def _ts_on_size_allocate(self, _widget, alloc) -> None:
            if max(alloc.width, alloc.height) < 800 or min(alloc.width, alloc.height) < 480:
                return
            # Ignore transient pre-fullscreen CSD allocations (e.g. 1972x1252 shadow margins)
            # that exceed the monitor geometry before Weston settles fullscreen.
            try:
                toplevel = self.get_toplevel()
                gdk_win = toplevel.get_window() if toplevel is not None else None
                if gdk_win is not None:
                    disp = gdk_win.get_display()
                    mon = disp.get_monitor_at_window(gdk_win) if disp is not None else None
                    if mon is not None:
                        geo = mon.get_geometry()
                        if alloc.width > geo.width + 2 or alloc.height > geo.height + 2:
                            return
            except Exception:
                pass
            if mode == 'auto':
                new_zoom = _calc_zoom(alloc.width, alloc.height)
                if abs(new_zoom - self._ts_target_zoom) > 1e-4:
                    self._ts_target_zoom = new_zoom
            self._ts_apply_zoom(f'alloc {alloc.width}x{alloc.height}')

        def _ts_on_load_changed(self, _view, event) -> None:
            if event in (
                WebKit2.LoadEvent.STARTED,
                WebKit2.LoadEvent.COMMITTED,
                WebKit2.LoadEvent.FINISHED,
            ):
                self._ts_apply_zoom('load')

        def _ts_on_terminated(self, *_args) -> None:
            GLib.idle_add(self._ts_reapply_idle)

        def _ts_on_zoom_notify(self, *_args) -> None:
            if not self._ts_zoom_applying and abs(self.get_zoom_level() - self._ts_target_zoom) > 1e-4:
                GLib.idle_add(self._ts_reapply_idle)

    WebKit2.WebView = _ScaledWebView


try:
    _install()
except Exception as _exc:
    print(
        f'<4>thinksmart-kiosk: display scale overlay init failed: {type(_exc).__name__}: {_exc}',
        flush=True,
    )
