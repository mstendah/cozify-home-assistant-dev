#!/usr/bin/env python3
"""Read the JSON of a Cozify HomeAssistant problem report from a saved report file.

    python tools/decode_report.py mail.eml                 # print the report as JSON
    python tools/decode_report.py mail.txt -o report.json  # save it
    python tools/decode_report.py mail.txt --fixture tests/fixtures/report_dishwasher.json

Works on the mail as text (also quoted with ">" or with CRLF line ends) and on the downloaded
report file. Three forms are read: the JSON between the BEGIN and END lines (the standard, version 3), the packed
block between the same lines (development builds before 1.1.0), and the JSON after a "Complete data:" line (the
Cozify HUB development builds, which had no marker lines). The same block is used by every kind of Cozify entry (Cozify HAN, Cozify HUB, appliance learning); the field
"product" says which one it is. Needs only Python, nothing from Home Assistant.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import zlib

BEGIN = "-----BEGIN COZIFY HOMEASSISTANT REPORT-----"
END = "-----END COZIFY HOMEASSISTANT REPORT-----"


MARK = "Complete data:"


def decode_marked(lines: list[str]) -> dict | None:
    """The JSON after the last "Complete data:" line (the user's own words cannot come after it)."""
    stripped = [re.sub(r"^[>\s]+", "", ln).strip() for ln in lines]
    for index in range(len(stripped) - 1, -1, -1):
        if stripped[index] == MARK:
            try:
                value, _ = json.JSONDecoder().raw_decode("\n".join(stripped[index + 1:]).lstrip())
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def decode(text: str) -> dict:
    lines = [re.sub(r"^(?:>\s?)+", "", ln) for ln in text.replace("\r", "").split("\n")]
    marks = [ln.strip() for ln in lines]
    if BEGIN not in marks or END not in marks:
        found = decode_marked(lines)
        if found is None:
            raise SystemExit("No JSON found. The mail itself is plain text; the JSON is in the report file.")
        return found
    start, end = marks.index(BEGIN), marks.index(END)
    inner = lines[start + 1:end]
    if "".join(inner).lstrip().startswith("{"):          # plain JSON (1.1.0)
        return json.loads("\n".join(inner))
    packed = "".join(ln.strip() for ln in inner).replace("-", "+").replace("_", "/")   # packed (development builds before 1.1.0)
    return json.loads(zlib.decompress(base64.b64decode(packed)).decode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("file", help="saved mail or report file ('-' for standard input)")
    ap.add_argument("-o", "--output", help="write the JSON here instead of printing it")
    ap.add_argument("--fixture", help="save as a test fixture (sorted keys, the user's text removed)")
    args = ap.parse_args()
    text = sys.stdin.read() if args.file == "-" else open(args.file, encoding="utf-8", errors="replace").read()
    report = decode(text)
    if args.fixture:
        report.get("report", {})["text"] = ""
        with open(args.fixture, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1, sort_keys=True)
        print(f"Saved {args.fixture}")
        return
    out = json.dumps(report, ensure_ascii=False, indent=1)
    if args.output:
        open(args.output, "w", encoding="utf-8").write(out + "\n")
        print(f"Saved {args.output}: {report.get('product')} {report.get('integration', {}).get('version')}, "
              f"{report.get('report', {}).get('area')}")
    else:
        print(out)


if __name__ == "__main__":
    main()
