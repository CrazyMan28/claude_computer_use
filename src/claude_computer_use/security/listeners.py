"""The phone listener: its certificate, and a supervisor that never gives up.

Tailscale may be off, late or change address. None of that may stop the main
server, so this runs on its own and retries with a growing delay.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import ipaddress
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Awaitable, Callable, NamedTuple, Optional

from claude_computer_use import config as cfgmod
from claude_computer_use.security import sockets

DEVICE_PORT = 8834
_NETS = [ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48")]


class Certificate(NamedTuple):
    cert: Path
    key: Path
    fingerprint: str  # SHA-256 of the DER certificate; the phone pins it


def certificate() -> Certificate:
    """This computer's own certificate, made once. The phone trusts only it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    base = cfgmod.config_dir() / "tls"
    cert_p, key_p = base / "cert.pem", base / "key.pem"
    if not (cert_p.exists() and key_p.exists()):
        base.mkdir(parents=True, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ccu")])
        now = dt.datetime.now(dt.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=3650))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("ccu.internal")]), False)
                .sign(key, hashes.SHA256()))
        fd = os.open(key_p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
        cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    der = x509.load_pem_x509_certificate(cert_p.read_bytes()).public_bytes(serialization.Encoding.DER)
    return Certificate(cert_p, key_p, hashlib.sha256(der).hexdigest())


def is_tailscale(host: str) -> bool:
    try:
        # Python takes anything at all after a %, and a link would read some of it as another host.
        return "%" not in host and any(ipaddress.ip_address(host) in n for n in _NETS)
    except ValueError:
        return False


def tailscale_exe() -> Optional[str]:
    if sys.platform == "win32":
        p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
        return str(p) if p.exists() else None
    return shutil.which("tailscale")


def tailscale_ip() -> Optional[str]:
    exe = tailscale_exe()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "ip", "-4"], capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return next((ip for ip in out.split() if is_tailscale(ip)), None)


async def supervise(find_ip: Callable[[], Optional[str]], serve: Callable[[str], Awaitable[None]],
                    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
    """Serve whenever there is a Tailscale address. Only cancelling ends this."""
    delay = 2.0
    while True:
        ip = await asyncio.to_thread(find_ip)
        if ip:
            started = asyncio.get_running_loop().time()
            try:
                await serve(ip)
            except (Exception, SystemExit) as exc:  # noqa: BLE001 - uvicorn exits on a bad bind
                print(f"ccu: phone listener stopped ({type(exc).__name__}); retrying", flush=True)
            if asyncio.get_running_loop().time() - started > 60:
                delay = 2.0
        await sleep(delay)
        delay = min(delay * 2, 60.0)


async def serve_device(app, ip: str, port: int = DEVICE_PORT,
                       find_ip: Callable[[], Optional[str]] = tailscale_ip, every: float = 30) -> None:
    """Serve until this computer's Tailscale address goes away or changes."""
    import uvicorn

    if not is_tailscale(ip):
        raise OSError("not a Tailscale address")
    c = certificate()
    sock = socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((ip, port))
        server = uvicorn.Server(uvicorn.Config(
            app, log_level="warning", access_log=False, proxy_headers=False, server_header=False,
            ssl_certfile=str(c.cert), ssl_keyfile=str(c.key), timeout_graceful_shutdown=2,
            **sockets.OPTIONS))

        async def watch():
            while await asyncio.to_thread(find_ip) == ip:
                await asyncio.sleep(every)
            server.should_exit = True

        w = asyncio.create_task(watch())
        try:
            await server._serve([sock])  # _serve: leave Ctrl+C to the main server
        finally:
            w.cancel()
    finally:
        sock.close()
