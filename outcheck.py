"""Checks the deliverables before the harness accepts a final answer.

Runs inside the task container: python3 outcheck.py MINUTES DIR [DIR ...]
Looks at files under each DIR changed in the last MINUTES (zip members
included) and prints one line per problem: empty files, workbook sheets
without data rows, files that do not open, near-empty PDFs and notes, and
differences from the task's templates (missing sheets, renamed headings,
drawing layers left empty or not in the template).
Prints nothing when it finds no problem.
"""

import io
import os
import re
import sys
import time
import zipfile

PDF_MIN_BYTES = 2500
TEXT_MIN_BYTES = 500
MAX_LINES = 15
# text of the task's input files (preextract.py writes it there); identifiers
# in the deliverables are looked up in it
CORPUS_DIR = os.environ.get("OUTCHECK_CORPUS", "/tmp/ple/extract")
CORPUS_MAX_BYTES = 40_000_000
# a cell that looks like a code or an identifier: no spaces, a digit or an
# upper-case letter, at most 24 characters, not a plain number
CODE = re.compile(r"^(?=.*[0-9A-Z])[A-Za-z0-9][A-Za-z0-9/._#+-]{1,23}$")
NUMBER = re.compile(r"^[-+]?\d+(\.\d+)?([eE][-+]?\d+)?$")
PLACEHOLDER = re.compile(
    r"\b(tbd|tba|todo|placeholder|dummy|lorem|xxx+|to be (determined|confirmed))\b",
    re.I,
)
SAME_VALUE_MIN_ROWS = 4
_corpus = None

problems = []
# file name without "template" -> sheet names / first rows / layers of the
# task's template
TEMPLATE_SHEETS = {}
TEMPLATE_HEADERS = {}
TEMPLATE_LAYERS = {}
STOCK_LAYERS = {"0", "defpoints"}


def stem_of(name):
  stem = os.path.splitext(os.path.basename(name).lower())[0]
  for cut in ("_template", "-template", "template_", "template-", "template"):
    stem = stem.replace(cut, "")
  return stem.strip("_- ")


def header(ws):
  for row in ws.iter_rows(max_row=1, values_only=True):
    return [str(v).strip() for v in row if v not in (None, "")]
  return []


def load_templates(dirs):
  """Reads sheets/headings of *template*.xlsx and layers of *template*.dxf."""
  outs = {os.path.abspath(d) for d in dirs}
  for top in {os.path.dirname(o) for o in outs}:
    for root, sub, files in os.walk(top):
      sub[:] = [s for s in sub if os.path.join(root, s) not in outs]
      for f in files:
        low = f.lower()
        if "template" not in low:
          continue
        path = os.path.join(root, f)
        try:
          if low.endswith((".xlsx", ".xlsm")):
            import openpyxl  # pylint: disable=g-import-not-at-top
            wb = openpyxl.load_workbook(path, read_only=True)
            TEMPLATE_SHEETS[stem_of(f)] = wb.sheetnames
            TEMPLATE_HEADERS[stem_of(f)] = {ws.title: header(ws) for ws in wb}
          elif low.endswith(".dxf"):
            import ezdxf  # pylint: disable=g-import-not-at-top
            doc = ezdxf.readfile(path)
            TEMPLATE_LAYERS[stem_of(f)] = [
                l.dxf.name for l in doc.layers
                if l.dxf.name.lower() not in STOCK_LAYERS
            ]
        except Exception:  # pylint: disable=broad-except
          pass


def corpus():
  """Lower-case text of the extracted input files ("" when there is none)."""
  global _corpus
  if _corpus is None:
    parts, size = [], 0
    if os.path.isdir(CORPUS_DIR):
      for root, _, files in os.walk(CORPUS_DIR):
        for f in sorted(files):
          try:
            with open(os.path.join(root, f), "rb") as fh:
              text = fh.read(CORPUS_MAX_BYTES - size)
          except OSError:
            continue
          parts.append(text.decode("utf-8", "replace").lower())
          size += len(text)
          if size >= CORPUS_MAX_BYTES:
            break
    _corpus = "\n".join(parts)
  return _corpus


def check_values(ws, name, template_head):
  """Flags placeholder cells, constant columns and codes no input file has."""
  rows = list(ws.iter_rows(values_only=True))
  if len(rows) < 2:
    return
  head = [str(h).strip() if h is not None else f"col{i + 1}"
          for i, h in enumerate(rows[0])]
  data = [r for r in rows[1:] if any(v not in (None, "") for v in r)]
  text = corpus()
  marks, unknown = [], {}
  for i, col in enumerate(head):
    vals = [r[i] for r in data if i < len(r) and r[i] not in (None, "")]
    nums = [v for v in vals if isinstance(v, (int, float))
            and not isinstance(v, bool)]
    if (len(nums) >= SAME_VALUE_MIN_ROWS and len(nums) == len(vals)
        and len(set(nums)) == 1 and nums[0] != 0):
      problems.append(
          f"{name}: sheet '{ws.title}' column '{col}' is {nums[0]} in all"
          f" {len(nums)} rows (a placeholder? compute each row)"
      )
    for v in vals:
      if not isinstance(v, str):
        continue
      s = v.strip()
      if PLACEHOLDER.search(s):
        marks.append(f"'{col}'={s[:30]}")
      elif (text and CODE.match(s) and not NUMBER.match(s)
            and s not in template_head and s.lower() not in text):
        unknown.setdefault(col, [])
        if s not in unknown[col]:
          unknown[col].append(s)
  if marks:
    problems.append(
        f"{name}: sheet '{ws.title}' has placeholder text: {', '.join(marks[:4])}"
    )
  for col, vals in list(unknown.items())[:3]:
    problems.append(
        f"{name}: sheet '{ws.title}' column '{col}': {', '.join(vals[:5])}"
        " not found in any input file (codes, marks, zone/line/item ids from"
        " the project must be copied exactly as the documents write them)"
    )


