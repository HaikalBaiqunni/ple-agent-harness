#!/usr/bin/env python3
"""Turns a task's input files into plain text and writes an INDEX.md.

Runs inside the task container before the agent starts (no LLM tokens).
Uses only the standard library plus whatever optional parsers the container
has (pymupdf / pdfplumber / pdftotext, openpyxl, ezdxf, ifcopenshell,
python-docx); a missing parser just leaves that file un-extracted.

Usage: python3 preextract.py <workdir> <outdir>
"""

import csv
import io
import os
import shutil
import subprocess
import sys
import re
import time
import unicodedata

TEXT_EXT = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".ini",
    ".cfg", ".log", ".py", ".html", ".htm", ".tex", ".rst", ".inp", ".dat",
}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
MAX_TEXT_COPY = 3_000_000
SKIP_DIRS = {"output", "outputs", ".git", "__pycache__", "node_modules"}
MAX_FILE_BYTES = 60_000_000
MAX_ROWS = 400  # rows dumped per sheet
MAX_DXF_TEXT = 1500
MAX_IFC_ITEMS = 300
MAX_GEOM = 600  # DXF geometry entities / IFC element extents listed
MAX_PLY_POINTS = 2_000_000
TIME_BUDGET = float(os.environ.get("PREEXTRACT_SECONDS", "420"))
START = time.time()


def out_of_time():
  return time.time() - START > TIME_BUDGET


SCANNED = {}  # path -> page numbers with no text layer but an image
DRAWN = {}  # path -> page numbers that are drawings (many vector paths)
DRAWING_MAX_PAGES = 60
DRAWING_MIN_PATHS = 150


def paths_on(page):
  """Number of vector paths on a PDF page (0 when pymupdf cannot tell)."""
  try:
    fn = getattr(page, "get_cdrawings", None) or page.get_drawings
    return len(fn())
  except Exception:  # pylint: disable=broad-except
    return 0


def nfkc(text):
  """Folds Unicode mathematical letters and digits (𝐀, 𝟏) to plain ones."""
  return unicodedata.normalize("NFKC", text) if text and not text.isascii() else text


def annot_lines(page):
  """Text of a page's annotations: markups carry author, date and note."""
  out = []
  for a in page.annots() or []:
    info = a.info or {}
    note = (info.get("content") or "").strip()
    try:
      covered = page.get_textbox(a.rect).strip()
    except Exception:  # pylint: disable=broad-except
      covered = ""
    color = (a.colors or {}).get("stroke")
    bits = [f"[annotation {a.type[1]}"]
    for key, val in (("author", info.get("title")), ("subject", info.get("subject")),
                     ("date", info.get("modDate") or info.get("creationDate")),
                     ("color", color), ("at", tuple(round(v) for v in a.rect))):
      if val:
        bits.append(f"{key}={val}")
    line = " ".join(bits) + "]"
    if note:
      line += " " + " ".join(note.split())
    if covered and covered != note:
      line += " | marks: " + " ".join(covered.split())[:200]
    out.append(line)
  return out


def pdf_text(path):
  """Returns a list of page texts, with each page's annotations appended."""
  try:
    import fitz  # pymupdf
    pages, scanned, drawn = [], [], []
    with fitz.open(path) as doc:
      # drawing sheets are short documents; long standards are skipped (time)
      sheets = doc.page_count <= DRAWING_MAX_PAGES
      for n, page in enumerate(doc, 1):
        text = nfkc(page.get_text())
        if len(text.strip()) < 30 and page.get_images():
          scanned.append(n)
          text += ("\n[no text layer: this page is a scanned image; look at it"
                   f" with view_image(path, page={n})]\n")
        elif sheets and paths_on(page) >= DRAWING_MIN_PATHS:
          drawn.append(n)
          text += ("\n[drawing: layout, tables, title and revision blocks and"
                   " symbols are visual; this text loses their arrangement."
                   f" Look at it with view_image(path, page={n}), region= to"
                   " zoom]\n")
        notes = annot_lines(page)
        if notes:
          text += "\n" + "\n".join(nfkc(t) for t in notes) + "\n"
        pages.append(text)
    if scanned:
      SCANNED[path] = scanned
    if drawn:
      DRAWN[path] = drawn
    return pages
  except Exception:  # pylint: disable=broad-except
    pass
  try:
    import pdfplumber
    with pdfplumber.open(path) as pdf:
      return [nfkc(p.extract_text() or "") for p in pdf.pages]
  except Exception:  # pylint: disable=broad-except
    pass
  if shutil.which("pdftotext"):
    res = subprocess.run(
        ["pdftotext", "-layout", path, "-"], capture_output=True, timeout=120,
        check=False,
    )
    return res.stdout.decode("utf-8", "replace").split("\f")
  return None


def fmt(value):
  if value is None:
    return ""
  if isinstance(value, float):
    return f"{value:.6g}"
  return str(value).replace("\t", " ").replace("\n", " ")


