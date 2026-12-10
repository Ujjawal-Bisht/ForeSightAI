# ForeSightAI

ForeSightAI is a data-driven AI project focused on software review simulation, data processing, embedding-based feature extraction, and evaluation workflows. The repository is organized to support experimentation, backend services, and modular ML/data engineering components.

## Repository Structure

```text
ForeSightAI/
├── .env
├── .env.example
├── .gitignore
├── .github/
│   └── workflows/
│       └── .gitkeep
├── backend/
│   ├── db.sqlite3
│   ├── manage.py
│   └── foreSightAI/
│       ├── __init__.py
│       ├── asgi.py
│       ├── settings.py
│       ├── urls.py
│       ├── wsgi.py
│       └── __pycache__/
├── config/
│   └── config.yaml
├── data/
│   ├── demo/
│   │   ├── dataset_12k.json
│   │   ├── dataset_25k.json
│   │   └── dataset_50k.json
│   ├── processed/
│   │   ├── .gitkeep
│   │   └── software_clean.jsonl
│   └── raw/
│       ├── .gitkeep
│       └── Software.jsonl
├── docs/
│   ├── architecture.md
│   ├── design.md
│   ├── memory.md
│   ├── PRD.md
│   ├── rules.md
│   └── tasks.md
├── logs/
├── notebooks/
│   ├── break_dataset.ipynb
│   ├── trials.ipynb
│   └── ingestion/
│       ├── 01_data_exploration.ipynb
│       ├── 02_data_preprocessing.ipynb
│       ├── 03_pipeline_validation.ipynb
│       └── 04_optimizing_workflow.ipynb
├── prompts/
├── reports/
│   ├── 01_data_exploration_report.md
│   └── 02_data_preprocessing_report.md
├── src/
│   └── foresightai/
│       ├── __init__.py
│       ├── __pycache__/
│       ├── config/
│       │   ├── __init__.py
│       │   ├── configuration.py
│       │   └── __pycache__/
│       ├── constants/
│       │   └── __init__.py
│       ├── database/
│       │   ├── __init__.py
│       │   ├── connection.py
│       │   ├── __pycache__/
│       │   └── repositories/
│       │       ├── __init__.py
│       │       ├── review_hash_repository.py
│       │       └── __pycache__/
│       ├── feature_extraction/
│       │   ├── __init__.py
│       │   ├── embeddings.py
│       │   ├── llm_extractor.py
│       │   └── __pycache__/
│       ├── ingestion/
│       │   ├── __init__.py
│       │   ├── preprocessing.py
│       │   └── __pycache__/
│       ├── personas/
│       │   ├── __init__.py
│       │   ├── clustering.py
│       │   └── __pycache__/
│       ├── pipeline/
│       │   └── __init__.py
│       ├── simulation/
│       │   ├── __init__.py
│       │   ├── agents.py
│       │   ├── orchestrator.py
│       │   └── __pycache__/
│       ├── utils/
│       │   ├── __init__.py
│       │   ├── common.py
│       │   ├── logger.py
│       │   └── __pycache__/
│       ├── validation/
│       │   ├── __init__.py
│       │   ├── evaluator.py
│       │   └── __pycache__/
│       └── foresightai.egg-info/
│           ├── dependency_links.txt
│           ├── PKG-INFO
│           ├── requires.txt
│           ├── SOURCES.txt
│           └── top_level.txt
├── checklist.md
├── params.yaml
├── README.md
├── requirements.txt
├── setup.py
├── template.py
└── .venv/
```

## Project Areas

- Backend: Django-based application under `backend/`
- Core source code: Python modules under `src/foresightai/`
- Data assets: raw, processed, and demo datasets under `data/`
- Documentation: product and technical specs under `docs/`
- Notebooks: experimentation and pipeline notebooks under `notebooks/`
- Reports: analysis summaries and validation reports under `reports/`

## Notes

The repository is organized for experimentation, preprocessing, simulation, and evaluation, with supporting backend and documentation files for project delivery.

## Simulation API

Run from the project root with PostgreSQL and the review-feature tables configured. The worker uses the bundled pilot persona report and Gemini 3.5 Flash-Lite by default. Set `SIMULATION_PERSONA_REPORT` or `SIMULATION_MODEL` in `.env` to change either. Configure `GEMINI_API_KEY` before starting a worker that will process real jobs.

```powershell
.\.venv\Scripts\python.exe backend/manage.py migrate
.\.venv\Scripts\python.exe backend/manage.py runserver
```

In a second terminal, start the worker.

```powershell
.\.venv\Scripts\python.exe backend/manage.py run_simulation_worker
```

Use `--once` to process at most one queued job. While polling, the worker marks abandoned jobs failed after `SIMULATION_MAX_RUN_SECONDS`, which defaults to 1800.

An operator can provision a token for an existing Django user with `backend/manage.py drf_create_token <username>`. Put the token in the `Authorization: Token <token>` header. In the example below, assign it to `$foresightToken` before running the requests. Use HTTPS outside localhost. Django sessions also work with the usual CSRF checks.

```powershell
$foresightHeaders = @{ Authorization = "Token $foresightToken" }
$foresightJob = Invoke-RestMethod -Method Post `
  -Uri 'http://127.0.0.1:8000/api/v1/simulations/' `
  -Headers $foresightHeaders -ContentType 'application/json' `
  -Body (@{ change = 'Reduce application startup time from eight seconds to three.' } | ConvertTo-Json)
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/simulations/$($foresightJob.id)/" `
  -Headers $foresightHeaders
```

Submission returns HTTP 202 and a `Location` header. The status endpoint returns `queued`, `running`, `succeeded`, or `failed`. A successful response includes the report in `result`. A failed response includes a safe `error` code and message. Only the owner can retrieve the job. The legacy submission route is `POST /api/simulate/`.

Run API tests with a disposable database and a stubbed provider.

```powershell
.\.venv\Scripts\python.exe backend/manage.py test foreSightAI.api --settings=foreSightAI.settings_for_tests
```

## Regression tests

From the project root, run the research and PostgreSQL regressions, then the Django API suite.

```powershell
.\.venv\Scripts\python.exe -m pytest -m 'not live_api'
.\.venv\Scripts\python.exe backend/manage.py test foreSightAI.api --settings=foreSightAI.settings_for_tests
```

The research suite uses the configured PostgreSQL instance, the cleaned Software dataset at `data/processed/software_clean.jsonl`, and the MiniLM embedding model. The Django API suite uses a disposable database and exercises localhost HTTP with a stubbed provider.

## Offline Windows desktop

The personal desktop edition imports a project’s own reviews and proposal documents and runs the assessment entirely with local services. See [the desktop build and installation guide](desktop/README.md) for the Windows bundle, file formats, and verification commands.
