"""Временный HTTPS-прокси на loopback для проверки SSE в браузере."""

import asyncio
import contextlib
import re
import socket
import ssl
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path

import httpx


def prepare(folder: Path, upstream: int, caddy: bool = False) -> tuple[int, Path]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            "privkey.pem",
            "-out",
            "fullchain.pem",
        ],
        cwd=folder,
        timeout=15,
        check=True,
        stderr=subprocess.DEVNULL,
    )
    if caddy:
        fixture = Path(__file__).resolve().parents[2] / "deploy/Caddyfile"
        site = (
            fixture.read_text(encoding="utf-8")
            .replace(
                "{$GUPKAMENTOR_DOMAIN::80} {",
                f"https://127.0.0.1:{port} {{\n tls fullchain.pem privkey.pem",
            )
            .replace("127.0.0.1:8000", f"127.0.0.1:{upstream}")
        )
        config = folder / "Caddyfile"
        config.write_text(
            "{\n admin off\n auto_https disable_redirects\n}\n" + site, encoding="utf8"
        )
        return port, config
    fixture = Path(__file__).resolve().parents[2] / "deploy/nginx.conf"
    site = fixture.read_text(encoding="utf-8").replace(
        "listen 443 ssl;", f"listen 127.0.0.1:{port} ssl;"
    )
    version = subprocess.run(
        ["nginx", "-v"], capture_output=True, timeout=10, check=True, text=True
    )
    match = re.search(r"nginx/(\d+)\.(\d+)\.(\d+)", version.stderr)
    if match and tuple(map(int, match.groups())) < (1, 25, 1):
        site = site.replace("ssl;", "ssl http2;").replace("http2 on;", "")
    site = site.replace("127.0.0.1:8000", f"127.0.0.1:{upstream}").replace(
        "/etc/letsencrypt/live/mentor.example/", str(folder) + "/"
    )
    config = folder / "nginx.conf"
    (folder / "logs").mkdir()
    config.write_text(
        f"""daemon off;
master_process off;
error_log stderr;
pid {folder}/test.pid;
events {{}}
http {{
access_log off;
client_body_temp_path {folder}/body;
proxy_temp_path {folder}/proxy;
fastcgi_temp_path {folder}/fastcgi;
uwsgi_temp_path {folder}/uwsgi;
scgi_temp_path {folder}/scgi;
{site}
}}
""",
        encoding="utf8",
    )
    return port, config


@contextlib.asynccontextmanager
async def https_proxy(folder: Path, upstream: int, *, caddy: bool) -> AsyncIterator[int]:
    port, config = await asyncio.to_thread(prepare, folder, upstream, caddy)
    command = (
        ["caddy", "run", "--config", str(config)]
        if caddy
        else ["nginx", "-p", str(folder), "-c", str(config)]
    )
    process = await asyncio.create_subprocess_exec(
        *command, cwd=folder, stdin=asyncio.subprocess.DEVNULL
    )
    try:
        ctx = ssl.create_default_context(cafile=str(folder / "fullchain.pem"))
        async with httpx.AsyncClient(
            base_url=f"https://127.0.0.1:{port}", verify=ctx, trust_env=False
        ) as client:
            for _ in range(50):
                if process.returncode is not None:
                    raise RuntimeError("Прокси завершился до проверки")
                try:
                    health = await client.get("/api/v1/health")
                    health.raise_for_status()
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.1)
            else:
                raise TimeoutError("Прокси не запустился")
            large = await client.post("/api/v1/auth/login", content=b"x" * 2150000)
            assert large.status_code == 413 and large.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
            yield port
            offline = await client.get("/api/v1/health")
            assert (
                offline.status_code == 502 and offline.json()["error"]["code"] == "INTERNAL_ERROR"
            )
            assert offline.headers["cache-control"] == "no-store"
    finally:
        if process.returncode is None:
            process.terminate()
            await asyncio.wait_for(process.wait(), 8)