def xlsx_text(path):
  import openpyxl
  parts, info = [], []
  values = openpyxl.load_workbook(path, data_only=True, read_only=True)
  formulas = openpyxl.load_workbook(path, data_only=False, read_only=True)
  for ws in values.worksheets:
    fws = formulas[ws.title]
    parts.append(f"=== sheet: {ws.title} ===")
    n = 0
    for row, frow in zip(ws.iter_rows(), fws.iter_rows()):
      cells = []
      for c, fc in zip(row, frow):
        v = fmt(c.value)
        f = fc.value if isinstance(fc.value, str) and fc.value.startswith("=") else ""
        if v or f:
          cells.append(f"{c.coordinate}={v}" + (f" [{f}]" if f else ""))
      if cells:
        parts.append(" | ".join(cells))
        n += 1
        if n >= MAX_ROWS:
          parts.append(f"[... more rows; open {path} with openpyxl]")
          break
    info.append(f"{ws.title}({n} rows)")
  return "\n".join(parts), "sheets: " + ", ".join(info)


def xls_text(path):
  import xlrd
  book = xlrd.open_workbook(path)
  parts, info = [], []
  for sh in book.sheets():
    parts.append(f"=== sheet: {sh.name} ===")
    for r in range(min(sh.nrows, MAX_ROWS)):
      parts.append("\t".join(fmt(v) for v in sh.row_values(r)))
    info.append(f"{sh.name}({sh.nrows} rows)")
  return "\n".join(parts), "sheets: " + ", ".join(info)


def dxf_plain(path):
  """DXF without ezdxf: entity counts, layers and every text with its point.

  DXF is tagged text: a group code line then a value line. Enough of the
  drawing (labels, schedules, titles) is in its TEXT/MTEXT/ATTRIB values.
  """
  with open(path, encoding="utf-8", errors="replace") as fh:
    raw = fh.read().splitlines()
  pairs = [(raw[i].strip(), raw[i + 1]) for i in range(0, len(raw) - 1, 2)]
  counts, texts, layers = {}, [], set()
  cur, ent = None, {}
  in_entities = False

  def flush():
    if cur in ("TEXT", "MTEXT", "ATTRIB") and ent.get("1"):
      body = ent.get("3", "") + ent["1"]
      body = re.sub(r"\\[A-Za-z][^;\\]*;|\\P|[{}]", " ", body)
      texts.append(f"{ent.get('8', '?')} | {' '.join(body.split())} | "
                   f"{ent.get('10', '?')},{ent.get('20', '?')}")

  for code, val in pairs:
    if code == "2" and cur == "SECTION":
      in_entities = val.strip() in ("ENTITIES", "BLOCKS")
    if code == "0":
      flush()
      cur, ent = val.strip(), {}
      if in_entities:
        counts[cur] = counts.get(cur, 0) + 1
      continue
    if code == "8":
      layers.add(val.strip())
    if code in ("1", "3") and code in ent:
      ent[code] += val
    else:
      ent[code] = val.strip() if code != "3" else val
  flush()
  lines = ["(read without ezdxf: texts and counts only; use python3 for geometry)",
           "layers: " + ", ".join(sorted(layers)),
           "entity counts: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
           "=== texts (layer | text | x,y) ==="] + texts[:MAX_DXF_TEXT]
  return "\n".join(lines), f"{len(texts)} texts (plain DXF reader)"


def dxf_text(path):
  try:
    import ezdxf
  except ImportError:
    return dxf_plain(path)
  doc = ezdxf.readfile(path)
  msp = doc.modelspace()
  counts, texts, dims = {}, [], []
  for e in msp:
    t = e.dxftype()
    counts[t] = counts.get(t, 0) + 1
    try:
      if t in ("TEXT", "ATTRIB"):
        texts.append((e.dxf.layer, e.dxf.text, e.dxf.insert))
      elif t == "MTEXT":
        texts.append((e.dxf.layer, e.plain_text(), e.dxf.insert))
      elif t == "DIMENSION":
        dims.append((e.dxf.layer, e.get_measurement(), e.dxf.get("text", "")))
    except Exception:  # pylint: disable=broad-except
      pass
  for e in msp.query("INSERT"):
    for a in getattr(e, "attribs", []):
      try:
        texts.append((e.dxf.layer, f"{e.dxf.name}.{a.dxf.tag}={a.dxf.text}", e.dxf.insert))
      except Exception:  # pylint: disable=broad-except
        pass
  lines = [f"units: $INSUNITS={doc.header.get('$INSUNITS')}",
           "layers: " + ", ".join(l.dxf.name for l in doc.layers),
           "entity counts: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))]
  lines.append("=== texts (layer | text | x,y) ===")
  for layer, text, ins in texts[:MAX_DXF_TEXT]:
    lines.append(f"{layer} | {fmt(text)} | {ins[0]:.3f},{ins[1]:.3f}")
  if dims:
    lines.append("=== dimensions (layer | measured | override) ===")
    for layer, m, txt in dims[:MAX_DXF_TEXT]:
      lines.append(f"{layer} | {fmt(m)} | {txt}")
  geom = dxf_geometry(msp)
  lines += geom
  return "\n".join(lines), (
      f"{len(texts)} texts, {len(dims)} dims, {len(geom) - 1} geometry lines (extents + entities)"
  )


def area_perimeter(pts, closed):
  per = sum(((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5
            for i in range(len(pts) - 1))
  if not closed or len(pts) < 3:
    return None, per
  per += ((pts[0][0] - pts[-1][0]) ** 2 + (pts[0][1] - pts[-1][1]) ** 2) ** 0.5
  area = 0.5 * abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1]
                       - pts[(i + 1) % len(pts)][0] * pts[i][1]
                       for i in range(len(pts))))
  return area, per


