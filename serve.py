# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Tool-calling harness for PLEBench on an OpenAI-compatible endpoint (Gemini).

Connects to `MODEL_BASE_URL` with `MODEL_API_KEY` and `MODEL_NAME`. The model
works in the task container through bash, read_file, write_file, edit_file and
view_image plus the task's own MCP tools, and finishes when it answers without
calling a tool. Settings: `MAX_OUTPUT_TOKENS`, `COMPACT_AT_TOKENS`,
`REASONING_EFFORT` (default high), `BUDGET_USD` and `PRICE_*`.
"""

from __future__ import annotations

import asyncio
import base64
import csv
import io
import json
import os
import posixpath
import re
import shlex
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import openai
import preextract
import taskbridge

MODEL = os.environ.get("MODEL_NAME", "")
EFFORT = os.environ.get("REASONING_EFFORT") or "high"
COMPACT_AT_TOKENS = int(os.environ.get("COMPACT_AT_TOKENS", "150000"))
TOOL_RESULT_CHARS = int(os.environ.get("TOOL_RESULT_CHARS", "3000"))
# where clipped tool outputs and the pre-extracted inputs go in the task
# container (outside the task folder, so nothing extra is graded)
SCRATCH = "/tmp/ple"
EXTRACT_DIR = SCRATCH + "/extract"
INDEX_CHARS = int(os.environ.get("INDEX_CHARS", "6000"))
PREEXTRACT_SECONDS = int(os.environ.get("PREEXTRACT_SECONDS", "420"))
# files the container could not convert (no parser, no python3) are converted
# in the harness process, up to these limits
RESCUE_SECONDS = int(os.environ.get("RESCUE_SECONDS", "240"))
RESCUE_BYTES = 400 << 20
READ_PART = 8 << 20  # the bridge returns at most 10 MB per read
RESCUE_NOTE = re.compile(
    r"no PDF parser|extract failed: (?:ModuleNotFoundError|ImportError)"
    r"|plain DXF reader|not converted in the container"
)
# tool call by which every deliverable should exist as a draft
DRAFT_BY_CALL = int(os.environ.get("DRAFT_BY_CALL", "25"))
DRAFT_EVERY = int(os.environ.get("DRAFT_EVERY", "6"))
# a final answer while more than this share of the time is left is sent
# back to work (at most MAX_RESUMES times): small models stop after a
# placeholder draft saying they 'will now proceed'
RESUME_IF_LEFT = float(os.environ.get("RESUME_IF_LEFT", "0.25"))
MAX_RESUMES = int(os.environ.get("MAX_RESUMES", "10"))
# tool call by which the task's own apps (MCP) should have been opened
APPS_NUDGE_AT = int(os.environ.get("APPS_NUDGE_AT", "6"))
UNOPENED_SHOWN = 30
UNSEEN_SHOWN = 6
# an early answer with no placeholder gets these second-look passes, one
# per resume: capable models stop after the first obvious findings and a
# bare "keep going" only makes them re-run the checker
REVIEW_PASSES = (
    "Check coverage. Go through {asks} line by line: the deliverable must"
    " answer each demand explicitly, including where the answer is no, none"
    " or not required, and carry every name, path, party, date and format"
    " it asks for. Open the procedure, standard, checklist or form that"
    " governs the work, read each governing clause in full (every lettered"
    " paragraph), and confirm every step, screen, criterion, paragraph and"
    " section it defines has its own determination and basis; open every"
    " document the item's own entry names; where the data a step"
    " needs is not in the record, say so (not on file) and apply the"
    " procedure's rule for incomplete results.",
    "Check correctness. For every key input the work relies on (levels,"
    " dimensions, material and soil properties, test results, loads,"
    " ratings, dates, revisions), confirm the document it comes from is"
    " about the same object: the same material or source, location,"
    " element, revision, project and date. Where it is not, the value does"
    " not apply: say so and treat it as not on file. Compare each design"
    " assumption with the actual conditions in drawings, logs and site"
    " records; apply the codes the project adopts; check who prepared,"
    " checked and approved each record, and who received it against who the"
    " governing clause says must; and give the consequences for every"
    " scheduled activity that depends on the open item (not only the element"
    " reviewed), with who must provide what before which step. Confirm"
    " every action in the apps that {asks} lists was done and read back.",
)
# the harness opens the task's apps read-only before the agent starts: tools
# whose name reads like a listing and that need no argument; their output is
# saved under APPS_DIR and listed with the input files
APPS_DIR = SCRATCH + "/apps"
READ_VERBS = frozenset(
    "list search get read find browse query fetch show view".split()
)
WRITE_VERBS = frozenset(
    "create update add post send upload close set write delete remove move"
    " comment reply edit submit assign save put patch mark complete approve"
    " reject resolve archive rename copy share insert append".split()
)


def tool_words(name: str) -> set[str]:
  """The lowercase words of a tool name (snake_case, camelCase or kebab)."""
  return {
      w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)
  }


def writes(name: str) -> bool:
  """True if a tool name reads like it changes something."""
  return bool(tool_words(name) & WRITE_VERBS)
PREREAD_MAX_TOOLS = 24
PREREAD_SECONDS = 60
# the agent's own working notes (the system prompt asks for them)
ASKS = SCRATCH + "/asks.md"
# touched when the agent starts: files newer than it are the agent's work
START_MARK = SCRATCH + "/start.mark"
FINDINGS = SCRATCH + "/findings.md"
DATA_OUTPUTS = (".zip", ".xlsx", ".xls", ".csv", ".ifc", ".json", ".dxf")
# before a final answer is accepted, outcheck.py looks at the deliverables
# (empty files/sheets, files that do not open); problems send the model
# back with the list, at most MAX_CHECKS times and while CHECK_MIN_LEFT
# seconds are left beyond the finish margin
MAX_CHECKS = int(os.environ.get("MAX_CHECKS", "6"))
CHECK_MIN_LEFT = int(os.environ.get("CHECK_MIN_LEFT", "300"))
PLACEHOLDER_WORDS = (
    "placeholder", "tbd", "will now", "next step", "i will", "proceed to",
    "to be calculated", "initial", "dummy", "example value",
)
# MCP tools are offered as functions up to this many characters of JSON in all
DIRECT_MCP_CHARS = 40_000
# functions one request may offer (OpenAI's limit), the built-in four included
MAX_TOOLS = 128
KEEP_RECENT_RESULTS = int(os.environ.get("KEEP_RECENT_RESULTS", "12"))
FINISH_MARGIN_SEC = 180
RETRY_WAITS = (5, 15, 30, 60, 120)
# after RETRY_WAITS, a busy or rate-limited endpoint (429, 503) is tried again
# every RETRY_WAITS[-1] s for up to this many seconds in a row (free tiers
# answer "high demand" for minutes at a time)
RETRY_PATIENCE = int(os.environ.get("RETRY_PATIENCE", "1800"))
# Spend cap per task in USD (0 = none), priced per 1M tokens from the PRICE_*
# settings. At BUDGET_WARN of it the model is told to write its final
# deliverables; at the cap the run finishes.
BUDGET_USD = float(os.environ.get("BUDGET_USD", "0"))
BUDGET_WARN = 0.7
# A spend cap, not the clock, ends a capped run: the model is told the cap in
# tool calls (CALL_COST_EST USD per call until its own average is known), sees
# what is left after each tool round, and the harness's own pushes (draft
# nudge, resume review passes) follow the budget instead of the minutes.
CALL_COST_EST = float(os.environ.get("CALL_COST_EST", "0.009"))
DRAFT_BY_SHARE = 0.3  # first draft due by this share of the expected calls
REVIEW_MIN_BUDGET = 0.35  # no review pass with less of the budget left
# a draft nudge with less than this share of the budget left (or a second
# ignored one) forces the next call to be a write_file of the build script
FORCE_DRAFT_BELOW = 0.5
# a named tool_choice is a 400 on Claude (docs/models.md), and any 400 ends the
# task in the evaluation, so only Gemini-family models get a forced turn
FORCE_TOOL_OK = "claude" not in MODEL.lower()
BUDGET_LIMITS = (
    "Your cost budget, not the clock, is the limit: it allows about {calls}"
    " tool calls in total, and each call costs more as the conversation grows;"
    " what is left is shown after the results of your tools. Have every"
    " deliverable complete, with your final findings, numbers and conclusions"
    " and no draft, placeholder or 'pending' wording, by about half of the"
    " budget; use the rest to check and correct the files, rebuilding them"
    " after each correction. Work that is only in your final answer is lost."
)
TIME_LIMITS = (
    "You have about {minutes} minutes in total; the time left is shown after"
    " the results of your tools."
)
PRICE_IN = float(os.environ.get("PRICE_IN", "0"))
PRICE_CACHED = float(os.environ.get("PRICE_CACHED", "0"))
PRICE_OUT = float(os.environ.get("PRICE_OUT", "0"))
# consecutive empty turns (no text, no tool call) that end the run, with more
# allowed while plenty of time is left
MAX_EMPTY_TURNS, MAX_EMPTY_TURNS_EARLY = 2, 8
EMPTY_TURNS_EARLY_SEC = 1800
# How endpoints word an error saying the conversation no longer fits (xAI's:
# "maximum prompt length is N but the request contains M tokens"). OpenAI's
# error for too many tools ("'tools': array too long") does not match.
CONTEXT_FULL = re.compile(
    r"context.?(length|window|size|limit)|maximum context|too many"
    r" tokens|prompt is too long|maximum prompt length"
    r"|(input|prompt|request|messages?)\b[^.]{0,40}(too long|exceed)"
    r"|exceed[^.]{0,40}(token|context)",
    re.I,
)
# characters an unread tool result keeps, however full the context
UNREAD_KEEP = 600
# The standard fields of a streamed tool call, of its function, and of a reply's
# delta. Any other field an endpoint sends goes back with the message: Gemini
# refuses a tool call without its thought signature, which comes in the call's
# extra_content.
CALL_FIELDS = {"index", "id", "type", "function"}
FUNCTION_FIELDS = {"name", "arguments"}
DELTA_FIELDS = {
    "role",
    "content",
    "tool_calls",
    "function_call",
    "refusal",
    "audio",
    "annotations",
    "reasoning_content",
    "reasoning",
}

client = openai.AsyncOpenAI(
    base_url=os.environ.get("MODEL_BASE_URL"),
    api_key=os.environ.get("MODEL_API_KEY") or "none",
    max_retries=0,
    timeout=900,
)

SYSTEM = """You are an expert engineer working on a task in a Linux container. Your tools act inside it: bash (it \
starts in {workdir}), read_file, write_file, edit_file and view_image. The container has no internet access.{mcp}

