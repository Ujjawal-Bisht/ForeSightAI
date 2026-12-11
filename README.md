# ForeSightAI

Assess how customers may react to proposed software changes before release, using their reviews and a local AI model.

## 1. Project Overview

ForeSightAI helps product managers, QA teams, and developers decide which changes to ship, revise, or hold. Import rated customer reviews and a proposed-change document, confirm the changes you want to assess, and review a report that connects simulated customer reactions to excerpts from the imported reviews.

The Windows desktop app runs on one PC with bundled models and local storage. The repository also includes a separate Django simulation API and research pipeline that use Gemini.

## 2. Features

- Import customer reviews from CSV, XLSX, JSON, or JSONL. Map custom column names and review duplicate and rejected row counts.
- Extract proposed changes from DOCX, text-based PDF, or TXT and edit them before assessment.
- Start with a rating-balanced sample of up to 200 reviews or analyze all imported reviews, up to 50,000 per project.
- Pause, resume, or cancel processing. Running jobs respond after their current local operation finishes.
- View per-change recommendations, persona reactions, evidence coverage, and cited review excerpts. Export the assessment as printable HTML.
- Store reviews and reports per project. Delete a project and its saved data after confirmation.

## 3. Demo / Screenshots

Try the synthetic reviews and startup-time proposal in [Usage](#8-usage). The workflow takes you from **New project** to **Activity and reports** and then to the exportable assessment.

### Demo 1

![Demo screenshot 1](demo/demo-screenshot-1.png)


### Demo 2

![Demo screenshot 2](demo/demo-screenshot-2.png)


See the [saved startup-time simulation](reports/startup_time_simulation.json) for an example from the research pipeline and the [validation pilot](reports/validation_pilot.md) for historical evaluation results.

## 4. Architecture / Workflow

```mermaid
flowchart TD
    A[Import rated reviews and a change proposal] --> B[Validate reviews and extract proposed changes]
    B --> C[Confirm or edit the proposed changes]
    B --> D[Analyze a review sample or the full import]
    D --> E[Extract review features, embed reviews, and build personas]
    C --> F[Match evidence and simulate reactions]
    E --> F
    F --> G[Generate per-change recommendations and export the report]
```

The WPF launcher opens the desktop UI in WebView2 and starts Django, an analysis worker, PostgreSQL, and llama.cpp on the same PC. These services communicate over loopback. The worker uses Qwen3 for language tasks, MiniLM for review embeddings, and K-means to group reviews into three personas. The release recommendation takes the most cautious recommendation across individual changes. Use the report as decision support alongside QA and product judgment.

## 5. Tech Stack

| Area | Technologies |
| --- | --- |
| Windows UI | C#, .NET 10, WPF, WebView2 |
| Backend | Python 3.12, Django, Django REST Framework, Waitress |
| Storage and migrations | PostgreSQL, pgvector, Django migrations, SQLAlchemy, Alembic |
| Desktop analysis | CPU-only llama.cpp, Qwen3 4B, MiniLM-L6-v2, scikit-learn |
| Imports | openpyxl, python-docx, pypdf |
| Optional research/API inference | Gemini |

## 6. Installation

### Offline Windows desktop

Use a Windows 11 x64 PC. If the unpacked bundle is already in the repo's `dist/` folder, you can launch it directly from VS Code using the command in [Usage](#8-usage).

To install a build from a ZIP, verify its SHA-256 against the supplied checksum, extract it, open PowerShell in the folder containing the installer, and run:

```powershell
.\Install-ForeSightAI.ps1
```

Open **ForeSightAI** from the Windows Start menu. The bundle includes the model files and runtimes. To build it from source, follow the [desktop build guide](desktop/README.md). An existing ZIP contains the version it was built from. Use a build containing the current source for the latest project controls.

### Source setup for developers

From the repository root on Windows, with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

The optional server also needs a PostgreSQL database and role, with pgvector available on the server. Running the desktop tests from source uses a temporary SQLite database.

## 7. Environment Variables

The offline desktop launcher configures its own local services and stores the workspace under `%LOCALAPPDATA%\ForeSightAI`. It requires no `.env` file or API key.

For the optional server and research workflows, copy [`.env.example`](.env.example) to `.env` and set the following values:

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS` | Django secret key, debug mode, and comma-separated allowed hosts |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection |
| `GEMINI_API_KEY` | Gemini credentials for live simulation and feature extraction |
| `PERSONA_K_MIN`, `PERSONA_K_MAX` | Persona count bounds for the research pipeline |
| `SIMULATION_PERSONA_REPORT` | Optional path to the simulation worker's persona report |
| `SIMULATION_MODEL` | Optional model override for the simulation worker |
| `SIMULATION_MAX_RUN_SECONDS` | Time before an abandoned job is marked failed. Defaults to 1,800 seconds. |

## 8. Usage

### Run the desktop app from VS Code

1. Open the repository in VS Code. In its PowerShell terminal, run the unpacked build from the repository root:

   ```powershell
   .\dist\ForeSightAI-Offline-0.1.0-win-x64\ForeSightAI.exe
   ```

2. Wait for the ForeSightAI window to open. If you need test inputs, run these commands in the terminal to create two synthetic files in your Windows temporary folder:

   ```powershell
   $demoFolder = Join-Path $env:TEMP 'ForeSightAI-demo'
   New-Item -ItemType Directory -Path $demoFolder -Force | Out-Null
   @'
   text,rating
   Startup takes too long every morning,2
   I wait several seconds before the app opens,1
   Crash recovery restored my unfinished work,5
   The app saved my changes after a crash,4
   The subscription price is fair for my team,4
   Our small team needs a cheaper plan,3
   '@ | Set-Content -Encoding ascii (Join-Path $demoFolder 'reviews.csv')
   'Reduce application startup time from eight seconds to three.' |
     Set-Content -Encoding ascii (Join-Path $demoFolder 'proposal.txt')
   Write-Output $demoFolder
   ```

3. Under **New project**, enter a name, select both files, and click **Import project**. For your own CSV, use `text` and `rating` headers or open **Map review columns**. The importer needs at least four distinct, valid reviews with ratings from 1 to 5.
4. Wait for the proposal to be read. Review the extracted text under **Confirm proposed changes**, edit it if needed, and click **Save changes**.
5. Click **Analyze up to 200 reviews**. Use **Analyze all reviews** to process the full import. Follow progress on the project page, where you can also pause, resume, or cancel the job.
6. Click **Run assessment**. When it finishes, click **Open report** under **Activity and reports**, then **Export printable HTML** to save a copy.

To remove the project's reviews and saved reports, open **Delete project** on the project page and confirm. Pause or cancel running work first.

### Run the optional simulation API

1. Follow [source setup](#6-installation), configure your server database in `.env`, and use a persona report that corresponds to feature rows in that database. Running the server with an empty database lets you start the service, but meaningful simulations require matching review features.
2. From the repository root, apply both sets of migrations, create a Django user and token, and start the server:

   ```powershell
   .\.venv\Scripts\python.exe -m alembic upgrade head
   .\.venv\Scripts\python.exe backend/manage.py migrate
   .\.venv\Scripts\python.exe backend/manage.py createsuperuser
   $username = Read-Host 'Django username'
   .\.venv\Scripts\python.exe backend/manage.py drf_create_token $username
   .\.venv\Scripts\python.exe backend/manage.py runserver
   ```

   Enter the Django username you created when prompted.
3. In a second terminal at the repository root, start the worker:

   ```powershell
   .\.venv\Scripts\python.exe backend/manage.py run_simulation_worker
   ```

   Use `--once` to process at most one queued job.
4. In a third terminal, submit and check a job. When prompted, enter the token from step 2:

   ```powershell
   $token = Read-Host 'Django API token'
   $headers = @{ Authorization = "Token $token" }
   $api = 'http://127.0.0.1:8000/api/v1/simulations/'
   $body = @{ change = 'Reduce application startup time from eight seconds to three.' } | ConvertTo-Json
   $job = Invoke-RestMethod -Method Post -Uri $api -Headers $headers -ContentType 'application/json' -Body $body
   Invoke-RestMethod -Uri "$api$($job.id)/" -Headers $headers
   ```

   Submission returns HTTP 202. Repeat the last command to check the status. A successful job includes its report in `result`.

## 9. Project Structure

```text
ForeSightAI/
|-- backend/foreSightAI/desktop/  # Desktop screens, project storage, and local jobs
|-- backend/foreSightAI/api/      # Authenticated simulation API
|-- desktop/                     # WPF launcher, packaging, and Windows installation guide
|-- src/foresightai/              # Ingestion, feature extraction, personas, and simulation
|-- migrations/                   # Alembic migrations for the research and server database
|-- prompts/                      # Prompt templates
|-- notebooks/                    # Data exploration and pipeline experiments
|-- reports/                      # Saved simulations and validation results
|-- tests/                        # Shared pipeline unit and integration tests
`-- .env.example                 # Optional server and research configuration
```

## 10. Example Query & Output

**Proposed change** — Reduce application startup time from eight seconds to three.

This abbreviated result comes from the [saved research simulation](reports/startup_time_simulation.json):

```text
Change type: performance
Affected aspect: startup time
Directly matching reviews: 0
Recommendation: Revise
```

The desktop report also shows the analyzed review count, source labels for changes, and supporting excerpts when evidence is available. Results depend on the reviews and model used.

## 11. Future Improvements

- Verify installation and the full desktop workflow on a clean Windows PC with internet access blocked.
- Benchmark CPU processing time on larger review sets and improve progress estimates.
- Evaluate recommendations against more historical releases and measure how they change across review samples.

## 12. Contributing

Open an issue or pull request with reproduction steps, expected behavior, and the checks you ran. Use synthetic reviews in fixtures and bug reports.

From the repository root, run the desktop and API tests:

```powershell
.\.venv\Scripts\python.exe backend/manage.py test foreSightAI.desktop --settings=foreSightAI.desktop_test_settings
.\.venv\Scripts\python.exe backend/manage.py test foreSightAI.api --settings=foreSightAI.settings_for_tests
```

Run `python -m pytest -m "not live_api"` in the virtual environment for shared pipeline regressions. Some tests require a configured PostgreSQL database, the cleaned Software dataset, and MiniLM.

## 13. License

This project is licensed under the [MIT License](LICENSE).

## 14. Author

Ujjawal Bisht

GitHub: https://github.com/Ujjawal-Bisht

LinkedIn: https://linkedin.com/in/ujjawal-bisht
