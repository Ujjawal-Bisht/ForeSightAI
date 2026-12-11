# ForeSightAI for Windows desktop

Import your own customer reviews and proposed changes to run a local impact assessment. The desktop edition uses separate per-user storage under %LOCALAPPDATA%\ForeSightAI. It starts an IPv4 loopback-only database, model, worker, and web server. The dedicated window uses a bundled WebView2 runtime. No Gemini key, remote PostgreSQL connection, external assets, or runtime model downloads are used.

## Prepare an offline bundle

On a connected Windows build machine, install the .NET 10 SDK and stage these assets. Keep hashes, redistribution notices, and the exact version of each component in the licenses directory. Match the pgvector DLL to the PostgreSQL major version and x64 binary build.

| Folder | Contents |
|---|---|
| python | x64 Python 3.12 embeddable runtime. Run Prepare-OfflinePython.ps1 with a complete, hash-pinned lock file and matching Windows CPU wheels. |
| postgres | PostgreSQL x64 runtime (bin, lib, and share) with matching pgvector. Copy only binaries and support files. Exclude all existing database directories. |
| llama | Windows x64 CPU build of llama.cpp with llama-server.exe and companion DLLs. |
| webview2 | Extracted x64 Fixed Version WebView2 Runtime with msedgewebview2.exe at its root. |
| models | Qwen3 4B Q4_K_M GGUF as qwen3-4b-q4-k-m.gguf, and the complete MiniLM-L6-v2 model under all-MiniLM-L6-v2. |
| crt | Optional app-local Visual C++ redistributable DLLs from the licensed Visual Studio redistribution directory. |
| licenses | License and provenance files for every staged runtime, wheel, binary and model. |

Use the official [PostgreSQL Windows binaries](https://www.postgresql.org/download/windows/), [pgvector build instructions](https://github.com/pgvector/pgvector#windows), [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases), [WebView2 Fixed Version runtime](https://developer.microsoft.com/microsoft-edge/webview2/#download-section), [Qwen GGUF](https://huggingface.co/Qwen/Qwen3-4B-GGUF), and [MiniLM files](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2).

    .\desktop\Build-OfflineBundle.ps1 -Assets C:\staged-runtime -Output C:\release

The ZIP includes a file manifest. Publish the ZIP's SHA-256 checksum alongside it from a trusted location. Transfer the ZIP to the offline PC, verify the checksum, extract it, and run Install-ForeSightAI.ps1. Open **ForeSightAI** from the Start menu. The per-user installer requires no administrator access. Updates install side by side and keep the user profile. Use a Windows 11 x64 machine and qualify each runtime bundle on a clean machine before sharing it.

## Run an assessment

1. Import reviews as CSV, XLSX, JSON or JSONL. Map the text and rating columns if needed. The three project demo JSON arrays match the default fields.
2. Upload a DOCX, text-based PDF or TXT proposal. Review and edit the suggested changes.
3. Analyze up to 200 rating-balanced reviews first, or run a resumable full analysis.
4. Run the assessment and export the printable HTML report if needed.

Pause, resume, or cancel processing from the project page. A running job responds after its current local operation finishes. Resume retains saved checkpoints. Cancel ends the job and keeps the project and any completed reports. To remove the project's imported data and saved reports, open **Delete project** and confirm. Pause or cancel any running job before deleting its project.

The report separates review excerpts from model-generated reactions. The release recommendation is the most cautious of the individual change recommendations. It does not estimate interactions between changes or represent measured deployment outcomes.

## Verification

    .\.venv\Scripts\python.exe backend/manage.py test foreSightAI.desktop --settings=foreSightAI.desktop_test_settings

The integration suite uses isolated storage and deterministic model stubs. Release qualification additionally requires testing an installed bundle with internet access blocked, exercising imports and a full report with the actual local models, and testing restart and project deletion. CPU latency depends on machine and corpus size.

Run the real-model smoke check from the repository using the unpacked release folder:

    .\.venv\Scripts\python.exe desktop/Smoke-OfflineBundle.py dist/ForeSightAI-Offline-0.1.0-win-x64

It starts local runtimes with a disposable database, imports synthetic reviews and a proposal, and verifies the generated report over loopback.
