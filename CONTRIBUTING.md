# Contributing

This is primarily a portfolio and learning project, but issues and pull requests are welcome. Before opening a PR, please read the guidelines below.

---

## Setup

```bash
git clone https://github.com/<your-username>/hft-matching-engine.git
cd hft-matching-engine

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
pytest tests/ -v                 # All 58 tests must pass
```

---

## Before Submitting a Pull Request

### 1. All tests pass

```bash
pytest tests/ -v
```

The test suite must show 58 passed with no failures or warnings before you open a PR.

### 2. New logic has new tests

This project deliberately maintains >90% coverage on `engine/`. A PR that adds matching logic without a corresponding test in `tests/test_matching_engine.py` (or the relevant test file) will be asked to add one before merging.

### 3. No floating-point prices

Every price in the engine is an integer number of cents — `$100.50` is stored as `10050`. See [docs/ARCHITECTURE.md §1](./docs/ARCHITECTURE.md#1-price-representation) for the full rationale. PRs introducing `float` prices will be rejected.

### 4. Benchmark delta on hot-path changes

If your change touches any of the core hot-path files (`order_book.py`, `matching_engine.py`, `fenwick.py`, `dll.py`), run the benchmark suite **before and after** your change and include the delta in your PR description:

```bash
python -m benchmarks.load_test --orders 200000 --save
```

A regression in throughput or p99 latency without a strong justification will block the PR.

---

## Code Style

- **Type hints** on all public functions and methods.
- **Docstrings** explain *why*, not just *what*. See the existing modules for the expected level of detail on complexity and design rationale.
- **No new runtime dependencies in `engine/`** — it is intentionally zero-dependency pure Python. New dependencies are acceptable in `network/`, `scripts/`, or `ui/` if clearly justified.

---

## Reporting Issues

Please include:

- Python version (`python --version`)
- Minimal, self-contained reproduction steps
- Expected vs. actual behaviour
- Any relevant tracebacks or error messages