def xy(pts):
  return " ".join(f"({p[0]:.3f},{p[1]:.3f})" for p in pts)


def dxf_geometry(msp):
  """Lists drawn geometry: polylines (with area), lines, circles, arcs, blocks."""
  out, ext = [], {}
  def grow(layer, pts):
    for x, y in pts:
      b = ext.setdefault(layer, [x, y, x, y])
      b[0], b[1], b[2], b[3] = min(b[0], x), min(b[1], y), max(b[2], x), max(b[3], y)
  for e in msp:
    t, layer = e.dxftype(), e.dxf.layer
    try:
      if t == "LWPOLYLINE":
        pts = [(p[0], p[1]) for p in e.get_points("xy")]
        closed = bool(e.closed)
      elif t == "POLYLINE":
        pts = [(v.dxf.location[0], v.dxf.location[1]) for v in e.vertices]
        closed = bool(e.is_closed)
      elif t == "LINE":
        a, b = e.dxf.start, e.dxf.end
        pts, closed = [(a[0], a[1]), (b[0], b[1])], False
      elif t in ("CIRCLE", "ARC"):
        c, r = e.dxf.center, e.dxf.radius
        grow(layer, [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)])
        extra = (f" angles {e.dxf.start_angle:.1f}-{e.dxf.end_angle:.1f}"
                 if t == "ARC" else "")
        out.append(f"{layer} | {t} | center ({c[0]:.3f},{c[1]:.3f}) r={r:.3f}{extra}")
        continue
      elif t == "INSERT":
        i = e.dxf.insert
        grow(layer, [(i[0], i[1])])
        out.append(f"{layer} | INSERT {e.dxf.name} | at ({i[0]:.3f},{i[1]:.3f})"
                   f" rot={e.dxf.get('rotation', 0):.1f}")
        continue
      else:
        continue
    except Exception:  # pylint: disable=broad-except
      continue
    grow(layer, pts)
    area, per = area_perimeter(pts, closed)
    if t == "LINE":
      out.append(f"{layer} | LINE | {xy(pts)} length={per:.3f}")
    else:
      kind = "closed" if closed else "open"
      size = f" area={area:.3f}" if area is not None else ""
      out.append(f"{layer} | POLYLINE {kind} {len(pts)} pts{size} perimeter={per:.3f}"
                 f" | {xy(pts[:80])}{' ...' if len(pts) > 80 else ''}")
  head = ["=== geometry (layer | entity | coordinates in drawing units) ==="]
  for layer, b in sorted(ext.items()):
    head.append(f"extent {layer}: x {b[0]:.3f} to {b[2]:.3f}, y {b[1]:.3f} to {b[3]:.3f}")
  return head + out[:MAX_GEOM] + (
      [f"... {len(out) - MAX_GEOM} more entities"] if len(out) > MAX_GEOM else [])


def ifc_text(path):
  import ifcopenshell
  model = ifcopenshell.open(path)
  counts = {}
  for e in model:
    counts[e.is_a()] = counts.get(e.is_a(), 0) + 1
  lines = [f"schema: {model.schema}",
           "entity counts (Ifc products): " + ", ".join(
               f"{k}={v}" for k, v in sorted(counts.items())
               if k.startswith("Ifc") and v < 100000 and not k.startswith("IfcCartesian"))]
  for st in model.by_type("IfcBuildingStorey"):
    lines.append(f"storey: {st.Name} elevation={st.Elevation}")
  n = 0
  for e in model.by_type("IfcProduct"):
    if e.is_a() in ("IfcBuildingStorey", "IfcSite", "IfcBuilding", "IfcSpace") or n >= MAX_IFC_ITEMS:
      continue
    props = []
    try:
      import ifcopenshell.util.element as ue
      for pset, vals in ue.get_psets(e).items():
        props.append(pset + "{" + ", ".join(f"{k}={fmt(v)}" for k, v in vals.items() if k != "id") + "}")
    except Exception:  # pylint: disable=broad-except
      pass
    lines.append(f"{e.is_a()} #{e.id()} name={e.Name} " + " ".join(props)[:600])
    n += 1
  lines += ifc_geometry(model)
  return "\n".join(lines), f"{sum(counts.values())} entities"


