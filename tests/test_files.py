import pytest

from tests.make_files import GOOD_BRIEF, SCAM_BRIEF, archive, pdf
from triage.checks import check_files
from triage.files import _read, inspect
from triage.models import Email


def test_pdf_text_and_hidden_links_are_taken_out():
    report = _read("brief.pdf", SCAM_BRIEF)
    assert "sign in with your Google account" in report.text
    assert report.links == ["https://creator-unlock.example/google"] and not report.dangers


def test_works_through_the_separate_process():
    assert "Usage rights" in inspect("brief.pdf", GOOD_BRIEF).text


@pytest.mark.parametrize("name, data", [
    ("brief.pdf", b"MZ\x90\x00 pretending to be a pdf"),
    ("brief.pdf.exe", b"anything"),
    ("kit.zip", archive(["readme.txt", "contract.pdf.scr"])),
    ("brief.docx", archive(["word/document.xml", "word/vbaProject.bin"])),
    ("brief.pdf", pdf(["Hi"], extra="/OpenAction << /S /JavaScript /JS (x) >>")),
    ("brief.pdf", pdf(["Hi"], link="https://files.example/setup.exe?dl=1")),
])
def test_dangerous_files(name, data):
    report = _read(name, data)
    assert report.dangers  # also for the .docx, whose body is broken on purpose
    email = Email(id="t", from_email="a@b.example", body="hi", files=[report])
    assert [f.code for f in check_files(email)] == ["dangerous_file"]


@pytest.mark.parametrize("name, data", [("kit.rar", b"Rar!\x1a\x07"), ("a.png", b"\x89PNG\0\0"), ("x.pdf", b"%PDF-1.4 broken")])
def test_unreadable_is_never_called_fine(name, data):
    assert inspect(name, data).unread


def test_too_large_is_refused_without_reading():
    assert "5 MB" in inspect("a.pdf", b"%PDF" + b"0" * 5_000_001).unread
