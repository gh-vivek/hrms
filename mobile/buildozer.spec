[app]
title = HRMS
package.name = hrms
package.domain = com.company
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0
requirements = python3,kivy==2.3.0,kivymd==1.2.0,pillow,requests,urllib3,idna,charset-normalizer,chardet,certifi
orientation = portrait
fullscreen = 0
android.permissions = INTERNET,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a
p4a.branch = v2024.01.21
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
