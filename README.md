# VeriCore

VeriCore is a verification-driven AI math tutor prototype. It combines Groq-generated tutor responses with symbolic computation and answer validation using SymPy.

The project now has a FastAPI tutor endpoint alongside its existing benchmark scripts. The HTML frontend is an empty placeholder; browser integration and persistent user sessions are not implemented yet.

## Progress checkpoint — 11 December 2026

Today the project moved from saved benchmark verification toward answering user questions:

- Made benchmark generation and scoring scripts safe to import by moving execution behind `main()` guards.
- Added `ENABLE_BENCHMARKS`, disabled by default. Normal API startup skips benchmark datasets and does not register `/verify`.
- Connected optional `/verify` to the matching advanced-integral dataset and saved responses, preserving benchmark recovery.
- Added `SolveRequest` and `POST /solve` for a user's question.
- Connected the mathematical engine and added an early response when it cannot compute a reference.
- Added `Services/prompt_router.py` to build explanation prompts using the question and reference answer.
- Connected Groq's text stream, combined its chunks, parsed JSON, and handled malformed output.
- Passed parsed model output to `validate_solution` and added a separate response for invalid mathematical output.
- Kept rejected model output and the reference in the API response for debugging. The planned frontend will display the error and reference answer instead of the rejected explanation.
- Disabled automatic editor suggestions and formatting in this workspace to support hands-on learning.

The work was developed incrementally: request model, echo endpoint, mathematical reference, prompt, model output, parsing, then validation. Each stage was reviewed before adding the next connection. This is a development checkpoint, not a finished user-facing tutor.

## Current request workflow

```mermaid
flowchart TD
    Request[User question via POST /solve] --> Reference[Compute mathematical reference]
    Reference -->|Unverified| Stop[Return verification unavailable message]
    Reference -->|Computed| Prompt[Build tutor prompt]
    Prompt --> Groq[Groq via stream_tutor]
    Groq --> Join[Join text chunks and parse JSON]
    Join -->|Malformed JSON| ParseError[Return invalid response message]
    Join -->|Parsed| Validate[Validate answer and supported steps]
    Validate -->|Invalid| Debug[Return debugging details and reference]
    Validate -->|Other verdict| Result[Return model output and verification]
```

Groq streams internally, but `/solve` currently collects the entire response before returning JSON. It does not stream to the browser. The HTML page is not yet served or connected.

Benchmark processing remains a separate, manually invoked path:

`Dataset generator → dataset → Groq benchmark runner → saved responses → scorer + mathematical engine → scores and metrics`

The environment flag controls the API's benchmark route. It does not prevent explicitly running benchmark commands.

## Architecture

![VeriCore architecture: current prototype and recommended design](architecture_flowchart.svg)

The diagram and [Software architecture](SOFTWARE_ARCHITECTURE.md) document the earlier script-driven prototype and proposed design. They predate this API checkpoint; the workflow above describes the current request path.

| Component | Purpose |
| --- | --- |
| `Mathematical_Vericore.py` | Normalize mathematical input, compute answers, and validate solutions using SymPy. |
| `Services/Load_Model.py` | Configure the Groq client and stream tutor responses. |
| `Services/problemTypeDetector.py` | Classify questions and detect follow-up phrases. |
| `api.py` | Accept user questions and optionally verify saved benchmark responses. |
| `Services/prompt_router.py` | Build structured tutor explanation prompts. |
| `Frontend/VeriCore_Assistant.html` | Empty placeholder for the next frontend milestone. |
| `benchmarks/` | Generate model responses, score saved results, and store datasets and metrics. |
| `groq_smoke_test.py` | Check live Groq API connectivity. |

## Local setup

Use Python 3.10 or newer. From the project root in PowerShell:

```powershell
.\setup_windows.ps1
```

Create a local `.env` file containing your own credentials:

```dotenv
GROQ_API_KEY=your_api_key_here
# Optional model override:
GROQ_MODEL=openai/gpt-oss-120b
```