def ifc_geometry(model):
  """Element extents in world coordinates, plus plan outlines of extrusions."""
  out = []
  for u in model.by_type("IfcSIUnit"):
    out.append(f"unit: {u.UnitType} = {u.Prefix or ''}{u.Name}")
  scale = 1.0
  try:
    import ifcopenshell.util.unit as uu
    scale = uu.calculate_unit_scale(model)  # model length unit -> metre
  except Exception:  # pylint: disable=broad-except
    pass
  hosts = {}
  for r in model.by_type("IfcRelVoidsElement"):
    hosts[r.RelatedOpeningElement.id()] = r.RelatingBuildingElement.Name
  try:
    import ifcopenshell.geom as geom
    settings = geom.settings()
    settings.set("use-world-coords", True)
  except Exception as exc:  # pylint: disable=broad-except
    return out + [f"(no ifcopenshell.geom: {exc})"]
  out.append("=== element extents, world coordinates in metres and feet "
             "(x min-max | y min-max | z min-max) ===")
  n = 0
  for e in model.by_type("IfcProduct"):
    if not e.Representation or n >= MAX_GEOM or out_of_time():
      continue
    try:
      # keep the shape alive while reading: verts of a freed shape are garbage
      shape = geom.create_shape(settings, e)
      v = list(shape.geometry.verts)
    except Exception:  # pylint: disable=broad-except
      continue
    b = [min(v[0::3]), max(v[0::3]), min(v[1::3]), max(v[1::3]), min(v[2::3]), max(v[2::3])]
    m = " | ".join(f"{b[i]:.3f}-{b[i + 1]:.3f}" for i in (0, 2, 4))
    f = " | ".join(f"{b[i] / 0.3048:.2f}-{b[i + 1] / 0.3048:.2f}" for i in (0, 2, 4))
    host = f" in {hosts[e.id()]}" if e.id() in hosts else ""
    out.append(f"{e.is_a()} {e.Name}{host}: m {m} ; ft {f}")
    n += 1
  out += ifc_outlines(model, scale)
  return out


def ifc_outlines(model, scale):
  """Plan outline (and voids) of slabs/roofs/spaces, in feet."""
  import ifcopenshell.util.placement as up
  out = []
  for e in model.by_type("IfcProduct"):
    if not e.is_a() in ("IfcSlab", "IfcRoof", "IfcSpace", "IfcCovering"):
      continue
    try:
      mat = up.get_local_placement(e.ObjectPlacement)
      for rep in e.Representation.Representations:
        for item in rep.Items:
          if not item.is_a("IfcExtrudedAreaSolid"):
            continue
          pos = up.get_axis2placement(item.Position) if item.Position else None
          area = item.SweptArea
          curves = [("outer", getattr(area, "OuterCurve", None))] + [
              ("void", c) for c in (getattr(area, "InnerCurves", None) or [])]
          for kind, curve in curves:
            if curve is None or not curve.is_a("IfcPolyline"):
              continue
            pts = []
            for p in curve.Points:
              c = list(p.Coordinates) + [0.0] * (3 - len(p.Coordinates))
              q = c + [1.0]
              if pos is not None:
                q = list(pos @ q)
              q = list(mat @ q)
              pts.append((q[0] * scale / 0.3048, q[1] * scale / 0.3048))
            if len(pts) > 1 and pts[0] == pts[-1]:
              pts = pts[:-1]
            a, per = area_perimeter(pts, True)
            out.append(f"outline {e.is_a()} {e.Name} {kind} (ft): {len(pts)} pts"
                       f" area={a:.1f} sf perimeter={per:.1f} | {xy(pts[:80])}")
    except Exception as exc:  # pylint: disable=broad-except
      out.append(f"outline {e.is_a()} {e.Name}: failed ({type(exc).__name__})")
  return ["=== plan outlines ==="] + out if out else []


