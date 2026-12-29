"""Ежедневные копии SQLite и уведомления о недоступности сервиса."""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sqlite3
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path("/opt/gupkamentor")
DATA = Path("/var/lib/gupkamentor")
DB = DATA / "gupkamentor.sqlite"
BACKUPS = Path("/var/backups/gupkamentor")
OPS = Path("/var/lib/gupkamentor-ops")
CONFIG = Path("/etc/gupkamentor")
CURRENT = ROOT / "current"
RETAINED_RELEASES = 3


@contextlib.contextmanager
def lock():
    import fcntl

    with (ROOT / ".deploy.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def atomic(path, content, mode=0o600):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(content.encode())
        os.chmod(handle.name, mode)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, path)


def obsolete_releases(root, current, previous):
    """Отбираем только проверенные каталоги выпусков, сохраняя цепочку отката."""
    if root.is_symlink() or root.resolve() != root.absolute():
        raise ValueError("Недопустимый каталог сборок")
    valid = {}
    for folder in root.iterdir():
        if not re.fullmatch(r"[a-f0-9]{12}-[a-f0-9]{8}", folder.name):
            continue
        if folder.is_symlink() or not folder.is_dir() or folder.is_mount():
            continue
        metadata = folder / "release.json"
        if metadata.is_symlink() or not metadata.is_file():
            continue
        if json.loads(metadata.read_text()).get("sha") == folder.name[:12]:
            valid[folder.name] = folder
    if current not in valid.values() or previous not in valid.values():
        raise ValueError("Не удалось подтвердить текущую и резервную сборки")
    keep = {current, previous}
    for release in (current, previous):
        visited = set()
        while len(keep) < RETAINED_RELEASES and (release / "parent").is_file():
            if release in visited:
                break
            visited.add(release)
            parent = valid.get((release / "parent").read_text().strip())
            if not parent:
                break
            if release == parent:
                break
            keep.add(parent)
            release = parent
    candidates = sorted(set(valid.values()) - keep, key=lambda p:p.stat().st_mtime_ns, reverse=True)
    return candidates[RETAINED_RELEASES-len(keep):]


def prune_releases():
    """Вызывается под блокировкой выпуска после проверки новой версии."""
    root = ROOT / "releases"
    current = CURRENT.resolve(strict=True)
    previous = (ROOT / "previous").resolve(strict=True)
    for folder in obsolete_releases(root, current, previous):
        if folder.resolve(strict=True).parent != root or folder.is_symlink():
            raise ValueError("Путь сборки изменился")
        shutil.rmtree(folder)
        print("Удалена устаревшая сборка", folder.name)
    pool = ROOT / "python-envs"
    if not pool.is_dir() or pool.resolve() != pool:
        return
    referenced = {
        (release / "backend/.venv").resolve()
        for release in root.iterdir()
        if release.is_dir()
    }
    for folder in pool.iterdir():
        if (
            re.fullmatch(r"[a-f0-9]{64}", folder.name)
            and folder.is_dir()
            and folder.resolve() == folder
            and not folder.is_mount()
            and folder not in referenced
            and (folder / ".ready").is_file()
        ):
            shutil.rmtree(folder)
            print("Удалено неиспользуемое Python-окружение", folder.name)


def verify(connection):
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise RuntimeError("Нарушена целостность SQLite")
    if not connection.execute("SELECT version_num FROM alembic_version").fetchone():
        raise RuntimeError("Не определена версия схемы")


def prune_pre_release_backups():
    """Хранит последние семь снимков и отдельные ссылки для штатного отката."""
    snapshots = sorted(
        (path for path in BACKUPS.iterdir()
         if re.fullmatch(r"before-[0-9]{8}T[0-9]{12}Z\.sqlite", path.name)
         and not path.is_symlink() and path.is_file()),
        reverse=True,
    )
    for snapshot in snapshots[7:]:
        snapshot.unlink()


def copy_db(source, target, *, offline=False):
    if source.is_symlink() or not source.is_file() or source.stat().st_size == 0:
        raise ValueError("Исходная БД отсутствует или некорректна")
    start = time.monotonic()

    def progress(status, remaining, total):
        if time.monotonic() - start > 300:
            raise TimeoutError("Превышено время копирования")

    with (
        contextlib.closing(
            sqlite3.connect(
                source.as_uri()
                + (
                    "?mode=ro&immutable=1"
                    if offline and not Path(str(source) + "-wal").exists()
                    else "?mode=ro"
                ),
                uri=True,
            )
        ) as src,
        contextlib.closing(sqlite3.connect(target)) as dst,
    ):
        src.backup(dst, pages=256, progress=progress)
        dst.execute("PRAGMA journal_mode=DELETE")
        verify(dst)


def encrypted_export(snapshot):
    """Упаковывает проверенный снимок только при явной настройке получателя."""
    recipient = CONFIG / "backup.age.pub"
    if not recipient.exists():
        return
    key = recipient.read_text().strip()
    if not key.startswith("age1") or not key.isalnum():
        raise ValueError("Укажите один публичный ключ age")
    with tempfile.TemporaryDirectory(dir=BACKUPS) as folder:
        pending = Path(folder) / "backup.age"
        subprocess.run(
            ["/usr/bin/age", "-r", key, "-o", str(pending), str(snapshot)],
            check=True, stdin=subprocess.DEVNULL, timeout=120,
        )
        if not pending.stat().st_size:
            raise RuntimeError("Пустой архив age")
        pending.chmod(0o600)
        pending.replace(BACKUPS / "latest.sqlite.age")