How to work:
- The input files were already converted to text in {extract} (the index follows the task message). Use \
grep -n and sed -n on those .txt files; do not write your own PDF/Excel/DXF/IFC extraction scripts. Open an \
original file with python3 only when you need something the text lacks (geometry, formulas, exact cells).
- Images, sketches, drawing sheets (PDF pages marked DRAWING, DXF files) and scanned pages hold what their text \
loses: the layout, symbols, tables, title and revision blocks. Look at the ones the work depends on with view_image \
and zoom with region to read small text and dimensions. PDF markups appear as [annotation ...] lines.
- First: read the task and any templates, and write {asks}: one numbered line per demand of the task (each \
question asked, each deliverable with its path and format, recipient, sender, date and signature, rounding and \
units, the as-of date of the record, items the task puts out of scope). Prefix each action to take in the task's \
apps (create, update or close an item, post a note, save a file to a folder) with APP:.
- Keep {findings} as you work: one line per finding with the value, the document, its revision and date, and the \
clause; include what is not on file and values whose source does not match the object.
- Then write a complete first draft of EVERY deliverable early, within your first {draft_by} tool calls, even with \
rough numbers marked as assumptions. Improve the drafts afterwards; a missing file scores zero.
- Keep tool output small (head, grep, sed -n, wc). Long outputs are cut and saved to a file you can grep.
- Work in small, verified steps. Compute numbers with code rather than by hand, and check units.
- Keep one script per deliverable. To fix or extend it, change only the wrong lines with edit_file \
(copy old_text exactly from grep -n or sed -n output) and run it again rather than writing the whole script again.
- When the task says how the result is checked (a time limit, a format, a test), check it that way yourself.
- When the task sets hard constraints on the result (clearances, no overlaps or clashes, connectivity, capacities, \
limits, required fields), write a checker script that tests the output file against every one of them, run it, and \
fix the result until it reports no violations. An infeasible result usually scores zero, so feasibility comes first.
- Write each deliverable exactly where, under the name and in the format the task asks for. Write it early, then \
improve it.
- When a template or schema gives the columns, fill each row by column name (a dict keyed by the template's own \
header), never by position, and remove the template's placeholder or example rows. Then read the file back and \
print the header with the first rows to check every value sits under the right column.
- Produce office and binary formats (docx, xlsx, pdf, ...) with code, such as python3 and the libraries in the \
container, so they are real files of that format.
- Before you finish, open every deliverable again and check that it is complete and readable, and recompute each \
number in it (totals, unit conversions, date and time arithmetic) with code.
- {limits}
- Copy ids, marks, catalogue codes, document titles and clause numbers exactly as the files write them; never \
invent one.

Reviewing the project record (it is a real engineering file, with traps):
- List every document with its revision and date. The latest issued revision governs; superseded, archived, draft \
or other-project documents never do, so do not rely on or cite them, but note where someone else did.
- Cross-check: wherever two documents state the same thing (a value, date, revision, elevation, source, party, \
test, quantity), compare them. Each mismatch, error, missing item or requirement not met is a finding. Do it \
systematically: grep every extracted file for each key id, date, revision and value you rely on, and compare every \
place it appears.
- A value is evidence only for the object it was measured or issued for: the same material or source, location, \
element, revision, project and date. Never carry a value from one source, sample, area or revision over to another; \
two sources, samples or revisions are different unless a record establishes they are the same, so do not leave it \
open or accept the value provisionally, and do not mark individual results pass or fail against a reference that \
does not apply;
where the record has no value for the object itself, the finding is that it is not on file (undetermined). What \
follows from missing data is what the governing procedure or specification says for that case (it may be a hold, a \
rejection, a retest, or advancing to further study); look that rule up and apply it rather than choosing one.
- Use the record as it stood on the date the task gives; documents issued later are not a basis. Leave out items \
the task puts out of scope. Do not trust an earlier review, memo or sign-off that says PASS: check its basis.
- Compare every design assumption with the actual conditions the drawings, logs and site records show.
- The item's own entry (a register row, log line, ticket, directive or email) names the documents and checks it \
covers: open every document it names and note in {findings} what each shows. Read the correspondence too.
- Read each governing clause in full: every lettered paragraph of the article (sed -n over the whole article), not \
only the line grep finds. Its paragraphs on notification, who must receive records, holds and conditions on further \
work are requirements; check what actually happened against each.
- Where a requirement names who must receive, issue or approve something, find who actually did in the records and \
look both up in the project directory (organisation and role).
- Where test data and a report's narrative or summary state the same property, compare them value by value.
- Apply the codes and standards the record adopts, and those that govern the work even when no document repeats \
them; for each requirement note the document, clause and value.
- When a procedure, standard, checklist or form governs the work, list every step, screen, criterion or section it \
defines and give each its own determination with the basis, even where earlier work covered only some of them. \
Where the record lacks the data a step needs, say so explicitly (what is not on file) and apply the procedure's own \
rule for incomplete or inconclusive results; missing data is a finding, not a reason to skip the step.
- In a memo, letter, review or report: state each finding plainly in its own sentence, with the numbers, the \
documents and the clause; show the working behind computed values; give a clear disposition (accept, reject, \
hold, not verified, ...), its consequences (dependent work, hold points, dates), and what must be produced, by \
whom, before the item can close. Answer every question the task asks in its own sentence, also where the answer \
is no or none. Keep the headings and the parties of any form or template you are given.
- In a register (of findings, issues, requirements or items): one row for every issue the record supports, all of \
them rather than a sample, each citing its source document by exact title and its clause, sheet or page. Before \
you finish, go through {findings} and add a row for each supported finding the register still lacks.

When the work is done, answer without calling a tool: a short summary of what you delivered (the path of each file), \
the key findings and results, and the disposition. That answer is graded together with your files."""

MCP_DIRECT = """

The task also offers its own tools (the functions named <server>__<tool>). These apps are part of the project \
record: early on, list or search the content of every app, then open and read each item that concerns the task (a \
list shows only titles)."""

MCP_CATALOG = """

The task also offers its own tools, listed below by server. Call mcp_find to see a tool's parameters, then mcp_call \
to run it. These apps are part of the project record (messages, events, pages, files, work items, logs): early on, \
list or search the content of every app, then open and read each item that concerns the task (a list shows only \
titles). If a call fails for a missing argument, call mcp_find for that tool and call it again with the arguments.
{catalog}"""

SUMMARY_PROMPT = """The conversation is getting long, so the earlier turns will be removed. Write notes that let you \
continue without them: what the task requires, what you found in the files, every file you created or changed (with \
its path, state and, for scripts, what each part does so you can fix it with edit_file instead of rewriting it), the numbers and decisions so far, and what remains to do. Be specific."""


def tool(
    name: str, description: str, required: list[str], **properties: Any
) -> dict[str, Any]:
  """Builds an OpenAI function-tool definition dictionary."""
  return {
      "type": "function",
      "function": {
          "name": name,
          "description": description,
          "parameters": {
              "type": "object",
              "properties": properties,
              "required": required,
          },
      },
  }


TOOLS = [
    tool(
        "bash",
        "Run a bash command in the task container and return its exit code and"
        " output. Each call starts a new shell in the working directory: only"
        " files persist between calls.",
        ["command"],
        command={"type": "string"},
        timeout_sec={
            "type": "integer",
            "description": (
                "Stop the command after this many seconds (default 120)."
            ),
        },
    ),
    tool(
        "read_file",
        "Read a text file from the task container.",
        ["path"],
        path={"type": "string"},
    ),
    tool(
        "write_file",
        "Create or overwrite a file in the task container; parent directories"
        " are created.",
        ["path", "content"],
        path={"type": "string"},
        content={"type": "string"},
        append={
            "type": "boolean",
            "description": (
                "Add to the end of the file instead (write a large file in"
                " parts)."
            ),
        },
    ),
    tool(
        "edit_file",
        "Replace exact text in a file. old_text must occur exactly once unless"
        " replace_all is true.",
        ["path", "old_text", "new_text"],
        path={"type": "string"},
        old_text={"type": "string"},
        new_text={"type": "string"},
        replace_all={"type": "boolean"},
    ),
]
TOOLS.append(
    tool(
        "view_image",
        "Look at an image file (png, jpg, ...), one page of a PDF or a DXF"
        " drawing: drawing sheets, sketches, scanned pages with no text"
        " layer, charts. Use region to zoom into part of a sheet to read"
        " small text, symbols and dimensions.",
        ["path"],
        path={"type": "string"},
        page={"type": "integer", "description": "PDF page, from 1."},
        region={
            "type": "array",
            "items": {"type": "number"},
            "description": (
                "[x0, y0, x1, y1] as fractions 0-1 of the width and height"
                " (top-left origin) to zoom into; omit for the whole page."
            ),
        },
    )
)
# longer side of a rendered image, and how many images stay in the context
VIEW_MAX_PX = int(os.environ.get("VIEW_MAX_PX", "1600"))
IMAGES_KEPT = int(os.environ.get("IMAGES_KEPT", "2"))
# counted per image when estimating the prompt (base64 length is not tokens)
IMAGE_TOKENS = 1500
LISTING_META = re.compile(
    r"^(success|error|truncated|total\w*|count|\w*_count|\w*_path|page\w*|"
    r"limit|offset|earliest\w*|latest\w*)$"
)


def listing_empty(text: str) -> bool:
  """True for an app listing that holds no items ('No emails found', [])."""
  if re.match(r"\s*no \w+(?: \w+)? found", text, re.I):
    return True
  try:
    data = json.loads(text)
  except ValueError:
    return False

  def full(v: Any) -> bool:
    if isinstance(v, dict):
      return any(full(x) for k, x in v.items() if not LISTING_META.match(str(k)))
    if isinstance(v, list):
      return bool(v)
    return v not in (None, "", 0, False)

  return not full(data)


def has_images(m: dict[str, Any]) -> bool:
  """True for a message carrying image parts (content is a list)."""
  return isinstance(m.get("content"), list) and any(
      isinstance(p, dict) and p.get("type") == "image_url" for p in m["content"]
  )


def render_dxf(raw: bytes, box: list[float], maxpx: int) -> tuple[bytes, str]:
  """Plots a DXF's modelspace to PNG (ezdxf + matplotlib), cropped to `box`."""
  # pylint: disable=import-outside-toplevel
  import io
  import ezdxf
  from ezdxf import bbox
  from ezdxf.addons.drawing import Frontend, RenderContext
  from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
  import matplotlib
  matplotlib.use("Agg")
  import matplotlib.pyplot as plt

  doc = ezdxf.read(io.StringIO(raw.decode("utf-8", "replace")))
  msp = doc.modelspace()
  ext = bbox.extents(msp)
  if not ext.has_data:
    raise ValueError("the drawing has no entities in modelspace")
  (x0, y0), (x1, y1) = ext.extmin.vec2, ext.extmax.vec2
  w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
  cx0, cx1 = x0 + box[0] * w, x0 + box[2] * w
  cy0, cy1 = y1 - box[3] * h, y1 - box[1] * h
  aspect = (cx1 - cx0) / max(cy1 - cy0, 1e-9)
  dpi = 100
  fw = maxpx / dpi if aspect >= 1 else maxpx / dpi * aspect
  fh = maxpx / dpi / aspect if aspect >= 1 else maxpx / dpi
  fig = plt.figure(figsize=(max(fw, 1), max(fh, 1)), dpi=dpi)
  ax = fig.add_axes([0, 0, 1, 1])
  try:
    from ezdxf.addons.drawing import config as dconfig
    cfg = dconfig.Configuration(
        background_policy=dconfig.BackgroundPolicy.WHITE,
        color_policy=dconfig.ColorPolicy.BLACK,
    )
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=cfg).draw_layout(
        msp, finalize=True
    )
    ax.set_xlim(cx0, cx1)
    ax.set_ylim(cy0, cy1)
    ax.set_aspect("equal", adjustable="datalim")
    fig.set_size_inches(max(fw, 1), max(fh, 1))
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white")
  finally:
    plt.close(fig)
  return buf.getvalue(), (
      f"DXF plot x {cx0:.2f}..{cx1:.2f}, y {cy0:.2f}..{cy1:.2f} (drawing units)"
  )


