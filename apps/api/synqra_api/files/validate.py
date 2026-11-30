"""Upload validation: allow-listed types, checked by extension AND content signature."""

import zipfile
from io import BytesIO

ALLOWED: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
}
_OOXML_MARKER = {".docx": "word/", ".xlsx": "xl/", ".pptx": "ppt/"}


class UploadRejected(Exception):
    pass


def detect(filename: str, data: bytes) -> tuple[str, str]:
    """Return (extension, mime) or raise UploadRejected."""
    name = filename.lower()
    ext = name[name.rfind(".") :] if "." in name else ""
    if ext not in ALLOWED:
        raise UploadRejected("This file type is not supported. Use PDF, DOCX, XLSX, PPTX, CSV, TXT or MD.")
    if not data:
        raise UploadRejected("The file is empty.")
    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise UploadRejected("The file is not a valid PDF.")
    if ext in _OOXML_MARKER:
        try:
            with zipfile.ZipFile(BytesIO(data)) as z:
                names = z.namelist()
                if not any(n.startswith(_OOXML_MARKER[ext]) for n in names):
                    raise UploadRejected(f"The file is not a valid {ext[1:].upper()} document.")
                if sum(i.file_size for i in z.infolist()) > 300 * 1024 * 1024:
                    raise UploadRejected("The document expands to an unsafe size.")
        except zipfile.BadZipFile as exc:
            raise UploadRejected(f"The file is not a valid {ext[1:].upper()} document.") from exc
    if ext in (".csv", ".txt", ".md"):
        head = data[:65536]
        try:
            head.decode("utf-8")
        except UnicodeDecodeError as exc:
            # tolerate a multi-byte character cut at the 64 KB boundary
            if exc.start < len(head) - 4:
                raise UploadRejected("Text files must be UTF-8 encoded.") from exc
        if b"\x00" in head:
            raise UploadRejected("Text files must not contain binary data.")
    return ext, ALLOWED[ext]
