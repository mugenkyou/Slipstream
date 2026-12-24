"""The Slipstream desktop app: one process that owns the main window, the tray icon, the bar and the backend.

    pythonw desktop/launch_slipstream.pyw                open Slipstream (or bring the running one forward)
                                          --background   what "start when I sign in" runs: the tray only
                                          --quit         close the running Slipstream (the installer uses it)

Minimising is the normal Windows one. Closing the window keeps Slipstream in the tray, and the bar on the screen unless the
user chose otherwise (keep_island); "Quit Slipstream" there ends everything it started."""
from __future__ import annotations

import base64
import ctypes
import faulthandler
import os
import pathlib
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from html import escape

from service import Backend, Layout, StartError

ROOT = pathlib.Path(__file__).resolve().parent.parent
ICON = ROOT / "desktop" / "assets" / "slipstream.ico"


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    for name in ("CreateMutexW", "OpenMutexW", "CreateEventW"):
        getattr(k, name).restype = wintypes.HANDLE
    k.SetEvent.argtypes = k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def claim(name: str) -> bool:
    """True if nobody else holds this name. The handle is kept on purpose: it lives as long as the process."""
    k = _kernel()
    handle = k.CreateMutexW(None, False, name)
    return bool(handle) and ctypes.get_last_error() != 183          # ERROR_ALREADY_EXISTS


def running(name: str) -> bool:
    k = _kernel()
    handle = k.OpenMutexW(0x00100000, False, name)
    if handle:
        k.CloseHandle(handle)
    return bool(handle)


def signal(name: str) -> None:
    k = _kernel()
    k.SetEvent(k.CreateEventW(None, False, False, name))


def names(layout: Layout) -> dict:
    """One app per user data folder."""
    return {kind: f"Local\\Slipstream{kind}-{layout.instance_id()}" for kind in ("App", "Show", "Quit")}


def page(state: str, message: str = "", buttons: bool = False) -> str:
    """The starting and "could not start" screen: the avatar on midnight."""
    from brand import animations_on
    folder = ROOT / "backend" / "app" / "static" / "brand"
    still = not animations_on()
    file = folder / (f"avatar-{state}-256.png" if still else f"avatar-{state}.svg")
    mime = "image/png" if still else "image/svg+xml"
    data = base64.b64encode(file.read_bytes()).decode()
    extra = ('<p><button onclick="pywebview.api.retry()">Try again</button> '
             '<button onclick="pywebview.api.quit()">Quit</button></p>') if buttons else ""
    return (f'<body style="margin:0;height:100vh;display:grid;place-content:center;justify-items:center;text-align:center;'
            f'padding:16px;box-sizing:border-box;background:#0A0E24;color:#fff;font:14px Segoe UI,sans-serif">'
            f'<img width="180" height="180" alt="Slipstream" src="data:{mime};base64,{data}"><p>{escape(message)}</p>{extra}</body>')