def render_image(
    raw: bytes, name: str, page: int, box: list[float], maxpx: int
) -> tuple[bytes, str]:
  """Renders an image file or PDF page to PNG bytes in the harness process."""
  ext = posixpath.splitext(name)[1].lower().lstrip(".") or "png"
  if ext == "dxf":
    return render_dxf(raw, box, maxpx)
  import pymupdf  # pylint: disable=import-outside-toplevel
  with pymupdf.open(stream=raw, filetype=ext) as doc:
    if not 1 <= page <= doc.page_count:
      raise ValueError(f"page {page} is out of range 1-{doc.page_count}")
    pg = doc[page - 1]
    r = pg.rect
    clip = pymupdf.Rect(r.x0 + box[0] * r.width, r.y0 + box[1] * r.height,
                        r.x0 + box[2] * r.width, r.y0 + box[3] * r.height)
    zoom = min(maxpx / clip.width, maxpx / clip.height, 8.0)
    pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
    if pix.colorspace is None or pix.colorspace.n != 3:
      # Some model APIs reject grayscale or CMYK images; always send RGB.
      pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    return pix.tobytes("png"), f"{pix.width}x{pix.height} px of {doc.page_count} page(s)"
MCP_TOOLS = [
    tool(
        "mcp_find",
        "Show the description and parameters of the task's own tools that match"
        " a query.",
        ["query"],
        query={
            "type": "string",
            "description": "A tool name, or words describing what you need.",
        },
    ),
    tool(
        "mcp_call",
        "Run one of the task's own tools.",
        ["tool", "arguments"],
        tool={"type": "string", "description": "The tool's name as listed."},
        arguments={"type": "object"},
    ),
]


def clip(text: str, limit: int = TOOL_RESULT_CHARS) -> str:
  """Truncates `text` in the middle if it exceeds `limit` characters."""
  if len(text) <= limit:
    return text
  head = limit * 2 // 3
  return (
      f"{text[:head]}\n[... {len(text) - limit} characters cut"
      f" ...]\n{text[-(limit - head):]}"
  )


CLIP_TAIL = 400  # characters of a clipped result kept from its end (errors, totals)
ARG_KEEP = 300  # characters kept of a long argument of an old tool call


def trim_call_arguments(message: dict[str, Any]) -> bool:
  """Shortens long string arguments of the tool calls in an assistant message.

  The arguments stay valid JSON (providers parse them back into function-call
  arguments). Returns whether anything was shortened.
  """
  changed = False
  for call in message.get("tool_calls") or []:
    fn = call.get("function") or {}
    try:
      args = json.loads(fn.get("arguments") or "{}")
    except ValueError:
      continue
    if not isinstance(args, dict):
      continue
    hit = False
    for k, v in args.items():
      if isinstance(v, str) and len(v) > 2 * ARG_KEEP:
        args[k] = v[:ARG_KEEP] + " [... removed to save context ...]"
        hit = True
    if hit:
      fn["arguments"] = json.dumps(args)
      changed = True
  return changed


