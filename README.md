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
  Question and SQLite database in, executed SQL query out. A 7B writer and a 3B reviser, served locally with vLLM.
</p>

<p align="center">
  <img src="assets/pipeline.png" width="1000" alt="Pipeline: introspection, schema size check, table linker, DDL prompt, writer, repair, execute and group, reviser, vote, with counts from BIRD dev" />
</p>

<p align="center">
  <em>The pipeline. Only the orange boxes call a model. Counts are from the 1,534 BIRD dev questions.</em>
</p>

## 1. Overview

Netra Text2SQL writes SQL for a question against a SQLite database. A writer model ([Arctic-Text2SQL-R1-7B](https://huggingface.co/Snowflake/Arctic-Text2SQL-R1-7B)) samples eight queries, the harness runs all of them, and the answer is the result most samples agree on. When they disagree, a smaller reviser model sees the two leading answers next to the rows each one returned, and writes the final query.

Two parts do most of the work outside the models. **Schema linking** decides which tables the writer sees when a database is too large for its prompt: on a 445-table test built from BIRD, it shows the writer every column a question needs 78.4% of the time, against 35.9% for the column retrieval it replaces. **Corrective self-consistency** (after CSC-SQL) turns disagreement between samples into a second, better-informed attempt instead of a coin flip.

| Benchmark | Execution accuracy |
| :--- | ---: |
| BIRD dev (1,534 questions) | 59.9% |
| Spider 1.0 dev (1,034), official test-suite | 78.2% |
| Spider 2.0-Lite, SQLite subset (135), official | 14.8% |

On two 16 GB GPUs the full BIRD dev set takes 44 minutes, about 35 questions a minute.

## 2. How it works

### 2.1 The schema prompt

The harness reads the database's tables, column types, primary keys and foreign keys from SQLite, plus three distinct values per column from a bounded scan of 50,000 rows. It renders them as `CREATE TABLE` statements, with the benchmark's column descriptions and the sample values as comments. Coder models are pretrained on real SQL, so DDL is closer to what they know than a bulleted list, and the `FOREIGN KEY` lines spell out the join paths.

```sql
CREATE TABLE "satscores" (
  "cds" TEXT PRIMARY KEY, -- California Department Schools; examples: '10101080000000', '10101080109991', ...
  "sname" TEXT, -- school name; examples: 'FAME Public Charter', 'Envision Academy for Arts & Technology', ...
  "AvgScrMath" INTEGER, -- average scores in Math; values: average scores in Math; examples: 418, 546, 387
  FOREIGN KEY ("cds") REFERENCES "schools"("CDSCode")
);
```

The rendered DDL is measured with the writer's tokenizer. Up to 10,000 tokens, the writer gets the whole schema, which leaves room in the 16,384-token context for the question and the writer's reasoning. Every database in BIRD dev (largest: 7,988 tokens), Spider 1.0 dev and the Spider 2.0-Lite SQLite subset fits, so the benchmark numbers above use no linking.

### 2.2 Schema linking

Over 10,000 tokens, the table linker chooses what the writer sees. It works on whole tables, not single columns. In earlier versions of this project, dropping columns from tables that were already selected was the main way linking lost the answer, and on every benchmark here the writer has done better with whole schemas than with narrowed ones.

1. **Score every table.** Each column is embedded once with BGE-small, from its table and column name, its description, and its value description or sample values. The question and evidence retrieve the 150 nearest columns. A table scores `s1 + 0.5·s2 + 0.25·s3`, its three best column similarities, so a table with several relevant columns beats one lucky match. It gets +0.3 if it holds a cell value the question names (+0.1 for a short single-word match; one bonus per table), and +0.2 if its name appears in the question.
2. **Seed.** The two highest-scoring tables go in first.
3. **Expand along joins.** From then on, a table joined by foreign key to any selected table gets +0.5. The tables one question needs are connected, so a neighbour of a good table is a better bet than an unconnected table that merely sounds similar. Tables on the shortest join path (up to 2 hops) come along with the table that needs them.
4. **Fill the budget.** Tables are added in priority order until the DDL budget (8,000 tokens in the test below) is spent. A table that doesn't fit is skipped, and smaller ones after it can still go in. A table that alone would take more than half the budget keeps only its retrieved columns, value-matched columns and key columns, including the columns other tables' foreign keys point at.

No step calls a model. Linking one question takes about 0.4 s on the CPU, most of it value matching.

<p align="center">
  <img src="assets/linker_walkthrough.png" width="1000" alt="The table linker's first steps on BIRD question 1040 in a 453-table schema" />
</p>

<p><em>Figure 1: The linker on BIRD dev question 1040 ("top 10 players' names whose heights are above 180, by average heading accuracy") in the 444-table version of <code>european_football_2</code>. Each row is a table in the order it was considered; the bar is its priority, split into its parts. Orange names are tables of the real database; both gold tables (<code>Player_Attributes</code>, <code>Player</code>) are in after three steps. Faded rows were skipped for budget. Drawn from <code>results/linker_trace_1040.json</code>.</em></p>

### 2.3 Value linking

The value index holds every distinct text cell of up to 64 characters (longer ones are prose, not filter values), with the table and column it sits in. The question and evidence are cut into n-grams of up to five words. Each n-gram is looked up exactly, case-insensitive, and then matched loosely (difflib ratio ≥ 0.88) against values that share its rarest word, which catches `St Marys Academy` for `St. Mary's Academy`. SQL function names and `snake_case` identifiers in BIRD's evidence are removed first, so `MAX(SUM(home_team_goal))` doesn't match a player named Max.

Value matches feed the linker's scores. With `--value-hints`, they are also listed for the writer below the schema, with their stored spelling. On the benchmarks the evidence text already names most values, which limits what this adds there.

### 2.4 Sampling, repair and grouping

The writer is Snowflake's Arctic-Text2SQL-R1-7B, Qwen2.5-Coder-7B-Instruct trained with reinforcement learning on execution rewards for text-to-SQL, served with FP8 weights. It gets the schema, the question and the evidence, and is asked to reason inside `<think>` and answer inside `<answer>`. One request returns eight samples at temperature 0.8, so the prompt is processed once. Each sample may use up to 1,536 tokens: Arctic's answers average about 485 tokens, and the rare sample that runs past 1,000 is almost always stuck repeating itself, with no `<answer>` to use.

Before anything runs, each query goes through deterministic repair. BIRD has column names like `Percent (%) Eligible Free (K-12)` that the writer often leaves unquoted, and it sometimes invents a table or column name that is close to a real one. Repair quotes the former and replaces the latter when exactly one real name matches; it also turns backtick-quoted values back into string literals. It runs before voting, so a query that only needed quoting still counts.

The harness then runs every query and groups them by the rows they return, compared as an unordered multiset, the same way BIRD scores answers. Two differently written queries with the same result count as one answer. Queries that fail to run never form a group. If all executable samples land in one group, that is the answer, after one model call. That happened on 48.6% of BIRD dev questions.

### 2.5 Revision and vote

When there are two or more groups, the reviser gets the schema, the question, and the two largest groups: each group's SQL, its vote count, its column names, its row count and its first five rows. It is asked which reading of the question the rows support, and may return either query unchanged or a corrected one. Eight samples are drawn; the largest group among those that run is the final answer. If none of them run, the writer's leading group stands.

The reviser is Qwen2.5-Coder-3B-Instruct with a LoRA adapter. Its training targets come from execution: for real disagreements on BIRD train questions, the target is the candidate that returned the gold result, unchanged, or the gold SQL when neither did.

<p align="center">
  <img src="assets/revision_example.png" width="1000" alt="Eight writer samples split into two groups returning 0 and 121; the reviser returns 121, matching gold" />
</p>

<p><em>Figure 2: BIRD dev question 537, from a run with the earlier Qwen2.5-Coder-7B writer. The writer's samples tie 4–4. Group 1 filters <code>posts.OwnerDisplayName</code>, which is empty for this user, and counts 0; group 2 joins <code>users</code> and counts 121. With both results in view, 6 of 8 revisions return 121, the gold answer. Drawn from <code>results/revision_example_537.json</code>.</em></p>

## 3. Results

### Benchmarks

| Benchmark | Questions | Reviser | Execution accuracy | Scorer |
| :--- | ---: | :--- | ---: | :--- |
| BIRD dev | 1,534 | `bird/` | **59.9%** | BIRD execution match |
| Spider 1.0 dev | 1,034 | `bird-spider1/` | **78.2%** (exact match 32.3%) | Official test-suite evaluator |
| Spider 2.0-Lite, SQLite subset | 135 | `bird/` | **14.8%** (20 of 135) | Official Spider 2.0 evaluator |

Writer Arctic-Text2SQL-R1-7B, up to 1,536 tokens per sample, one run each. Before Arctic the writer was Qwen2.5-Coder-7B-Instruct (4-bit AWQ), with the same harness and revisers:

| Benchmark | Qwen2.5-Coder-7B writer | Arctic writer |
| :--- | ---: | ---: |
| BIRD dev | 56.1% | 59.9% |
| Spider 1.0 dev | 76.2% | 78.2% |
| Spider 2.0-Lite, SQLite subset | 5.9% (8 of 135) | 14.8% (20 of 135) |

<p align="center">
  <img src="assets/bird_by_difficulty.png" width="560" alt="BIRD dev execution accuracy by difficulty for three reviser settings" />
</p>

<p><em>Figure 3: BIRD dev execution accuracy by difficulty for the earlier Qwen2.5-Coder-7B writer and for Arctic at two token limits. Reviser <code>bird/</code> in all three; one run each.</em></p>

Two runs of the same configuration scored 56.1% and 54.8% on BIRD dev, so differences under about 1.4 points are within noise. Arctic's lead over the earlier writer (+3.8 points on BIRD dev) is larger than that. Cutting Arctic's limit from 4,096 to 1,536 tokens changed nothing measurable: question by question, 90 answers became correct and 81 became wrong (McNemar p = 0.54), and Spider 2.0-Lite stayed at 20 of 135. On Spider 1.0 the official score was 79.9% at 4,096 tokens and 78.2% at 1,536 (36 questions gained, 53 lost, p = 0.09). The limit is not the cause: in both runs only 3 of 1,034 questions had a sample without an answer, so the difference is most likely run-to-run variation, which has not been measured on Spider 1.0.

The reviser's ceiling is the candidates it gets. On BIRD dev, a correct query is among the samples and revisions for 74.1% of questions, but the chosen answer is correct for 59.9%: 218 questions are lost at selection. Every final answer executes without error.

With the earlier writer, the reviser adapters compared as follows. Without an adapter, the writer revising its own samples scored 54.6% on BIRD dev, inside noise of `bird/`'s 56.1%. On Spider 1.0 the gap was larger: `bird-spider1/` scored 76.2% and `bird/` 72.0%. These comparisons have not been repeated with Arctic.

### Schema linking on 445-table schemas

`--mega` builds the test: each of the 11 BIRD dev databases (3–14 tables) is presented together with all 522 tables of the 69 BIRD train databases, 444–453 tables and 128,610–135,336 tokens of DDL in all, 8 times the writer's context. Table order is shuffled, and the distractors carry descriptions and example values like the real tables, so nothing but content tells them apart. Recall here is strict: a question counts only if every table and column in its gold SQL reaches the prompt, because a missing column can't be recovered later.

<p align="center">
  <img src="assets/recall_by_database.png" width="1000" alt="Schema-linking recall per BIRD dev database, previous linker vs table linker" />
</p>

<p><em>Figure 4: Strict recall per database, 1,534 BIRD dev questions, no model calls (<code>scripts/experiments/linker_recall.py</code>). Sorted by the table linker's recall.</em></p>

<p align="center">
  <img src="assets/linker_ablation.png" width="1000" alt="Strict recall of each linker configuration" />
</p>

<p><em>Figure 5: Strict recall by configuration, with the average DDL tokens sent to the writer.</em></p>

The table linker shows the writer every needed column for 78.4% of questions, against 35.9% for the top-25 column retrieval it replaces and 50.7% for top-100 columns at about the same prompt size. Following joins is worth 8.9 points (78.2% vs 69.3%, both with 4 seeds). Value matching adds 0.6 points and roughly quadruples linking time. Doubling the budget from 4,000 to 8,000 tokens adds 12.2 points. Recall is uneven across databases: four stay under 60%.

These recall numbers were measured before the value-matching fix described in 2.3 (SQL function names in the evidence) and the one-bonus-per-table rule; a re-measurement is pending.

The join rule was set after reading misses on the first 60 questions (`california_schools`); the wide-table, seeding and value-bonus rules after reading misses on `card_games` and `european_football_2`. The other eight databases were not inspected. End-to-end accuracy on this test (both linkers through the full pipeline) has not been measured yet.

### Speed

Three changes make the harness 3.2 times faster on the first 200 BIRD dev questions, one change at a time (`results/speed_ladder.json`):

| Setting | Questions per minute | Median time per question |
| :--- | ---: | ---: |
| No CUDA graphs, 4,096-token limit, 8 questions at a time | 8.9 | 32.5 s |
| Token limit 1,536 | 13.7 | 30.1 s |
| + CUDA graphs | 21.9 | 16.2 s |
| + 16 questions at a time (default) | 28.4 | 25.8 s |

- **Token limit.** With 4,096 tokens, about 2% of Arctic's samples ran to the limit repeating themselves, used 19% of all generated tokens, and held their question for two to four minutes. Real answers end well under 1,536.
- **CUDA graphs** are on in both servers; `EAGER=1` turns them off.
- **16 questions at a time** keeps the GPUs busy while other questions run SQL. Each question waits longer, but more finish per minute.

On full runs, BIRD dev went from 118 to 44 minutes and Spider 2.0-Lite from 36 to 17 minutes, with the accuracy above. Identical queries among the eight samples are executed once.

Two ideas measured slower here and are off by default. **Adaptive sampling** (`--adaptive-k 4`: draw four samples, stop if they agree) saves 28% of samples, but the second round adds a wait that costs more than the samples save. **N-gram speculative decoding** (`SPEC=ngram bash scripts/serve_arctic.sh`) accepted 23% of drafted tokens and halved writer throughput (1,213 to 635 tokens per second, `results/writer_throughput_arctic.jsonl`): with 64 sequences in flight the GPU is already busy.

## 4. Quick start

You need Linux, two 16 GB NVIDIA GPUs (one per model) and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/netra-ai-lab/Netra-Text2SQL.git
cd Netra-Text2SQL
uv sync
bash scripts/download_bird.sh                                       # BIRD dev -> data/bird/
uv run hf download Netra-Lab/Netra-Text2SQL-Reviser --local-dir reviser
```

Start both model servers. This loads Arctic on GPU 0 (port 8000) and the reviser on GPU 1 (port 8001), and returns when both answer:

```bash
BENCH=bird bash scripts/serve_stack.sh        # reviser/bird; BENCH=spider1 loads reviser/bird-spider1
```

Run BIRD dev. The runners' defaults match the servers above:

```bash
uv run python scripts/run_bird_dev.py --run-name my_run
```

Sampling keeps both GPUs near full load for the whole run. If a card runs hot, cap its power first, for example `sudo nvidia-smi -i 1 -pl 200`.

Results go to `eval/results/my_run/`. A stopped run resumes where it left off; `--no-resume` starts over.

> **The reviser is for non-commercial use.** Its base model is under the Qwen Research License. With `--reviser-model none`, the writer revises its own samples (54.6% on BIRD dev with the earlier writer; not measured with Arctic).

## 5. Usage

**Python.** One question against one database:

```python
from eval.harness.types import Question
from src.execution.sqlite_adapter import SQLiteExecutor
from src.llm.client import VLLMPool
from src.pipeline import make_predict_fn

writer = VLLMPool(["http://localhost:8000"], model="arctic")
reviser = VLLMPool(["http://localhost:8001"], model="reviser")  # optional
predict = make_predict_fn(writer_client=writer, reviser_client=reviser)

executor = SQLiteExecutor("data/bird/dev_20240627/dev_databases")
q = Question(qid="demo", db_id="california_schools", gold_sql="",
             question="How many active schools are there in Amador county?")
sql, n_calls, _, trace, candidates, _ = predict(q, executor)
print(sql)    # SELECT COUNT(CDSCode) FROM schools WHERE StatusType = 'Active' AND County = 'Amador'
print(trace)  # ['schema:full:3904tok', 'csc:sampled8/8:groups2:[7, 1]', 'csc:revised:7/8:changed_answer']
```

The trace records each stage: the schema decision, how the samples grouped, and what revision did.

**Large databases.** Build the column index and the value index once per database and pass `linker="table"`. Linking only runs when the DDL is over `token_budget`.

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
                          token_budget=3000)  # small, to force linking on this 3,904-token schema
sql, *_, trace, _, _ = predict(q, executor)
print(trace[0])  # schema:table_linked:2tables/60cols:~2697tok:from:3904tok
```

`link_tables_to_budget(..., explain={})` fills the dict with every score and decision, as in Figure 1.

**Command line.** Each benchmark has a runner. They share `--writer-model/--writer-urls` and `--reviser-model/--reviser-urls` (comma-separated URLs for several replicas; defaults `arctic` on port 8000 and `reviser` on port 8001), `--linker column|table`, `--value-hints`, `--token-budget`, `--max-tokens` (1,536), `--workers` (16), `--adaptive-k` (off) and `--limit`.

```bash
uv run python scripts/run_bird_dev.py --run-name bird             # BIRD dev
uv run python scripts/run_spider1_dev.py --run-name s1             # Spider 1.0 dev (serve with BENCH=spider1)
uv run python scripts/eval_spider1_official.py --run-name s1       # Spider 1.0 official score
uv run python scripts/run_spider2_lite_local.py --run-name s2      # Spider 2.0-Lite, SQLite subset
uv run python scripts/eval_spider2_lite_local.py --run-name s2     # Spider 2.0 official score
uv run python scripts/run_bird_dev.py --run-name mega --mega --linker table --token-budget 8000
```

> **Spider 1.0's in-loop score is not the official one.** The official evaluator runs each query on 20–30 perturbed copies of the database and scores lower.

The earlier writer is still available: `GPU=0 bash scripts/serve_writer.sh` in place of `scripts/serve_arctic.sh`, then `--writer-model writer-base --max-tokens 1024`.

The measurement scripts in `scripts/experiments/` need no model unless noted: `linker_recall.py` (Figures 4–5), `linker_trace.py` (Figure 1), `value_linking_precheck.py` (how many wrong answers miss a value the index could supply), `adaptive_sampling_sim.py` (what stopping after k agreeing samples would cost) and `writer_throughput.py` (needs the writer). `assets/make_figures.py` redraws every figure here from `results/`.

## 6. Install

```bash
uv sync                                                  # runtime, including vLLM
uv sync --extra dev                                      # + pytest, ruff
uv run --extra dev pytest tests/                         # no GPU or data needed
uv run --with matplotlib python assets/make_figures.py   # figures
```

`scripts/download_bird_train.sh` fetches BIRD train, which `--mega` needs; `scripts/download_spider1.sh` fetches Spider 1.0.

## 7. Limitations

- **SQLite only.** There is no introspection for Snowflake, Postgres or other engines, and table names aren't schema-qualified.
- **Joins have to be declared.** The linker follows foreign keys. A warehouse without them loses that rule, worth 8.9 points of recall here, unless joins are inferred first.
- **The distractors come from other domains.** A single database with many look-alike tables (`account`, `account_hist`, `account_snapshot`) hasn't been tested and is likely harder.
- **Some databases stay hard.** On the 445-table test, recall is 25% on debit_card_specializing, 42% on financial, 53% on student_club and 57% on european_football_2.
- **Descriptions matter.** Column retrieval reads names and descriptions; databases without descriptions haven't been tested.
- **The value index stores cell text.** Leave columns with personal data out of it on sensitive databases.
- **The reviser is non-commercial** (Qwen Research License), and its BIRD gain is within run-to-run noise.

## 8. Licensing

This repository is released under the Apache License 2.0 (see [LICENSE](LICENSE)).
- **Writer:** [Snowflake/Arctic-Text2SQL-R1-7B](https://huggingface.co/Snowflake/Arctic-Text2SQL-R1-7B), Apache-2.0, derived from Qwen2.5-Coder-7B-Instruct (Apache-2.0). The earlier writer, Qwen2.5-Coder-7B-Instruct-AWQ, is also Apache-2.0.
- **Reviser:** [Netra-Lab/Netra-Text2SQL-Reviser](https://huggingface.co/Netra-Lab/Netra-Text2SQL-Reviser) is built with Qwen and derives from Qwen2.5-Coder-3B-Instruct, so it is under the **Qwen Research License, for non-commercial use**. Its card source is [docs/REVISER_MODEL_CARD.md](docs/REVISER_MODEL_CARD.md).
- **Evaluators:** `eval/vendor/` is [taoyds/test-suite-sql-eval](https://github.com/taoyds/test-suite-sql-eval), Apache-2.0 ([LICENSE](eval/vendor/LICENSE)). `eval/vendor/spider2_lite/` and `eval/vendor/spider2_snow/` come from [xlang-ai/Spider2](https://github.com/xlang-ai/Spider2), MIT.
- **Data:** BIRD and Spider 1.0 are CC BY-SA 4.0 and are downloaded separately.

## References

1. **CSC-SQL: Corrective Self-Consistency in Text-to-SQL**  
   arXiv:2505.13271. Sampling, grouping by result, and merge-revision.
2. **APEX-SQL: Talking to the Data via Agentic Exploration for Text-to-SQL**  
   KDD 2026. Schema-linking recall as the measure; table-level pruning.
3. **LitE-SQL: A Lightweight and Efficient Text-to-SQL Framework with Vector-based Schema Linking and Execution-Guided Self-Correction**  
   arXiv:2602.16720. Column retrieval for schema linking, the `--linker column` path.
4. **Text-to-SQL based on Large Language Models and Database Keyword Search**  
   arXiv:2501.13594. Matching question keywords to stored values, and joining over the foreign-key graph.
5. **Arctic-Text2SQL-R1: Simple Rewards, Strong Reasoning in Text-to-SQL**  
   arXiv:2505.20315. The writer model.
