"""Установка и переключение версий GupkaMentor на Linux с systemd."""

import argparse
import base64
import getpass
import hashlib
import json
import os
import platform
import pwd
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from ops import (
    BACKUPS,
    CONFIG,
    CURRENT,
    DATA,
    DB,
    OPS,
    ROOT,
    atomic,
    backup,
    copy_db,
    lock,
    prune_named_release_backups,
    prune_pre_release_backups,
    prune_releases,
)

SOURCE = Path(__file__).resolve().parents[1]
RELEASES = ROOT / "releases"
PREVIOUS = ROOT / "previous"
ENV = CONFIG / "prod.env"
USER = "gupkamentor"
BUILD = "gupkamentor-build"
SERVICE = "gupkamentor.service"


def run(*args, cwd=None, user=None, env=None, timeout=120, capture=False):
    options = {}
    if user:
        options = {"user": user, "group": user, "extra_groups": []}
    return subprocess.run(
        args,
        cwd=cwd,
        check=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE if capture else None,
        text=True,
        env=env,
        **options,
    ).stdout


def initialize(domain, provider):
    if not domain or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", domain):
        raise ValueError("Укажите --domain без схемы и порта")
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    if CONFIG.is_symlink() or CONFIG.stat().st_uid or CONFIG.stat().st_mode & 0o077:
        raise ValueError("Для /etc/gupkamentor нужны root и режим 700")
    if ENV.exists():
        raise ValueError("prod.env уже существует")
    key = (
        getpass.getpass("Ключ " + provider + " (скрытый ввод): ")
        if sys.stdin.isatty()
        else sys.stdin.readline()
    ).strip()
    if not key or not re.fullmatch(r"[A-Za-z0-9._+/=-]+", key):
        raise ValueError("Проверьте ключ провайдера")
    values = {
        "LLM_ENV": "prod",
        "LLM_PROVIDER": provider,
        provider.upper() + "_API_KEY": key,
        "OPENROUTER_MODEL": "openrouter/free",
        "CLOUDRU_MODEL": "GigaChat/GigaChat-4-708B-A41",
        "BYOK_ENABLED": "true",
        "BYOK_ALLOW_PUBLIC_HOSTS": "true",
        "LLM_CREDENTIALS_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
        "JWT_SECRET": secrets.token_hex(48),
        "REGISTRATION_INVITE_CODE": secrets.token_urlsafe(24),
        "CORS_ORIGINS": "https://" + domain,
        "RATE_LIMIT_ENABLED": "true",
        "DAILY_TURN_LIMIT_PER_USER": "50",
        "DAILY_TURN_LIMIT_GLOBAL": "600",
        "LLM_MAX_TOKENS": "4096",
        "LOG_FORMAT": "json",
    }
    with ENV.open("x", encoding="utf-8") as file:
        file.writelines(f"{k}={v}\n" for k, v in values.items())
    print("Создан", ENV)


def config():
    if CONFIG.is_symlink() or CONFIG.stat().st_uid or CONFIG.stat().st_mode & 0o022:
        raise ValueError("Проверьте владельца и права каталога конфигурации")
    if ENV.is_symlink() or ENV.stat().st_uid or ENV.stat().st_mode & 0o077:
        raise ValueError("prod.env должен принадлежать root с режимом 600")
    values = {}
    for line in ENV.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]+", key) or key in values:
            raise ValueError("Некорректная или повторяющаяся строка prod.env")
        if key.startswith(("LD_", "PYTHON", "ALEMBIC_")) or key in {
            "PATH",
            "APP_BUILD_SHA",
            "FRONTEND_DIST_DIR",
            "DATABASE_URL",
            "BACKUP_STATUS_FILE",
        }:
            raise ValueError("Зарезервированный параметр " + key)
        if value.strip() != value or value.startswith(("'", '"', "<")) or "\\" in value:
            raise ValueError("Проверьте значение " + key)
        values[key] = value
    if values.get("LLM_ENV") != "prod" or not values.get("CORS_ORIGINS"):
        raise ValueError("Укажите LLM_ENV=prod и CORS_ORIGINS")
    return values


