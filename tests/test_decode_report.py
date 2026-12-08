"""tools/decode_report.py reads every form of a report file, and the shared encode and decode agree with it."""
import base64
import importlib.util
import json
import subprocess
import sys
import textwrap
import zlib
from pathlib import Path

import pytest

from custom_components.cozify import problem_report

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("decode_report", ROOT / "tools" / "decode_report.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

REPORT = {"schema": 3, "product": "hub", "integration": {"version": "1.0.0"},
          "report": {"area": "devices", "text": "free words"}, "data": {"hub_id": "id", "x": list(range(50))}}


def _marked(report=REPORT):
    """The form of the Cozify HUB development builds: no marker lines, "Complete data:" and indented JSON."""
    return "Subject: s\n\nWhat happened:\nfree words\n\nComplete data:\n" + textwrap.indent(json.dumps(report, indent=2), "  ") + "\n"


def test_the_standard_form_and_the_shared_decoder_agree():
    text = "Subject: s\n\n" + problem_report.encode(REPORT) + "\n"
    assert tool.decode(text) == problem_report.decode(text) == REPORT


def test_a_quoted_mail_with_crlf_is_read():
    block = problem_report.encode(REPORT)
    mail = "Hi,\r\n\r\n" + "".join(f"> {ln}\r\n" for ln in block.split("\n")) + "\r\nBye\r\n"
    assert tool.decode(mail) == problem_report.decode(mail) == REPORT


def test_the_packed_block_of_early_builds_is_read():
    packed = base64.urlsafe_b64encode(zlib.compress(json.dumps(REPORT).encode())).decode()
    text = f"{tool.BEGIN}\n{packed}\n{tool.END}\n"
    assert tool.decode(text) == problem_report.decode(text) == REPORT


def test_the_complete_data_form_of_the_hub_development_builds_is_read():
    assert tool.decode(_marked()) == REPORT
    quoted = "".join(f"> {ln}\n" for ln in _marked().split("\n"))
    assert tool.decode(quoted) == REPORT
    # the last marker counts: the user's own words above cannot hide the data
    assert tool.decode("Complete data:\nnot json\n" + _marked()) == REPORT


def test_text_without_data_is_refused():
    for text in ("just a mail", "Complete data:\n  not json", "Complete data:\n  [1, 2]"):
        with pytest.raises(SystemExit):
            tool.decode(text)


def test_the_command_prints_saves_and_makes_fixtures(tmp_path):
    src = tmp_path / "report.txt"
    src.write_text(_marked(), encoding="utf-8")
    run = lambda *args: subprocess.run([sys.executable, str(ROOT / "tools" / "decode_report.py"), str(src), *args],  # noqa: E731
                                       capture_output=True, text=True, check=True)
    assert json.loads(run().stdout) == REPORT
    out = tmp_path / "out.json"
    assert "Saved" in run("-o", str(out)).stdout and json.loads(out.read_text()) == REPORT
    fixture = tmp_path / "fixture.json"
    run("--fixture", str(fixture))
    assert json.loads(fixture.read_text())["report"]["text"] == ""
    piped = subprocess.run([sys.executable, str(ROOT / "tools" / "decode_report.py"), "-"], input=_marked(),
                           capture_output=True, text=True, check=True)
    assert json.loads(piped.stdout)["product"] == "hub"