class App:
    def __init__(self, layout: Layout, background: bool) -> None:
        self.layout, self.background = layout, background
        self.backend = Backend(layout)
        self.splash = self.main = self.bar = self.api = None
        self.quitting = False
        self.watching = False
        self.mic_allowed = False
        self.keep_island = True                      # the setting, from the server's heartbeat

    # ---- windows -----------------------------------------------------------------------------------------------------
    def app_url(self, where: str = "") -> str:
        token = f"?token={self.backend.token}" if self.backend.token else ""
        return f"{self.backend.url}/app2/{token}{where}"

    def show_main(self, where: str = "") -> None:
        self.background = False                      # the user asked for Slipstream: the bar may show again
        if not self.main:
            if self.splash:
                self.splash.show()
            return
        self.main.show()
        from the_slipstream import _hwnd             # safe while the window is closing
        hwnd = _hwnd(self.main)
        if ctypes.windll.user32.IsIconic(hwnd):
            ctypes.windll.user32.ShowWindow(hwnd, 9)     # SW_RESTORE: a maximised window comes back maximised
        if where:
            self.main.run_js(f"location.hash = {where.lstrip('#')!r}; location.reload()")

    def quit(self) -> None:
        self.quitting = True
        threading.Thread(target=self.force_quit, daemon=True).start()
        for window in list(self.webview.windows):
            window.destroy()

    def force_quit(self, after: float = 20) -> None:
        """Closing the windows hung: end anyway, or an upgrade would replace files that are still in use."""
        time.sleep(after)
        print(f"still closing after {after:.0f} s: ending now")
        faulthandler.dump_traceback(sys.stderr)
        stop = threading.Thread(target=self.backend.stop, daemon=True)
        stop.start()
        stop.join(5)                             # --quit waits 30 s in all
        os._exit(1)

    def retry(self) -> None:
        threading.Thread(target=self.boot, daemon=True).start()

    # ---- start --------------------------------------------------------------------------------------------------------
    def boot(self) -> None:
        self.splash.load_html(page("working", "Starting Slipstream…"))
        try:
            self.backend.start()
        except StartError as exc:
            self.splash.load_html(page("error", str(exc), buttons=True))
            self.splash.show()
            return
        self.open_windows()

    def load_bar_module(self):
        """the_slipstream.py reads the address and token when imported, so only once the port is known."""
        os.environ["SLIPSTREAM_URL"], os.environ["APP_TOKEN"] = self.backend.url, self.backend.token
        import the_slipstream as bar
        if not self.mic_allowed:                 # WebView2's microphone question, answered for our own page only
            bar._allow_mic_for_slipstream()
            self.mic_allowed = True
        return bar

    def open_windows(self) -> None:
        webview = self.webview
        bar = self.load_bar_module()
        built = (ROOT / "web" / "dist" / "index.html").is_file()         # a source checkout without Node has none
        screen = {"url": self.app_url()} if built else {
            "html": page("error", "The web app is not built yet. Install Node.js 20+ and run install.ps1 again.")}
        self.main = webview.create_window("Slipstream", width=1180, height=800, min_size=(420, 560),
                                          hidden=self.background, background_color="#FFFFFF", text_select=True, **screen)

        def closing():
            if not self.quitting:
                self.main.hide()                     # closing keeps Slipstream in the tray
                if not self.keep_island:
                    self.background = True           # the bar goes too (next heartbeat), and is back with the window
                return False

        self.main.events.closing += closing
        try:
            self.start_bar(bar)
        except Exception as exc:                     # the app works without the bar
            print("bar unavailable:", type(exc).__name__, exc)
        if not self.watching:
            self.watching = True
            threading.Thread(target=self.backend.monitor, args=(self.on_backend,), daemon=True).start()
        self.splash.destroy()
        self.splash = None

    def start_bar(self, bar) -> None:
        """The floating bar, tray, companion and orb that the_slipstream.py already has, run inside this process."""
        import brand

        app = self

        class Api(bar.SlipstreamApi):
            asked = None                             # the last answer to "should the bar show?"

            def quiet(self) -> bool:
                """Nothing on top of the desktop after a quiet start at sign-in. (First-run setup: the server's visible().)"""
                return app.background

            def _sync_visibility(self, visible: bool) -> None:
                if self.asked is not None and visible != self.asked:
                    app.background = False           # the choice changed since this start: somebody is asking
                self.asked = visible
                super()._sync_visibility(visible and not self.quiet())
                self._apply_head()                   # the circle, once a quiet start is over

            def _apply_head(self) -> None:
                if not self.quiet():
                    super()._apply_head()
                elif self.head_shown:
                    self.orb.show(False)
                    self.head_shown = False

            def apply_settings(self, body: dict) -> None:
                app.keep_island = body.get("keep_island") is not False
                super().apply_settings(body)

            def come_forward(self) -> None:
                app.background = False
                super().come_forward()

            def open_link(self, url: str) -> bool:
                if url.startswith(app.backend.url + "/app2"):
                    app.show_main()
                    return True
                return super().open_link(url)

            def command(self, name: str) -> None:
                if name == "quit":
                    app.quit()
                elif name == "restart":
                    app.restart()
                elif name == "install_update":
                    app.install_update()
                elif name == "update_found":
                    app.notify("A new version of Slipstream is available. See Settings > About.")

        api = self.api = Api()
        bar._links_in_default_browser(api)
        api.visible = False                                      # the server's choice shows it, within a second
        try:
            screen = next((s for s in self.webview.screens if s.x == 0 and s.y == 0), self.webview.screens[0])
            scale = ctypes.windll.user32.GetDpiForSystem() / 96
            api.screen_w, api.screen_h = int(screen.width / scale), int(screen.height / scale)
        except Exception:
            pass
        token = f"&token={bar.TOKEN}" if bar.TOKEN else ""
        win = self.bar = bar.create_bar(self.webview, f"{bar.BACKEND}/overlay?v={int(time.time())}{token}", api, hidden=True)
        try:
            from orb import Orb
            api.orb = Orb(lambda: api.head_click(True), diameter=58)
        except Exception as exc:
            print("round look unavailable:", exc)
        try:
            brand.recover()
            from companion import Companion
            from tray import Tray
            api.tray = Tray(self.tray_menu, on_open=self.show_main)
            api.companion = Companion()
            brand.assistant.listeners += [api.tray.set_state, api.companion.set_state, api.cursor.apply]
        except Exception as exc:
            print("tray/companion unavailable:", exc)
        for target, args in ((bar._hotkey, (api,)), (bar._presence, ()), (bar._follow_visibility, (api,))):
            threading.Thread(target=target, args=args, daemon=True).start()

    # ---- tray ----------------------------------------------------------------------------------------------------------
    def tray_menu(self) -> list:
        import brand
        api = self.api
        try:
            startup = self.backend.request("/api/v1/desktop", timeout=2)["autostart"]["enabled"]
        except Exception:
            startup = False

        def put(path: str, body: dict) -> None:
            try:
                self.backend.request(path, "PUT", body)
            except OSError as exc:
                print("setting not saved:", exc)

        def stop_all() -> None:
            try:
                self.backend.request("/api/v1/stop", "POST")
            except OSError:
                api.tray.notify("Slipstream", "Could not reach the service to stop it.")

        def show_bar() -> None:
            was_quiet, self.background = self.background, False
            api.head_click(was_quiet or not api.visible)

        return [("Open Slipstream", False, self.show_main),
                ("Settings", False, lambda: self.show_main("#settings/devices")),
                ("Show Slipstream bar", api.visible, show_bar),
                ("Stop everything", False, stop_all),
                None,
                ("Start Slipstream when I sign in", startup, lambda: put("/api/v1/desktop", {"autostart": not startup})),
                ("Use Slipstream cursor everywhere", api.cursor.on, lambda: api.save_setting(cursor_everywhere=not api.cursor.on)),
                ("Floating companion", bool(api.companion and api.companion.enabled),
                 lambda: api.save_setting(companion=not api.companion.enabled)),
                ("Install Slipstream cursor scheme…", False, brand.install_scheme),
                None,
                ("Restart Slipstream services", False, self.restart),
                ("Quit Slipstream", False, self.quit)]

    def install_update(self) -> None:
        """Hand over to the installer: it closes this app (--quit), replaces it and opens it again. This process starts it, not
        the backend: what it opens afterwards inherits its environment, and the backend's holds the user's keys."""
        try:
            path = self.backend.request("/api/v1/desktop/update/installer", timeout=60)["path"]
            env = {k: v for k, v in os.environ.items() if k not in ("SLIPSTREAM_URL", "APP_TOKEN")}        # set by load_bar_module()
            installer = subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH=1",
                                          f"/LOG={self.layout.data_dir / 'update.log'}"], env=env, cwd=os.path.dirname(path))
        except OSError as exc:                       # refused by the service, or Windows would not start it
            self.update_failed(exc)
            return

        def watch() -> None:                         # it closes this app early on: still being here means it gave up
            code = installer.wait()
            time.sleep(5)
            if not self.quitting:
                self.update_failed(f"the installer ended with code {code}")
        threading.Thread(target=watch, daemon=True).start()

    def update_failed(self, why) -> None:
        print("update not installed:", why)
        self.notify("The update was not installed. Slipstream was not changed.")
        try:
            self.backend.request("/api/v1/desktop/update/failed", "POST")
        except OSError:
            pass

    # ---- backend state -------------------------------------------------------------------------------------------------
    def notify(self, text: str) -> None:
        if self.api and self.api.tray:
            self.api.tray.notify("Slipstream", text)

    def on_backend(self, state: str) -> None:
        import brand
        brand.set_assistant_state("idle" if state == "up" else "error")
        if state == "down":
            self.notify("Slipstream's service stopped. Restarting it…")
        elif state == "up":
            self.notify("Slipstream is running again.")
            self.main.load_url(self.app_url())
        else:
            self.watching = False
            self.notify("Slipstream could not restart its service.")
            self.main.load_html(page("error", "Slipstream's service keeps stopping. Choose Restart Slipstream services "
                                              f"from the tray. Logs: {self.layout.data_dir}"))
            self.main.show()

    def restart(self) -> None:
        def run() -> None:
            try:
                self.backend.restart()
            except StartError as exc:
                self.notify(str(exc))
                return
            self.main.load_url(self.app_url())
            if not self.watching:
                self.watching = True
                self.backend.monitor(self.on_backend)
        threading.Thread(target=run, daemon=True).start()

    # ---- run ------------------------------------------------------------------------------------------------------------
    def wait_for_signals(self, events: dict) -> None:
        k = _kernel()
        handles = (wintypes.HANDLE * 2)(k.CreateEventW(None, False, False, events["Show"]),
                                        k.CreateEventW(None, False, False, events["Quit"]))
        while True:
            which = k.WaitForMultipleObjects(2, handles, False, 0xFFFFFFFF)
            if which == 0:
                self.show_main()
            else:
                self.quit()
                return

    def run(self) -> None:
        import webview
        import brand
        self.webview = webview
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("mugenkyou.Slipstream")
        self.splash = webview.create_window("Slipstream", html=page("working", "Starting Slipstream…"), width=420, height=420,
                                            hidden=self.background, background_color="#0A0E24",
                                            js_api=_SplashApi(self))
        threading.Thread(target=self.wait_for_signals, args=(names(self.layout),), daemon=True).start()

        try:
            webview.start(self.boot, gui="edgechromium", icon=str(ICON), private_mode=False,
                          storage_path=str(self.layout.data_dir / "webview"))
        finally:
            self.quitting = True
            if self.api:
                self.api.cursor.close()
                if self.api.tray:
                    self.api.tray.close()
            brand.set_assistant_state("idle")
            self.backend.stop()


class _SplashApi:
    def __init__(self, app: App) -> None:
        self._app = app

    def retry(self) -> None:
        self._app.retry()

    def quit(self) -> None:
        self._app.quit()


def main(argv: list[str]) -> int | None:
    """The exit code: 1 when --quit could not close Slipstream."""
    layout = Layout(ROOT)
    name = names(layout)
    if "--quit" in argv:
        if running(name["App"]):
            signal(name["Quit"])
            for _ in range(120):                 # the installer waits for this process
                if not running(name["App"]):
                    break
                time.sleep(0.25)
            return int(running(name["App"]))
        else:
            Backend(layout).stop()               # a service left behind by a crashed app holds files open
        return
    if not claim(name["App"]):
        if "--background" not in argv:
            signal(name["Show"])
        return
    layout.data_dir.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None or "pythonw" in sys.executable.lower():
        log = open(layout.data_dir / "app.log", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    layout.first_run_prefs()
    App(layout, "--background" in argv).run()
