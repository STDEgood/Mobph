"""IR → AndroidManifest.xml"""

from ..ir.nodes import IRProgram


# 语言里的权限名 → Android 权限（新系统要求新权限的，两个都申明）
PERMISSION_MAP = {
    'camera':       ['android.permission.CAMERA'],
    'vibrate':      ['android.permission.VIBRATE'],
    'storage':      ['android.permission.READ_EXTERNAL_STORAGE',
                     'android.permission.READ_MEDIA_IMAGES'],
    'location':     ['android.permission.ACCESS_FINE_LOCATION',
                     'android.permission.ACCESS_COARSE_LOCATION'],
    'microphone':   ['android.permission.RECORD_AUDIO'],
    'notification': ['android.permission.POST_NOTIFICATIONS'],
}


def gen_manifest(program: IRProgram, min_sdk: int = 21, target_sdk: int = 34,
                 has_icon: bool = False, version_name: str = '1.0',
                 version_code: int = 1) -> str:
    pkg = program.package
    if has_icon:
        icon_attr = 'android:icon="@mipmap/ic_launcher"'
    else:
        icon_attr = 'android:icon="@android:drawable/sym_def_app_icon"'

    perm_lines = ['    <uses-permission android:name="android.permission.INTERNET" />']
    for key in sorted(set(getattr(program, 'permissions', []) or [])):
        for name in PERMISSION_MAP.get(key, []):
            if name == 'android.permission.INTERNET':
                continue
            perm_lines.append(f'    <uses-permission android:name="{name}" />')
    perms = '\n'.join(perm_lines)

    return f'''<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="{pkg}"
    android:versionCode="{version_code}"
    android:versionName="{_esc(version_name)}">

    <uses-sdk
        android:minSdkVersion="{min_sdk}"
        android:targetSdkVersion="{target_sdk}" />

{perms}

    <application
        android:label="{_esc(program.title)}"
        {icon_attr}
        android:usesCleartextTraffic="true"
        android:allowBackup="true">

        <activity
            android:name=".MainActivity"
            android:exported="true"
            android:windowSoftInputMode="adjustResize"
            android:label="{_esc(program.title)}">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
'''


def _esc(s: str) -> str:
    return (s.replace('&', '&amp;')
             .replace('<', '&lt;')
             .replace('>', '&gt;')
             .replace('"', '&quot;'))