def clip_lines(text: str, limit: int, where: str = "") -> str:
  """Clips `text` to about `limit` chars at line boundaries, naming what is missing.

  Keeps the head and a short tail; the note says which lines (or characters, for
  text without line breaks) were left out and, when the full text was saved at
  `where`, the exact command that shows them.
  """
  if len(text) <= limit:
    return text
  tail_budget = min(CLIP_TAIL, limit // 4)
  head_budget = limit - tail_budget
  lines = text.split("\n")
  if len(lines) >= 3:
    head, size = [], 0
    for line in lines:
      if size + len(line) + 1 > head_budget and head:
        break
      head.append(line)
      size += len(line) + 1
    tail, size = [], 0
    for line in reversed(lines[len(head):]):
      if size + len(line) + 1 > tail_budget:
        break
      tail.insert(0, line)
      size += len(line) + 1
    first, last = len(head) + 1, len(lines) - len(tail)
    shown_head = "\n".join(head)
    # line mode only when whole lines fill at least half the head budget
    if first <= last and head_budget // 2 <= len(shown_head) <= head_budget:
      gap = sum(len(l) + 1 for l in lines[first - 1:last])
      how = (
          f" they are in {where}: sed -n '{first},{last}p' {where}" if where
          else " they were not saved"
      )
      return (
          f"{shown_head}\n[... lines {first}-{last} of {len(lines)} not shown"
          f" ({gap} chars);{how} ...]"
          + ("\n" + "\n".join(tail) if tail else "")
      )
  # few or very long lines: clip by characters
  start, end = head_budget, len(text) - tail_budget
  how = (
      f" they are in {where}: python3 -c \"print(open('{where}').read()"
      f"[{start}:{end}])\"" if where else " they were not saved"
  )
  return (
      f"{text[:start]}\n[... characters {start}-{end} of {len(text)} not shown;"
      f"{how} ...]\n{text[end:]}"
  )


def parse_arguments(call: dict[str, Any]) -> dict[str, Any] | str:
  """Parses a tool call's arguments into a dict or returns an error string."""

  def reject(constant):
    raise ValueError(f"{constant} is not valid JSON")

  try:
    args = json.loads(call["arguments"] or "{}", parse_constant=reject)
    if not isinstance(args, dict):
      raise ValueError("the arguments must be a JSON object")
    call["arguments"] = (
        json.dumps(args, ensure_ascii=False)
        .encode("utf-8", "replace")
        .decode("utf-8")
    )
    return args
  except ValueError as exc:
    call["arguments"] = "{}"
    return (
        f"error: the arguments are not a valid JSON object ({exc}); send the"
        " call again"
    )


def unique_name(name: str, taken: Any) -> str:
  """Truncates `name` to 64 chars and appends `_2`, `_3`, ... if in `taken`."""
  candidate, n = name[:64], 1
  while candidate in taken:
    n += 1
    candidate = f"{name[:63 - len(str(n))]}_{n}"
  return candidate


def visible(text: str) -> str:
  """Strips `<think>...</think>` reasoning blocks from `text`."""
  return re.sub(r"<think>.*?(</think>|$)", "", text or "", flags=re.S).strip()


def extra_fields(part: Any, known: set[str]) -> dict[str, Any]:
  """Extracts non-null extra fields from a streamed SDK object `part`."""
  fields = getattr(part, "model_extra", None) or {}
  return {k: v for k, v in fields.items() if k not in known and v is not None}


def merged(old: Any, new: Any, key: str = "") -> Any:
  """Merges a single delta's extra field value `new` into `old`."""
  if isinstance(old, dict) and isinstance(new, dict):
    return {**old, **{k: merged(old.get(k), v, k) for k, v in new.items()}}
  if isinstance(old, list) and isinstance(new, list):
    return old + new
  return new














class MCPServer(taskbridge.MCPClient):
  """Client wrapper for a single task MCP server and its discovered tools."""

  def __init__(self, session: taskbridge.Session, spec: dict[str, Any]):
    super().__init__(session, spec["url"], client="custom-harness")
    self.name = spec["name"]
    self.tools: list[dict[str, Any]] = []

  async def start(self) -> None:
    """Initializes the MCP session and fetches the server's tool list."""
    await self.initialize()
    self.tools = await self.list_tools()

  async def call(self, name: str, arguments: dict[str, Any]) -> str:
    """Calls tool `name` on the MCP server and formats the result as text."""
    result = await self.call_tool(name, arguments)
    parts = []
    content = (
        result.get("content") if isinstance(result.get("content"), list) else []
    )
    for item in content:
      kind = item.get("type") if isinstance(item, dict) else None
      if kind == "text":
        parts.append(str(item.get("text", "")))
      elif kind == "resource":
        parts.append(json.dumps(item.get("resource"))[:TOOL_RESULT_CHARS])
      elif kind == "resource_link":  # its uri, name and mimeType
        parts.append(json.dumps(item)[:TOOL_RESULT_CHARS])
      else:
        parts.append(f"[{kind or 'unknown'} content not shown]")
    if not parts and result.get("structuredContent") is not None:
      parts.append(json.dumps(result["structuredContent"]))
    text = "\n".join(parts) or "(no content)"
    return f"error: {text}" if result.get("isError") else text


class Reply:
  """Accumulates a streamed chat-completion response and its tool calls."""

  def __init__(self):
    self.text, self.reasoning, self.calls, self.usage, self.finish = (
        "",
        "",
        {},
        None,
        None,
    )
    self.extra = {}  # fields beyond DELTA_FIELDS, sent back with the message
    self._by_index, self._by_id, self._last = {}, {}, None

  def add_call(self, part: Any) -> None:
    """Adds one streamed tool-call delta to the accumulated calls."""
    index, call_id = (
        getattr(part, "index", None),
        getattr(part, "id", None) or "",
    )
    function = getattr(part, "function", None)
    name = (getattr(function, "name", None) or "") if function else ""
    key = self._by_index.get(index) if index is not None else None
    if (
        key is not None
        and call_id
        and self.calls[key]["id"] not in ("", call_id)
    ):
      key = None
    if (
        key is not None
        and not call_id
        and name
        and self._another_call(self.calls[key], name)
    ):
      key = None
    if key is None and call_id:
      key = self._by_id.get(call_id)
    if (
        key is None
        and index is None
        and not call_id
        and self._last is not None
        and not (name and self._another_call(self.calls[self._last], name))
    ):
      key = self._last
    if key is None:
      key = len(self.calls)
      self.calls[key] = {
          "id": "",
          "name": "",
          "arguments": "",
          "extra": {},
          "function_extra": {},
      }
    if index is not None:
      self._by_index[index] = key
    if call_id:
      self._by_id[call_id] = key
    call = self.calls[key]
    call["id"] = call["id"] or call_id
    call["name"] = call["name"] or name
    call["arguments"] += (
        (getattr(function, "arguments", None) or "") if function else ""
    )
    call["extra"] = merged(call["extra"], extra_fields(part, CALL_FIELDS))
    if function:
      call["function_extra"] = merged(
          call["function_extra"], extra_fields(function, FUNCTION_FIELDS)
      )
    self._last = key

  @staticmethod
  def _another_call(call: dict[str, Any], name: str) -> bool:
    """Checks whether a nameless-ID delta for `name` starts a new tool call."""
    if not call["name"]:
      return False
    if name != call["name"]:
      return True
    try:
      return isinstance(json.loads(call["arguments"]), dict)
    except ValueError:
      return False

  def message(self) -> dict[str, Any]:
    """Builds the assistant message dict for the conversation history."""
    message = {**self.extra, "role": "assistant", "content": self.text or None}
    if self.calls:
      message["tool_calls"] = [
          {
              **c["extra"],
              "id": c["id"],
              "type": "function",
              "function": {
                  **c["function_extra"],
                  "name": c["name"],
                  "arguments": c["arguments"],
              },
          }
          for c in self.calls.values()
      ]
    if self.reasoning:
      message["reasoning_content"] = self.reasoning
    return message


class OutOfTime(Exception):  # pylint: disable=g-bad-exception-name
  """Raised when retrying a failed model call would exceed the time budget."""


class CutOff(asyncio.TimeoutError):  # pylint: disable=g-bad-exception-name
  """Raised when a streamed reply is cut off by its per-call deadline."""


class StreamBadRequest(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream reports a non-retryable bad request error."""


# `type` or `code` values of an in-stream error that mark a bad request
BAD_REQUEST = frozenset({
    "invalid_request_error",
    "context_length_exceeded",
    "invalid_value",
    "invalid_prompt",
})


def stream_error(error: Any) -> openai.OpenAIError:
  """Classifies an in-stream error object as a bad request or a truncated
  stream.
  """
  def field(name: str) -> Any:
    if isinstance(error, dict):
      return error.get(name)
    return getattr(error, name, None)

  message = str(field("message") or "")
  named = {field("type"), field("code")} & BAD_REQUEST
  if named or CONTEXT_FULL.search(message):
    return StreamBadRequest(message)
  return StreamCut(f"the stream reported an error: {message}")


class StreamCut(openai.OpenAIError):  # pylint: disable=g-bad-exception-name
  """Raised when an SSE stream ends before reporting a finish reason."""


class Agent:
  """Manages the conversation, tool execution, and context compaction loop."""

  def __init__(self, session: taskbridge.Session):
    self.session = session
    self.tools = list(TOOLS)
    self.mcp: dict[str, tuple[MCPServer, dict[str, Any]]] = {}
    self.messages: list[dict[str, Any]] = []
    self.prompt_tokens = 0
    self.max_output = int(os.environ.get("MAX_OUTPUT_TOKENS", "32000"))
    self.effort = {} if EFFORT == "none" else {"reasoning_effort": EFFORT}
    self.finish_margin = FINISH_MARGIN_SEC
    # folder bash commands start in, when it differs from the evaluator's
    # workdir (see enter_task_dir)
    self.cd = ""
    self.part_no = 0  # temp file counter for reads in parts (read_bytes)

  async def enter_task_dir(self) -> None:
    """Makes the task folder named in the instruction the workdir."""
    text, base = self.session.instruction, self.session.workdir
    found = re.findall(r"working in `(/[^`\s]+)`", text) + re.findall(
        r"(?<![\w.-])(/[^\s`'\"()]+?)/outputs?/", text
    )
    for d in found:
      d = posixpath.normpath(d)
      if d == posixpath.normpath(base) or not d.startswith(
          base.rstrip("/") + "/"
      ):
        continue
      try:
        result = await self.session.exec(f"test -d {shlex.quote(d)}", 10)
      except (OSError, taskbridge.TaskError):
        return
      if result.get("exit_code") == 0:
        await self.session.log(f"harness: workdir {base} -> {d}")
        self.session.workdir = self.cd = d
        return

  async def run(self) -> str:
    """Runs the agent tool-calling loop until the task is complete."""
    mcp = await self.connect_mcp()
    await self.enter_task_dir()
    left = self.session.time_left()
    # time kept for the final summary: FINISH_MARGIN_SEC, or a quarter of a
    # short task's time
    self.finish_margin = (
        FINISH_MARGIN_SEC
        if left is None
        else min(FINISH_MARGIN_SEC, max(left, 0) / 4)
    )
    expected = int(BUDGET_USD / CALL_COST_EST) if BUDGET_USD > 0 else 0
    self.draft_by = (
        min(DRAFT_BY_CALL, max(8, int(expected * DRAFT_BY_SHARE)))
        if expected else DRAFT_BY_CALL
    )
    limits = (
        BUDGET_LIMITS.format(calls=expected) if expected
        else TIME_LIMITS.format(minutes=int(left / 60) if left else "unlimited")
    )
    self.messages = [
        {
            "role": "system",
            "content": SYSTEM.format(
                workdir=self.session.workdir,
                mcp=mcp,
                extract=EXTRACT_DIR,
                asks=ASKS,
                findings=FINDINGS,
                draft_by=self.draft_by,
                limits=limits,
            ),
        },
        {
            "role": "user",
            "content": (
                self.session.instruction
                + await self.preextract()
                + await self.preread_apps()
                + self.data_hint()
            ),
        },
    ]
    self.calls, self.total_time = 0, left
    self.mcp_calls, self.apps_nudged, self.named = 0, False, ""
    self.app_writes, self.app_checked = 0, False
    # review pass whose result must reach the deliverable (see
    # unchanged_since_review), and whether the findings table was asked for
    self.review_open = 0
    self.pending_images: list[tuple[str, bytes]] = []
    self.viewed: set[str] = set()
    self.drafted = False
    self.force_tool, self.draft_nudges = None, 0
    self.started = time.monotonic()
    try:
      result = await self.session.exec(
          f"mkdir -p {SCRATCH} && touch {START_MARK}", 20
      )
      self.start_marked = result.get("exit_code") == 0
    except (OSError, taskbridge.TaskError):
      self.start_marked = False
    self.resumes, self.checks = 0, 0
    self.spent, self.budget_warned = 0.0, False
    # head: the text of an answer cut off at the output limit
    nudges, head = 0, ""
    while True:
      left = self.session.time_left()
      if left is not None and left < self.finish_margin:
        return await self.finish("Time is almost up.")
      if BUDGET_USD > 0 and self.spent >= BUDGET_USD:
        await self.session.log(f"budget: ${self.spent:.2f} spent; finishing")
        return await self.finish("The cost budget for this task is spent.")
      if (
          BUDGET_USD > 0
          and not self.budget_warned
          and self.spent >= BUDGET_WARN * BUDGET_USD
      ):
        self.budget_warned = True
        await self.session.log(f"budget: ${self.spent:.2f} spent; warning")
        if not self.drafted and FORCE_TOOL_OK:  # no deliverable yet: write next
          self.force_tool = "write_file"
        self.messages.append({
            "role": "user",
            "content": (
                f"{BUDGET_WARN:.0%} of this task's cost budget is spent and"
                f" only about {self.calls_left()} tool calls are left. Stop"
                " reading. Now write or rebuild every final"
                " deliverable (and any submission archive the task asks for)"
                " from your best current results, replacing any placeholder"
                " content, then answer with your summary."
            ),
        })
      try:
        # a forced write_file turn (see draft_nudge) when drafts are overdue
        forced, self.force_tool = self.force_tool, None
        reply = await self.complete(
            head=head,
            tool_choice=(
                {"type": "function", "function": {"name": forced}}
                if forced else "auto"
            ),
        )
      except OutOfTime:
        return await self.finish(
            "Time is almost up, and the model is not answering."
        )
      # what it streamed is the answer if the summary call fails too
      except CutOff:
        return await self.finish("Time is almost up.")
      arguments = [parse_arguments(call) for call in reply.calls.values()]
      if reply.text or reply.calls:
        # A turn with neither (its output went to hidden reasoning, or a content
        # filter stopped it) is not sent back: endpoints refuse an assistant
        # message with null content and no tool calls.
        message = reply.message()
        message.pop("reasoning_content", None)
        self.messages.append(message)
      text = visible(head + reply.text)
      if text:
        self.session.final_message = text
      if not reply.calls:
        if visible(reply.text) and reply.finish == "length":
          # cut off at the output limit: ask for the rest, and reset the
          # empty-turn count
          nudges, head = 0, head + reply.text
          self.messages.append({
              "role": "user",
              "content": (
                  f"Your reply was cut off at the {self.max_output}-token"
                  " output limit. Continue where it stopped, and put long"
                  " content in files with write_file rather than in a reply."
              ),
          })
          continue
        if visible(reply.text) and await self.resume(text):
          continue
        left = self.session.time_left()
        limit = (
            MAX_EMPTY_TURNS_EARLY
            if left is None or left > EMPTY_TURNS_EARLY_SEC
            else MAX_EMPTY_TURNS
        )
        if visible(reply.text) or nudges >= limit:
          return text or self.session.final_message
        nudges += 1  # only consecutive empty turns end the run
        await self.session.log(
            f"empty turn {nudges}/{limit} (finish={reply.finish}); nudging"
        )
        self.messages.append({
            "role": "user",
            "content": (
                "Your last reply was empty. Keep your reasoning short and"
                " call a tool now: continue the task and write the"
                " deliverables with write_file. When everything is written,"
                " answer with your summary of the deliverables."
            ),
        })
        continue
      nudges, head = 0, ""
      for call, args in zip(reply.calls.values(), arguments):
        result = (
            await self.run_tool(call["name"], args)
            if isinstance(args, dict)
            else args
        )
        if reply.finish == "length" and isinstance(args, str):
          result += (
              f" Your reply hit the {self.max_output}-token output limit; write"
              " large files in parts."
          )
        self.messages.append(
            {"role": "tool", "tool_call_id": call["id"], "content": result}
        )
      self.calls += len(reply.calls)
      note = self.left_note(self.session.time_left())
      if note:
        self.messages[-1]["content"] += f"\n[{note}]"
      if self.pending_images:
        self.attach_images()
      nudge = self.apps_nudge()
      if forced:
        nudge = self.after_forced_write(reply, arguments) or nudge
      if not nudge:
        nudge = await self.draft_nudge(len(reply.calls))
      if nudge:
        await self.session.log(f"harness: nudge: {nudge[:60]}")
        # a user turn of its own: the model follows it more than a note in a
        # tool result, and appending keeps the prompt prefix (cache) intact
        self.messages.append({"role": "user", "content": f"[harness] {nudge}"})
      if self.prompt_tokens > COMPACT_AT_TOKENS:
        await self.compact()

  async def finish(self, why: str) -> str:
    """Prompts the model for a final summary without tools when time is up."""
    self.messages.append({
        "role": "user",
        "content": (
            f"{why} Stop working now and answer with your final "
            "summary: what you delivered, where, and the key results."
        ),
    })
    left = self.session.time_left()
    # the summary call gets taskbridge.time_share(left, 30) seconds, and at
    # least 5
    reserve = (
        0 if left is None else left - max(5, taskbridge.time_share(left, 30))
    )
    try:
      text = visible(
          (
              await self.complete(tool_choice="none", reserve=reserve, head="")
          ).text
      )
    except (CutOff, openai.OpenAIError, OutOfTime):
      text = ""
    return text or self.session.final_message


  async def connect_mcp(self) -> str:
    """Connects to the task's MCP servers and registers their tools."""
    for spec in self.session.mcp_servers:
      server = MCPServer(self.session, spec)
      try:
        await server.start()
      except (taskbridge.TaskError, RuntimeError, ValueError) as exc:
        await self.session.log(f"MCP server {server.name} unavailable: {exc}")
        continue
      for t in server.tools:
        name = re.sub(r"[^A-Za-z0-9_-]", "_", f"{server.name}__{t['name']}")
        self.mcp[unique_name(name, self.mcp)] = (server, t)
      await self.session.log(
          f"MCP server {server.name}: {len(server.tools)} tools"
      )
    if not self.mcp:
      return ""
    functions = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": (t.get("description") or t["name"])[:1024],
                "parameters": (
                    {
                        k: v
                        for k, v in (t.get("inputSchema") or {}).items()
                        if k != "$schema"
                    }
                    or {"type": "object", "properties": {}}
                ),
            },
        }
        for name, (_, t) in self.mcp.items()
    ]
    if (
        len(json.dumps(functions)) <= DIRECT_MCP_CHARS
        and len(self.tools) + len(functions) <= MAX_TOOLS
    ):
      self.tools += functions
      return MCP_DIRECT
    self.tools += MCP_TOOLS
    servers: dict[str, list[str]] = {}
    for name, (server, _) in self.mcp.items():
      servers.setdefault(server.name, []).append(name)
    return MCP_CATALOG.format(
        catalog="\n".join(
            f"{s}: {', '.join(names)}" for s, names in servers.items()
        )
    )

  def find_mcp(self, query: str) -> str:
    """Finds MCP tools matching `query` and formats their schemas."""
    words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

    def score(item):
      name, (_, t) = item
      text = f"{name} {t.get('description') or ''}".lower()
      return (
          (query == name) * 100
          + sum(w in name.lower() for w in words) * 3
          + sum(w in text for w in words)
      )

    best = [
        item
        for item in sorted(self.mcp.items(), key=score, reverse=True)[:8]
        if score(item) > 0
    ]
    if not best:
      return (
          f"no tool matches {query!r}; the names are listed in the system"
          " prompt"
      )
    found = [
        f"{name}: {(t.get('description') or '')[:400]}\nparameters:"
        f" {json.dumps(t.get('inputSchema') or {})}"
        for name, (_, t) in best
    ]
    while len(found) > 1 and len("\n\n".join(found)) > TOOL_RESULT_CHARS:
      found.pop()
    return "\n\n".join(found)

  async def complete(
      self,
      tool_choice: str = "auto",
      reserve: float | None = None,
      head: str | None = None,
  ) -> Reply:
    """Streams one model completion with retries and context-limit recovery."""
    reserve = self.finish_margin if reserve is None else reserve
    waits = iter(RETRY_WAITS)
    waited = 0
    while True:
      try:
        reply = await self.stream(self.messages, tool_choice, reserve, head)
        if reply.finish is None:
          raise StreamCut("the stream ended without a finish reason")
        await self.record(reply)
        return reply
      except openai.APIStatusError as exc:
        if exc.status_code == 400 and await self.remedy(str(exc)):
          continue
        if exc.status_code == 400 and isinstance(tool_choice, dict):
          # an endpoint that refuses a forced tool: ask again without it
          await self.session.log(f"forced tool refused: {str(exc)[:200]}")
          tool_choice = "auto"
          continue
        if not (exc.status_code in (408, 409, 429) or exc.status_code >= 500):
          raise
        failure = exc
      except StreamBadRequest as exc:
        if isinstance(tool_choice, dict):
          await self.session.log(f"forced tool refused: {str(exc)[:200]}")
          tool_choice = "auto"
          continue
        if await self.remedy(str(exc)):
          continue
        raise
      # a connection error, a timeout, or a stream that errored or ended early
      except (openai.APIError, StreamCut) as exc:
        failure = exc
      wait = next(waits, None)
      busy = getattr(failure, "status_code", None) in (429, 503)
      if wait is None and busy and waited < RETRY_PATIENCE:
        wait = RETRY_WAITS[-1]
      if wait is None:
        raise failure
      waited += wait
      left = self.session.time_left()
      if left is not None and left - wait < reserve:
        await self.session.log(
            f"model call failed ({str(failure)[:300]}); no time left to wait"
            f" {wait}s"
        )
        raise OutOfTime(str(failure)[:300]) from failure
      await self.session.log(
          f"model call failed ({str(failure)[:300]}); again in {wait}s"
      )
      await asyncio.sleep(wait)

  async def remedy(self, error: str) -> bool:
    """Adjusts request parameters for the next call after a bad request."""
    if CONTEXT_FULL.search(error):
      # the conversation does not fit: drop what was read, then shorten
      # what was not
      return bool(await self.compact(force=True) or self.cut_unread())
    return False









  def attach_images(self) -> None:
    """Sends the images view_image rendered as one user message."""
    parts: list[dict[str, Any]] = []
    for label, data in self.pending_images:
      parts.append({"type": "text", "text": f"[image: {label}]"})
      parts.append({
          "type": "image_url",
          "image_url": {
              "url": "data:image/png;base64,"
              + base64.b64encode(data).decode("ascii")
          },
      })
    self.pending_images = []
    self.messages.append({"role": "user", "content": parts})
    shown = [m for m in self.messages if has_images(m)]
    for m in shown[:-IMAGES_KEPT]:
      labels = [p["text"] for p in m["content"] if p.get("type") == "text"]
      m["content"] = (
          " ".join(labels) + " (picture removed to save context; view it"
          " again if needed)"
      )

  def estimate_prompt_tokens(self) -> int:
    """Estimates prompt token count at four JSON characters per token."""
    total = 0
    for m in self.messages:
      if has_images(m):
        total += IMAGE_TOKENS * sum(
            1 for p in m["content"] if p.get("type") == "image_url"
        ) * 4
        continue
      total += len(
          json.dumps(m)
      )
    return total // 4


  async def stream(
      self,
      messages: list[dict[str, Any]],
      tool_choice: str,
      reserve: float,
      head: str | None = None,
  ) -> Reply:
    """Streams a single chat completion call up to `reserve` seconds before
    end.
    """
    left = self.session.time_left()
    reply = Reply()

    async def read():
      stream = await client.chat.completions.create(
          model=MODEL,
          messages=messages,
          tools=self.tools,
          tool_choice=tool_choice,
          stream=True,
          stream_options={"include_usage": True},
          **self.effort,
          max_completion_tokens=self.max_output,
      )
      async for chunk in stream:
        reply.usage = chunk.usage or reply.usage
        if not chunk.choices:
          continue
        delta = chunk.choices[0].delta
        reply.finish = chunk.choices[0].finish_reason or reply.finish
        reply.text += delta.content or ""
        reply.reasoning += (
            getattr(delta, "reasoning_content", None)
            or getattr(delta, "reasoning", None)
            or ""
        )
        reply.extra = merged(reply.extra, extra_fields(delta, DELTA_FIELDS))
        for part in delta.tool_calls or []:
          reply.add_call(part)

    try:
      await asyncio.wait_for(read(), None if left is None else left - reserve)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
      if head is not None:
        self.session.final_message = (
            visible(head + reply.text) or self.session.final_message
        )
      if isinstance(exc, asyncio.CancelledError):
        raise
      raise CutOff() from None
    except openai.APIError as exc:
      # the SDK raises an error sent inside a chat stream as an APIError
      said = {
          "message": getattr(exc, "message", None) or str(exc),
          "type": getattr(exc, "type", None),
          "code": getattr(exc, "code", None),
      }
      if isinstance(exc, openai.APIStatusError) or isinstance(
          stream_error(said), StreamCut
      ):
        raise
      raise StreamBadRequest(said["message"]) from exc
    for n, call in reply.calls.items():
      call["id"] = call["id"] or f"call_{n}_{len(self.messages)}"
    return reply


  async def record(self, reply: Reply) -> None:
    """Updates `prompt_tokens` from `reply` and reports token usage."""
    if reply.usage is None:
      self.prompt_tokens = self.estimate_prompt_tokens()
      return
    self.prompt_tokens = reply.usage.prompt_tokens or 0
    await self.report(reply)

  def charge(self, usage: Any) -> None:
    """Adds the price of one call (main loop or compaction) to `spent`."""
    if BUDGET_USD <= 0 or usage is None:
      return
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    fresh = max(0, (usage.prompt_tokens or 0) - cached)
    self.spent = getattr(self, "spent", 0.0) + (
        fresh * PRICE_IN
        + cached * PRICE_CACHED
        + (usage.completion_tokens or 0) * PRICE_OUT
    ) / 1e6

  async def report(self, reply: Reply) -> None:
    """Reports token usage from `reply` to the evaluator session if present."""
    usage = reply.usage
    if usage is None:
      return
    self.charge(usage)
    cached = (
        getattr(
            getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0
        )
        or 0
    )
    await self.session.usage(
        MODEL, usage.prompt_tokens or 0, usage.completion_tokens or 0, cached
    )

  async def run_tool(self, name: str, args: dict[str, Any]) -> str:
    """Dispatches a tool call by `name` and returns its clipped text output."""
    await self.session.log(f"{name} {json.dumps(args)[:400]}")
    if name in ("bash", "read_file"):  # not text the model writes
      cmd = str(args.get("command") or args.get("path") or "")
      self.named += cmd.split("<<", 1)[0] + "\n"
    try:
      if name == "mcp_call":
        name, args = str(args.get("tool", "")), args.get("arguments") or {}
        args = json.loads(args) if isinstance(args, str) else args
        if name not in self.mcp:
          return f"error: no tool named {name!r}; use mcp_find"
      if name in self.mcp:
        self.mcp_calls += 1
        server, t = self.mcp[name]
        out = await server.call(t["name"], args)
        if writes(t["name"]) and not out.startswith("error"):
          self.app_writes += 1
        return await self.keep(out)
      if name == "mcp_find":
        return self.find_mcp(str(args.get("query", "")))
      if name == "view_image":
        self.named += str(args.get("path", "")) + "\n"
        self.viewed.add(posixpath.basename(str(args.get("path", ""))))
        return await self.view_image(**args)
      handler = {
          "bash": self.bash,
          "read_file": self.read_file,
          "write_file": self.write_file,
          "edit_file": self.edit_file,
      }.get(name)
      return (
          await self.keep(await handler(**args))
          if handler
          else f"error: there is no tool named {name}"
      )
    except taskbridge.TaskError as exc:
      return f"error: {exc}"
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
    ) as exc:
      return f"error: {type(exc).__name__}: {exc}"

  def apps_nudge(self) -> str:
    """Once, early: sends the model to the task's own apps if unused."""
    if (
        not self.mcp
        or not getattr(self, "apps_have_content", False)
        or self.mcp_calls
        or self.apps_nudged
        or self.calls < APPS_NUDGE_AT
    ):
      return ""
    self.apps_nudged = True
    return (
        "You have not opened any item in the task's own apps yet (the"
        f" listings in {APPS_DIR} hold titles only). They often hold records"
        " that are not in the files: messages, threads, events, pages,"
        " logs, instructions from the client and who sent what to whom."
        " Before you go on, list or search the content of every app"
        " (use mcp_find with words like list, search, messages, events,"
        " pages, files), read everything about this project, and use it as"
        " evidence alongside the files."
    )

  async def preread_apps(self) -> str:
    """Lists the content of the task's apps before the agent starts."""
    if not self.mcp:
      return ""
    rows, tried = [], 0
    until = time.monotonic() + 3 * PREREAD_SECONDS
    try:
      await self.session.exec(f"mkdir -p {APPS_DIR}", 20)
    except (OSError, taskbridge.TaskError):
      return ""
    for name, (server, t) in self.mcp.items():
      words = tool_words(t["name"])
      if (
          not words & READ_VERBS
          or words & WRITE_VERBS
          or (t.get("inputSchema") or {}).get("required")
      ):
        continue
      if tried >= PREREAD_MAX_TOOLS or time.monotonic() > until:
        break
      tried += 1
      try:
        out = await asyncio.wait_for(
            server.call(t["name"], {}), PREREAD_SECONDS
        )
      except (
          asyncio.TimeoutError, taskbridge.TaskError, OSError,
          RuntimeError, ValueError, KeyError, TypeError,
      ) as exc:
        await self.session.log(f"harness: preread {name} failed: {exc}")
        continue
      text = out.strip()
      if out.startswith("error") or len(text) < 3:
        continue
      try:
        await self.session.write_file(f"{APPS_DIR}/{name}.txt", out)
      except taskbridge.TaskError:
        continue
      if listing_empty(text):
        continue
      if "filesystem" not in name:  # the input files, listed again
        self.apps_have_content = True
      first = re.sub(r"\s+", " ", text[:120]).replace("|", "/")
      rows.append(f"| {name}.txt | {len(out)} | {first} |")
    await self.session.log(
        f"harness: preread {len(rows)} of {tried} app listings"
    )
    if not rows:
      return ""
    return (
        "\n\n---\n[harness] The task's apps were listed read-only before you"
        f" started (output in {APPS_DIR}/). These are only lists of titles"
        " and ids, not the records: the content of each page, case, work"
        " item, message or file is not here. Call the app's own get/read"
        " tool for every listed item that concerns this project and read it"
        " before you write.\n| file | chars | start |\n|---|---|---|\n"
        + "\n".join(rows)
    )

  def data_hint(self) -> str:
    """A note for tasks whose deliverables are data files, not documents."""
    named = sorted({
        m.lower()
        for m in re.findall(
            r"[\w./-]+(?:" + "|".join(re.escape(e) for e in DATA_OUTPUTS)
            + r")\b",
            self.session.instruction,
            re.I,
        )
    })
    if not named:
      return ""
    return (
        "\n\n---\n[harness] The task names data files ("
        + ", ".join(named[:6])
        + "). Build each with one python3 script from the input files: copy"
        " every id, code and mark exactly as the inputs write it, leave no"
        " TBD, blank or repeated filler values, then open the result and"
        " check it against every column, sheet and format rule the task"
        " gives."
    )

  async def pending_app_actions(self) -> str:
    """The APP: lines of the agent's demands list while no app change
    succeeded.
    """
    if (
        self.app_checked
        or self.app_writes
        or not any(writes(t["name"]) for _, t in self.mcp.values())
    ):
      return ""
    try:
      result = await self.session.exec(
          f"grep -nE '^[[:space:]]*[0-9]*[.)]?[[:space:]]*APP:' {ASKS} 2>/dev/null | head -12", 20
      )
    except (OSError, taskbridge.TaskError):
      return ""
    return (result.get("output") or "").strip()

  async def mark_review(self) -> None:
    """Notes the time a review pass was ordered (see unchanged_since_review)."""
    try:
      await self.session.exec(f"touch {SCRATCH}/review.mark", 20)
      self.review_open = self.resumes
    except (OSError, taskbridge.TaskError):
      self.review_open = 0

  async def unchanged_since_review(self) -> bool:
    """True, once per pass, if no deliverable changed since the last review."""
    if not self.review_open:
      return False
    self.review_open = 0
    _, dirs = self.output_dirs()
    try:
      found = await self.session.exec(
          f"find {' '.join(shlex.quote(d) for d in dirs)} -type f"
          f" ! -name .keep -newer {SCRATCH}/review.mark 2>/dev/null | head -3",
          30,
      )
    except (OSError, taskbridge.TaskError):
      return False
    return not (found.get("output") or "").strip()

  async def resume(self, text: str) -> bool:
    """Sends the model back to work when it answers early."""
    left = self.session.time_left()
    if left is None or not self.total_time:
      return False
    if (
        self.checks < MAX_CHECKS
        and left > self.finish_margin + CHECK_MIN_LEFT
    ):
      problems = await self.check_outputs()
      if problems:
        self.checks += 1
        await self.session.log(
            f"harness: check {self.checks}: {problems.count(chr(10)) + 1}"
            f" problem(s): {problems[:80]}"
        )
        self.messages.append({
            "role": "user",
            "content": (
                "[harness] Not done yet. A check of the deliverables found:\n"
                f"{problems}\n"
                f"You have {self.left_note(left)}. Fix each problem"
                " (fill empty sheets and files with values computed from the"
                " input files), rebuild the deliverable, open it again to"
                " confirm, then answer."
            ),
        })
        return True
    actions = await self.pending_app_actions()
    if actions and left > self.finish_margin + CHECK_MIN_LEFT:
      self.app_checked = True
      await self.session.log(f"harness: app actions not done: {actions[:80]}")
      self.messages.append({
          "role": "user",
          "content": (
              "[harness] Not done yet. Your list of demands has actions to"
              " take in the task's apps, but no call that changes an app has"
              f" succeeded:\n{actions}\nDo each of them now with the app's"
              " tools (call mcp_find for a tool's arguments when a call"
              " fails), then list or open the item again to confirm the"
              " change is there, and say in your answer what you changed."
              " If an action is not wanted after all, say why."
          ),
      })
      return True
    enough = left > self.finish_margin + CHECK_MIN_LEFT
    if (
        enough
        and not getattr(self, "review_pushed", False)
        and await self.unchanged_since_review()
    ):
      # once per run: a second push rarely changed the deliverable (8 Dec)
      self.review_pushed = True
      await self.session.log(f"harness: review {self.resumes} not applied")
      self.messages.append({
          "role": "user",
          "content": (
              f"[harness] The deliverable has not changed since review pass"
              f" {self.resumes}, so nothing that pass found is in it; only"
              " the file on disk is graded. Put each new finding into the"
              " deliverable now (with its values, documents and clauses, and"
              " the disposition and actions it changes), rebuild it, open it"
              " to confirm, then answer."
          ),
      })
      return True
    if (
        left < self.total_time * RESUME_IF_LEFT
        or self.resumes >= MAX_RESUMES
    ):
      return False
    low = text.lower()
    hits = [w for w in PLACEHOLDER_WORDS if w in low]
    # a review pass reads the inputs again: not with little budget left
    budget_low = (
        BUDGET_USD > 0 and self.budget_share() < REVIEW_MIN_BUDGET
    )
    if not hits and (self.resumes >= len(REVIEW_PASSES) or budget_low):
      return False
    self.resumes += 1
    if hits:
      order = (
          f"Your answer says the work is not final ({', '.join(hits[:3])})."
          f" You still have {self.left_note(left)}; do not stop now."
          " Replace every placeholder, assumed or dummy value in the"
          " deliverables with values computed from the input files, check"
          " each required field/sheet/column against the task text, rebuild"
          " the deliverable, and verify it opens. Answer with a summary only"
          " when nothing is left to improve."
      )
    else:
      cited = await self.crossref() if self.resumes == 1 else ""
      unopened = await self.unopened_inputs() if self.resumes == 1 else []
      unseen = await self.unseen_visuals() if self.resumes == 1 else []
      if unseen:
        cited = (
            "Drawings, scans and images you read as text but never looked at"
            " (their layout, tables, title and revision blocks and symbols"
            " are lost in the text; view each with view_image and zoom with"
            " region): " + "; ".join(unseen) + "\n" + cited
        )
      if cited:
        unread = (
            " First, the harness cross-referenced your task, notes and"
            " deliverable against the inputs: documents they name that you"
            " never opened, and other documents' lines (file, line number)"
            " citing the same ids:\n"
            f"{cited}\nRead every named document in full, open each of the"
            " other files around those lines and read"
            " the whole entry: each may limit, contradict or depend on what"
            " you wrote (the scope or source an item covers, a revision, a"
            " pending or conditional approval, another area's record of the"
            " same thing). Then:"
        )
      elif unopened:
        shown = ", ".join(unopened[:UNOPENED_SHOWN])
        more = len(unopened) - UNOPENED_SHOWN
        unread = (
            f" First, these {len(unopened)} input files were never opened:"
            f" {shown}{f' and {more} more' if more > 0 else ''}"
            f" (text in {EXTRACT_DIR}). Read in full each one that the task,"
            " a register or a cited document refers to, or that may bear on"
            " the work. Then:"
        )
      else:
        unread = ""
      order = (
          f"Before you finish ({self.left_note(left)}), do review"
          f" pass {self.resumes} of {len(REVIEW_PASSES)}.{unread} "
          + REVIEW_PASSES[self.resumes - 1].format(asks=ASKS)
          + " Work from the input files with tools (search and read them"
          " again; do not rely on memory). Add every new finding to the"
          " deliverable with its numbers, documents and clauses, rebuild it,"
          " open it to confirm, then answer."
      )
    why = "placeholder" if hits else f"review pass {self.resumes}"
    if not hits:
      await self.mark_review()
    await self.session.log(f"harness: resume {self.resumes}: {why[:60]}")
    self.messages.append({"role": "user", "content": f"[harness] {order}"})
    return True

  def output_dirs(self) -> tuple[list[str], list[str]]:
    """Returns the output paths the task names and the folders to search."""
    # absolute (/.../output/x) or workdir-relative (output/x) paths
    paths = re.findall(
        r"(?<![\w.-])((?:/[^\s`'\"()]*/)?outputs?/[^\s`'\"()]+)",
        self.session.instruction,
    )
    paths = sorted({self.path(p.rstrip(".,;:")) for p in paths})[:5]
    # search the output folder itself (its subfolders may not exist yet);
    # with no output path in the task, any new file under the workdir counts
    dirs = sorted({re.sub(r"(/outputs?)/.*", r"\1", p) for p in paths}) or [
        self.session.workdir
    ]
    return paths, dirs

  def budget_share(self) -> float:
    """Share of the cost budget not spent yet (1.0 without a budget)."""
    if BUDGET_USD <= 0:
      return 1.0
    return max(0.0, 1 - getattr(self, "spent", 0.0) / BUDGET_USD)

  def calls_left(self) -> int:
    """Tool calls the rest of the budget pays for at the run's cost per call."""
    spent, calls = getattr(self, "spent", 0.0), getattr(self, "calls", 0)
    per = spent / calls if calls >= 5 and spent > 0 else CALL_COST_EST
    return max(0, int((BUDGET_USD - spent) / per))

  def left_note(self, left: float | None) -> str:
    """What is left: the budget (when capped) and the time, for the model."""
    parts = []
    if BUDGET_USD > 0:
      parts.append(
          f"{self.budget_share():.0%} of the cost budget left, about"
          f" {self.calls_left()} tool calls"
      )
    if left is not None:
      parts.append(f"{int(left // 60)} minutes")
    return " and ".join(parts) + " left" if parts else ""

  def since(self) -> str:
    """The reference for 'changed by the agent': the start marker, or minutes."""
    if getattr(self, "start_marked", False):
      return START_MARK
    return str(int((time.monotonic() - self.started) // 60) + 1)

  async def check_outputs(self) -> str:
    """Runs outcheck.py on the deliverables changed since the start."""
    _, dirs = self.output_dirs()
    minutes = self.since()
    try:
      if not getattr(self, "check_ready", False):
        code = Path(__file__).with_name("outcheck.py").read_text()
        await self.session.write_file(f"{SCRATCH}/outcheck.py", code)
        self.check_ready = True
      result = await self.session.exec(
          f"python3 {SCRATCH}/outcheck.py {minutes} "
          + " ".join(shlex.quote(d) for d in dirs),
          60,
      )
    except (OSError, taskbridge.TaskError) as exc:
      await self.session.log(f"harness: check failed: {exc}")
      return ""
    if result.get("exit_code"):
      await self.session.log(
          f"harness: check failed: {(result.get('output') or '')[:200]}"
      )
      return ""
    return (result.get("output") or "").strip()

  async def crossref(self) -> str:
    """Runs crossref.py: other input lines that cite the ids of the work."""
    _, dirs = self.output_dirs()
    minutes = self.since()
    try:
      code = Path(__file__).with_name("crossref.py").read_text()
      await self.session.write_file(f"{SCRATCH}/crossref.py", code)
      await self.session.write_file(
          f"{SCRATCH}/task.md", self.session.instruction
      )
      await self.session.write_file(f"{SCRATCH}/opened.txt", self.named)
      result = await self.session.exec(
          f"python3 {SCRATCH}/crossref.py {minutes} {EXTRACT_DIR} {SCRATCH} "
          + " ".join(shlex.quote(d) for d in dirs),
          60,
      )
    except (OSError, taskbridge.TaskError) as exc:
      await self.session.log(f"harness: crossref failed: {exc}")
      return ""
    out = (result.get("output") or "").strip()
    if result.get("exit_code"):
      await self.session.log(f"harness: crossref failed: {out[:200]}")
      return ""
    await self.session.log(f"harness: crossref {out.count(chr(10)) + 1} lines")
    return out

  async def unseen_visuals(self) -> list[str]:
    """Visual inputs (INDEX: DRAWING/SCANNED pages, images, DXF) the agent read
    as text or named, but never opened with view_image.
    """
    try:
      result = await self.session.exec(
          f"grep -E 'DRAWING pages|SCANNED pages|^[^|]*\\.dxf\\||image: look'"
          f" {EXTRACT_DIR}/INDEX.md | head -60",
          30,
      )
    except (OSError, taskbridge.TaskError):
      return []
    out = []
    for line in (result.get("output") or "").splitlines():
      cols = line.split("|")
      if len(cols) < 4:
        continue
      rel, note = cols[0], cols[3]
      base = posixpath.basename(rel)
      stem = base.rsplit(".", 1)[0]
      if base in self.viewed or stem not in self.named:
        continue
      pages = re.search(r"(?:DRAWING|SCANNED) pages ([\d,.]+)", note)
      out.append(f"{rel}" + (f" (pages {pages.group(1)})" if pages else ""))
    return out[:UNSEEN_SHOWN]

  async def unopened_inputs(self) -> list[str]:
    """Returns input files (by extracted-text name) no tool call named yet."""
    try:
      result = await self.session.exec(f"ls {EXTRACT_DIR}", 30)
    except (OSError, taskbridge.TaskError):
      return []
    names = [
        n.removesuffix(".txt")
        for n in (result.get("output") or "").split()
        if n.endswith(".txt") and n != "INDEX.md"
    ]
    return [
        n for n in names
        if n.rsplit(".", 1)[0] not in self.named
    ]

  async def draft_nudge(self, made: int) -> str:
    """Returns an order to write the deliverables while none exists yet."""
    by = getattr(self, "draft_by", DRAFT_BY_CALL)
    if self.drafted or self.calls < by:
      return ""
    before = self.calls - made
    due = before < by or (
        (self.calls - by) // DRAFT_EVERY > (before - by) // DRAFT_EVERY
    )
    if not due:
      return ""
    paths, dirs = self.output_dirs()
    # files changed since the agent started; the task's own input files are
    # younger than any minute count when the container was just created, so
    # the start marker is the reference when it exists
    since = self.since()
    newer = (
        f"-newer {since}" if since.startswith("/")
        else f"-mmin -{since}"
    )
    try:
      found = await self.session.exec(
          f"find {' '.join(shlex.quote(d) for d in dirs)} -type f"
          f" ! -name .keep {newer} 2>/dev/null | head -5",
          30,
      )
    except taskbridge.TaskError:
      found = {}
    if (found.get("output") or "").strip():
      self.drafted = True
      await self.session.log(f"harness: draft exists after {self.calls} calls")
      return ""
    where = ", ".join(paths) if paths else "the paths the task names"
    self.draft_nudges += 1
    force = ""
    if FORCE_TOOL_OK and (self.draft_nudges >= 2 or (
        BUDGET_USD > 0 and self.budget_share() < FORCE_DRAFT_BELOW
    )):
      # asked before and ignored, or half the budget gone: the next call is
      # a write_file, and the one after it runs what was written
      self.force_tool = "write_file"
      force = (
          " Your next call is write_file: write the complete python3 script"
          f" (under {SCRATCH}/) that builds every deliverable at its path with"
          " your current findings; the call after it must run that script."
      )
    return (
        f"After {self.calls} tool calls no deliverable exists yet at {where}."
        + force +
        " Your next tool calls must create a first draft: write a python3"
        " script that builds every required file from what you already know"
        " (copy ids, marks and catalogue codes exactly as the input files"
        " write them; where a number is not computed yet use your best"
        " estimate from the documents and never invent codes or ids). Write"
        " each answer and conclusion as final, from what you know now, with"
        " no draft, placeholder or 'pending' wording: this file may be the"
        " one that is graded. Then keep reading: check each value in the"
        " draft against every other"
        " document that states it (dates and revisions, test data vs the text"
        " that summarizes it, recipients) and rebuild the draft with what"
        " differs."
    )

  def after_forced_write(self, reply: Reply, arguments: list[Any]) -> str:
    """After a forced write_file turn: the order to run what was written."""
    scripts = [
        str(a.get("path", "")) for c, a in zip(reply.calls.values(), arguments)
        if c.get("name") == "write_file" and isinstance(a, dict)
        and str(a.get("path", "")).endswith(".py")
    ]
    if not scripts:
      return ""
    return (
        f"Run it now: python3 {scripts[-1]}, then list the deliverable paths"
        " to confirm each file exists; fix and rerun the script if it fails."
    )



  async def keep(self, text: str) -> str:
    """Clips a long tool result and saves the full text in the container."""
    if len(text) <= TOOL_RESULT_CHARS:
      return text
    self.saved = getattr(self, "saved", 0) + 1
    where = f"{SCRATCH}/out/{self.saved}.txt"
    try:
      await self.session.write_file(where, text)
      saved = True
    except taskbridge.TaskError:
      saved = False
    return clip_lines(text, TOOL_RESULT_CHARS, where if saved else "")

  async def preextract(self) -> str:
    """Converts the task's input files to text before the agent starts."""
    try:
      code = Path(__file__).with_name("preextract.py").read_text()
      await self.session.write_file(f"{SCRATCH}/preextract.py", code)
      left = self.session.time_left()
      budget = PREEXTRACT_SECONDS
      if left is not None:
        budget = max(30, min(budget, int(left * 0.05)))
      result = await self.session.exec(
          f"PREEXTRACT_SECONDS={budget} python3 {SCRATCH}/preextract.py"
          f" {shlex.quote(self.session.workdir)} {EXTRACT_DIR} >/dev/null"
          f" && cat {EXTRACT_DIR}/INDEX.md",
          budget + 60,
      )
    except (OSError, taskbridge.TaskError) as exc:
      await self.session.log(f"harness: preextract failed: {exc}")
      return ""
    index = result.get("output") or ""
    if result.get("exit_code") != 0 or "|" not in index:
      await self.session.log(f"harness: preextract failed: {index[:300]}")
      index = await self.list_inputs()
      if not index:
        return ""
    try:
      index = await self.rescue_extract(index)
    except (OSError, taskbridge.TaskError) as exc:
      await self.session.log(f"harness: rescue failed: {exc}")
    await self.session.log(f"harness: preextract ok, index {len(index)} chars")
    if len(index) > INDEX_CHARS:
      index = (
          index[:INDEX_CHARS]
          + f"\n[... index cut; full index: {EXTRACT_DIR}/INDEX.md]"
      )
    return "\n\n---\n[harness] Input files, already converted to text:\n" + index

  async def list_inputs(self) -> str:
    """An INDEX.md of the input files when preextract.py could not run."""
    wd = shlex.quote(self.session.workdir)
    res = await self.session.exec(
        f"cd {wd} && find . -type f -not -path '*/.*' -not -path './output*'"
        " -printf '%P\\t%s\\n' | head -3000", 120
    )
    rows = [l.split("\t") for l in (res.get("output") or "").splitlines()]
    rows = [r for r in rows if len(r) == 2 and r[1].isdigit()]
    if not rows:
      return ""
    buf = io.StringIO()
    buf.write(f"# Input files under {self.session.workdir}/\n\n")
    buf.write(f"Extracted text is in {EXTRACT_DIR}/<name>.txt.\n\n")
    w = csv.writer(buf, delimiter="|", lineterminator="\n")
    w.writerow(["file", "bytes", "extracted", "notes"])
    for rel, size in rows:
      w.writerow([rel, size, "-", "not converted in the container"])
    return buf.getvalue()

  async def read_bytes(self, path: str, limit: int = RESCUE_BYTES) -> bytes:
    """Reads a container file, in parts when it is over the bridge's read limit."""
    try:
      return await self.session.read_file(path)
    except taskbridge.TaskError as exc:
      if "over the 10 MB" not in str(exc):
        raise
    q = shlex.quote(path)
    res = await self.session.exec(f"stat -c %s {q}", 30)
    size = int(((res.get("output") or "0").split() or ["0"])[0])
    if size > limit:
      raise taskbridge.TaskError(
          f"{path} is {size} bytes, over the {limit >> 20} MB read limit")
    self.part_no += 1
    tmp = f"{SCRATCH}/.part{self.part_no}"
    out = bytearray()
    step = READ_PART >> 20
    for k in range((size + READ_PART - 1) // READ_PART):
      await self.session.exec(
          f"mkdir -p {SCRATCH} && dd if={q} of={tmp} bs=1M skip={k * step}"
          f" count={step} status=none", 120)
      out += await self.session.read_file(tmp)
    await self.session.exec(f"rm -f {tmp}", 30)
    return bytes(out)

  async def rescue_extract(self, index: str) -> str:
    """Converts in the harness the files the container had no parser for."""
    m = re.search(r"^# Input files under (.*?)/?\s*$", index, re.M)
    base = m.group(1) if m else self.session.workdir
    lines = index.split("\n")
    rows = {}
    for i, line in enumerate(lines):
      r = next(csv.reader([line], delimiter="|"), [])
      if len(r) >= 4 and r[1].isdigit() and r[2] == "-" and RESCUE_NOTE.search(r[3]):
        rows[i] = r
    if not rows:
      return index
    used = {next(csv.reader([l], delimiter="|"), ["", "", ""])[2:3][0]
            for l in lines if l.count("|") >= 3}
    start, total, done = time.time(), 0, 0
    with tempfile.TemporaryDirectory() as tmp:
      for i, r in rows.items():
        rel, size = r[0], int(r[1])
        if time.time() - start > RESCUE_SECONDS or total + size > RESCUE_BYTES:
          break
        name = posixpath.basename(rel)
        ext = posixpath.splitext(name)[1].lower()
        try:
          raw = await self.read_bytes(posixpath.join(base, rel))
        except (OSError, taskbridge.TaskError) as exc:
          await self.session.log(f"harness: rescue read {rel}: {exc}")
          continue
        total += len(raw)
        local = os.path.join(tmp, f"{done}{ext}")
        with open(local, "wb") as fh:
          fh.write(raw)
        text, note = await asyncio.to_thread(preextract.extract_one, local, ext, len(raw))
        os.remove(local)
        done += 1
        if text is None:
          r[3] = f"{r[3]}; harness: {note}"
        else:
          short, k = name + ".txt", 2
          while short in used:
            short, k = f"{posixpath.splitext(name)[0]}_{k}{ext}.txt", k + 1
          used.add(short)
          await self.session.write_file(f"{EXTRACT_DIR}/{short}", text)
          r[2], r[3] = short, f"{note} (converted by the harness)"
        buf = io.StringIO()
        csv.writer(buf, delimiter="|", lineterminator="").writerow(r)
        lines[i] = buf.getvalue()
    index = "\n".join(lines)
    if done < len(rows):
      index += f"\n{len(rows) - done} file(s) not converted (time or size limit).\n"
    await self.session.exec(f"mkdir -p {EXTRACT_DIR}", 30)
    await self.session.write_file(f"{EXTRACT_DIR}/INDEX.md", index)
    await self.session.log(f"harness: rescue converted {done}/{len(rows)} file(s)")
    return index

  def path(self, path: str) -> str:
    """Resolves `path` relative to `self.session.workdir` if not absolute."""
    return (
        path
        if path.startswith("/")
        else posixpath.join(self.session.workdir, path)
    )


  async def bash(self, command: str, timeout_sec: int = 120) -> str:
    """Executes `command` with bash in the task container."""
    cap = int(self.session.limits.get("exec_timeout_sec") or 600)
    left = self.session.time_left()
    if left is not None:
      cap = min(cap, max(1, int(left - self.finish_margin)))
    if self.cd:
      command = f"cd {shlex.quote(self.cd)} && {command}"
    result = await self.session.exec(
        command, taskbridge.positive_int(timeout_sec, 120, cap)
    )
    note = " (timed out)" if result.get("timed_out") else ""
    return (
        f"exit code {result['exit_code']}{note}" + chr(10)
        + (result['output'] or '(no output)')
    )

  async def view_image(
      self, path: str, page: int = 1, region: Any = None
  ) -> str:
    """Renders an image file or a PDF page and queues it for the model."""
    box = [0.0, 0.0, 1.0, 1.0]
    if region:
      if isinstance(region, str):
        region = re.findall(r"[\d.]+", region)
      box = [min(1.0, max(0.0, float(v))) for v in list(region)[:4]]
      if len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
        return "error: region must be [x0, y0, x1, y1] fractions with x0<x1, y0<y1"
    try:
      raw = await self.read_bytes(self.path(path))
    except taskbridge.TaskError as exc:
      return f"error: could not read {path}: {exc}"
    try:
      data, text = await asyncio.to_thread(
          render_image, raw, path, int(page), box, VIEW_MAX_PX
      )
    except Exception as exc:  # pylint: disable=broad-except
      return f"error: could not render {path}: {type(exc).__name__}: {exc}"
    self.pending_images.append((f"{path} p{page} {text}", data))
    return f"{path} page {page} ({text}): the image follows."

  async def read_file(self, path: str) -> str:
    """Reads a UTF-8 text file from `path` in the task container."""
    data = await self.session.read_file(self.path(path))
    if b"\0" in data[:8192]:
      return (
          f"{path} is a binary file ({len(data)} bytes); inspect it with bash"
          " (python3, unzip -l, ...)"
      )
    return data.decode("utf-8", "replace") or "(empty file)"

  async def write_file(
      self, path: str, content: str, append: bool = False
  ) -> str:
    """Writes or appends `content` to `path` in the task container."""
    size = await self.session.write_file(
        self.path(path), content, append=bool(append)
    )
    return f"{path} now holds {size} bytes"

  async def edit_file(
      self, path: str, old_text: str, new_text: str, replace_all: bool = False
  ) -> str:
    """Replaces `old_text` with `new_text` in `path` inside the task container."""
    text = (await self.session.read_file(self.path(path))).decode("utf-8")
    count = text.count(old_text) if old_text else 0
    if count == 0:
      return (
          f"error: old_text was not found in {path}. Print the current lines"
          " with `grep -n` or `sed -n` and copy them exactly (indentation"
          " included)."
      )
    if count > 1 and not replace_all:
      return (
          f"error: old_text occurs {count} times in {path}; add context to make"
          " it unique, or set replace_all"
      )
    await self.session.write_file(
        self.path(path),
        text.replace(old_text, new_text, -1 if replace_all else 1),
    )
    return f"replaced {count if replace_all else 1} occurrence(s) in {path}"

  def unread(self) -> list[dict[str, Any]]:
    """Returns tool result messages appended after the last assistant turn."""
    last = max(
        (n for n, m in enumerate(self.messages) if m["role"] == "assistant"),
        default=0,
    )
    return [m for m in self.messages[last:] if m["role"] == "tool"]

  async def compact(self, force: bool = False) -> bool:
    """Compacts conversation history without modifying unread tool results."""
    unread = {id(m) for m in self.unread()}
    results = [
        (n, m) for n, m in enumerate(self.messages) if m["role"] == "tool"
    ]
    cuts = []
    for n, m in results if force else results[:-KEEP_RECENT_RESULTS]:
      if len(m["content"]) > 600 and id(m) not in unread:
        m["content"] = (
            m["content"][:400]
            + "\n[... removed to save context; run the tool again if needed"
            " ...]"
        )
        cuts.append(n)
    # the long arguments of old tool calls too (file contents, scripts): the
    # files are on disk, the model reads them again if it needs them
    keep_from = (
        len(self.messages) if force
        else results[-KEEP_RECENT_RESULTS][0]
        if len(results) > KEEP_RECENT_RESULTS else 0
    )
    # the assistant turn that made the first kept result stays whole too
    while keep_from > 0 and self.messages[keep_from - 1]["role"] == "tool":
      keep_from -= 1
    if keep_from > 0 and self.messages[keep_from - 1]["role"] == "assistant":
      keep_from -= 1
    for n, m in enumerate(self.messages[:keep_from]):
      if m["role"] == "assistant" and trim_call_arguments(m):
        cuts.append(n)
    if cuts:
      await self.session.log(f"context: cut {len(cuts)} old tool results")
      self.prompt_tokens = self.estimate_prompt_tokens()
      return True
    cut = len(self.messages) - 6
    # the kept turns must not start with tool results whose call was replaced by
    # the notes
    while cut > 3 and self.messages[cut]["role"] == "tool":
      cut -= 1
    if cut < 10:  # too few turns to be worth a notes call
      return bool(cuts)
    try:
      notes = await self.stream(
          self.slim(self.messages[:cut])
          + [{"role": "user", "content": SUMMARY_PROMPT}],
          "none",
          self.finish_margin,
      )
    except (openai.APIError, StreamCut, asyncio.TimeoutError) as exc:
      await self.session.log(
          f"context: notes failed ({str(exc)[:200] or 'out of time'})"
      )
      return bool(cuts)
    await self.report(notes)
    if notes.finish is None:
      await self.session.log(
          "context: the notes were cut short, so the turns are kept"
      )
      return bool(cuts)
    text = visible(notes.text)
    if not text:
      await self.session.log(
          "context: the notes came back empty, so the turns are kept"
      )
      return bool(cuts)
    if notes.finish == "length":
      text += "\n[the notes were cut off at the output limit]"
    self.messages = (
        self.messages[:2]
        + [{
            "role": "user",
            "content": (
                "Your notes on the work so far (earlier "
                "turns were removed to save context):\n"
                + text
            ),
        }]
        + self.messages[cut:]
    )
    await self.session.log(f"context: replaced {cut - 2} messages with notes")
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True

  def slim(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Returns a copy of `messages` small enough for the notes call."""
    out = []
    for m in messages:
      m = {k: v for k, v in m.items() if k != "reasoning_content"}
      if m["role"] == "tool" and len(m.get("content") or "") > 300:
        m["content"] = m["content"][:300] + " [...]"
      if has_images(m):
        m["content"] = " ".join(
            p["text"] for p in m["content"] if p.get("type") == "text"
        )
      out.append(m)
    return out

  def cut_unread(self) -> bool:
    """Truncates unread tool results as a last resort when context is full."""
    unread = [m for m in self.unread() if len(m["content"]) > 2 * UNREAD_KEEP]
    if not unread:
      return False
    for m in unread:
      size = len(m["content"])
      # a share within 100 characters of the size would barely shrink it
      keep = size // 2
      m["content"] = clip(m["content"], max(UNREAD_KEEP, keep))
    self.prompt_tokens = self.estimate_prompt_tokens()
    return True


async def solve(session: taskbridge.Session) -> str:
  """Runs `Agent` on `session` and returns the final answer."""
  print(
      f"task: workdir {session.workdir}, model {MODEL},"
      f" {len(session.mcp_servers)} MCP server(s)",
      file=sys.stderr,
  )
  return await Agent(session).run()


if __name__ == "__main__":
  taskbridge.run(solve)
