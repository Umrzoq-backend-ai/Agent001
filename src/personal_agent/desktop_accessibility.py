"""Read named controls from the front window and invoke a freshly matched control."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import deque
from pathlib import Path


def signature(*fields):
    return hashlib.sha256(repr(fields).encode('utf-8')).hexdigest()[:20]


def win32_controls(target, stopped, window_id=None):
    import uiautomation as ui
    if window_id is not None:
        from .desktop_windows import windows
        if window_id not in windows():
            raise ValueError('Tanlangan oyna yopilgan yoki ko‘rinmayapti.')
        handle = int(window_id.split('-', 1)[1])
        get_root = lambda: ui.ControlFromHandle(handle)
    else:
        get_root = ui.GetForegroundControl
    with ui.UIAutomationInitializerInThread():
        root = get_root()
        if root is None:
            raise ValueError('Oyna elementlari olinmadi.')
        window = (root.ProcessId, root.NativeWindowHandle, root.Name)
        queue, result = deque([root]), []
        deadline = time.monotonic() + 2
        examined = 0
        while queue and examined < 180 and time.monotonic() < deadline and not stopped.is_set():
            node = queue.popleft()
            examined += 1
            if node.IsPassword:
                continue
            name, role = node.Name, node.ControlTypeName
            if name and not node.IsOffscreen:
                identifier = signature(window, node.GetRuntimeId(), name, role)
                if identifier == target:
                    fresh = get_root()
                    if (stopped.is_set() or not fresh or
                            (fresh.ProcessId, fresh.NativeWindowHandle, fresh.Name) != window):
                        raise ValueError('Oyna yoki brauzer sahifasi almashdi.')
                    pattern = node.GetPattern(ui.PatternId.InvokePattern) if node.IsEnabled else None
                    if pattern is None or not pattern.Invoke(0):
                        raise ValueError('Element ushbu amalni qabul qilmadi.')
                    return {'invoked': name}
                result.append({'id': identifier, 'name': name[:120], 'role': role})
            child = node.GetFirstChildControl()
            while child and len(queue) < 180 and time.monotonic() < deadline:
                queue.append(child)
                child = child.GetNextSiblingControl()
        return result


def mac_controls(target, stopped):
    import ApplicationServices as ax
    from AppKit import NSWorkspace
    workspace = NSWorkspace.sharedWorkspace()
    pid = workspace.frontmostApplication().processIdentifier()
    app = ax.AXUIElementCreateApplication(pid)

    def attr(node, key):
        error, value = ax.AXUIElementCopyAttributeValue(node, key, None)
        return value if error == 0 else None

    root = attr(app, 'AXFocusedWindow')
    if root is None:
        raise ValueError('Faol oynani o‘qish uchun Accessibility ruxsatini tekshiring.')
    result, queue = [], deque([((), root)])
    deadline = time.monotonic() + 2
    examined = 0
    while queue and examined < 180 and time.monotonic() < deadline and not stopped.is_set():
        path, node = queue.popleft()
        examined += 1
        if attr(node, 'AXSubrole') == 'AXSecureTextField':
            continue
        role = attr(node, 'AXRole')
        name = str(attr(node, 'AXTitle') or attr(node, 'AXDescription') or '')
        if name:
            identifier = signature(pid, str(attr(root, 'AXTitle')), path, role, name)
            if identifier == target:
                if stopped.is_set() or workspace.frontmostApplication().processIdentifier() != pid:
                    raise ValueError('Faol oyna almashdi.')
                if ax.AXUIElementPerformAction(node, 'AXPress') != 0:
                    raise ValueError('Element bosishni qabul qilmadi.')
                return {'invoked': name}
            result.append({'id': identifier, 'name': name[:120], 'role': str(role)})
        for index, child in enumerate((attr(node, 'AXChildren') or [])[:180-len(queue)]):
            queue.append((path + (index,), child))
    return result


_LINUX_ATSPI_HELPER = r'''
import hashlib, json, sys, time
from collections import deque
import gi
gi.require_version('Atspi', '2.0')
from gi.repository import Atspi

req = json.loads(sys.stdin.read())
target = req.get('target')
target_pid = req.get('pid')
target_title = req.get('title')
desktop = Atspi.get_desktop(0)
roles = {'push button', 'toggle button', 'check box', 'radio button', 'menu item', 'link', 'text', 'page tab', 'combo box'}

def sig(*fields):
    return hashlib.sha256(repr(fields).encode('utf-8')).hexdigest()[:20]

def active_frame():
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if not app:
            continue
        pid = app.get_process_id()
        if target_pid and pid != target_pid:
            continue
        for j in range(app.get_child_count()):
            win = app.get_child_at_index(j)
            if not win:
                continue
            states = win.get_state_set()
            if target_pid:
                if not target_title or target_title == (win.get_name() or '').strip():
                    return app, win
            elif states.contains(Atspi.StateType.ACTIVE):
                return app, win
    if target_pid:
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if app and app.get_process_id() == target_pid and app.get_child_count() > 0:
                return app, app.get_child_at_index(0)
    return None, None

app, frame = active_frame()
if frame is None:
    print(json.dumps({'error': 'Oyna elementlari olinmadi.'}))
    raise SystemExit(0)

pid = app.get_process_id()
frame_name = frame.get_name() or ''
queue = deque([((), frame)])
result = []
deadline = time.monotonic() + 2.0
examined = 0
while queue and examined < 180 and time.monotonic() < deadline:
    path, node = queue.popleft()
    examined += 1
    try:
        role = node.get_role_name()
        if role == 'password text':
            continue
        name = (node.get_name() or '').strip()
        states = node.get_state_set()
        visible = states.contains(Atspi.StateType.SHOWING) or states.contains(Atspi.StateType.VISIBLE)
        if name and visible and role in roles:
            identifier = sig(pid, frame_name, path, role, name)
            if identifier == target:
                if not states.contains(Atspi.StateType.ENABLED) or not node.do_action(0):
                    print(json.dumps({'error': 'Element ushbu amalni qabul qilmadi.'}))
                else:
                    print(json.dumps({'invoked': name}))
                raise SystemExit(0)
            result.append({'id': identifier, 'name': name[:120], 'role': role})
        count = min(node.get_child_count(), 180 - len(queue))
        for idx in range(count):
            child = node.get_child_at_index(idx)
            if child is not None:
                queue.append((path + (idx,), child))
    except Exception:
        continue
print(json.dumps({'controls': result}))
'''


def linux_controls(target, stopped, window_id=None):
    if stopped.is_set() or not Path('/usr/bin/python3').is_file():
        return []
    pid = None
    title = None
    if window_id and '-' in window_id:
        pid_part, wid = window_id.split('-', 1)
        if pid_part.isdigit():
            pid = int(pid_part)
        if shutil.which('xdotool') and os.environ.get('DISPLAY') and (wid.isdigit() or wid.startswith('0x')):
            try:
                title = subprocess.run(['xdotool', 'getwindowname', wid],
                                       capture_output=True, text=True, check=False, timeout=2).stdout.strip() or None
            except (OSError, subprocess.SubprocessError):
                pass
    try:
        completed = subprocess.run(
            ['/usr/bin/python3', '-c', _LINUX_ATSPI_HELPER],
            input=json.dumps({'target': target, 'pid': pid, 'title': title}),
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if completed.returncode != 0 or not completed.stdout.strip():
        return []
    try:
        payload = json.loads(completed.stdout)
    except ValueError:
        return []
    if 'error' in payload:
        raise ValueError(payload['error'])
    if 'invoked' in payload:
        return payload
    return payload.get('controls', [])


def inspect_controls(target, stopped, window_id=None):
    if sys.platform == 'darwin':
        if window_id:
            from AppKit import NSWorkspace
            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            if str(front.processIdentifier()) != window_id:
                raise ValueError('Tanlangan dastur oynasini oldinga chiqaring.')
        result = mac_controls(target, stopped)
    elif sys.platform.startswith('linux'):
        result = linux_controls(target, stopped, window_id)
    else:
        result = win32_controls(target, stopped, window_id)
    if target and isinstance(result, list):
        raise ValueError('Element o‘zgargan yoki ko‘rinmayapti. Oynani qayta o‘qing.')
    return result
