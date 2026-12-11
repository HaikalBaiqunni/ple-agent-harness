# ple-harness

Our entry for the Kaggle hackathon **Google - Agent Harness on Physical-Engineering's Last Exam (PLE)**.
It is a single-loop agent harness for `google-cloud/gemini-4-hydrogen`, built on the
reference harness from [google-research/ple](https://github.com/google-research/ple) (Apache-2.0).

- Dev set (29 tasks): mean score **[FINAL]**, about **[FINAL] USD per task** at Pareto prices.
- Writeup: [FINAL link to the Kaggle Writeup]

## How it works

`serve.py` runs one loop: the model gets the task and five tools (`bash`, `read_file`,
`write_file`, `edit_file`, `view_image`, plus the task's own apps over MCP when it has them),
and the harness runs each tool call in the task container through `taskbridge.py`.
Around that loop the harness does a few things the model cannot do for itself:

- **Converts every input file to text before the first model call** (`preextract.py`:
  PDF, DOCX, XLSX, DXF, images), and gives the model an index of what was converted.
- **States the budget in tool calls.** The real limit is the per-task spend cap
  (`BUDGET_USD`), so the prompt says how many tool calls that buys, and every tool result
  ends with the share of budget left. The first draft of the deliverable is due at 30% of
  the expected calls.
- **Checks the output folder** and asks for a draft when none exists. On models that accept
  a named `tool_choice` (not Claude), an overdue draft is a forced `write_file` call.
- **Keeps two notes files** in the container: what the task asks for, and findings with
  their source.
- **Clips long tool output** at 6,000 characters, line-aware, saves the full text, and says
  which lines were cut and the `sed -n` command that shows them.
- **Compacts the prompt** past 30K tokens: old tool results are dropped (the last 6 stay
  whole) and old tool-call arguments are shortened.
- **Checks the deliverables before accepting a final answer** (`outcheck.py`, `crossref.py`):
  empty or unreadable files and missing template parts, and the ids they cite are
  cross-checked against the inputs.
- **Tracks spend** from the token counts the gateway returns and stops at the budget.

## Configuration (`submission.yaml`)

| Setting | Value | Why |
|---|---|---|
| `REASONING_EFFORT` | medium | high cost more and scored the same on 6 tasks |
| `MAX_OUTPUT_TOKENS` | 16000 | room for long deliverable scripts |
| `BUDGET_USD` | 0.5 | about 55 tool calls with Hydrogen |
| `TOOL_RESULT_CHARS` | 6000 | the model saw ~96% of opened files in replays, vs ~89% at 3000 |
| `COMPACT_AT_TOKENS` / `KEEP_RECENT_RESULTS` | 30000 / 6 | same replayed cost as the old 3000-char clip |
| `PRICE_IN` / `PRICE_CACHED` / `PRICE_OUT` | 1.5 / 0.075 / 7.5 | Pareto prices, USD per 1M tokens |

## Reproducing

From a clone of [google-research/ple](https://github.com/google-research/ple), with this
repository checked out next to it as `../ple-harness`:

```bash
uv run python -m kit check ../ple-harness                       # build, smoke test, artifact review
uv run python eval/run.py ../ple-harness --env-file local.env   # the 29 dev tasks
```

`local.env.example` shows the variables `--env-file` needs (model proxy URL and key).
`artifacts/` holds what this harness produced on the dev set, as exported by `eval/run.py`.

## Files

| Path | Purpose |
|---|---|
| `submission.yaml` | Entry config (model, limits, budget) |
| `serve.py` | The harness loop |
| `taskbridge.py` | Tool calls into the task container |
| `preextract.py` | Input files to text, before the first model call |
| `outcheck.py` | Checks the deliverables before a final answer is accepted (empty files, sheets without rows, files that do not open, template differences) |
| `crossref.py` | Cross-checks the ids the deliverables cite (document, item, equipment numbers) against the inputs |
| `artifacts/` | Dev-set outputs of the final run |
| `docs/SETUP.md` | Windows 11 + WSL2 setup we used, including a Harbor sidecar fix |
| `scripts/patch_harbor_sidecar.sh` | That fix |

## License

Apache-2.0, as the reference harness it started from.
