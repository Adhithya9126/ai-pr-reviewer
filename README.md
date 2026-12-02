# AI-Powered PR Code Review & Test Assistant

A diff-scoped Pull Request review engine built with **Python 3.11**, **FastAPI**, **AST static analysis**, **GitHub REST API**, and **optional local/cloud LLM semantic review** (Ollama `llama3.2:1b` or OpenAI-compatible endpoints).

Instead of dumping entire repositories into an LLM prompt, the service parses unified Git diffs, runs deterministic high-precision AST rules on changed lines first, optionally invokes an LLM for semantic edge cases with line-number hallucination filtering, and generates runnable `pytest` unit test scaffolds for modified functions.

## Architecture

```text
GitHub PR / git diff
        │
        ▼
┌────────────────────┐
│  Unified Diff      │  Extracts changed hunks & exact new-file line numbers
│  Parser            │  (ignores deleted files & untouched legacy code)
└─────────┬──────────┘
          ▼
┌────────────────────┐
│  Deterministic AST │  9 high-signal rules (SQLi, secrets, eval/shell=True,
│  Static Analyzer   │  unsafe YAML, mutable defaults, bare except, leaks)
└─────────┬──────────┘
          ├──────────────────────────────────┐
          ▼                                  ▼
┌────────────────────┐             ┌────────────────────┐
│  Optional LLM      │             │  AST Pytest        │
│  Semantic Reviewer │             │  Test Generator    │
│  (Ollama / OpenAI) │             │  (happy/edge/raise)│
│  + Diff-Line Guard │             └─────────┬──────────┘
└─────────┬──────────┘                       │
          └────────────────┬─────────────────┘
                           ▼
             ┌──────────────────────────┐
             │  FastAPI / CLI / GitHub  │  Upserts sticky Markdown PR comment
             │  Actions CI Gate         │  & blocks merge on CRITICAL/HIGH
             └──────────────────────────┘
```

## Deterministic Static Rules

| Rule ID | Severity | Detection |
|---|---|---|
| `SEC001` | High | Hardcoded API keys, tokens, or passwords (ignores env lookups and placeholders) |
| `SEC002` | Critical | SQL injection via dynamic formatting (`f""`, `%`, `+`, `.format()`) in `.execute()` |
| `SEC003` | High | Unsafe `eval()`, `exec()`, `pickle.loads()`, or `subprocess.*(..., shell=True)` |
| `SEC004` | High | Unsafe `yaml.load()` without `SafeLoader` |
| `BUG001` | Medium | Mutable default function arguments (`[]`, `{}`, `set()`) |
| `BUG002` | Medium | Bare `except:` clauses catching `SystemExit` / `KeyboardInterrupt` |
| `BUG003` | Low | Silently swallowed exceptions (`except ...: pass`) |
| `BUG004` | Low | Equality checks (`==` / `!=`) against `None`, `True`, or `False` |
| `PERF001` | Medium | Direct `open()` calls outside a `with` context manager |

## Review Quality Benchmark (False-Positive Evaluation)

Evaluated against `eval/benchmark_dataset.json` — **16 documented PR diffs** (11 defective PRs covering all 9 rules plus 5 clean near-miss PRs testing parameterized SQL, `yaml.safe_load`, `with open()`, `os.getenv`, and untouched legacy bugs in diff context).

```bash
python eval/run_benchmark.py --min-precision 0.90 --min-recall 0.90 --max-fpr 0.10
```

| Metric | Measured Result |
|---|---|
| Documented PR Diffs | 16 (11 defective, 5 clean near-misses) |
| True Positives / False Positives / False Negatives | 12 / 0 / 0 |
| Precision | 100.0% |
| Recall | 100.0% |
| F1 Score | 100.0% |
| False Positive Rate (Clean PRs) | 0.0% |
| Median Analysis Latency | 0.24 ms |

CI automatically runs this benchmark on every push via `.github/workflows/ci.yml` and fails the build if precision drops below 90%, recall drops below 90%, or clean-PR false positives exceed 10%.

## Quick Start

### 1. Local Setup & Tests

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate
pip install -r requirements.txt

pytest -v
python eval/run_benchmark.py
```

### 2. Run the FastAPI Server

```bash
uvicorn app.main:app --reload --port 8000
```

Open Swagger UI at `http://127.0.0.1:8000/docs` or test via `curl`:

```bash
curl -X POST http://127.0.0.1:8000/v1/review/diff \
  -H "Content-Type: application/json" \
  -d '{"diff":"diff --git a/app/calc.py b/app/calc.py\n--- /dev/null\n+++ b/app/calc.py\n@@ -0,0 +1,3 @@\n+def compute(expr: str):\n+    return eval(expr)","use_llm":false,"generate_tests":true}'
```

### 3. Run via CLI on Local Git Changes

```bash
git diff HEAD~1 | python cli.py --format markdown --fail-on-high
```

Enable local Ollama semantic analysis (requires `ollama pull llama3.2:1b`):

```bash
git diff HEAD~1 | python cli.py --use-llm --format markdown
```

### 4. Run with Docker

```bash
docker compose up --build
```

## GitHub Actions Pull Request Bot

`.github/workflows/pr-review.yml` runs automatically on every pull request opened in this repository:
1. Fetches the PR diff using the GitHub REST API.
2. Runs deterministic AST rules + `pytest` scaffold generation.
3. Upserts a single sticky Markdown review comment (`<!-- ai-pr-reviewer-report -->`) without spamming duplicate comments on subsequent commits.
4. Fails the check if any `CRITICAL` or `HIGH` defects remain unresolved.
