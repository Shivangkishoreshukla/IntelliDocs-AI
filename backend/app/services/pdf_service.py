import re

import pymupdf


class InvalidPDFError(ValueError):
    pass


class NoExtractableTextError(ValueError):
    pass


def _clean_page_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(?<=\w)-\n(?=\w)", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def extract_pdf_pages(content: bytes) -> list[tuple[int, str]]:
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise InvalidPDFError("Password-protected PDFs are not supported.")

            pages = [
                (page_number, _clean_page_text(page.get_text("text", sort=True)))
                for page_number, page in enumerate(document, start=1)
            ]
    except RuntimeError as exc:
        raise InvalidPDFError("The uploaded file is not a readable PDF.") from exc

    if not any(text for _, text in pages):
        raise NoExtractableTextError(
            "No selectable text was found. This PDF may be scanned; OCR is not "
            "supported yet."
        )

    return pages
