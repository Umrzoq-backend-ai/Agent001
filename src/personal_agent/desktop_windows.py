"""List visible applications and bring a selected application forward."""
import os
import re
import shutil
import subprocess
import sys


def linux_windows():
    """Return {pid-wid: title} for visible Linux desktop windows."""
    if not os.environ.get('DISPLAY'):
        return {}
    results = {}
    if shutil.which('wmctrl'):
        try:
            output = subprocess.run(['wmctrl', '-l', '-p'], capture_output=True, text=True, check=True, timeout=4).stdout
            for line in output.splitlines():
                parts = line.split(None, 4)
                if len(parts) < 5:
                    continue
                wid, desktop, pid, _, title = parts
                if desktop == '-1' or not title.strip():
                    continue
                results[f'{pid}-{wid}'] = title.strip()
            return results
        except (OSError, subprocess.SubprocessError):
            pass
    if shutil.which('xdotool'):
        try:
            ids = subprocess.run(['xdotool', 'search', '--onlyvisible', '--name', ''],
                                 capture_output=True, text=True, check=False, timeout=4).stdout.splitlines()
            for wid in ids[:60]:
                wid = wid.strip()
                if not wid.isdigit():
                    continue
                title = subprocess.run(['xdotool', 'getwindowname', wid],
                                       capture_output=True, text=True, check=False, timeout=2).stdout.strip()
                if not title:
                    continue
                pid = subprocess.run(['xdotool', 'getwindowpid', wid],
                                     capture_output=True, text=True, check=False, timeout=2).stdout.strip() or '0'
                results[f'{pid}-{wid}'] = title
        except (OSError, subprocess.SubprocessError):
            pass
    return results


def windows():
    if sys.platform == 'darwin':
        from AppKit import NSApplicationActivationPolicyRegular, NSWorkspace
        return {str(app.processIdentifier()): str(app.localizedName())
                for app in NSWorkspace.sharedWorkspace().runningApplications()
                if app.activationPolicy() == NSApplicationActivationPolicyRegular}
    if sys.platform.startswith('linux'):
        return linux_windows()
    if sys.platform != 'win32':
        return {}
    import ctypes
    from ctypes import wintypes
    user = ctypes.windll.user32
    results = {}
    def collect(hwnd, param):
        if user.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(256)
            if user.GetWindowTextW(hwnd, title, len(title)):
                pid = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                results[f'{pid.value}-{hwnd}'] = title.value
        return True
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(collect)
    user.EnumWindows(callback, 0)
    return results


def activate(identifier, seen):
    current = windows()
    if identifier not in seen or identifier not in current:
        raise ValueError('Oynalar ro‘yxatini yangilang.')
    if sys.platform == 'darwin':
        from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(identifier))
        ok = app is not None and app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
    elif sys.platform.startswith('linux'):
        wid = identifier.split('-', 1)[1] if '-' in identifier else identifier
        if not re.fullmatch(r'0x[0-9a-fA-F]+|[0-9]+', wid):
            raise ValueError('Oyna identifikatori noto‘g‘ri.')
        if shutil.which('wmctrl'):
            ok = subprocess.run(['wmctrl', '-i', '-a', wid], check=False, timeout=5).returncode == 0
        elif shutil.which('xdotool'):
            ok = subprocess.run(['xdotool', 'windowactivate', '--sync', wid], check=False, timeout=5).returncode == 0
        else:
            ok = False
    else:
        from ctypes import windll, wintypes
        hwnd = wintypes.HWND(int(identifier.split('-')[1]))
        user = windll.user32
        if user.IsIconic(hwnd):
            user.ShowWindow(hwnd, 9)
        ok = user.SetForegroundWindow(hwnd)
    if not ok:
        raise ValueError('Tizim oynani oldinga olishga ruxsat bermadi.')
    return {'requested': current[identifier]}