def ply_text(path):
  """Point count, extents and a z profile along the longer plan axis."""
  with open(path, "rb") as fh:
    header = []
    while True:
      line = fh.readline().decode("latin-1").strip()
      header.append(line)
      if line == "end_header" or len(header) > 200:
        break
    fmt_line = next((h for h in header if h.startswith("format")), "")
    lines = ["=== header ==="] + header
    if "ascii" not in fmt_line:
      try:
        import trimesh
        pts = trimesh.load(path).vertices.tolist()
      except Exception:  # pylint: disable=broad-except
        return "\n".join(lines), "binary PLY, header only"
    else:
      pts = []
      for raw in fh:
        parts = raw.split()
        if len(parts) < 3:
          continue
        try:
          pts.append((float(parts[0]), float(parts[1]), float(parts[2])))
        except ValueError:
          break
        if len(pts) >= MAX_PLY_POINTS:
          break
  if not pts:
    return "\n".join(lines), "no points read"
  cols = list(zip(*pts))
  lo = [min(c) for c in cols[:3]]
  hi = [max(c) for c in cols[:3]]
  lines.append(f"points: {len(pts)}")
  lines.append("extent: " + ", ".join(f"{a} {lo[i]:.3f} to {hi[i]:.3f}"
                                     for i, a in enumerate("xyz")))
  zs = sorted(cols[2])
  lines.append("z percentiles 1/5/50/95/99: " + " ".join(
      f"{zs[int(q * (len(zs) - 1))]:.3f}" for q in (0.01, 0.05, 0.5, 0.95, 0.99)))
  ax = 0 if hi[0] - lo[0] >= hi[1] - lo[1] else 1
  bins = 30
  width = (hi[ax] - lo[ax]) / bins or 1.0
  agg = {}
  for p in pts:
    k = min(bins - 1, int((p[ax] - lo[ax]) / width))
    a = agg.setdefault(k, [p[2], p[2], 0.0, 0])
    a[0], a[1], a[2], a[3] = min(a[0], p[2]), max(a[1], p[2]), a[2] + p[2], a[3] + 1
  lines.append(f"=== z profile along {'xy'[ax]} ({bins} bins: from-to | n | z min/mean/max) ===")
  for k in sorted(agg):
    a = agg[k]
    lines.append(f"{lo[ax] + k * width:.2f}-{lo[ax] + (k + 1) * width:.2f} | {a[3]} |"
                 f" {a[0]:.3f} / {a[2] / a[3]:.3f} / {a[1]:.3f}")
  return "\n".join(lines), f"{len(pts)} points"


def docx_text(path):
  import docx
  d = docx.Document(path)
  parts = [p.text for p in d.paragraphs if p.text.strip()]
  for i, t in enumerate(d.tables):
    parts.append(f"=== table {i + 1} ===")
    for row in t.rows:
      parts.append(" | ".join(c.text.strip() for c in row.cells))
  return "\n".join(parts), f"{len(d.tables)} tables"


def text_encoding(path):
  """Encoding of a text file (utf-8 or cp1252), or None for a binary file.

  Looks at the first 64 KB: no NUL bytes, and either valid UTF-8 or
  single-byte Windows text (cp1252/latin-1) that is almost all printable.
  """
  with open(path, "rb") as fh:
    head = fh.read(65536)
  if not head or b"\0" in head:
    return None
  try:
    head.decode("utf-8")
    return "utf-8"
  except UnicodeDecodeError as exc:
    if exc.start >= len(head) - 4:  # just a character cut at the end
      return "utf-8"
  text = head.decode("cp1252", "replace")
  bad = sum(1 for ch in text if ch == "�" or (ord(ch) < 32 and ch not in "\r\n\t\f"))
  return "cp1252" if bad <= len(text) // 200 else None


def looks_like_text(path):
  """True for a file that reads as text (UTF-8 or cp1252, no NUL bytes)."""
  return text_encoding(path) is not None


STEP_LINE = re.compile(r"^#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$", re.S)
STEP_STR = re.compile(r"'((?:[^']|'')*)'")
IFC_NOISE = ("IFCCARTESIANPOINT", "IFCDIRECTION", "IFCPOLYLOOP", "IFCFACE", "IFCFACEOUTERBOUND",
             "IFCFACEBOUND", "IFCCARTESIANPOINTLIST", "IFCINDEXEDPOLYGONALFACE", "IFCAXIS2PLACEMENT",
             "IFCLOCALPLACEMENT", "IFCSHAPEREPRESENTATION", "IFCPRODUCTDEFINITIONSHAPE",
             "IFCPOLYLINE", "IFCOWNERHISTORY", "IFCREL", "IFCPROPERTY", "IFCQUANTITY",
             "IFCELEMENTQUANTITY", "IFCPRESENTATION", "IFCSTYLED", "IFCSURFACESTYLE",
             "IFCCOLOURRGB", "IFCEXTRUDEDAREASOLID", "IFCMAPPEDITEM", "IFCREPRESENTATIONMAP",
             "IFCCLOSEDSHELL", "IFCFACETEDBREP", "IFCPOLYGONALFACESET", "IFCTRIANGULATEDFACESET",
             "IFCGEOMETRICREPRESENTATION", "IFCCARTESIANTRANSFORMATION", "IFCBOOLEAN",
             "IFCHALFSPACE", "IFCPLANE", "IFCVECTOR", "IFCLINE", "IFCCIRCLE", "IFCTRIMMED",
             "IFCCOMPOSITECURVE", "IFCARBITRARY", "IFCRECTANGLEPROFILE", "IFCIPROFILE",
             "IFCSIUNIT", "IFCMEASUREWITHUNIT", "IFCDIMENSIONALEXPONENTS",
             "IFCCONVERSIONBASEDUNIT", "IFCUNITASSIGNMENT", "IFCDERIVEDUNIT", "IFCPERSON",
             "IFCORGANIZATION", "IFCAPPLICATION")