The `.env` file, virtual environments, and Python caches are excluded from Git. See [Local setup](LOCAL_SETUP.md) for interpreter selection and PowerShell setup details.

Check the math engine without calling the model:

```powershell
.\.venv\Scripts\python.exe -c "from Mathematical_Vericore import compute_ground_truth; print(compute_ground_truth('2 + 2'))"
```

## Running the API and benchmarks

### Start the tutor API

After installing `requirements.txt` into your selected Python environment, run:

```powershell
$env:ENABLE_BENCHMARKS = "false"
python -m uvicorn api:app --reload
```

Open `http://127.0.0.1:8000/docs` and try `POST /solve` with:

```json
{"question": "2*x + 3 = 7"}
```

Solvable requests call Groq and require `GROQ_API_KEY`. Unsupported input returns before the model call. No benchmark result files are written by `/solve`.

### Recover benchmark mode

Stop the server, set the flag, and restart:

```powershell
$env:ENABLE_BENCHMARKS = "true"
python -m uvicorn api:app --reload
```

`POST /verify` now accepts a `case_id` from `benchmarks/advanced_integral_checks.json` and reads `advanced_integral_checks_responses.jsonl`. It verifies saved responses without calling Groq. Set the flag back to `false` and restart to disable it.

To score the saved advanced-integral responses manually:

```powershell
python benchmarks/score_high_school.py --cases advanced_integral_checks.json --responses advanced_integral_checks_responses.jsonl --output-prefix advanced_integral_checks
```

This command writes scores and metrics. To generate new model responses, explicitly run the benchmark runner; use a separate output file for a new experiment:

```powershell
python benchmarks/run_benchMarks.py --cases advanced_integral_checks.json --output advanced_integral_checks_new_responses.jsonl
```

Generate responses for the small dataset (requires Groq API access):

```powershell
.\.venv\Scripts\python.exe .\benchmarks\run_benchMarks.py --cases cases.json
```

Generate and score the preserved original high-school dataset:

```powershell
.\.venv\Scripts\python.exe .\benchmarks\run_benchMarks.py --cases high_school_100_original.json
.\.venv\Scripts\python.exe .\benchmarks\score_high_school.py --cases high_school_100_original.json --responses high_school_100_original_responses.jsonl --output-prefix high_school_100_original
```

Scoring reads saved responses and does not call the model. The original high-school dataset contains 100 synthetic questions across ten algebra and arithmetic topics; it does not represent the full curriculum. The legacy filename `high_school_100.json` currently holds integral cases, so use explicit matching filenames rather than relying on the scorer defaults. See [Benchmark details](benchmarks/HIGH_SCHOOL_BENCHMARK.md) for the original suite's scope and scoring limitations.

## Current limitations

Checkpoint validation: all 19 existing mathematical validation/substitution tests passed with `python -m unittest discover -s tests -v`. Additional in-process API checks passed for benchmark mode off/on, matching dataset responses, correct and incorrect model answers, malformed JSON, unsupported questions, and missing input. Model responses were simulated; no live Groq calls were made for these checks.

This is a development prototype. Structured equation transitions can affect the validation decision, but a correct final answer does not guarantee every explanation step is verified. Inspect `steps_status` separately.

Remaining work:

- Build and serve the HTML frontend, then connect its form to `/solve`.
- Make response fields consistent across success, unsupported input, malformed output, and mathematical rejection. The mathematical rejection branch still needs the detailed `verification` object.
- Handle Groq connection failures, timeouts, and missing credentials cleanly.
- Validate empty input and handle special solution sets explicitly in prompts.
- Support advanced-integral user input: benchmark verification supplies structured integral data, while `/solve` currently passes only the question text to the engine.
- Verify a live Groq request and the full browser flow. Earlier API checks used simulated model responses; they do not prove live provider behavior.
- Add conversation history and browser streaming later.

Diagnostic fields returned by the API remain visible in browser developer tools even when the future interface hides them.
