<div align="center">
  <img src="https://raw.githubusercontent.com/netra-ai-lab/Netra-Text2SQL/main/assets/symbol.png" height="72" alt="Netra Lab" style="vertical-align: middle; margin-right: 24px;" />
  <img src="https://raw.githubusercontent.com/netra-ai-lab/Netra-Text2SQL/main/assets/wordmark-latin.png" height="56" alt="Netra" style="vertical-align: middle;" />
</div>

<hr>

<p align="center">
  <a href="https://github.com/netra-ai-lab/Netra-Text2SQL"><b>GitHub</b></a> |
  <a href="https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser"><b>Reviser Download</b></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-Apache--2.0-e75f1b?labelColor=4f2724" alt="License: Apache-2.0" />
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12-e75f1b?labelColor=4f2724&logo=python&logoColor=f5efe5" alt="Python 3.11 | 3.12" />
  <a href="https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser"><img src="https://img.shields.io/badge/params-7B%20%2B%203B-e75f1b?labelColor=4f2724&logo=huggingface&logoColor=f5efe5" alt="7B writer + 3B reviser" /></a>
</p>

<h2>
<p align="center">
  Netra Text2SQL: Text-to-SQL over SQLite with Schema Linking
</p>
</h2>

<p align="center">
  Question + SQLite database in, executed SQL query out. 7B writer + 3B reviser, served locally with vLLM.
</p>

<p align="center">
  <img src="assets/pipeline.png" width="1000" alt="Pipeline: question, introspection, schema size check, table linker, DDL prompt, writer, repair, execute and group, reviser, vote" />
</p>

<p align="center">
  <em>Maroon: deterministic code. Orange: model calls. On BIRD dev, 39.9% of questions end after one model call (all 8 writer samples return the same rows).</em>
</p>

## 1. Overview

| Stage | What it does | Code |
| :--- | :--- | :--- |
| Introspect | Reads tables, columns, types, primary and foreign keys, and 3 distinct values per column (bounded scan of 50,000 rows) | `src/execution/schema_introspection.py`, `src/writer/ddl_prompt.py` |
| Schema size | Renders the full DDL and counts tokens. Up to 10,000 tokens: the whole schema goes to the writer | `src/writer/schema_budget.py` |
| Table linker | Over 10,000 tokens: ranks tables by column-embedding similarity, cell-value matches and table-name matches; adds tables joined by foreign key to the selection; fills the token budget with whole tables | `src/schema_index/table_linker.py` |
| Value index | Index of text cells up to 64 characters. Exact n-gram match, then near-match (difflib ratio ≥ 0.88) via the rarest shared word | `src/schema_index/value_index.py` |
| DDL prompt | `CREATE TABLE` statements with types, keys, foreign keys, column descriptions and example values | `src/writer/ddl_prompt.py` |
| Writer | Qwen2.5-Coder-7B-Instruct-AWQ. 8 samples, temperature 0.8, up to 1,024 tokens, `<think>`/`<answer>` format | `src/writer/ddl_writer.py` |
| Repair | Requotes identifiers with spaces, unquotes literals written in backticks, maps unknown table/column names to unambiguous real ones. Runs before voting | `src/repair/hallucination.py` |
| Execute + group | Runs each sample. Samples returning the same rows form one group | `src/writer/ddl_writer.py` |
| Reviser | Only when groups disagree. Qwen2.5-Coder-3B-Instruct + LoRA. Input: the 2 largest groups with their rows. 8 samples | [Hugging Face](https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser) |
| Vote | Largest group among the reviser's samples. If none of them executes, the writer's top group is kept | `src/writer/ddl_writer.py` |

