# -*- mode: python ; coding: utf-8 -*-
# disparo.spec — PyInstaller spec para JOTA Disparo WhatsApp

block_cipher = None

a = Analysis(
    ['disparo.py'],
    pathex=[],
    binaries=[],
    datas=[
        # Inclui o servidor Node.js e config
        ('wa-server.js', '.'),
        # Config Twilio (se existir)
        ('twilio_config.json', '.'),
    ],
    hiddenimports=[
        'requests',
        'twilio',
        'twilio.rest',
        'twilio.http',
        'twilio.http.http_client',
        'sqlite3',
        'tkinter',
        'tkinter.ttk',
        'tkinter.messagebox',
        'tkinter.scrolledtext',
        '_tkinter',
        'pkg_resources.py2_warn',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'numpy', 'pandas', 'PIL', 'cv2'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='JOTA Disparo',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,          # sem janela de console
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icon.ico',
    version=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='JOTA Disparo',
)