def step_str(s):
  """Decodes a STEP string: '' quotes and \\X2\\..\\X0\\ unicode runs."""
  s = s.replace("''", "'")
  return re.sub(r"\\X2\\([0-9A-Fa-f]+)\\X0\\",
                lambda m: "".join(chr(int(m.group(1)[i:i + 4], 16))
                                  for i in range(0, len(m.group(1)), 4)), s)


def ifc_plain(path):
  """IFC without ifcopenshell: IFC is STEP text, so read entities line by line.

  Gives the schema, entity counts, storeys, named building elements and
  every single-value property (name = value), with #ids to grep for more.
  """
  counts, named, props, schema = {}, [], [], ""
  with open(path, encoding="utf-8", errors="replace") as fh:
    buf = ""
    for line in fh:
      if not schema and "FILE_SCHEMA" in line:
        schema = ",".join(STEP_STR.findall(line))
      buf += line.strip()
      if not buf.endswith(";"):
        continue
      m = STEP_LINE.match(buf)
      buf = ""
      if not m:
        continue
      eid, kind, args = m.groups()
      counts[kind] = counts.get(kind, 0) + 1
      if kind == "IFCPROPERTYSINGLEVALUE":
        if len(props) < MAX_IFC_ITEMS * 4:
          s = STEP_STR.findall(args)
          val = re.search(r"IFC[A-Z]+\((.*?)\)\s*,", args + ",")
          if s:
            v = step_str(val.group(1).strip("'")) if val else " ".join(s[1:])
            props.append(f"#{eid} {step_str(s[0])} = {v[:120]}")
        continue
      if kind.startswith(IFC_NOISE) or len(named) >= MAX_IFC_ITEMS * 3:
        continue
      s = [step_str(x) for x in STEP_STR.findall(args)]
      if len(s) >= 2:  # GlobalId, Name, Description, ObjectType, Tag ...
        named.append(f"#{eid} {kind} " + " | ".join(x for x in s[1:6] if x)[:200])
  lines = ["(read without ifcopenshell: names and properties from the STEP text;"
           " grep the .ifc for an #id to follow references, use python3 for geometry)",
           f"schema: {schema}",
           "entity counts: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
           "=== named entities (#id TYPE name | description | type | tag) ==="] + named
  lines += ["=== single-value properties (#id name = value) ==="] + props
  return "\n".join(lines), f"{sum(counts.values())} entities (plain IFC reader)"


def fcstd_text(path):
  """Objects of a FreeCAD file: name, label, type and short property values."""
  import xml.etree.ElementTree as ET
  import zipfile
  with zipfile.ZipFile(path) as z:
    root = ET.fromstring(z.read("Document.xml"))
  labels = {}
  types = {o.get("name"): o.get("type") for o in root.iter("Object") if o.get("type")}
  lines = []
  for obj in root.iter("Object"):
    name = obj.get("name")
    if not name or obj.find("Properties") is None:
      continue
    props = []
    for p in obj.find("Properties"):
      child = next(iter(p), None)
      if child is None:
        continue
      if child.get("value") is not None:
        val = child.get("value")
      elif child.tag == "PropertyPlacement":
        val = ",".join(f"{k}={child.get(k)}" for k in ("Px", "Py", "Pz", "A")
                       if child.get(k) is not None)
      else:
        continue
      if p.get("name") == "Label":
        labels[name] = val
      if len(val) <= 80 and p.get("name") not in ("Label", "Visibility"):
        props.append(f"{p.get('name')}={val}")
    lines.append(f"{name} [{types.get(name, '?')}] label={labels.get(name, name)}: "
                 + "; ".join(props[:25]))
  return "\n".join(lines), f"FreeCAD model, {len(lines)} objects"


def eml_text(path):
  """Headers, text body and attachment names of an email file."""
  import email
  import html
  import re
  from email import policy
  with open(path, "rb") as fh:
    m = email.message_from_binary_file(fh, policy=policy.default)
  parts = [f"{h}: {m[h]}" for h in ("From", "To", "Cc", "Date", "Subject") if m[h]]
  attach = []
  for p in m.walk():
    if p.is_multipart():
      continue
    name = p.get_filename()
    if name:
      attach.append(name)
      continue
    kind = p.get_content_type()
    if kind in ("text/plain", "text/html"):
      try:
        t = p.get_content()
      except Exception:  # pylint: disable=broad-except
        t = (p.get_payload(decode=True) or b"").decode("utf-8", "replace")
      if kind == "text/html":
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
      parts.append("")
      parts.append(t.strip())
  if attach:
    parts.append("\nAttachments: " + ", ".join(attach))
  note = f"email: {m['Subject'] or ''}"[:120]
  return "\n".join(parts), note


def headings(pages, limit=10):
  """First meaningful line of each page, as a cheap table of contents."""
  out = []
  for i, text in enumerate(pages):
    for line in text.splitlines():
      line = line.strip()
      if len(line) > 3 and any(ch.isalpha() for ch in line):
        if not any(o.endswith(": " + line[:60]) for o in out):
          out.append(f"p{i + 1}: {line[:60]}")
        break
    if len(out) >= limit:
      break
  return out


