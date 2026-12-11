#!/usr/bin/env python3
"""Cross-references the ids a task and its deliverables cite against the inputs.

Usage: crossref.py MINUTES EXTRACT_DIR NOTES_DIR DIR [DIR ...]

Collects identifiers (document and report numbers, item / RFI / NCR numbers,
equipment and feeder ids) from NOTES_DIR/task.md, the agent's notes and the
deliverables changed in the last MINUTES minutes under each DIR, finds every
other line of the extracted input texts in EXTRACT_DIR that cites them, and
prints those lines, files the agent never opened first (NOTES_DIR/opened.txt
holds the commands and paths it used to read files).

Models search for the one id they are working on and miss the register entry,
RFI or log line elsewhere that limits or contradicts it. Standard library
only; prints nothing when it finds nothing.
"""
import os
import re
import sys
import time
import zipfile

LIMIT = 3500
PER_FILE = 4
PER_TOKEN = 6
MAX_TOKENS = 60
# a share of input files above which an id is too common to point anywhere
COMMON = 0.4

CODE = re.compile(r"\b[A-Z][A-Z0-9]{0,9}(?:[-_][A-Z0-9]{1,10}){1,5}\b")
LABELLED = re.compile(
    r"\b(RFI|Item|NCR|ASI|CCD|PCO|CO|Submittal|Transmittal|Bulletin|Case|"
    r"Ticket|Change Order|Work Package|Deviation|Waiver|Variance)"
    r"\s*(?:No\.?|#)?\s*([A-Z]{0,3}-?\d[\dA-Z.-]*)",
)
XML_TAG = re.compile(r"<[^>]+>")


def text_of(path):
    """Text of a deliverable: office XML by unzipping, else as UTF-8."""
    low = path.lower()
    try:
        if low.endswith((".docx", ".xlsx", ".pptx")):
            with zipfile.ZipFile(path) as z:
                parts = [
                    z.read(n).decode("utf-8", "ignore")
                    for n in z.namelist()
                    if n.endswith(".xml")
                    and ("document" in n or "sheet" in n or "sharedStrings" in n
                         or "slide" in n)
                ]
            return XML_TAG.sub(" ", " ".join(parts))
        if low.endswith(".zip"):
            out = []
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    if n.lower().endswith((".txt", ".md", ".csv", ".json")):
                        out.append(z.read(n).decode("utf-8", "ignore"))
            return "\n".join(out)
        if low.endswith((".txt", ".md", ".csv", ".json", ".html")):
            with open(path, encoding="utf-8", errors="ignore") as f:
                return f.read()
    except (OSError, zipfile.BadZipFile, KeyError):
        pass
    return ""


def tokens(text):
    """Ids in `text`: codes with a hyphen and a digit, and labelled numbers."""
    found = []
    for m in CODE.finditer(text):
        t = m.group(0)
        if any(c.isdigit() for c in t) and len(t) >= 4:
            found.append(t)
    for label, num in LABELLED.findall(text):
        found.append(f"{label} {num.rstrip('.-')}")
    seen, out = set(), []
    for t in found:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def pattern(tok):
    """A regex for `tok` that allows any spacing, #, No. or leading zeros."""
    if " " in tok:
        label, num = tok.split(" ", 1)
        num = num.lstrip("0") or "0"
        return re.compile(
            r"\b" + re.escape(label) + r"\s*(?:No\.?|#)?\s*0*"
            + re.escape(num) + r"(?![\d])",
            re.I,
        )
    return re.compile(r"(?<![\w-])" + re.escape(tok) + r"(?![\w])")


STOP = {"and", "the", "for", "with", "rev", "pkg", "of", "to", "in", "on"}
WINDOW = 10
MAX_NAMED = 12