def backup(label="daily"):
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    final = BACKUPS / f"{label}-{stamp}.sqlite"
    with tempfile.NamedTemporaryFile(dir=BACKUPS, delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        copy_db(DB, pending, offline=label != "daily")
        if label == "daily":
            # Проверяем восстановление в изолированной папке до ротации.
            with tempfile.TemporaryDirectory(dir=BACKUPS) as folder:
                copy_db(pending, Path(folder) / "restored.sqlite", offline=True)
        pending.replace(final)
    finally:
        pending.unlink(missing_ok=True)
    marker = {
        "verified_at": datetime.now(UTC).isoformat(),
        "bytes": final.stat().st_size,
    }
    atomic(OPS / "backup.json", json.dumps(marker), 0o644)
    if label == "daily":
        for old in sorted(BACKUPS.glob("daily-*.sqlite"), reverse=True)[7:]:
            old.unlink()
        encrypted_export(final)
    print("Копия проверена", final.name)
    return final


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(url, data=None, *, headers=None):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or not parts.hostname
        or parts.username
        or parts.fragment
    ):
        raise ValueError("Нужен HTTPS URL без учётных данных")
    req = Request(
        url, data=data, headers={"Content-Type": "application/json", **(headers or {})}
    )
    with build_opener(NoRedirect()).open(req, timeout=8) as response:
        return response.read(16384)


def healthy(origin, sha):
    try:
        result = json.loads(request(origin + "/api/v1/health"))
        return (
            isinstance(result, dict)
            and result.get("status") == "ok"
            and result.get("db") == "ok"
            and result.get("build_sha") == sha
        )
    except (ValueError, OSError):
        return False


def email_alert(release, event):
    recipient = (CONFIG / "alert.email").read_text().strip()
    if not recipient or any(c in recipient for c in ",;\r\n"):
        raise ValueError("Укажите один адрес оповещений")
    settings = {}
    for line in (CONFIG / "prod.env").read_text().splitlines():
        key, _, value = line.partition("=")
        if key in {"RESEND_API_KEY", "RESEND_FROM_EMAIL"}:
            settings[key] = value.strip()
    title = {
        "down": "Сайт недоступен",
        "recovered": "Сайт снова доступен",
        "test": "Проверка оповещений",
    }[event]
    payload = {
        "from": settings["RESEND_FROM_EMAIL"],
        "to": [recipient],
        "subject": f"GupkaMentor · {title}",
        "text": f"{title}\n{release['origin']}\nСборка {release['sha']}\n{datetime.now(UTC).isoformat()}",
    }
    result = request(
        "https://api.resend.com/emails",
        json.dumps(payload).encode(),
        headers={
            "Authorization": "Bearer " + settings["RESEND_API_KEY"],
            "User-Agent": "GupkaMentor-Monitor/1.0",
        },
    )
    if not json.loads(result).get("id"):
        raise ValueError("Resend не подтвердил приём письма")


def record_resources(now, memory, load, disk):
    path = OPS / "resources.json"
    rows = []
    with contextlib.suppress(ValueError, OSError):
        rows = json.loads(path.read_text())
    if not isinstance(rows, list):
        rows = []
    if rows and rows[-1][0] // 900 == now // 900:
        return
    rows.append([now, memory, load, disk])
    atomic(path, json.dumps(rows[-672:]), 0o644)


def sample_resources():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            record_resources(int(time.time()), int(line.split()[1]) * 1024,
                             round(os.getloadavg()[0], 2), shutil.disk_usage(DATA).free)
            break


def monitor():
    with contextlib.suppress(OSError, ValueError, IndexError, TypeError):
        sample_resources()
    # Только публичные данные релиза. URL вебхука хранится отдельно от приложения.
    release = json.loads((CURRENT / "release.json").read_text())
    path = ROOT / ".monitor.json"
    old = (
        json.loads(path.read_text())
        if path.exists()
        else {"down": False, "failures": 0}
    )
    ok = healthy(release["origin"], release["sha"])
    failures = 0 if ok else old["failures"] + 1
    down = failures >= 2
    if down != old["down"]:
        event = "down" if down else "recovered"
        payload = {"event": event, "url": release["origin"], "sha": release["sha"]}
        print("GupkaMentor", event, release["origin"], flush=True)
        hook = CONFIG / "alert.url"
        if (CONFIG / "alert.email").exists():
            email_alert(release, event)
        elif hook.exists():
            request(hook.read_text().strip(), json.dumps(payload).encode())
    atomic(path, json.dumps({"down": down, "failures": failures}))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["backup"]:
            with lock():
                backup()
        elif sys.argv[1:] == ["test-email"]:
            email_alert(json.loads((CURRENT / "release.json").read_text()), "test")
            print("Resend принял проверочное письмо")
        elif sys.argv[1:] == ["monitor"]:
            monitor()
        else:
            raise SystemExit("ops.py backup | monitor | test-email")
    except (OSError, ValueError, RuntimeError, sqlite3.Error, KeyError) as exc:
        # Не заносим в журнал URL вебхука и токены.
        raise SystemExit(f"Операция не выполнена ({type(exc).__name__})") from None
