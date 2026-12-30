# Alumnx AI Assistant

A WhatsApp-style web assistant that answers grounded Alumnx program questions, extracts resume profiles, recommends live jobs through Alumnx Jobs MCP, and presents feedback and usage analytics.

## Run locally

Use Python 3.11 or 3.12 and Node.js 22 or newer. In Windows PowerShell, run these commands in the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

For live job search, sign in to [Alumnx Jobs](https://alumnx.com/jobs), select **Connect through MCP** and put your private link in `ALUMNX_MCP_URL` in `.env`. For the competition, set `GEMINI_FDE_TALENT_HUNT_KEY` in the same private file. Restart the server after changing settings.

```powershell
.\.venv\Scripts\python.exe -m scripts.import_kb
npm.cmd run build
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). No login is required. On macOS or Linux use `python3` to create the environment, `.venv/bin/python` in place of the Windows interpreter path, `npm` for Node commands and `cp -n .env.example .env` for the copy step.

Run the import again to refresh the [official knowledge base](https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/edit?usp=sharing). If Google export fails, download a UTF-8 text copy of that document and run `python -m scripts.import_kb path/to/knowledge.txt` in the virtual environment. A failed refresh preserves the existing copy.

## Try it

1. Select **Explore programs**, open the sources, rate a reply and reload. Ask “How much does the second one cost?” to check memory.
2. Ask about an unlisted detail. Open the reply's token count, then **Usage** for conversation totals.
3. Select **Find jobs**, search for “AI Engineer” and check the original listing links.
4. Choose **New chat → Review résumé → Try a fictional résumé**. Check the profile, then choose **Find jobs matching my résumé**. You can also use your own PDF or DOCX up to 5 MB. PDFs require selectable text and have a 20-page limit.
5. Check the separate human ratings and AI estimates in **Analytics**. Expand a conversation for details.

See the [architecture PDF](docs/architecture.pdf), [presentation script](docs/demo.md) and [fictional Word résumé](examples/fictional-resume.docx).

## Architecture

![Alumnx agent and tools](docs/architecture.png)

- **Grounding.** FastAPI resolves follow-ups from chat history. The server retrieves supporting passages locally and can use Gemini to select evidence IDs. It renders excerpts and citations from the document and flags unsupported questions. The separately labelled participant guide supplies Talent Hunt rules.
- **Privacy.** The server parses attachments in memory and discards the file. The derived professional profile stays in the chat. Only matching requests send that profile to Alumnx Jobs. Keyword searches send terms and an optional location. Keep contact details out of chat.
- **Job search.** The MCP client allows only `search_jobs_by_keyword` and `search_jobs_by_resume`. It filters by location, removes duplicate links and retains portal HTTPS URLs. Fit weights documented skills at 60 points, experience at 25 and education at 15. Criteria absent from a listing are excluded and the result is rescaled to 100. Missing résumé evidence earns no credit. Skill match separately measures coverage of listed skills.
- **Feedback.** Gemini can assess sentiment signals from the current exchange. A local Naive Bayes classifier trained on synthetic examples handles offline, sensitive, job and résumé turns. Each human rating replaces the estimate in dashboard counts. Removing the rating restores the estimate.
- **Costs.** The server estimates USD cost per stage from uncached inputs, cached inputs and outputs including reasoning, using separate per-million rates. Missing usage or price data shows as unknown. Local work consumes zero model tokens. Check [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) when changing model or rates.

## Talent Hunt gateway

The backend follows the [Alumnx instructions](https://github.com/alumnx-ai-labs/fde-talent-hunt-key-instructions). The Google Gen AI SDK uses the fixed base URL `https://fde-talent-hunt-geminikeys.onrender.com` for the hunt key. It defaults to `gemini-3.5-flash-lite`. The other allowed models are `gemini-3.1-flash-lite`, `gemini-3.6-flash` and `gemini-4-hydrogen`. A failed hunt request falls back to local processing. It never switches to direct Google credentials.

**Privacy.** Organizers log requests and replies. The hunt prompts contain fixed topic or sentiment labels, candidate numbers and limited signals such as a repeated question or previous rating. The server maps selections back to the original passages locally. Raw messages, chat transcripts, contact details, source excerpts, job descriptions and résumé files stay out of these prompts. Unknown vocabulary and sensitive inputs use local analysis. The gateway receives text only. Local retrieval needs no embedding calls.

**Usage.** Open **Personal workspace → Refresh** to query the shared balance. An eligible chat request also checks the balance before generation, reusing a recent check for up to one minute. The server reads the official `/v1/usage` endpoint and returns only quota and status fields. **Usage** shows estimated costs for your chat alongside the last confirmed shared USD balance. The balance includes activity from other clients using this key and can lag the current reply. The official monthly allowance is ₹50, reported as $0.55. The local month changes on the first at 00:00 UTC because the guide specifies no timezone. A new balance check confirms credit before calls resume.

**Limits.** All workers sharing one database and key reserve at most 30 requests per rolling minute, including balance reads. Keep a single shared database when scaling. Each generation reserves an estimated cost before the request. The SDK sends at most 200,000 bytes of JSON and requests at most 1,024 output tokens including reasoning, within the 4,096 limit. Automatic retries are disabled. A rate limit or service failure pauses calls for a minute. A depleted balance pauses generation until monthly reset. Check the emailed key for a 401 and the configured model for an unknown-model response. Do not put a contest key in the direct Google setting.

To check the integration, ask “Which programs cover Python?” and inspect the reply's token count. A model stage should show the selected model and token usage when the gateway is available. Exact source lookups and private questions can stay local.

## Storage and deployment

| Setting | Purpose |
| --- | --- |
| `ALUMNX_MCP_URL` | Private portal URL. Blank disables live jobs. |
| `GEMINI_FDE_TALENT_HUNT_KEY`, `GEMINI_FDE_MODEL` | Organizer credential and optional model selection. Set these in the host's environment for a hosted instance. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Optional direct Google mode for separate deployments without a hunt key. Direct mode can send relevant messages and source excerpts to Google. |
| `GEMINI_INPUT_PER_MILLION`, `GEMINI_OUTPUT_PER_MILLION`, `GEMINI_CACHED_PER_MILLION` | Override the displayed USD estimates for the configured model. |
| `DATABASE_URL` | PostgreSQL connection string for hosted persistence. |
| `SQLITE_PATH`, `KB_PATH` | Local defaults are `data/chat.sqlite3` and `data/knowledge.txt`. |
| `COOKIE_SECURE` | Set to `1` behind HTTPS. Leave unset for local HTTP. |

The server isolates chats by a random HttpOnly browser cookie valid for 180 days. Deleting a conversation removes its messages, saved replies and profile. Cookie expiry or clearing the browser removes access but leaves records in the database. A shared browser profile shares history.

Docker builds React and imports the document at build time, requiring network access. When Docker is running, test locally with the following commands.

```sh
docker build -t alumnx-assistant .
docker run --rm --env-file .env -e SQLITE_PATH=/state/chat.sqlite3 -v alumnx-state:/state -p 127.0.0.1:10000:10000 alumnx-assistant
```

The container uses `PORT`, defaulting to 10000. Use PostgreSQL or a persistent volume. Set secrets on the host. Never commit keys, private URLs, personal résumés or databases. The browser bundle includes only the fictional sample. Check `GET /api/state` in a fresh session after deployment. Jobs and Gemini flags indicate configuration. Verify service access with a keyword search, fictional résumé match and a Gemini-backed reply.

## Tests

Build the frontend first. From an activated virtual environment run `python -m unittest discover -s tests -v`. The suite uses temporary SQLite databases, fictional documents and mocked services. It covers grounding, browser isolation, feedback, deletion, uploads, job ranking, Google SDK routing, privacy, concurrent spending, quota resets, service errors and token accounting.