def prepare():
    if shutil.which("systemctl") is None or not Path("/run/systemd/system").is_dir():
        raise ValueError("Требуется Linux с systemd")
    for user in (USER, BUILD):
        try:
            pwd.getpwnam(user)
        except KeyError:
            run(
                "useradd",
                "--system",
                "--user-group",
                "--no-create-home",
                "--shell",
                "/usr/sbin/nologin",
                user,
            )
    for path, mode in (
        (ROOT, 0o755),
        (RELEASES, 0o755),
        (DATA, 0o750),
        (OPS, 0o755),
        (BACKUPS, 0o700),
    ):
        path.mkdir(mode=mode, parents=True, exist_ok=True)
        if path.is_symlink() or (
            path != DATA and (path.stat().st_uid or path.stat().st_mode & 0o022)
        ):
            raise ValueError("Небезопасный владелец или права " + str(path))
    shutil.chown(DATA, USER, USER)
    BACKUPS.chmod(0o700)


def runtime(release):
    info = json.loads((release / "release.json").read_text())
    return {
        "DATABASE_URL": "sqlite+aiosqlite:///" + str(DB),
        "FRONTEND_DIST_DIR": str(release / "frontend/dist"),
        "APP_BUILD_SHA": info["sha"],
        "BACKUP_STATUS_FILE": str(OPS / "backup.json"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def app_command(release, *args):
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", **config(), **runtime(release)}
    base = release / "backend"
    run(
        base / ".venv/bin/python",
        "-m",
        *args,
        user=USER,
        env=env,
        cwd=base,
        timeout=300,
    )


def prepare_python(backend, step):
    pool = ROOT / "python-envs"
    pool.mkdir(exist_ok=True)
    identity = hashlib.sha256()
    identity.update((backend / "requirements.txt").read_bytes())
    identity.update(repr((sys.version, sysconfig.get_platform(), platform.libc_ver())).encode())
    identity.update(Path(sys.executable).resolve().read_bytes())
    environment = pool / identity.hexdigest()
    marker = environment / ".ready"
    if not marker.is_file():
        if environment.exists():
            shutil.rmtree(environment)
        environment.mkdir()
        shutil.chown(environment, BUILD, BUILD)
        try:
            step(sys.executable, "-m", "venv", environment, cwd=backend)
            python = environment / "bin/python"
            step(python, "-m", "pip", "install", "-r", "requirements.txt", cwd=backend)
            step(python, "-m", "pip", "check", cwd=backend)
            run("chown", "-hR", "root:root", environment)
            atomic(marker, "ready\n", 0o644)
        except BaseException:
            shutil.rmtree(environment)
            raise
    (backend / ".venv").symlink_to(environment, target_is_directory=True)


def extract_frontend(archive, front, origin):
    dist = front / "dist"
    dist.mkdir()
    with tarfile.open(archive, "r:gz") as source:
        total = 0
        for count, item in enumerate(source, 1):
            total += item.size
            if count > 3000 or total > 80 * 1024**2:
                raise ValueError("Сборка фронтенда превышает лимит")
            if not (item.isfile() or item.isdir()):
                raise ValueError("Сборка фронтенда содержит ссылку или специальный файл")
            source.extract(item, dist, filter="data")
    if f'rel="canonical" href="{origin}/"' not in (dist / "index.html").read_text():
        raise ValueError("Сборка фронтенда выпущена для другого домена")


def build(release, origin, frontend_archive=None):
    front = release / "frontend"
    backend = release / "backend"
    run("chown", "-R", BUILD + ":" + BUILD, front)
    with tempfile.TemporaryDirectory() as home:
        shutil.chown(home, BUILD, BUILD)
        env = {
            "PATH": os.environ["PATH"],
            "HOME": home,
            "LANG": "C.UTF-8",
            "VITE_SITE_URL": origin,
        }

        def step(*args, cwd=front):
            run(*args, user=BUILD, cwd=cwd, env=env, timeout=600)

        prepare_python(backend, step)
        if frontend_archive is None:
            step("npm", "ci", "--no-audit", "--no-fund")
            step("npm", "run", "build")
    if frontend_archive is not None:
        extract_frontend(frontend_archive, front, origin)
    run("chown", "-hR", "root:root", front)
    for path in front.iterdir():
        if path.name != "dist":
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
    tests = backend / "tests"
    if tests.is_dir():
        shutil.rmtree(tests)
    files = sorted(str(path.relative_to(front / "dist/assets"))
                   for path in (front / "dist/assets").rglob("*") if path.is_file())
    atomic(release / "assets.json", json.dumps(files), 0o644)


def stage(frontend_archive=None):
    origin = config()["CORS_ORIGINS"]

    def git(*args):
        return run(
            "git", "-c", f"safe.directory={SOURCE}", "-C", SOURCE, *args, capture=True
        ).strip()

    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Сначала зафиксируйте изменения в Git")
    sha = git("rev-parse", "HEAD")
    release = RELEASES / (sha[:12] + "-" + secrets.token_hex(4))
    release.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "source.tar"
        run(
            "git",
            "-c",
            f"safe.directory={SOURCE}",
            "-C",
            SOURCE,
            "archive",
            "--output",
            path,
            sha,
            "frontend",
            "backend",
            "deploy",
        )
        with tarfile.open(path) as src:
            src.extractall(release, filter="data")
    atomic(
        release / "release.json", json.dumps({"sha": sha[:12], "origin": origin}), 0o644
    )
    atomic(
        release / "release.env",
        "".join(f"{key}={value}\n" for key, value in runtime(release).items()),
        0o644,
    )
    try:
        build(release, origin, frontend_archive)
        app_command(release, "scripts.preflight")
    except BaseException:
        # Каталог создан этим запуском и ещё не подключён к сервису.
        shutil.rmtree(release)
        raise
    return release


def link(path, release):
    tmp = ROOT / (".switch-" + secrets.token_hex(6))
    tmp.symlink_to(release)
    tmp.replace(path)


def sync_assets(source, target):
    # Файлы текущей и предыдущей сборки доступны и после отката.
    src = source / "frontend/dist/assets"
    dest = target / "frontend/dist/assets"
    manifest = source / "assets.json"
    names = (json.loads(manifest.read_text()) if manifest.is_file()
             else [str(path.relative_to(src)) for path in src.rglob("*") if path.is_file()])
    for name in names:
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Недопустимый путь статического файла")
        item = src / relative
        other = dest / item.relative_to(src)
        if item.is_file() and not other.exists():
            other.parent.mkdir(parents=True, exist_ok=True)
            os.link(item, other)


def install_units(release):
    for unit in (release / "deploy").glob("gupkamentor*.*"):
        if unit.suffix in {".service", ".timer"}:
            atomic(Path("/etc/systemd/system") / unit.name, unit.read_text(), 0o644)
    run("systemctl", "daemon-reload")


def start(release):
    link(CURRENT, release)
    install_units(release)
    run("systemctl", "start", SERVICE)
    expected = runtime(release)["APP_BUILD_SHA"]
    for _ in range(30):
        try:
            with urlopen("http://127.0.0.1:8000/api/v1/health", timeout=1) as resp:
                health = json.load(resp)
            if (
                health.get("build_sha") == expected
                and health.get("status") == health.get("db") == "ok"
            ):
                if (release / "deploy/gupkamentor-digest.timer").is_file():
                    run("systemctl", "enable", "--now", "gupkamentor-digest.timer")
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError("Новая версия не прошла проверку /health")


def restore(snapshot):
    # Только при остановленном сервисе. Подготовка идёт вне доступного приложению каталога.
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        staged = Path(tmp) / "restore.sqlite"
        copy_db(snapshot, staged, offline=True)
        shutil.chown(staged, USER, USER)
        staged.chmod(0o600)
        for suffix in ("-wal", "-shm"):
            Path(str(DB) + suffix).unlink(missing_ok=True)
        staged.replace(DB)


def rotate_secret():
    values = config()
    values["JWT_SECRET"] = secrets.token_hex(48)
    atomic(ENV, "".join(f"{key}={value}\n" for key, value in values.items()))


def activate(target, old, rollback, restore_db):
    if restore_db and (
        not (BACKUPS / (old.name + ".sqlite")).is_file()
        or not (old / "parent").exists()
        or (old / "parent").read_text() != target.name
    ):
        raise ValueError("Нет снимка для этой пары релизов")
    if old:
        sync_assets(old, target)
        if (old / "deploy/gupkamentor-digest.timer").is_file():
            run("systemctl", "disable", "--now", "gupkamentor-digest.timer")
            run("systemctl", "stop", "gupkamentor-digest.service")
        run("systemctl", "stop", SERVICE)
    saved = None
    started = False
    try:
        if old:
            saved = backup("before")
        if restore_db:
            snapshot = BACKUPS / (old.name + ".sqlite")
            rotate_secret()
            restore(snapshot)
        if not rollback:
            app_command(target, "alembic", "upgrade", "head")
        app_command(target, "alembic", "check")
        if old and not rollback:
            os.link(saved, BACKUPS / (target.name + ".sqlite"))
            atomic(target / "parent", old.name)
        started = True
        start(target)
    except BaseException:
        if started:
            run("systemctl", "stop", SERVICE)
        if old:
            if saved and (not rollback or restore_db):
                if started:
                    backup("failed")
                restore(saved)
            start(old)
        raise
    if old:
        link(PREVIOUS, old)
    run("systemctl", "enable", SERVICE)
    run(
        "systemctl",
        "enable",
        "--now",
        "gupkamentor-backup.timer",
        "gupkamentor-monitor.timer",
    )
    print("Активная версия", target.name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["init", "install", "update", "check", "rollback", "backup"]
    )
    parser.add_argument("--restore-snapshot", action="store_true")
    parser.add_argument("--frontend-archive", type=Path)
    parser.add_argument("--domain")
    parser.add_argument(
        "--provider", choices=["openrouter", "cloudru"], default="cloudru"
    )
    args = parser.parse_args()
    if args.frontend_archive and args.command not in ("install", "update"):
        parser.error("--frontend-archive доступен при установке и обновлении")
    if os.geteuid() or sys.version_info < (3, 12):
        raise ValueError("Запускайте от root на Python 3.12+")
    if args.restore_snapshot and args.command != "rollback":
        parser.error("--restore-snapshot разрешён только при откате")
    if args.command == "init":
        os.umask(0o077)
        initialize(args.domain, args.provider)
        return
    os.umask(0o022)
    config()
    prepare()
    with lock():
        current = CURRENT.resolve(strict=True) if CURRENT.is_symlink() else None
        if args.command == "backup":
            backup()
            return
        if args.command == "install":
            if (
                current
                or DB.exists()
                or Path("/etc/systemd/system/gupkamentor.service").exists()
            ):
                raise ValueError(
                    "Обнаружена существующая установка. Автоматическая замена запрещена"
                )
        elif not current:
            raise ValueError("Сначала выполните install")
        if args.command == "check":
            app_command(current, "scripts.preflight")
            app_command(current, "alembic", "check")
            return
        rollback = args.command == "rollback"
        target = PREVIOUS.resolve(strict=True) if rollback else stage(args.frontend_archive)
        if rollback:
            app_command(target, "scripts.preflight")
        activate(target, current, rollback, args.restore_snapshot)
        if not current:
            backup()
        elif not rollback and any(
            (CONFIG / flag).is_file()
            for flag in ("keep-two-releases", "keep-three-releases", "keep-four-releases")
        ):
            try:
                prune_releases()
                prune_pre_release_backups()
                prune_named_release_backups(target, current)
            except (OSError,ValueError) as error:
                print("Очистка сборок отложена:", error, file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        sqlite3.Error,
    ) as error:
        raise SystemExit(f"Операция прервана: {error}") from None