| | |
| :--- | :--- |
| Models | Writer: [Qwen2.5-Coder-7B-Instruct-AWQ](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-AWQ) (5.3 GiB of weights). Reviser: [Qwen2.5-Coder-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct) + [LoRA rank 32](https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser) |
| Hardware | Linux, two 16 GB NVIDIA GPUs (one model per GPU), vLLM, 16,384-token context |
| Model calls | 1.58 per question on average (BIRD dev): 1 when the writer's samples agree, 2 when the reviser runs |
| Latency | 22.6 s per question on average, BIRD dev, 12 concurrent questions, writer in eager mode |
| Databases | SQLite only |
| Input | Question, optional evidence text (BIRD's hint), database id |
| Output | SQL query, all candidate queries, and a per-stage trace |

## 2. Results

### Benchmarks

| Benchmark | Questions | Reviser | Execution accuracy | Scorer |
| :--- | ---: | :--- | ---: | :--- |
| BIRD dev | 1,534 | `bird/` | **56.1%** | BIRD execution match |
| Spider 1.0 dev | 1,034 | `bird-spider1/` | **76.2%** (exact match 43.1%) | Official test-suite evaluator |
| Spider 2.0-Lite, SQLite subset | 135 | `bird/` | **5.9%** (8 of 135) | Official Spider 2.0 evaluator |

All three benchmarks fit in 10,000 tokens per database, so these runs use the whole schema and no linking.

<p align="center">
  <img src="assets/bird_by_difficulty.png" width="560" alt="BIRD dev execution accuracy by difficulty for three reviser settings" />
</p>

<p><em>Figure 1: BIRD dev execution accuracy by difficulty. Same writer and sampling settings; only the revision step changes. One run each.</em></p>

| BIRD dev measurement | Value | Source |
| :--- | ---: | :--- |
| A second run of the `bird/` configuration | 54.8% | `results/bird_dev__reviser_bird__repeat/` |
| Run-to-run spread, same configuration | 1.4 points | the two runs above |
| Questions with a correct candidate among the 8 samples + revisions | 71.1% | `results/bird_dev__reviser_bird/` |
| Questions lost at selection (correct candidate existed, wrong one chosen) | 229 | same |
| Final queries that execute without error | 97.9% | same |

- The reviser's BIRD gain (54.6% → 56.1%) is smaller than the run-to-run spread.
- On Spider 1.0, `bird-spider1/` scores 76.2% and `bird/` 72.0% (official test-suite score, `results/spider1_dev__*`).
- On BIRD's 145 challenging questions, `bird-spider1/` scores 40.7% and `bird/` 45.5%.

### Schema linking on 445-table schemas

Test setup (`--mega`, `scripts/experiments/mega_schema.py`):

| | |
| :--- | :--- |
| Target databases | The 11 BIRD dev databases, 3–14 tables each |
| Distractors | All 522 tables of the 69 BIRD train databases, added to every target |
| Schema size | 444–453 tables, 128,610–135,336 tokens of DDL per database (8× the 16,384-token context) |
| Rendering | Table order shuffled; distractors have descriptions and example values like real tables; duplicate table names dropped |
| Metric | Strict recall: share of questions where every table and column in the gold SQL reaches the prompt |
| Budget | 8,000 tokens of DDL |

<p align="center">
  <img src="assets/recall_by_database.png" width="1000" alt="Schema-linking recall per BIRD dev database, previous linker vs table linker" />
</p>

<p><em>Figure 2: Strict recall per database, 1,534 BIRD dev questions, no model calls (<code>scripts/experiments/linker_recall.py</code>). Lowest for the table linker: debit_card_specializing (25%), financial (42%), student_club (53%).</em></p>

<p align="center">
  <img src="assets/linker_ablation.png" width="1000" alt="Strict recall of each linker configuration" />
</p>

<p><em>Figure 3: Strict recall by linker configuration, with the average DDL tokens sent to the writer. Same 1,534 questions.</em></p>

| Effect | Recall change | Comparison |
| :--- | ---: | :--- |
| Table linker vs previous default (top-25 columns + keys) | +42.5 points | 78.4% vs 35.9% |
| Table linker vs top-100 columns at the same token cost | +27.7 points | 78.4% vs 50.7% |
| Following foreign-key joins | +8.9 points | 78.2% vs 69.3%, 4 seeds |
| Value index | +0.6 points | 78.2% vs 77.6%, 4 seeds; linking time 392 ms vs 101 ms |
| 8,000 vs 4,000 token budget | +12.2 points | 78.2% vs 66.0%, 4 seeds |
| 2 vs 4 seed tables | +0.2 points | 78.4% vs 78.2% |

Tuning: the join-following rule was set after inspecting misses on the first 60 questions (`california_schools`); the wide-table and seeding rules after inspecting misses on `card_games` and `european_football_2`. The other 8 databases were not inspected.

End-to-end execution accuracy on this test (both linkers, full pipeline) has not been measured yet.

### Serving speed

`scripts/experiments/writer_throughput.py`: 96 BIRD dev prompts, 8 samples each, 12 concurrent clients, one 16 GB GPU. Results in `results/writer_throughput.jsonl`.

| Writer server | Generated tokens/s | Median latency per question | Questions/min |
| :--- | ---: | ---: | ---: |
| `--enforce-eager` | 1,226 | 24.8 s | 27.6 |
| **CUDA graphs (default in `scripts/serve_writer.sh`)** | **1,631** | **17.8 s** | **36.8** |

CUDA graphs use 0.53 GiB of GPU memory and reduce the KV cache from 142,048 to 131,392 tokens. `EAGER=1` restores eager mode.

## 3. Quick start

```bash
git clone https://github.com/netra-ai-lab/Netra-Text2SQL.git
cd Netra-Text2SQL
uv sync
bash scripts/download_bird.sh                                       # BIRD dev -> data/bird/
uv run hf download Netra-Lab/Netra-Text2SQL-Reviser --include "bird/*" --local-dir reviser
```

Model servers, one terminal each:

```bash
GPU=0 PORT=8000 bash scripts/serve_writer.sh                        # served as "writer" and "writer-base"
ADAPTER=reviser/bird GPU=1 PORT=8001 bash scripts/serve_reviser_sft.sh   # served as "reviser"
```

BIRD dev:

```bash
uv run python scripts/run_bird_dev.py --run-name my_run \
  --writer-model writer-base --writer-urls http://localhost:8000 \
  --reviser-model reviser --reviser-urls http://localhost:8001
```

Output: `eval/results/my_run/predictions.jsonl` and `summary.json`. Runs resume after interruption; `--no-resume` restarts.

> **The reviser is non-commercial.** Its base model is under the Qwen Research License. Without `--reviser-model`, the writer revises its own samples (54.6% on BIRD dev).

## 4. Usage

**Python, one question:**

```python
from eval.harness.types import Question
from src.execution.sqlite_adapter import SQLiteExecutor
from src.llm.client import VLLMPool
from src.pipeline import make_predict_fn

writer = VLLMPool(["http://localhost:8000"], model="writer-base")
reviser = VLLMPool(["http://localhost:8001"], model="reviser")  # optional
predict = make_predict_fn(writer_client=writer, reviser_client=reviser)

executor = SQLiteExecutor("data/bird/dev_20240627/dev_databases")
q = Question(qid="demo", db_id="california_schools", gold_sql="",
             question="How many active schools are there in Amador county?")
sql, n_calls, _, trace, candidates, _ = predict(q, executor)
print(sql)    # SELECT COUNT(CDSCode) FROM schools WHERE StatusType = 'Active' AND County = 'Amador'
print(trace)  # ['schema:full:3904tok', 'csc:sampled8/8:groups2:[7, 1]', 'csc:revised:7/8:changed_answer']
```

**Python, large database.** Build the embedding index and value index once per database. Linking runs only when the DDL exceeds `token_budget` (default 10,000).

```python
from src.execution.schema_introspection import introspect
from src.schema_index.embedding_index import SchemaEmbeddingIndex
from src.schema_index.value_index import ValueIndex

root, db = "data/bird/dev_20240627/dev_databases", "california_schools"
executor = SQLiteExecutor(root)
index = SchemaEmbeddingIndex(persist_dir="data/indexes/demo", collection_name="demo")
index.index_schema(introspect(executor, db))
values = {db: ValueIndex.build(f"{root}/{db}/{db}.sqlite")}

predict = make_predict_fn(writer_client=writer, embedding_index=index,
                          linker="table", value_indexes=values,
                          token_budget=3000)  # forces linking on this 3,904-token schema
sql, *_, trace, _, _ = predict(q, executor)
print(trace[0])  # schema:table_linked:2tables/60cols:~2697tok:from:3904tok
```

**Command line.** Shared flags: `--writer-model/--writer-urls`, `--reviser-model/--reviser-urls` (comma-separated replica URLs), `--linker column|table`, `--value-hints`, `--token-budget`, `--workers`, `--limit`.

```bash
uv run python scripts/run_bird_dev.py --run-name bird ...          # BIRD dev
uv run python scripts/run_spider1_dev.py --run-name s1 ...         # Spider 1.0 dev
uv run python scripts/eval_spider1_official.py --run-name s1      # Spider 1.0 official test-suite score
uv run python scripts/run_spider2_lite_local.py --run-name s2 ...  # Spider 2.0-Lite, SQLite subset
uv run python scripts/eval_spider2_lite_local.py --run-name s2    # Spider 2.0 official score
uv run python scripts/run_bird_dev.py --run-name mega --mega --linker table --token-budget 8000 ...
```

> **Spider 1.0's in-loop score is not the official score.** The official evaluator runs each query on 20–30 perturbed copies of the database and scores lower.

| Script | Measures | Model calls |
| :--- | :--- | :--- |
| `scripts/experiments/linker_recall.py` | Strict recall of each linker on the 445-table test | none |
| `scripts/experiments/value_linking_precheck.py` | Wrong answers that miss a gold value literal the value index could supply | none |
| `scripts/experiments/adaptive_sampling_sim.py` | Accuracy and samples saved if sampling stops after k agreeing samples | none |
| `scripts/experiments/writer_throughput.py` | Writer tokens/s and latency on BIRD prompts | writer |
| `assets/make_figures.py` | Redraws the figures in this README from `results/` | none |

## 5. Install

```bash
uv sync                                                  # runtime, including vLLM
uv sync --extra dev                                      # + pytest, ruff
uv run --extra dev pytest tests/                         # 9 tests, no GPU or data needed
uv run --with matplotlib python assets/make_figures.py   # figures
```

Data: `scripts/download_bird.sh` (BIRD dev), `scripts/download_bird_train.sh` (BIRD train, needed for `--mega`), `scripts/download_spider1.sh` (Spider 1.0).

## 6. Limitations

- **SQLite only.** No introspection for Snowflake, Postgres or other engines; no schema-qualified table names.
- **Join-following needs declared foreign keys.** Without them the linker loses the 8.9-point gain measured above.
- **Distractors in the test come from other domains.** A single database with many similar tables (`account`, `account_hist`, `account_snapshot`) is not measured and is likely harder.
- **Low recall on 4 of 11 databases:** debit_card_specializing 25%, financial 42%, student_club 53%, european_football_2 57%.
- **The embedding search reads column names and descriptions.** Databases without column descriptions are not measured.
- **The value index stores cell text.** Exclude columns with personal data before indexing sensitive databases.
- **The reviser is non-commercial** (Qwen Research License), and its BIRD gain is within run-to-run noise.

## 7. Licensing

Apache License 2.0 (see [LICENSE](LICENSE)).

| Component | Licence |
| :--- | :--- |
| This repository | Apache-2.0 |
| Writer: Qwen2.5-Coder-7B-Instruct(-AWQ) | Apache-2.0 (upstream) |
| Reviser: [Netra-Lab/Netra-Text2SQL-Reviser](https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser) | Qwen Research License, non-commercial. Built with Qwen. Card source: [docs/REVISER_MODEL_CARD.md](docs/REVISER_MODEL_CARD.md) |
| `eval/vendor/`: [taoyds/test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval) | Apache-2.0 ([LICENSE](eval/vendor/LICENSE)) |
| `eval/vendor/spider2_lite/`, `eval/vendor/spider2_snow/`: [xlang-ai/Spider2](https://github.com/xlang-ai/Spider2) | MIT (LICENSE in each folder) |
| BIRD, Spider 1.0 data | CC BY-SA 4.0, downloaded separately |

## References

1. **CSC-SQL: Corrective Self-Consistency in Text-to-SQL**  
   arXiv:2505.13271. Sample, group by result, merge-revise.
2. **APEX-SQL: Talking to the Data via Agentic Exploration for Text-to-SQL**  
   KDD 2026. Schema-linking recall as the measure; table-level pruning.
3. **LitE-SQL: A Lightweight and Efficient Text-to-SQL Framework with Vector-based Schema Linking and Execution-Guided Self-Correction**  
   arXiv:2602.16720. Column retrieval for schema linking (`--linker column`).
4. **Text-to-SQL based on Large Language Models and Database Keyword Search**  
   arXiv:2501.13594. Value-keyword matching and join synthesis over the foreign-key graph.
