"""Malware scanning. ClamAV (clamd INSTREAM) when CLAMD_HOST is set; else built-in signature checks.
Production must run ClamAV (see infra) — the built-in check is a safety net, not a scanner."""

import asyncio
import struct

from ..config import get_settings

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
_EXECUTABLE_MAGIC = (b"MZ", b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


async def scan(data: bytes) -> tuple[bool, str]:
    """Return (clean, detail)."""
    s = get_settings()
    if s.clamd_host:
        return await _clamd(s.clamd_host, s.clamd_port, data)
    if EICAR in data:
        return False, "Eicar-Test-Signature"
    if data.startswith(_EXECUTABLE_MAGIC):
        return False, "Executable content"
    return True, "builtin-ok"


async def _clamd(host: str, port: int, data: bytes) -> tuple[bool, str]:
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=10)
    try:
        writer.write(b"zINSTREAM\0")
        for i in range(0, len(data), 65536):
            chunk = data[i : i + 65536]
            writer.write(struct.pack("!L", len(chunk)) + chunk)
        writer.write(struct.pack("!L", 0))
        await writer.drain()
        reply = (await asyncio.wait_for(reader.read(4096), timeout=60)).decode(errors="replace").strip("\0\n ")
    finally:
        writer.close()
    return reply.endswith("OK"), reply
