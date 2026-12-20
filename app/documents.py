import re
import uuid
from pathlib import PurePosixPath

import pymupdf
from fastapi import HTTPException

from app.config import MAX_UPLOAD_BYTES

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
MAX_EXTRACTED_CHARACTERS = 200_000


def safe_filename(name: str | None) -> str:
    normalized = (name or "document").replace("\\", "/")
    return PurePosixPath(normalized).name[:180] or "document"


def extract_pages(filename: str, content: bytes) -> list[tuple[int | None, str]]:
    extension = PurePosixPath(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Only PDF, TXT, and Markdown documents are supported.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Document exceeds the 8 MB upload limit.")
    if not content:
        raise HTTPException(status_code=422, detail="The uploaded document is empty.")
    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(status_code=415, detail="The file does not appear to be a valid PDF.")
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf:
                if len(pdf) > 200:
                    raise HTTPException(status_code=413, detail="PDFs are limited to 200 pages.")
                pages = []
                extracted_characters = 0
                for index, page in enumerate(pdf):
                    text = page.get_text()
                    extracted_characters += len(text)
                    if extracted_characters > MAX_EXTRACTED_CHARACTERS:
                        raise HTTPException(status_code=413, detail="Extracted document text exceeds the 200,000 character limit.")
                    pages.append((index + 1, text))
        except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="The PDF could not be read.") from exc
        return pages
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=415, detail="Text documents must use UTF-8 encoding.") from exc
    if len(text) > MAX_EXTRACTED_CHARACTERS:
        raise HTTPException(status_code=413, detail="Extracted document text exceeds the 200,000 character limit.")
    return [(None, text)]


def chunk_pages(pages: list[tuple[int | None, str]], size: int = 1100, overlap: int = 160) -> list[dict]:
    chunks = []
    for page_number, text in pages:
        cleaned = re.sub(r"\s+", " ", text).strip()
        if not cleaned:
            continue
        start = 0
        while start < len(cleaned):
            end = min(start + size, len(cleaned))
            if end < len(cleaned):
                boundary = cleaned.rfind(" ", start + size // 2, end)
                if boundary > start:
                    end = boundary
            piece = cleaned[start:end].strip()
            if piece:
                chunks.append({"page_number": page_number, "content": piece})
            if end == len(cleaned):
                break
            start = max(start + 1, end - overlap)
    return chunks


def new_document_id() -> str:
    return str(uuid.uuid4())
