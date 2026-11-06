"""Minimal text-only PDF writer for signed contract copies.

Written by hand on purpose: no new dependency for a one-page-type document.
Text is escaped, restricted to Latin-1 and wrapped; nothing from the contract
or the signer is ever interpreted as PDF syntax.
"""

import textwrap

_PAGE_W, _PAGE_H, _MARGIN = 595, 842, 56
_FONT, _LEADING = 10, 14
_LINES_PER_PAGE = (_PAGE_H - 2 * _MARGIN) // _LEADING
_WIDTH_CHARS = 92


def _clean(line: str) -> str:
    out = []
    for ch in line:
        code = ord(ch)
        if ch == "\t":
            out.append("    ")
        elif 32 <= code < 127 or 160 <= code <= 255:
            out.append(ch)
        elif ch in "‘’":
            out.append("'")
        elif ch in "“”":
            out.append('"')
        elif ch in "–—":
            out.append("-")
        elif code == 0x20A6:  # naira sign has no Latin-1 slot
            out.append("NGN ")
        else:
            out.append("?")
    return "".join(out)


def _escape(line: str) -> bytes:
    text = _clean(line).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return text.encode("latin-1")


def _wrap(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        wrapped = textwrap.wrap(_clean(raw), _WIDTH_CHARS, break_long_words=True) or [""]
        lines.extend(wrapped)
    return lines


def render_contract_pdf(title: str, body: str, signature_lines: list[str]) -> bytes:
    lines = _wrap(body) + [""] + [l for sig in signature_lines for l in _wrap(sig)]
    pages = [lines[i:i + _LINES_PER_PAGE] for i in range(0, len(lines), _LINES_PER_PAGE)] or [[]]

    objects: list[bytes] = []
    kids = []
    # 1 catalog, 2 pages, 3 font, then (page, content) pairs
    for index, page_lines in enumerate(pages):
        content = [b"BT", f"/F1 {_FONT} Tf".encode(), f"{_LEADING} TL".encode(),
                   f"{_MARGIN} {_PAGE_H - _MARGIN} Td".encode()]
        if index == 0:
            content.append(b"/F1 13 Tf")
            content.append(b"(" + _escape(title) + b") Tj T*")
            content.append(f"/F1 {_FONT} Tf".encode())
            content.append(b"T*")
        for line in page_lines:
            content.append(b"(" + _escape(line) + b") Tj T*")
        content.append(b"ET")
        stream = b"\n".join(content)
        page_obj_num = 4 + index * 2
        content_num = page_obj_num + 1
        kids.append(f"{page_obj_num} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_PAGE_W} {_PAGE_H}] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_num} 0 R >>".encode()
        )
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")

    head = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    all_objects = head + objects
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body_bytes in enumerate(all_objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body_bytes + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(all_objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(all_objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
