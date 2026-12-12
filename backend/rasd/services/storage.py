"""Evidence/object storage: content-addressed files outside relational rows, with checksum,
type/size restriction, magic-byte checks and optional ClamAV scanning."""

from __future__ import annotations

import hashlib
import os
import re
import socket
import struct
import uuid
from pathlib import Path

from rasd.config import get_settings

ALLOWED_TYPES = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "text/csv": None,
    "application/json": None,
    "text/plain": None,
}
EXTENSIONS = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".csv": "text/csv", ".json": "application/json", ".txt": "text/plain"}


class UploadRejected(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def sanitize_filename(name: str) -> str:
    name = os.path.basename(name or "upload")
    name = re.sub(r"[^A-Za-z0-9._\-؀-ۿ ]", "_", name).strip(" .") or "upload"
    return name[:120]


def detect_type(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    ctype = EXTENSIONS.get(ext)
    if ctype is None:
        raise UploadRejected("file_type_not_allowed", f"File type {ext or '(none)'} is not allowed")
    magic = ALLOWED_TYPES[ctype]
    if magic is not None and not any(data.startswith(m) for m in magic):
        raise UploadRejected("file_signature_mismatch", "File content does not match its extension")
    if magic is None:
        try:
            data[:65536].decode("utf-8")
        except UnicodeDecodeError:
            raise UploadRejected("file_not_text", "Text file is not valid UTF-8")
        if b"\x00" in data[:65536]:
            raise UploadRejected("file_not_text", "Text file contains binary data")
    return ctype


def _clamav_scan(data: bytes) -> str:
    s = get_settings()
    if not s.clamav_host:
        return "basic_checks_passed"
    with socket.create_connection((s.clamav_host, s.clamav_port), timeout=30) as sock:
        sock.sendall(b"zINSTREAM\0")
        for i in range(0, len(data), 8192):
            chunk = data[i : i + 8192]
            sock.sendall(struct.pack("!L", len(chunk)) + chunk)
        sock.sendall(struct.pack("!L", 0))
        reply = sock.recv(4096).decode(errors="replace")
    if "FOUND" in reply:
        raise UploadRejected("malware_detected", "Upload rejected by antivirus scan")
    return "clean"


def store(tenant_id: uuid.UUID, filename: str, data: bytes) -> dict:
    s = get_settings()
    if len(data) == 0:
        raise UploadRejected("file_empty", "File is empty")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise UploadRejected("file_too_large", f"File exceeds {s.max_upload_mb} MB")
    clean_name = sanitize_filename(filename)
    ctype = detect_type(clean_name, data)
    scan_status = _clamav_scan(data)
    checksum = hashlib.sha256(data).hexdigest()
    key = f"{tenant_id}/{checksum[:2]}/{checksum}"
    path = Path(s.storage_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o600)
        tmp.replace(path)
    return {"object_key": key, "checksum": checksum, "content_type": ctype, "size_bytes": len(data),
            "filename": clean_name, "scan_status": scan_status}


def read(tenant_id: uuid.UUID, object_key: str) -> bytes:
    if not object_key.startswith(f"{tenant_id}/") or ".." in object_key:
        raise PermissionError("object key outside tenant scope")
    path = Path(get_settings().storage_dir) / object_key
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != object_key.rsplit("/", 1)[-1]:
        raise OSError("stored object failed checksum verification")
    return data
