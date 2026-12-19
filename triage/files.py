"""Look inside an attachment without opening it the way a computer normally would.

Only text and link addresses are taken out. Nothing is run, saved to disk or downloaded, and the
work happens in a separate process with a time limit, because a file can be built to crash a reader.
A file with no warning is not proven safe.
"""
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from .checks import ARCHIVE, RISKY_FILE
from .models import FileReport

MAX_BYTES = 5_000_000
MAX_TEXT = 20_000
MAX_PAGES = 20
SECONDS = 25
ROOT = Path(__file__).resolve().parent.parent
PROGRAM_STARTS = (b"MZ", b"\x7fELF", b"#!", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def inspect(name: str, data: bytes) -> FileReport:
    if len(data) > MAX_BYTES:
        return FileReport(name=name, unread="It is larger than 5 MB")
    try:
        done = subprocess.run([sys.executable, "-m", "triage.files", name], input=data,
                              capture_output=True, timeout=SECONDS, cwd=ROOT)
        return FileReport.model_validate_json(done.stdout)
    except (subprocess.TimeoutExpired, ValueError):
        return FileReport(name=name, unread="It could not be read safely")


def _read(name: str, data: bytes) -> FileReport:
    report = FileReport(name=name)
    if data.startswith(PROGRAM_STARTS) or RISKY_FILE.search(name):
        report.dangers.append("It is a program, not a document")
    elif data.startswith((b"%PDF", b"PK")):
        try:
            (_read_pdf if data.startswith(b"%PDF") else _read_zip)(data, report)
        except Exception:  # damaged on purpose or not: keep the dangers found so far
            report.unread = "It is damaged or not what it claims to be"
    elif ARCHIVE.search(name):
        report.unread = "This kind of archive cannot be checked"
    elif b"\0" not in data[:4000]:
        report.text = data.decode("utf-8", errors="replace")
    else:
        report.unread = "This kind of file cannot be checked"
    report.text = report.text[:MAX_TEXT].strip()
    report.links = sorted({link for link in report.links if link.lower().startswith(("http://", "https://"))})
    report.dangers += [f"It links to a program: {link}" for link in report.links
                       if RISKY_FILE.search(link.split("?")[0])]
    return report


def _read_pdf(data: bytes, report: FileReport) -> None:
    from pypdf import PdfReader

    if re.search(rb"/(JavaScript|JS|Launch|EmbeddedFile)\b", data):
        report.dangers.append("The PDF contains a script or a hidden file")
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        report.unread = "It is locked with a password"
        return
    for page in reader.pages[:MAX_PAGES]:
        report.text += (page.extract_text() or "") + "\n"
        for note in page.get("/Annots") or []:
            action = note.get_object().get("/A")
            if action and action.get_object().get("/URI"):
                report.links.append(str(action.get_object()["/URI"]))
    if not report.text.strip():
        report.unread = "It has no readable text, only pictures"


def _read_zip(data: bytes, report: FileReport) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        programs = [n for n in names if RISKY_FILE.search(n) and not n.startswith(("word/", "_rels/"))]
        if programs:
            report.dangers.append(f"It contains a program: {programs[0]}")
        if any(n.endswith("vbaProject.bin") for n in names):
            report.dangers.append("The document contains macros")
        if any(info.flag_bits & 1 for info in archive.infolist()):
            report.unread = "It is locked with a password"
        elif "word/document.xml" in names and archive.getinfo("word/document.xml").file_size < MAX_BYTES:
            xml = archive.read("word/document.xml")
            if b"<!DOCTYPE" not in xml:  # refuses entity tricks
                report.text = "\n".join("".join(p.itertext()) for p in ElementTree.fromstring(xml).iter()
                                        if p.tag.endswith("}p"))
            rels = "word/_rels/document.xml.rels"
            if rels in names:
                report.links += re.findall(r'Target="(https?://[^"]+)"', archive.read(rels)[:MAX_BYTES].decode("utf-8", "replace"))
        else:
            report.text = "Files inside: " + ", ".join(names[:50])
            report.unread = "The files inside were not opened"


if __name__ == "__main__":
    found = _read(sys.argv[1], sys.stdin.buffer.read())
    sys.stdout.buffer.write(json.dumps(found.model_dump()).encode())
