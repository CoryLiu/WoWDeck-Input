"""Read one clipboard string for the API key import.

Runs as the session user. Each candidate X display is tried in its own
process, because GTK binds to a display once per process. The value is
written to stdout and read by the Decky side through a pipe; it is never
logged and never reaches a command line.
"""
import os
import subprocess
import sys
from pathlib import Path

LIMIT = 400
TIMEOUT = 3


def displays():
    """The game session first, then the desktop session where the user copies."""
    seen = []
    current = os.environ.get('DISPLAY', '').strip()
    if current:
        seen.append((current, os.environ.get('XAUTHORITY', '')))
    authority = Path.home()/'.Xauthority'
    seen.append((':0', str(authority) if authority.exists() else ''))
    return seen


def from_x_tools():
    for command in (['xclip', '-selection', 'clipboard', '-o'],
                    ['xsel', '--clipboard', '--output']):
        if not os.path.exists('/usr/bin/' + command[0]):
            continue
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and result.stdout:
            return result.stdout.decode('utf-8', 'replace')
    return ''


def from_gtk():
    try:
        import gi
        gi.require_version('Gtk', '3.0')
        gi.require_version('Gdk', '3.0')
        from gi.repository import Gdk, GLib, Gtk
    except (ImportError, ValueError):
        return ''
    if not Gtk.init_check()[0]:
        return ''
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    loop = GLib.MainLoop()
    result = {}

    def received(_clipboard, text, *_):
        result['text'] = text or ''
        loop.quit()

    timer = GLib.timeout_add(1500, lambda: (loop.quit(), True)[1])
    try:
        clipboard.request_text(received, None)
        if 'text' not in result:
            loop.run()
    finally:
        GLib.source_remove(timer)
        if loop.is_running():
            loop.quit()
    return result.get('text', '')


def read_here():
    return from_gtk() or from_x_tools()


def main():
    if '--display' in sys.argv:
        sys.stdout.write(read_here().strip()[:LIMIT])
        sys.stdout.flush()
        return
    for display, authority in displays():
        env = dict(os.environ, DISPLAY=display)
        if authority:
            env['XAUTHORITY'] = authority
        else:
            env.pop('XAUTHORITY', None)
        try:
            result = subprocess.run([sys.executable, os.path.abspath(__file__), '--display', display],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    env=env, timeout=8)
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and result.stdout:
            sys.stdout.write(result.stdout.decode('utf-8', 'replace').strip()[:LIMIT])
            sys.stdout.flush()
            return


if __name__ == '__main__':
    main()