def check_xlsx(data, name):
  try:
    import openpyxl  # pylint: disable=g-import-not-at-top
  except ImportError:  # no openpyxl in this container: skip the sheet check
    return
  try:
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
  except Exception as exc:  # pylint: disable=broad-except
    problems.append(f"{name}: does not open as a workbook ({type(exc).__name__})")
    return
  stem = stem_of(name.split(":")[-1])
  want = TEMPLATE_SHEETS.get(stem)
  if want:
    missing = [s for s in want if s not in wb.sheetnames]
    if missing:
      problems.append(
          f"{name}: sheets from the template are missing: {', '.join(missing)}"
      )
  heads = TEMPLATE_HEADERS.get(stem, {})
  for ws in wb.worksheets:
    want_head = heads.get(ws.title)
    if want_head:
      have = header(ws)
      gone = [h for h in want_head if h not in have]
      if gone:
        problems.append(
            f"{name}: sheet '{ws.title}' lacks the template headings"
            f" {', '.join(gone[:6])} (row 1 must keep them unchanged)"
        )
    rows = 0
    for row in ws.iter_rows(values_only=True):
      if any(v not in (None, "") for v in row):
        rows += 1
        if rows > 1:
          break
    if rows <= 1:
      what = "is empty" if rows == 0 else "has a header but no data rows"
      problems.append(f"{name}: sheet '{ws.title}' {what}")
    else:
      check_values(ws, name, set(want_head or []))


def check_dxf(data, name):
  try:
    import ezdxf  # pylint: disable=g-import-not-at-top
  except ImportError:
    return
  try:
    doc = ezdxf.read(io.StringIO(data.decode("utf-8", "replace")))
  except Exception as exc:  # pylint: disable=broad-except
    problems.append(f"{name}: does not open as a DXF ({type(exc).__name__})")
    return
  used = {}
  for layout in [doc.modelspace()] + list(doc.layouts):
    for e in layout:
      used[e.dxf.layer] = used.get(e.dxf.layer, 0) + 1
  if not used:
    problems.append(f"{name}: the drawing has no entities")
    return
  want = TEMPLATE_LAYERS.get(stem_of(name.split(":")[-1]))
  if not want:
    return
  empty = [l for l in want if not used.get(l)]
  if empty:
    problems.append(
        f"{name}: template layers with nothing drawn on them: {', '.join(empty)}"
    )
  low_want = {l.lower() for l in want}
  extra = [l for l in used if l.lower() not in low_want | STOCK_LAYERS]
  if extra:
    problems.append(
        f"{name}: drawn on layers the template does not have: {', '.join(extra[:8])}"
        " (put each item on the template layer the specification asks for)"
    )


def check(data, name):
  low = name.lower()
  if not data.strip():
    problems.append(f"{name}: empty file")
  elif low.endswith((".xlsx", ".xlsm")):
    check_xlsx(data, name)
  elif low.endswith(".dxf"):
    check_dxf(data, name)
  elif low.endswith(".zip"):
    try:
      z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
      problems.append(f"{name}: not a valid zip")
      return
    for info in z.infolist():
      if not info.is_dir():
        check(z.read(info), f"{name}:{info.filename}")
  elif low.endswith(".pdf"):
    if not data.startswith(b"%PDF"):
      problems.append(f"{name}: not a PDF")
    elif len(data) < PDF_MIN_BYTES:
      problems.append(f"{name}: only {len(data)} bytes, nearly empty")
  elif low.endswith((".md", ".txt", ".csv", ".json")):
    if len(data) < TEXT_MIN_BYTES:
      problems.append(f"{name}: only {len(data)} bytes, nearly empty")
    hits = PLACEHOLDER.findall(data.decode("utf-8", "replace"))
    if hits:
      problems.append(
          f"{name}: {len(hits)} placeholder mark(s) such as"
          f" '{hits[0][0]}' (replace them with the real content)"
      )


def stale_zip(path):
  """Flags loose files newer than the zip that packs a file of the same name.

  Graders read the zip, not the loose files beside it, so an edit made after
  zipping is lost unless the zip is made again.
  """
  with zipfile.ZipFile(path) as z:
    members = {os.path.basename(i.filename) for i in z.infolist() if not i.is_dir()}
  made = os.path.getmtime(path)
  newer = []
  for root, _, files in os.walk(os.path.dirname(path)):
    for f in files:
      p = os.path.join(root, f)
      if f in members and os.path.getmtime(p) > made + 1:
        newer.append(f)
  if newer:
    problems.append(
        f"{path}: older than {', '.join(sorted(newer)[:5])}; the zip is what is"
        " graded, so make it again from the current files"
    )


def main():
  # a marker file the harness touched at the start, or minutes since then
  ref = sys.argv[1]
  cut = (
      os.path.getmtime(ref) if os.path.isfile(ref)
      else time.time() - float(ref) * 60
  )
  dirs = sys.argv[2:]
  load_templates(dirs)
  seen = 0
  for d in dirs:
    for root, _, files in os.walk(d):
      for f in files:
        path = os.path.join(root, f)
        if f == ".keep" or os.path.getmtime(path) < cut:
          continue
        seen += 1
        try:
          with open(path, "rb") as fh:
            check(fh.read(), path)
          if f.lower().endswith(".zip"):
            stale_zip(path)
        except Exception as exc:  # pylint: disable=broad-except
          problems.append(f"{path}: could not be checked ({type(exc).__name__})")
  if not seen:
    problems.append("no deliverable was written under " + ", ".join(dirs))
  print("\n".join(problems[:MAX_LINES]))


if __name__ == "__main__":
  main()
