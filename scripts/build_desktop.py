"""Build launchable distributions using the project's locked runtime on first launch."""
import os
import plistlib
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT/'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
ASSETS = ROOT / 'src/personal_agent/desktop'


def add_project(bundle, prefix):
    files = [ROOT / name for name in ('uv.lock', 'pyproject.toml', 'README.md', 'LICENSE')]
    files.append(ROOT / 'docs/jonli-desktop.md')
    files.extend(ROOT/'scripts'/name for name in ('ensure-hermes.ps1', 'ensure-hermes.sh',
                                                'coolify-entrypoint.sh'))
    files.append(ROOT/'Dockerfile')
    files.extend(p for p in (ROOT / 'src').rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    from privacy_scan import inspect, private_file
    for path in files:
        if (path.is_symlink() or private_file(path) or path.suffix.lower() == '.crt'
                or inspect(path.read_bytes(), str(path))):
            raise ValueError('Desktop paketida maxfiy fayl topildi: '+path.name)
        bundle.write(path, prefix + path.relative_to(ROOT).as_posix())


def _add_executable(bundle, arcname, content):
    executable = zipfile.ZipInfo(arcname)
    executable.create_system = 3
    executable.external_attr = 0o100755 << 16
    bundle.writestr(executable, content.encode('utf-8'))


def build_linux(output):
    with zipfile.ZipFile(output / 'Agent001-Linux.zip', 'w', zipfile.ZIP_DEFLATED) as bundle:
        add_project(bundle, 'Agent001/')
        _add_executable(bundle, 'Agent001/scripts/desktop-launch-linux.sh',
                        (ROOT / 'scripts/desktop-launch-linux.sh').read_text(encoding='utf-8'))
        _add_executable(bundle, 'Agent001/Agent001.sh',
                        '#!/usr/bin/env bash\n'
                        'set -euo pipefail\n'
                        'exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/scripts/desktop-launch-linux.sh" "$@"\n')
        bundle.writestr(
            'Agent001/README-Linux.txt',
            'Agent001 (Linux Desktop)\n'
            '======================\n\n'
            'Ishga tushirish uchun terminalda yoki fayl boshqaruvchisida ./Agent001.sh ni oching:\n'
            '  chmod +x Agent001.sh scripts/desktop-launch-linux.sh && ./Agent001.sh\n',
        )


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    contents = 'Agent001.app/Contents/'
    with zipfile.ZipFile(output / 'Agent001-macOS.zip', 'w', zipfile.ZIP_DEFLATED) as bundle:
        add_project(bundle, contents + 'Resources/a01/')
        bundle.writestr(contents + 'Info.plist', plistlib.dumps({
            'CFBundleName': 'Agent001', 'CFBundleDisplayName': 'Agent001', 'CFBundleIdentifier': 'uz.codify.yordamchi',
            'CFBundlePackageType': 'APPL', 'CFBundleExecutable': 'Agent001', 'CFBundleIconFile': 'Agent001.icns',
            'CFBundleVersion': VERSION, 'CFBundleShortVersionString': VERSION,
            'NSMicrophoneUsageDescription': 'Jonli suhbat uchun mikrofon kerak.',
            'NSScreenCaptureUsageDescription': 'Ekran bo‘yicha savollarga javob berish uchun.',
            'NSHighResolutionCapable': True}))
        bundle.write(ASSETS / 'app.icns', contents + 'Resources/Agent001.icns')
        _add_executable(bundle, contents + 'MacOS/Agent001',
                        (ROOT / 'scripts/desktop-launch-mac.sh').read_text(encoding='utf-8'))
    build_linux(output)
    if sys.platform == 'win32':
        compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        with tempfile.TemporaryDirectory() as temp:
            launcher = Path(temp) / 'Agent001.exe'
            subprocess.run([compiler, '/nologo', '/codepage:65001', '/target:winexe', '/r:System.Windows.Forms.dll', '/r:System.Drawing.dll',
                '/win32icon:' + str(ASSETS / 'a01-app.ico'),
                '/out:' + str(launcher), str(ROOT / 'scripts/DesktopLauncher.cs')], check=True)
            with zipfile.ZipFile(output / 'Agent001-Windows.zip', 'w', zipfile.ZIP_DEFLATED) as bundle:
                add_project(bundle, 'Agent001/')
                bundle.write(launcher, 'Agent001/Agent001.exe')
                bundle.write(ROOT / 'scripts/desktop-launch.ps1', 'Agent001/scripts/desktop-launch.ps1')
            nsis = os.environ.get('NSIS_COMPILER')
            if nsis:
                with zipfile.ZipFile(output/'Agent001-Windows.zip') as bundle:
                    bundle.extractall(temp)
                subprocess.run([nsis, '/INPUTCHARSET', 'UTF8', f'/DVERSION={VERSION}',
                    f'/DOUTPUT={output/"Agent001-Setup.exe"}', f'/DPAYLOAD={Path(temp)/"Agent001"}',
                    str(ROOT/'scripts/A01.nsi')], check=True)


if __name__ == '__main__':
    build(ROOT / 'dist')
