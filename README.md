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
  <img src="https://img.shields.io/badge/params-7B%20%2B%203B-e75f1b?labelColor=4f2724" alt="7B writer + 3B reviser" />
</p>

<h2>
<p align="center">
  Netra Text2SQL: Question-to-SQL over Your Own Databases
</p>
</h2>

<p align="center">
  A question and a database in, an executed and cross-checked SQL query out. Two small local models, no API calls.
</p>

## 1. Overview

Netra Text2SQL is a text-to-SQL harness built around two open models served locally with vLLM: a 7B **writer** (Qwen2.5-Coder-7B-Instruct, 4-bit AWQ) that writes SQL, and a 3B **reviser** (Qwen2.5-Coder-3B-Instruct with a LoRA adapter) that settles disagreements between the writer's samples.

```
question + database -> schema linking -> DDL prompt -> writer x8 samples -> repair -> run + group by result
                    -> (groups disagree) reviser merges the top two -> vote -> SQL
```

On top of the models, the harness adds:

- **Schema linking for large databases.** When the schema doesn't fit the prompt budget, a table-level linker picks the tables to show. It ranks tables by embedding search over column descriptions, boosts tables that hold values the question mentions, follows foreign-key joins from the tables already chosen, and fills the token budget with whole tables. A small database is shown whole, which is the better choice whenever it fits.
- **Value linking.** An index of the short text values stored in the database finds the cells a question refers to (`'Amador'`, `'Active'`), with their exact stored spelling. It feeds the linker, and can optionally be shown to the writer.
- **Corrective self-consistency** (after CSC-SQL). The writer samples 8 queries. Each is executed and grouped by the rows it returns. If all groups agree, that is the answer. If not, the two largest groups, with their actual rows, go to the reviser.
- **Deterministic repair.** Misquoted identifiers and hallucinated table or column names are fixed against the real schema before voting, so a fixable query keeps its vote.
- **A rendered DDL prompt.** `CREATE TABLE` statements with types, keys, foreign keys, column descriptions and 3 sample values per column.

## 2. Quick start