def ooxml_parts(path, prefix):
  """(name, xml root) of the parts under `prefix` in an Office Open XML zip."""
  import xml.etree.ElementTree as ET
  import zipfile
  with zipfile.ZipFile(path) as z:
    names = sorted((n for n in z.namelist() if n.startswith(prefix) and n.endswith(".xml")),
                   key=lambda n: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", n)])
    return [(n, ET.fromstring(z.read(n))) for n in names]


def docx_plain(path):
  """DOCX without python-docx: paragraphs and table rows from the XML."""
  w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
  marks = {f"{w}tab": "\t", f"{w}br": "\n", f"{w}cr": "\n"}

  def ptext(p):
    return "".join((x.text or "") if x.tag == f"{w}t" else marks.get(x.tag, "") for x in p.iter())
  parts, tables = [], 0
  for _, root in ooxml_parts(path, "word/document"):
    body = root.find(f"{w}body")
    for block in (body if body is not None else []):
      if block.tag == f"{w}p":
        t = ptext(block)
        if t.strip():
          parts.append(t)
      elif block.tag == f"{w}tbl":
        tables += 1
        parts.append(f"=== table {tables} ===")
        for tr in block.iter(f"{w}tr"):
          parts.append(" | ".join(
              " ".join(ptext(p) for p in tc.iter(f"{w}p")).strip()
              for tc in tr.findall(f"{w}tc")))
  return "\n".join(parts), f"{tables} tables (plain DOCX reader)"


def xlsx_plain(path):
  """XLSX without openpyxl: cell values (and formulas) from the sheet XML."""
  import xml.etree.ElementTree as ET
  import zipfile
  s = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
  r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
  with zipfile.ZipFile(path) as z:
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
      for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{s}si"):
        shared.append("".join(t.text or "" for t in si.iter(f"{s}t")))
    rels = {}
    if "xl/_rels/workbook.xml.rels" in z.namelist():
      for rel in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
        rels[rel.get("Id")] = rel.get("Target").lstrip("/").replace("xl/", "")
    book = ET.fromstring(z.read("xl/workbook.xml"))
    # cell styles whose number format is a date: show serials as dates
    date_styles = set()
    if "xl/styles.xml" in z.namelist():
      st = ET.fromstring(z.read("xl/styles.xml"))
      custom = {nf.get("numFmtId"): nf.get("formatCode", "")
                for nf in st.iter(f"{s}numFmt")}
      xfs = st.find(f"{s}cellXfs")
      for i, xf in enumerate(xfs if xfs is not None else []):
        fid = xf.get("numFmtId", "0")
        code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", custom.get(fid, ""))
        if (fid.isdigit() and (14 <= int(fid) <= 22 or 45 <= int(fid) <= 47)) or \
           re.search(r"[dy]|m{3,}", code, re.I):
          date_styles.add(str(i))
    import datetime
    epoch = datetime.datetime(1899, 12, 30)
    parts, info = [], []
    for sh in book.iter(f"{s}sheet"):
      target = "xl/" + rels.get(sh.get(f"{r}id"), "")
      if target not in z.namelist():
        continue
      parts.append(f"=== sheet: {sh.get('name')} ===")
      n = 0
      for row in ET.fromstring(z.read(target)).iter(f"{s}row"):
        cells = []
        for c in row.findall(f"{s}c"):
          v, f = c.find(f"{s}v"), c.find(f"{s}f")
          val = v.text if v is not None and v.text is not None else ""
          if c.get("t") == "s" and val:
            val = shared[int(val)]
          elif c.get("t") == "inlineStr":
            val = "".join(t.text or "" for t in c.iter(f"{s}t"))
          elif val and c.get("s") in date_styles and c.get("t") in (None, "n"):
            try:
              val = str(epoch + datetime.timedelta(seconds=round(float(val) * 86400)))
            except (ValueError, OverflowError):
              pass
          form = f" [={f.text}]" if f is not None and f.text else ""
          if val or form:
            cells.append(f"{c.get('r')}={fmt(val)}{form}")
        if cells:
          parts.append(" | ".join(cells))
          n += 1
          if n >= MAX_ROWS:
            parts.append(f"[... more rows; open {path} with python3]")
            break
      info.append(f"{sh.get('name')}({n} rows)")
  return "\n".join(parts), "sheets: " + ", ".join(info) + " (plain XLSX reader)"


def with_fallback(full, plain, path):
  """Runs the full parser, or the standard-library one when its module is missing."""
  try:
    return full(path)
  except ImportError:
    return plain(path)


def extract_one(path, ext, size):
  """Converts one input file to text. Returns (text or None, index note)."""
  text, note = None, ""
  try:
    if size > MAX_FILE_BYTES:
      note = "too large, not extracted"
    elif size == 0:
      note = "empty file"
    elif ext == ".pdf":
      pages = pdf_text(path)
      if pages is None:
        note = "no PDF parser"
      else:
        text = "".join(f"\n=== page {i + 1} ===\n{p}" for i, p in enumerate(pages))
        note = f"{len(pages)} pages; " + "; ".join(headings(pages, 4))
        marks = text.count("[annotation ")
        if marks:
          note = f"{marks} markup annotations; " + note
        if path in DRAWN:
          d = DRAWN[path]
          note = (f"DRAWING pages {','.join(map(str, d[:8]))}"
                  f"{'...' if len(d) > 8 else ''}: view_image; ") + note
        if path in SCANNED:
          s = SCANNED[path]
          note = (f"SCANNED pages {','.join(map(str, s[:8]))}"
                  f"{'...' if len(s) > 8 else ''} have no text: view_image; ") + note
        empty = [i + 1 for i, p in enumerate(pages) if len(p.strip()) < 30]
        if empty and path not in SCANNED:
          note = (f"pages {','.join(map(str, empty[:8]))}{'...' if len(empty) > 8 else ''}"
                  " have no text (scan or drawing): view_image; ") + note
    elif ext in (".xlsx", ".xlsm"):
      text, note = with_fallback(xlsx_text, xlsx_plain, path)
    elif ext == ".xls":
      text, note = xls_text(path)
    elif ext == ".dxf":
      text, note = dxf_text(path)
      note += "; view_image renders the drawing"
    elif ext == ".ifc":
      text, note = with_fallback(ifc_text, ifc_plain, path)
    elif ext == ".ply":
      text, note = ply_text(path)
    elif ext == ".docx":
      text, note = with_fallback(docx_text, docx_plain, path)
    elif ext == ".eml":
      text, note = eml_text(path)
    elif ext in TEXT_EXT and text_encoding(path) == "utf-8":
      note = "plain text, read it directly"
    elif ext in IMAGE_EXT:
      note = "image: look at it with view_image (region= to zoom in)"
    elif ext == ".fcstd":
      text, note = fcstd_text(path)
    elif text_encoding(path):
      enc = text_encoding(path)
      with open(path, encoding=enc, errors="replace") as fh:
        text = fh.read(MAX_TEXT_COPY)
      note = f"plain text ({ext or 'no extension'}"
      note += ", converted from cp1252 to UTF-8)" if enc != "utf-8" else ")"
    else:
      note = "binary/other, not extracted"
  except Exception as exc:  # pylint: disable=broad-except
    note = f"extract failed: {type(exc).__name__}: {str(exc)[:100]}"
    text = None
  return text, note


def main():
  workdir, outdir = sys.argv[1], sys.argv[2]
  os.makedirs(outdir, exist_ok=True)
  # descend through single-folder levels so paths in the index stay short
  base = workdir
  while True:
    entries = [e for e in os.listdir(base) if not e.startswith(".")]
    if len(entries) == 1 and os.path.isdir(os.path.join(base, entries[0])):
      base = os.path.join(base, entries[0])
    else:
      break
  rows, skipped, used = [], [], set()
  for root, dirs, files in os.walk(base):
    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
    if os.path.abspath(root).startswith(os.path.abspath(outdir)):
      continue
    for name in sorted(files):
      path = os.path.join(root, name)
      rel = os.path.relpath(path, base)
      ext = os.path.splitext(name)[1].lower()
      size = os.path.getsize(path)
      short = name + ".txt"
      k = 2
      while short in used:
        short, k = f"{os.path.splitext(name)[0]}_{k}{ext}.txt", k + 1
      target = os.path.join(outdir, short)
      note, text = "", None
      if out_of_time():
        skipped.append(rel)
        rows.append((rel, size, "-", "not extracted (time budget)"))
        continue
      text, note = extract_one(path, ext, size)
      if text is not None:
        used.add(short)
        with open(target, "w", encoding="utf-8") as fh:
          fh.write(text)
        rows.append((rel, size, short, note))
      else:
        rows.append((rel, size, "-", note))
  buf = io.StringIO()
  buf.write(f"# Input files under {base}/\n\n")
  buf.write(f"Extracted text is in {outdir}/<name>.txt (pages marked "
            "'=== page N ===', sheets '=== sheet: X ===', cells as A1=value [=formula]).\n")
  buf.write("Search it with grep -n and read slices with sed -n; do not re-extract.\n\n")
  w = csv.writer(buf, delimiter="|", lineterminator="\n")
  w.writerow(["file", "bytes", "extracted", "notes"])
  for r in rows:
    w.writerow(r)
  if skipped:
    buf.write(f"\n{len(skipped)} file(s) skipped for time.\n")
  with open(os.path.join(outdir, "INDEX.md"), "w", encoding="utf-8") as fh:
    fh.write(buf.getvalue())
  print(buf.getvalue())


if __name__ == "__main__":
  main()