def named_unopened(texts, sources_text, opened):
    """Input files the task, notes or deliverables name but no call opened.

    A file counts as named when an id in its file name (S-101, CB-GEO-007)
    appears in the sources, or when every word of its title appears, by its
    first five letters, within a few words of each other ('Geotech Index
    Test Data' matches 'Geotechnical Index Test Data').
    """
    words = re.findall(r"[a-z0-9]+", sources_text.lower())
    pos = {}
    for i, w in enumerate(words):
        pos.setdefault(w[:5], []).append(i)
    out = []
    for f in texts:
        stem = f[:-4].rsplit(".", 1)[0]
        if stem in opened:
            continue
        ids = [t for t in tokens(stem.replace("_", " ")) if " " not in t]
        if any(pattern(t).search(sources_text) for t in ids):
            out.append(f)
            continue
        title = [
            w[:5] for w in re.findall(r"[A-Za-z]+", re.sub(r"([a-z])([A-Z])",
                                                          r"\1 \2", stem))
            if len(w) >= 3 and w.lower() not in STOP
        ]
        title = [w.lower() for w in title][:5]
        if len(title) < 2 or any(w not in pos for w in title):
            continue
        first = title[0]
        for i in pos[first]:
            if all(any(abs(j - i) <= WINDOW for j in pos[w]) for w in title[1:]):
                out.append(f)
                break
    return out[:MAX_NAMED]


def main():
    ref = sys.argv[1]  # the harness's start marker, or minutes since start
    extract, notes, dirs = sys.argv[2], sys.argv[3], sys.argv[4:]
    since = (
        os.path.getmtime(ref) if os.path.isfile(ref)
        else time.time() - float(ref) * 60
    )
    sources = []
    for name in ("task.md", "asks.md", "findings.md"):
        sources.append(text_of(os.path.join(notes, name)))
    for d in dirs:
        for root, _, files in os.walk(d):
            for f in files:
                p = os.path.join(root, f)
                try:
                    if os.path.getmtime(p) >= since:
                        sources.append(text_of(p))
                except OSError:
                    pass
    toks = tokens("\n".join(sources))[:MAX_TOKENS * 3]
    try:
        with open(os.path.join(notes, "opened.txt"), encoding="utf-8",
                  errors="ignore") as f:
            opened = f.read()
    except OSError:
        opened = ""
    texts = {}
    for f in sorted(os.listdir(extract)):
        if f.endswith(".txt") and f != "INDEX.md":
            try:
                with open(os.path.join(extract, f), encoding="utf-8",
                          errors="ignore") as fh:
                    texts[f] = fh.read().splitlines()
            except OSError:
                pass
    if not texts:
        return
    named = named_unopened(texts, "\n".join(sources), opened)
    if named:
        print("Named in your task, notes or deliverable but never opened"
              " (read each in full):")
        for f in named:
            print(f"  {f}")
    if not toks:
        return
    hits = {}  # file -> {line number: set(tokens)}
    rarity = {}  # token -> 1 / number of files citing it
    used = 0
    for tok in toks:
        rx = pattern(tok)
        where = {
            f: [i for i, line in enumerate(lines) if rx.search(line)]
            for f, lines in texts.items()
        }
        where = {f: v for f, v in where.items() if v}
        if not where or len(where) > max(2, COMMON * len(texts)):
            continue
        # the file named after the id (the report itself) is its home
        home = {f for f in where if tok.replace(" ", "").lower()
                in f.replace("_", "").replace(" ", "").lower()}
        others = {f: v for f, v in where.items() if f not in home}
        if not others:
            continue
        used += 1
        rarity[tok] = 1.0 / len(where)
        # an id cited by many files points less: keep its first PER_TOKEN
        for f, lines in list(others.items())[:PER_TOKEN]:
            for i in lines:
                hits.setdefault(f, {}).setdefault(i, set()).add(tok)
        if used >= MAX_TOKENS:
            break
    if not hits:
        return

    def stem(f):
        return f[:-4].rsplit(".", 1)[0]

    def weight(toks_here):
        return sum(rarity[t] for t in toks_here)

    # rarely cited ids first, then files never opened
    order = sorted(
        hits,
        key=lambda f: (
            -weight(set().union(*hits[f].values())) - (stem(f) not in opened),
        ),
    )
    out = []
    for f in order:
        mark = "" if stem(f) in opened else "  [never opened]"
        rows = sorted(hits[f].items(), key=lambda kv: -weight(kv[1]))[:PER_FILE]
        block = [f"{f}{mark}"]
        for i, toks_here in sorted(rows):
            line = re.sub(r"\s+", " ", texts[f][i]).strip()[:240]
            block.append(f"  {i + 1}: {line}")
        out.append("\n".join(block))
    text = "\n".join(out)
    if len(text) > LIMIT:
        text = text[:LIMIT].rsplit("\n", 1)[0] + "\n[... more lines cut]"
    print(text)


if __name__ == "__main__":
    main()
