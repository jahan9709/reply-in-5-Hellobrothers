"""Small harmless files for tests and the demo: python -m tests.make_files"""
import io
import zipfile
from pathlib import Path


def pdf(lines: list[str], link: str | None = None, extra: str = "") -> bytes:
    text = " ".join(f"({line.replace('(', '[').replace(')', ']')}) Tj 0 -24 Td" for line in lines)
    stream = f"BT /F1 14 Tf 60 760 Td {text} ET"
    note = f"/Annots [<< /Type /Annot /Subtype /Link /Rect [60 500 260 540] /A << /S /URI /URI ({link}) >> >>]" if link else ""
    objects = [
        f"<< /Type /Catalog /Pages 2 0 R {extra} >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> {note} >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    return out + (f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n"
                  f"<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF").encode()


def archive(names: list[str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as file:
        for name in names:
            file.writestr(name, "harmless test content")
    return buffer.getvalue()


SCAM_BRIEF = pdf(["Nordlane x Creator campaign brief", "Two videos, $800 total, live before January 20.",
                  "To unlock the media kit, sign in with your Google account", "on the partner page below."],
                 link="https://creator-unlock.example/google")
GOOD_BRIEF = pdf(["Copperpan January campaign brief", "One 60 second integration. Pay: $2,400, net 30.",
                  "Usage rights: organic posts only, 90 days."])

if __name__ == "__main__":
    folder = Path("data/files")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "brief_with_hidden_login.pdf").write_bytes(SCAM_BRIEF)
    (folder / "brief_normal.pdf").write_bytes(GOOD_BRIEF)