You need a Linux machine with two 16 GB NVIDIA GPUs (one model per GPU), [uv](https://docs.astral.sh/uv/), and the benchmark data.

```bash
git clone https://github.com/netra-ai-lab/Netra-Text2SQL.git
cd Netra-Text2SQL
uv sync
bash scripts/download_bird.sh                      # BIRD dev -> data/bird/
```

Download the reviser adapter from [Hugging Face](https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser) (`bird/` for BIRD-style data, `bird-spider1/` for Spider-style data):

```bash
uv run hf download Netra-Lab/Netra-Text2SQL-Reviser --include "bird/*" --local-dir reviser
```

Start the two model servers, each in its own terminal:

```bash
GPU=0 PORT=8000 bash scripts/serve_writer.sh       # writer, served as "writer" and "writer-base"
ADAPTER=reviser/bird GPU=1 PORT=8001 bash scripts/serve_reviser_sft.sh   # served as "reviser"
```

> **The reviser is for non-commercial use only.** Its base model, Qwen2.5-Coder-3B-Instruct, is under the Qwen Research License. For commercial use, leave out `--reviser-model` and `--reviser-urls` below and the writer revises its own samples (54.6% on BIRD dev vs 56.1% with the reviser, a gap within run-to-run noise).

Run BIRD dev:

```bash
uv run python scripts/run_bird_dev.py --run-name my_run \
  --writer-model writer-base --writer-urls http://localhost:8000 \
  --reviser-model reviser --reviser-urls http://localhost:8001
```

Results go to `eval/results/my_run/` (`predictions.jsonl`, `summary.json`). Runs resume where they stopped; `--no-resume` starts over.

| | |
| :--- | :--- |
| Platforms | Linux with NVIDIA GPUs (vLLM) |
| GPU | Two 16 GB cards: writer about 5.3 GB of weights, reviser on the second card |
| Speed | About 37 questions per minute for the writer stage alone on one 16 GB card (section 5) |
| Databases | SQLite. Snowflake and other engines aren't supported yet |
| Input | A question, optional evidence (BIRD's hint), a database id |
| Output | One SQL query, plus the candidates and a trace of every stage |

## 3. Install

```bash
uv sync                      # everything, including vLLM
uv sync --extra dev          # adds pytest and ruff
uv run --extra dev pytest tests/
```

The tests use tiny synthetic databases and need no GPU or downloads. The models download from Hugging Face on the first server start: `Qwen/Qwen2.5-Coder-7B-Instruct-AWQ` and `Qwen/Qwen2.5-Coder-3B-Instruct`.

## 4. Usage

**Python.** Ask one question against one SQLite database.

```python
from eval.harness.types import Question
from src.execution.sqlite_adapter import SQLiteExecutor
from src.llm.client import VLLMPool
from src.pipeline import make_predict_fn

writer = VLLMPool(["http://localhost:8000"], model="writer-base")
reviser = VLLMPool(["http://localhost:8001"], model="reviser")  # optional: omit and the writer revises
predict = make_predict_fn(writer_client=writer, reviser_client=reviser)

executor = SQLiteExecutor("data/bird/dev_20240627/dev_databases")
q = Question(qid="demo", db_id="california_schools", gold_sql="",
             question="How many active schools are there in Amador county?")
sql, n_calls, _, trace, candidates, _ = predict(q, executor)
print(sql)    # SELECT COUNT(CDSCode) FROM schools WHERE StatusType = 'Active' AND County = 'Amador'
print(trace)  # ['schema:full:3904tok', 'csc:sampled8/8:groups2:[7, 1]', 'csc:revised:7/8:changed_answer']
```

**Large databases.** Build the column embedding index and the value index once per database, and turn on the table linker. Linking only runs when the rendered schema is over `token_budget` (default 10,000 tokens).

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
                          token_budget=3000)  # small, to force linking on this 3-table database
sql, *_, trace, _, _ = predict(q, executor)
print(trace[0])  # schema:table_linked:2tables/60cols:~2697tok:from:3904tok
```

**Command line.** One runner per benchmark. All take `--writer-model/--writer-urls`, `--reviser-model/--reviser-urls` (comma-separated replica URLs), `--linker column|table`, `--value-hints` and `--token-budget`.

```bash
uv run python scripts/run_bird_dev.py --run-name bird --limit 50 ...       # BIRD dev
uv run python scripts/run_spider1_dev.py --run-name s1 ...                  # Spider 1.0 dev
uv run python scripts/eval_spider1_official.py --run-name s1               # official test-suite score
uv run python scripts/run_spider2_lite_local.py --run-name s2 ...           # Spider 2.0-Lite, SQLite subset
uv run python scripts/eval_spider2_lite_local.py --run-name s2             # official score
```

> **Spider 1.0's in-loop score isn't the official one.** The official evaluator runs each query against about 20–30 perturbed copies of every database and scores lower. Always run `eval_spider1_official.py` before quoting a Spider 1.0 number.

**Large-schema stress test.** `--mega` presents each BIRD dev database together with all 522 tables of the 69 BIRD-train databases as distractors: about 445 tables and 130,000 tokens of DDL per database, 8 times the writer's context. Table order is shuffled, and distractors render exactly like real tables. Needs BIRD train (`scripts/download_bird_train.sh`).

```bash
uv run python scripts/experiments/linker_recall.py                         # linking recall, CPU only
uv run python scripts/run_bird_dev.py --run-name mega_table --mega --linker table --token-budget 8000 ...
```

| Tool | |
| --- | --- |
| `scripts/experiments/linker_recall.py` | Schema-linking recall of each linker on the stress test, no model calls |
| `scripts/experiments/value_linking_precheck.py` | How many wrong answers miss a value literal that value linking could supply |
| `scripts/experiments/adaptive_sampling_sim.py` | Simulates "stop after k agreeing samples" from a stored run |
| `scripts/experiments/writer_throughput.py` | Writer serving throughput on real BIRD prompts |

## 5. Results

**Benchmarks.** One run each, with the reviser adapter named. On BIRD, two identical runs differed by 1.4 points, so treat differences under about 2 points as noise.

| Benchmark | Questions | Reviser adapter | Execution accuracy |
| :--- | ---: | :--- | ---: |
| BIRD dev | 1,534 | `bird/` | **56.1%** (simple 62.6%, moderate 46.6%, challenging 45.5%) |
| Spider 1.0 dev, official test-suite | 1,034 | `bird-spider1/` | **76.2%** (exact match 43.1%) |
| Spider 2.0-Lite, SQLite subset, official | 135 | `bird/` | **5.9%** |

The whole schema fits the prompt on all three, so these runs use no schema linking.

**Schema linking on the 445-table stress test.** Recall is the share of questions where the writer is shown every column the correct SQL uses. A missing column can't be recovered later. All 1,534 BIRD dev questions, no model calls:

| Linker | Recall | Prompt tokens | Tables shown | Time per question |
| :--- | ---: | ---: | ---: | ---: |
| Top-25 columns + keys (`--linker column`, previous default) | 35.9% | 2,170 | 16.1 | 88 ms |
| Top-100 columns + keys | 50.7% | 7,859 | 55.6 | 92 ms |
| Table linker, 4 seeds, 4,000-token budget | 66.0% | 4,020 | 9.3 | 402 ms |
| Table linker, 4 seed tables | 78.2% | 8,108 | 16.3 | 392 ms |
| Table linker, 4 seeds, no value index | 77.6% | 8,116 | 16.9 | 101 ms |
| Table linker, 4 seeds, no join-following | 69.3% | 8,032 | 16.2 | 394 ms |
| **Table linker, 8,000-token budget, 2 seeds (`--linker table` default)** | **78.4%** | **8,114** | **16.4** | **392 ms** |

- **The connectivity prior carries most of the gain.** Without it the linker loses 8.9 points (78.2% to 69.3%, both with 4 seeds). Seeding itself barely changes the total (78.4% with 2 seeds, 78.2% with 4, 78.2% with none); it guards against one wrong first pick taking over the budget.
- **Value linking adds little to recall here.** It adds 0.6 points (77.6% to 78.2%, both with 4 seeds) at about four times the linking time, because BIRD's evidence field and column descriptions already name most values. It may help more where questions name values that the schema text doesn't mention; that is untested.
- **How it was tuned.** The adjacency prior was added after looking at misses on the first 60 questions (one database), and the wide-table and seeding rules after looking at misses on `card_games` and `european_football_2`. The other databases were not inspected.

**End-to-end accuracy on the stress test** (full BIRD dev, both linkers through the whole pipeline) is being measured and will be added here. Recall bounds it from above: a question whose columns weren't shown can't be answered.

**Serving speed.** CUDA graphs are on by default in `scripts/serve_writer.sh` (`EAGER=1` turns them off). On the same 96 BIRD prompts, 8 samples each, 12 concurrent clients, one 16 GB card:

| Writer server | Generated tokens/s | Median latency | Questions/min |
| :--- | ---: | ---: | ---: |
| `--enforce-eager` | 1,226 | 24.8 s | 27.6 |
| **CUDA graphs** | **1,631** | **17.8 s** | **36.8** |

## 6. Limitations

- **SQLite only.** Schema introspection reads SQLite. A warehouse such as Snowflake or Postgres needs an introspection adapter, and table names qualified by schema.
- **The linker needs declared foreign keys.** Its main recall gain comes from following joins. A warehouse without declared keys would need joins inferred from column names or value overlap first.
- **Similar-domain distractors are the hard case.** On the stress test the distractors come from other domains. In one real database with many look-alike tables (`account`, `account_hist`, `account_snapshot`), expect lower recall than the numbers above.
- **Column descriptions matter.** The embedding search reads column names and descriptions. Cryptic names with no descriptions make it weak.
- **The value index stores cell values.** It indexes short text values from every text column. Keep columns holding personal data out of it before using it on sensitive data.
- **The reviser is non-commercial.** It inherits the Qwen Research License from its 3B base model. On BIRD its measured gain over the writer revising itself is within noise; on Spider 1.0, the Spider-trained adapter beats the BIRD-trained one by 4.2 points.

## 7. Licensing

This project is released under the Apache License 2.0 (see [LICENSE](LICENSE)).
- **Writer model:** Qwen2.5-Coder-7B-Instruct(-AWQ), downloaded from Hugging Face under its own licence (Apache-2.0 upstream).
- **Reviser adapter:** [Netra-Lab/Netra-Text2SQL-Reviser](https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser), built with Qwen. It derives from Qwen2.5-Coder-3B-Instruct and is distributed under the **Qwen Research License, non-commercial use only**. Its card source is [docs/REVISER_MODEL_CARD.md](docs/REVISER_MODEL_CARD.md).
- **Spider 1.0 evaluator:** `eval/vendor/` holds [taoyds/test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval), Apache-2.0 ([LICENSE](eval/vendor/LICENSE)).
- **Spider 2.0 evaluators:** `eval/vendor/spider2_lite/` and `eval/vendor/spider2_snow/` come from [xlang-ai/Spider2](https://github.com/xlang-ai/Spider2), MIT (LICENSE in each folder).
- **Benchmark data:** BIRD and Spider are downloaded separately by the scripts in `scripts/`, under their own terms.

## References

1. **CSC-SQL: Corrective Self-Consistency in Text-to-SQL**  
   arXiv:2505.13271. The sample, group-by-result and merge-revise loop.
2. **APEX-SQL: Talking to the Data via Agentic Exploration for Text-to-SQL**  
   KDD 2026. Schema-linking recall as the measure; table-level pruning.
3. **LitE-SQL: A Lightweight and Efficient Text-to-SQL Framework with Vector-based Schema Linking and Execution-Guided Self-Correction**  
   arXiv:2602.16720. Column retrieval for schema linking (the `--linker column` path).
4. **Text-to-SQL based on Large Language Models and Database Keyword Search**  
   arXiv:2501.13594. Value-keyword matching and join synthesis over the foreign-key graph.
