# HRMS – Shift-based Attendance (prototype of NEW_BRD.pdf)

Stack: KivyMD mobile app · Django REST Framework · JWT · PostgreSQL (SQLite fallback) · Celery + Beat · Pandas/Openpyxl · Buildozer.

## 1. Prerequisites
**Server PC (backend)**: Python 3.10+, pip, (optional) PostgreSQL 14+ and Redis 6+ for Celery.
**Developer PC (desktop test of the app)**: Python 3.10+, `pip install kivy==2.3.0 kivymd==1.2.0 requests`.
**APK build machine**: Linux/WSL2 Ubuntu 22.04, Python 3.10+, JDK 17, git, zip/unzip, autoconf, libtool,
pkg-config, zlib1g-dev, libncurses5-dev, libffi-dev, libssl-dev, ccache, `pip install buildozer cython==0.29.36`,
~10 GB disk and internet (Buildozer downloads Android SDK/NDK from dl.google.com).
**Phone**: Android 7.0+ (API 24), "Install unknown apps" allowed, same Wi-Fi as the server PC.

## 2. Run the backend
    cd backend
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py seed                 # demo users + December data
    python manage.py test                 # 4 tests incl. all BRD deviation examples
    WEEKLY_OFFS= python manage.py runserver 0.0.0.0:8000   # empty WEEKLY_OFFS allows punching on Sundays (demo)
PostgreSQL: set DB_NAME, DB_USER, DB_PASSWORD, DB_HOST. Celery: `celery -A config worker -l info` and
`celery -A config beat -l info` (finalizes yesterday at 00:30; manual: `python manage.py finalize`).

Logins - HR: hr@company.com / Hr@12345. Employees: alex@company.com, sarah@, rahul@, priya@, james@, riya@, vikram@ (all Emp@12345).

## 3. Run the app on desktop
    cd mobile && python main.py          # or set HRMS_SERVER, or edit the URL on the login screen

## 4. Build the APK
A (no Linux needed): GitHub Actions - push this folder to a GitHub repo, Actions > "Build HRMS APK", download artifact `hrms-apk`.
B (Linux/WSL): `cd mobile && buildozer android debug` -> `bin/hrms-1.0-arm64-v8a-debug.apk`.
Install with `adb install bin/*.apk` or copy to the phone. On the login screen enter `http://<server-PC-LAN-IP>:8000`
(Android emulator: `http://10.0.2.2:8000`).
