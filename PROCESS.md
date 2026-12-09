# Project Engineering & Design Process Log

This document records architectural decisions, test verification results, user interview feedback, and multi-agent coordination history for the Hardware & Machining Prototyping Assistant.

---

## User Discovery & Early Prototype Testing

- **Who We Talked To & What They Told Us**:
  - **Prospective 5C / HMC student builder (record player / speaker):** Wanted to build a physical project from scratch, scrolled through YouTube videos and Reddit searching for parts, didn't realize HMC's stockrooms already carried common hardware free for student projects, and got overwhelmed by the project scale:
    > *"I wanted to build a record player or a speaker but it seemed like too tall of a task, and after some time I realized I could just buy one so I did that."*
  - **Pitzer College student:** Typically pulls supplies from the Hive and didn't realize Harvey Mudd's Machine Shop and Makerspace existed or that they are open to non-Mudd 5C students.
  - **Friend testing the paper sketch (RC car build walkthrough):** Liked having chat right next to step instructions, then pointed at empty space in the wireframe and asked: *"Which shop do I walk into? Do I buy these parts or does Mudd have them? What if a step uses the mill?"* That feedback cut the vague "simplified instructions" toggle and introduced named campus facilities (`Machine Shop`, `Wood Shop`, `EE Stockroom`, `Makerspace`) and a campus-versus-external Bill of Materials.
- **Process Artifacts**:
  - ![Paper sketch v1](process/paper_sketch_v1.png)
  - ![Early web prototype v1](process/web_prototype_v1.png)
  - ![Early steward safety gate v1](process/web_safety_gate_v1.png)

---

## [Phase 0] Environment Setup & Multi-Agent Harmonization
- **Date**: 2026-11-03
- **Agents Involved**: Antigravity Lead Orchestrator
- **Actions Taken**:
  - Installed GitHub CLI (`gh` v2.103.3).
  - Cleaned repository state: restored `README.md`, added `.gitignore` and `.env.example`.
  - Harmonized agent rules: created `AGENTS.md` symlink pointing to `CLAUDE.md`.
  - Configured shared `/reflect` command in both harnesses (`.claude/commands/reflect.md` for Claude Code CLI and `.agents/skills/reflect/SKILL.md` for Antigravity).
  - Added comprehensive `IMPLEMENTATION_PLAN.md` tracking multi-agent roles and 6 vertical slices.
  - Verified GitHub remote connection, opened Pull Request #2, and merged into `main`.
- **Decisions**:
  - Kept single source of truth for engineering directives in `CLAUDE.md`, shared across both agent environments.
  - Configured GitHub CLI authentication via secure credentials.
- **Verification**:
  - PR #2 created and merged cleanly into `main` (commit `aa37c54`).
- **Next Steps**:
  - Branch from `main` to kick off **Slice 1** (FastAPI backend + SQLModel + Dockerized Postgres).

---

## [Slice 1] Multidisciplinary HMC Database Schemas, Role Persistence & Railway Docker Stack
- **Date**: 2026-11-03
- **Agents Involved**: 
  - `Claude-Backend` (Anthropic Claude Code CLI in `.worktrees/wt-1a-backend`)
  - `Claude-DevOps` (Anthropic Claude Code CLI in `.worktrees/wt-1b-devops`)
  - `AGY-Auditor` (Google DeepMind Gemini subagent for cross-model compliance audit)
  - `Lead Orchestrator` (Antigravity Coordinator)
- **Actions Taken**:
  - Provisioned local PostgreSQL 16 test database cluster and Python 3.13 venv.
  - `Claude-Backend` implemented:
    - FastAPI app skeleton with lifespan context manager (`app/main.py`).
    - Database engine management with connection pooling, `reset_engine()` restart simulator, and Railway `postgres://` -> `postgresql+psycopg://` URL normalizer (`app/database.py`).
    - Multidisciplinary HMC SQLModel schemas supporting Student & Steward roles, HMC facilities (`machine_shop`, `wood_shop`, `ee_stockroom`, `makerspace`), `ProjectStep` safety sign-off tracking, `InventoryItem`, and `ProjectBOMItem` campus-vs-external sourcing (`app/models/`).
    - `/health` endpoint returning 200 or honest 503 (without leaking credentials) and `/api/users` CRUD + role-switching endpoints (`app/routers/`).
    - Comprehensive 30-test suite verifying relational integrity, transaction rollbacks, cross-session engine resets, and zero LLM calls on startup or GET routes (`tests/backend/test_persistence.py`).
  - `Claude-DevOps` implemented:
    - Railway-optimized non-root `Dockerfile` respecting dynamic `$PORT`.
    - Local `docker-compose.yml` with persistent named Postgres volume (`postgres_data`).
    - `railway.toml` with `/health` deploy healthcheck.
  - Merged worktrees cleanly into `slice-1-backend-db`.
  - Dispatched `AGY-Auditor` subagent for independent adversarial compliance review. Addressed minor findings (broad 503 exception fallback in `/health`, compose port mapping alignment, and pytest config cleanup).
- **Decisions**:
  - Tagged all inventory items and project steps by HMC facility rather than generic metalworking.
  - Embedded safety gate tracking (`requires_steward_signoff`, `safety_approved_by`, `safety_approved_at`) directly in `ProjectStep` schema.
  - Allowed fast role switching (`PATCH /api/users/{id}/role`) to support seamless shop-floor demoing on mobile during steward interviews.
- **Verification**:
  - Independent Adversarial Audit Report: **VERDICT PASS**.
  - All 30 tests passing against live PostgreSQL in 0.65s.
  - Zero hardcoded secrets; full secret hygiene verified.
- **Next Steps**:
  - Open and merge PR #3 for Slice 1.
  - Proceed to **Slice 2: Stark Greek Design System & Mobile-First Semantic Shell**.

---

## [Slice 2] Stark Greek Design System & Mobile-First Semantic Shell
- **Date**: 2026-11-03
- **Agents Involved**:
  - `Frontend Artisan` (Gemini subagent)
  - `Lead Orchestrator` (Antigravity Coordinator)
- **Actions Taken**:
  - Engineered zero-`<div>` semantic HTML5 application shell (`app/templates/index.html`):
    - Strict semantic tag architecture using `<header>`, `<nav>`, `<main>`, `<section>`, `<article>`, `<aside>`, `<dialog>`, `<figure>`, `<figcaption>`, `<ul>`, `<li>`, `<form>`, `<fieldset>`, `<legend>`, `<label>`, `<input>`, `<textarea>`, `<button>`, `<table>`, `<thead>`, `<tbody>`, `<tr>`, `<th>`, `<td>`, `<code>`, `<kbd>`, `<time>`, `<span>`, `<strong>`, `<em>`, `<p>`, `<h1>`-`<h6>`.
    - Exactly 0 `<div>` or `</div>` tags verified across the entire markup.
    - Entablature header with brand title ("ARCHITECT & MAKER", Harvey Mudd College E190), connection status pill (`ONLINE • POSTGRES OK`), and accessible Student vs Steward role switcher.
    - Architectural 4-tab primary navigation: "Project Co-Pilot" (Student workflow), "Steward Safety Queue" (Shop floor sign-offs), "Campus Stockroom" (Inventory catalog), and "3D CAD Preview" (Classmate tool integration harness).
    - Sequential manufacturing step reader featuring interlocked steward safety sign-off gates and visual hazard barriers.
    - Bill of Materials (BOM) tabular checklist auditing campus shelf stock vs external procurement.
    - Steward safety queue with real-time facility filtering across Machine Shop, Wood Shop, EE Stockroom, and Makerspace.
    - Native HTML5 `<dialog id="safety-modal">` for steward physical fixture inspections, PPE validation, and sign-off authorization.
  - Implemented Stark Rustic Black-and-White Greek Design System (`app/static/css/style.css`):
    - Pure #000000 and #FFFFFF utilitarian palette with stark high-contrast borders (1px/2px solid black, 3px double entablature frieze rule).
    - Classical serif typography (Cormorant Garamond, Playfair Display, EB Garamond, Georgia) for architectural headers paired with crisp technical monospacing for tolerances, SKUs, and facility badges (`[EE_STOCKROOM]`, `[MACHINE_SHOP]`, `[WOOD_SHOP]`, `[MAKERSPACE]`).
    - Mobile-first responsiveness strictly targeting phone width (320px–390px) with touch targets >= 44px for shop stewards walking around machine shop floors.
  - Developed vanilla client interaction script (`app/static/js/app.js`):
    - Strict enforcement of ZERO LLM calls on page load (DOMContentLoaded only pings `GET /health` to update connection status pill).
    - Accessible tab navigation, dynamic role switcher toggle, interactive subsystem filters, native modal `showModal()` / `close()` handling, and live inventory search/filter.
  - Integrated static file mounting and root route in `app/main.py`:
    - Mounted `/static` directory via `StaticFiles(directory=str(STATIC_DIR), html=True)`.
    - Route `GET /` serves `app/templates/index.html` with Content-Type `text/html`.
  - Authored comprehensive frontend test suite (`tests/frontend/test_semantic_ui.py`):
    - 13 automated tests verifying zero `<div>` tags, all required semantic landmarks, mobile-first `<meta name="viewport">`, HTTP 200 `text/html`, zero LLM calls on page load, static asset reachability, and CSS design system compliance.
- **Verification**:
    - All 13 frontend tests passed.
    - Full test suite (43 tests: 30 backend persistence + 13 frontend semantic UI) passing in 0.82s.
- **Next Steps**:
    - PR #4 reviewed by `Claude-Reviewer` (APPROVE) and merged into `main`.
    - Proceed to **Slice 3: Student Project Breakdown & Explicit-Trigger LLM Assistant**.

---

## [Slice 3] Student Project Breakdown & Explicit-Trigger Google Gemini LLM Assistant
- **Date**: 2026-11-03
- **Agents Involved**:
  - `Claude-Integrations` (Anthropic Claude Code CLI in `.worktrees/wt-3a-integrations`)
  - `Frontend Artisan` (Google Gemini subagent in `.worktrees/wt-3b-frontend`)
  - `AGY-Auditor` (Google Gemini subagent for independent adversarial compliance audit)
  - `Lead Orchestrator` (Antigravity Coordinator)
- **Actions Taken**:
  - Installed official `google-genai` SDK in local Python 3.13 venv.
  - `Claude-Integrations` implemented:
    - `app/services/gemini.py`: Lazy initialization (zero key lookup at module import), custom exception hierarchy (`GeminiConfigurationError`, `GeminiNetworkError`, `GeminiRateLimitError`), structured outputs via Pydantic schemas, HMC-aware safety system prompt (flagging lathe, mill, table saw, high voltage >50V as steward sign-off required), and mock-injectable constructor.
    - `app/models/schemas.py`: DTOs for `ProjectCreate`, `ProjectRead`, `ProjectStepRead`, `ProjectBOMItemRead`, `ProjectChatRequest`, `ProjectChatResponse`, and `ErrorResponse`.
    - `app/routers/projects.py`: Mounted at `/api/projects`. Includes `POST /api/projects` (creates project), `GET /api/projects`, `GET /api/projects/{id}`, explicit `POST /api/projects/{id}/generate-steps` (decomposes plan and commits steps/BOM to Postgres with durable transaction commits), and explicit `POST /api/projects/{id}/chat` (interactive tooling advice).
    - Tests: 18 new tests in `tests/backend/test_gemini_service.py` and `tests/backend/test_projects_api.py` covering mock parsing, missing key 503, network timeout 504, engine reset restart durability against live PostgreSQL, and zero LLM calls on GET endpoints.
  - `Frontend Artisan` implemented:
    - Wired Project Co-Pilot submission form to `POST /api/projects` and explicit `POST /api/projects/{id}/generate-steps`.
    - High-contrast `<progress id="generation-progress">` and honest failure alert banners (`<aside class="stark-alert-box" role="alert">`) with working retry buttons (`#btn-retry-generate` and `#btn-retry-chat`).
    - Dynamic step reader rendering with subsystem badges, facility tags, and prominent Safety Barrier Gate indicators.
    - Interactive subsystem tabs (Mechanical, Electrical, Firmware, Assembly) filtering visible operations.
    - Bill of Materials (BOM) table rendering with campus shelf stock vs external procurement tags.
    - Project Chat section (`<section class="copilot-chat-section">`) for iterative Q&A.
    - Maintained strict zero `<div>` tags across template and dynamically generated JavaScript elements.
    - Zero LLM calls on page load (`DOMContentLoaded` pings `GET /health` exclusively).
  - Merged worktrees into `slice-3-gemini-integration`.
  - Dispatched `AGY-Auditor` for adversarial audit.
- **Decisions**:
  - Selected Google Gemini (`google-genai` SDK) as requested, configuring lazy loading and mock injection for testing.
  - Strictly enforced explicit-action-only model triggers.
  - Implemented honest error payloads (503 on missing key, 504 on timeout) rather than generic or silent failures.
- **Verification**:
  - Independent Adversarial Audit Report: **VERDICT PASS** (0 critical, 0 warnings).
  - Full test suite: **72 passed in 1.47s** against live PostgreSQL.
- **PR**: PR #5 squashed and merged into `main`.

---

## 2026-11-03: Slices 4, 5, and 6 — Shop Steward Workflow, Makerspace Inventory & Compliance Suite

- **Branch**: `feature/slices-4-5-6-complete`
- **Agents Involved**:
  - `Lead Orchestrator` (Antigravity Coordinator)
  - `Claude-Backend` (FastAPI / SQLModel schema & endpoint design)
  - `AGY-Frontend` (Semantic UI, zero-div DOM manipulation, interactive filters)
  - `AGY-Auditor` (Automated compliance verification & test harness)
- **Actions Taken**:
  - **Slice 4 (Shop Steward Safety Check-off Workflow)**:
    - Router `app/routers/steward.py` implementing:
      - `GET /api/steward/pending-signoffs`: Returns all hazardous steps requiring steward approval, joined with student and project metadata, filterable by facility.
      - `POST /api/steps/{step_id}/approve-safety`: Role-guarded endpoint (rejects non-stewards with 403), records steward id and timestamp, updates safety notes, commits to Postgres.
      - `POST /api/steps/{step_id}/flag-safety`: Allows steward to flag safety hazards, resetting approval and completion states with explanatory notice.
      - `POST /api/steps/{step_id}/toggle-complete`: Strictly blocks student step completion (400 Bad Request) if step requires steward sign-off and is not approved.
    - Frontend wiring:
      - Steward Queue tab dynamically loads pending requests and updates queue badge count.
      - Semantic `<dialog id="safety-modal">` checklist for PPE, fixturing, speeds/feeds, and notes.
      - Real-time step status badge transitions (`[STATUS: PENDING STEWARD SIGN-OFF]` -> `[STATUS: SAFETY APPROVED]`).
  - **Slice 5 (Makerspace Inventory & Pending Integrations)**:
    - Router `app/routers/inventory.py` implementing:
      - `GET /api/inventory`: Full catalog list with fuzzy search across SKU/name/location and facility filters.
      - `POST /api/inventory`: Creates new stock item.
      - `PATCH /api/inventory/{item_id}`: Quick stock adjustment (+/-).
      - `DELETE /api/inventory/{item_id}`: Removes item.
      - `POST /api/inventory/upload-csv`: Bulk CSV batch importer accepting CSV files, JSON payloads, or raw text; parses columns `sku,name,category,facility,location,quantity,unit`, updates existing SKUs and inserts new ones, returning structured import summaries.
    - Integration module `app/integrations/csv_import.py` for resilient delimiter and column normalization.
    - Integration module `app/integrations/cad_tool.py` and router `app/routers/integrations.py`:
      - `GET /api/integrations/cad/status`: Clean bridge contract for classmate's 3D CAD visualization software.
      - `POST /api/integrations/cad/export-stl-stub`: Mock export job scheduler returning STL download stub.
  - **Slice 6 (Automated Compliance Directives Suite)**:
    - Implemented `tests/test_directives.py` asserting all 6 core directives:
      1. Zero `<div>` tags in HTML templates and JavaScript frontend code.
      2. Zero page-load LLM calls across all GET routes (verified via MagicMock spy on `GeminiService`).
      3. Strict Steward Safety Gate invariant (hazardous steps blocked from completion until approved; non-stewards rejected).
      4. Relational durability across engine resets (`reset_engine()`).
      5. Zero hardcoded secrets in repository files.
      6. Honest error envelopes with 503 and retryable metadata.
- **Verification**:
  - All **90/90 tests passing** in `pytest` across backend, frontend, and directives.
- **Next Steps**:
  - Create focused PR #6 for human review.

---

## 2026-11-04: UI Branch Experiment — ChatGPT 3-Column Layout + Watts Palette & Collapsible Subsystems Drawer

- **Branch**: `ui/chatgpt-watts-layout` (branched from `feature/slices-4-5-6-complete` so both UI variants remain independently testable)
- **Agents Involved**:
  - `Lead Orchestrator` (Antigravity Coordinator)
  - `Frontend Artisan` (`frontend-artisan` subagent — semantic HTML/CSS/JS redesign)
  - `AGY-Auditor` (`qa-auditor` subagent — independent directive & test suite verification)
- **Design Goals & User Feedback**:
  - Following user feedback that the original multi-tab dashboard felt cluttered when all subsystem boxes and tools were constantly visible, we created a second UI branch modeled after **ChatGPT's familiar layout** paired with the warm, high-contrast **Watts** aesthetic:
    1. **Left Panel (`#projects-sidebar`)**: Persistent sidebar in warm stone (`#F5F3EE`) hosting the chunky `maker.` brand header, primary terracotta `+ New Project` button (`#C83E0B`), project history list (`#projects-history-list`), and bottom role/account switcher (`Student` vs. `Steward`).
    2. **Center Frame (`#main-content`, `#center-response-frame`)**: Clean, distraction-free bone-white (`#FAF9F6`) reading and conversation feed showing the `"Ready when you are."` welcome state, sequential manufacturing execution steps (`#steps-ordered-list`), and AI Co-Pilot Q&A responses (`#chat-thread-list`).
    3. **Bottom Chat Bar (`#chat-form.chatgpt-prompt-bar`)**: Floating pill prompt bar docked at the bottom of the center frame with a `+` drawer toggle for detailed project parameters, prompt input, `"Decompose Plan"` quick button, and circular send arrow.
    4. **Right Expandable Subsystems & Tools Panel (`#right-tools-drawer.sidebar-right.is-collapsed`)**: **Collapsed by default** so students only see it when needed. Clicking `Subsystems & Tools` in the top-right header expands the drawer to reveal Subsystem Filter Boxes (`Mechanical`, `Electrical`, `Firmware`, `Assembly`), Bill of Materials (`#bom-table-body`), Steward Safety Queue (`#tab-steward`), Campus Stockroom & CSV Import (`#tab-stockroom`), and 3D CAD Preview (`#tab-cad`).
- **Verification**:
  - Independent `AGY-Auditor` verification: **VERDICT PASS** (`0` `<div>` tags in `index.html` and `app.js`, `0` page-load LLM calls, all semantic landmarks and safety gate workflows preserved).
  - Full test suite: **90/90 tests passing** (`pytest -v`).

---

## 2026-11-09: HMC MAKE Theme Redesign — Matching `make.hmc.edu`

- **Branch**: `ui/hmc-make-theme` (branched cleanly from `main`)
- **Agents Involved**:
  - `HMC MAKE Theme Designer` (subagent investigating `make.hmc.edu` + updating semantic styles & markup)
- **Design Alignment**:
  - Audited live `https://make.hmc.edu` (`/`, `/areas`, `/inventory`) and user screenshots to extract authentic design tokens while preserving the ChatGPT 3-column layout and collapsible right-hand drawer:
    - **Left Projects Sidebar (`#projects-sidebar`)**: Solid HMC Makerspace Gold (`#F0A020` / `#EF9F1F`) with chunky geometric rounded **"MAKE"** wordmark, dark pill active selection states, HMC College crest block, and Student/Steward role switcher.
    - **Center Workspace & Prompt Pill**: Deep carbon warm-black surface (`#0D0808`), `"Welcome to MAKE / Ready when you are."` hero, dark prompt pill (`#chat-form.chatgpt-prompt-bar`) with glowing gold CTA send button, and dark warm-gray operation cards (`#1E1A1A`) matching the `make.hmc.edu/areas` layout.
    - **Stockroom & BOM Tables**: Restyled to match `make.hmc.edu/inventory` with green/red quantity status badges and dark cabinet/location chips inside the collapsible right drawer (`#right-tools-drawer`).
- **Verification**:
  - Full test suite: **90/90 tests passing** (`pytest -q`).
  - Verified live local preview via headless Chrome across desktop (1440×900, drawer open & closed) and mobile viewports.





---

## 2026-11-10 to 2026-11-17: Dual-Project Architecture (`Architect-MCP`) & Multi-University Validation

- **Architectural Realization**:
  - Following prototype presentation feedback, we realized the core makerspace knowledge layer (safety SOPs, machine certifications, live stockrooms, and token-budgeted context assembly) shouldn't be trapped inside one web portal.
  - We spun out a companion repository, **`Architect-MCP`** (`nate-noronha/Architect-MCP`), as a portable Model Context Protocol (MCP) server while renaming the Harvey Mudd web portal **"Wally"**.
- **Milestones Completed in `Architect-MCP` (Slices 1–8)**:
  - Built 5 modular context buckets (`safety`, `certifications`, `machines`, `inventory`, `workflows`) with a deterministic safety-first token budget packer, FastMCP/`MCPServer` (`stdio` + Streamable HTTP/SSE + `/health`), durable SQLModel persistence, optional companion DB bridge to Wally, Admin CLI (`validate-pack`, `ingest-csv`, `inspect-harness`, `init-pack`, `print-config`), audit telemetry, and GitHub Actions CI.
  - Proved zero-code campus portability by onboarding **UC Berkeley's Jacobs Hall (`ucb-jacobs-hall`)** directly from `jacobsinstitute.berkeley.edu` and 250 real items fetched from `store.jacobshall.org/products.json` (`45/45` tests passing).

---

## 2026-11-15 to 2026-11-16: Live Railway Deployment, Debugging & Mobile-First Overhaul

- **Live Deployment (`https://e190-final-project-production.up.railway.app`)**:
  - Deployed **Wally** (`E190-Final-Project`) to Railway with managed PostgreSQL (`#9`).
  - **Root Causes Diagnosed & Fixed Live**:
    1. Updated `DATABASE_URL` from local `localhost:5432` to Railway's `${{Postgres.DATABASE_URL}}` reference, bringing `/health` to `200 OK` (`database: connected`).
    2. Fixed a `400 INVALID_ARGUMENT` Gemini API error (`Developer instruction is not enabled for api version v1`) by configuring `genai.Client(..., http_options=types.HttpOptions(api_version="v1beta"))` in `app/services/gemini.py` (`1454c23`).
    3. Added cache-busting query versions on static CSS/JS assets so browsers immediately pick up fresh deploys.
- **Mobile Responsiveness Overhaul (`8e001db`, `b9e86f1`)**:
  - Audited live 390px phone viewport via headless Chrome and fixed horizontal clipping caused by `<fieldset>` and `<textarea>` default `min-width: min-content`.
  - Converted both sidebars into full-height slide-over drawers on screens `< 960px`, collapsed the left Projects sidebar by default on mobile, and set `font-size: 16px` on inputs to prevent iOS Safari auto-zoom.
- **Design Review Brief**:
  - Generated a 1-page Design Review Brief PDF (`Wally_Design_Review_Brief.pdf`) with a scannable QR code and live screenshot for peer review.

---

## 2026-11-18 to 2026-11-28: Design Review Reflections & Simplification (`#10`, `#11`)

- **Design Review Worksheets Collected (Peer Review)**:
  1. **Steve Wang** — ![Design review worksheet — Steve Wang](process/design_review_worksheet_1_steve_wang.jpg)
     - *Tried:* "Let the bot teach me build a FPV drone." Main task: Yes; checked "Nowhere: it was smooth."
     - *Stuck / Wondered:* Wondered *"What if the project is dangerous, potential risk?"*; found `[status: uncleared]` inside Project Brief confusing, and the bottom-left `+` button wasn't working.
     - *Worked well:* *"The further instruction is clear after I prompt: give me step by step guide."*
     - *Requested:* Add an interactive **project overview flowchart** on top and a **team mode** to distribute work to different people in a team (addressed in **PR #10**, **PR #11**, **PR #14**, **PR #15**, and **PR #20**).
  2. **Reviewer 2 (unnamed worksheet)** — ![Design review worksheet — Reviewer 2](process/design_review_worksheet_2.jpg)
     - *Tried:* "Make a project plan." Main task: Yes; checked "Hard to read or navigate."
     - *Wondered / Critiqued:* *"Which steps it helps with beyond planning?"* Noted *"Very clear starting spot"* and *"First-time flow is clear, but lots of text."*
     - *Worked well:* *"Visual BOM."*
     - *Requested:* *"More visuals, block diagrams, less walls of text"* (addressed in **PR #14**, **PR #15**, **PR #24**, **PR #26**, and **PR #27**).
  3. **William Ortega** — ![Design review worksheet — William Ortega](process/design_review_worksheet_3_william_ortega.jpg)
     - *Tried:* "I asked it to make a drone." Main task: Yes; checked "Hard to read or navigate."
     - *Wondered / Critiqued:* *"how do you handle safety with machine shop?"*; *"on phone can't see the full table"* (BOM); wanted *"some sort of home page which introduces the app"* and all its pages.
     - *Worked well:* *"Chatbot plan is pretty cool and concise/clear"* and *"Easy access to BOM."*
     - *Requested:* *"too much scrolling, less scrolling, use pages due to a lot of info dump (maybe overview plan, and add like a flow chart connected w/ checkmarks or '1/8 done'...)"* (addressed in **PR #14**, **PR #15**, **PR #20**, **PR #24**, and **PR #26**).
  4. **Nathan's Handwritten Design Review Synthesis Notes** — ![Handwritten Design Review synthesis notes (Wally v2 blueprint)](process/design_review_notes_nathan.jpg)
     - Captured immediately after the Design Review session and used directly to architect the 7-phase Wally v2 upgrade plan:
       - Split output into **two modes** (`high level plan mode` + `step-by-step build mode`) to eliminate the *"wall of text -> issue"*, plus an interactive **block diagram** where clicking a block expands into the plan.
       - Start with a **planning phase initially** where the chatbot asks questions so students describe their vision before generating a full plan.
       - **Fork chat** inside the same context window to spin off questions in different fields (e.g., electrical vs. mechanical), plus **Visuals** and fixing the **Sync button** (per-user privacy / accounts).
       - Fix UI overwhelm (*"UI confusing -> chat & steps / project brief confusing"*, *"chat bar goes away when scroll up"*, *"highlight to ask questions"*, *"lots of scrolling"*, *"overview option -> see current step -> next step"*, *"+ plus button does not work"*, *"right-side menu is confusing"*).
       - Add **Group Project** coordination (organize who does which part, distribute work with AI, per-user option to check off completed steps, motivational **progress bar** + overview at top).
       - Add **DigiKey API** (with automatic microcontroller **pinouts** from datasheets), **external reference links to guides**, **Bill of Materials**, live shop tooling, and explore CAD / exploded-view diagram integration (*"Ask Jay about exploded view / CAD diagram"*).

- **What We Learned From Testing & Design Review**:
  1. **Too much upfront UI chrome:** Separate "Project Brief" toggles (which confused Steve with `[status: uncleared]`) and multi-form flows slowed students down. In **PR #10 (`dd53f12`)**, we simplified Wally into a single landing page with a chat-only entry flow and cleaner readable plan rendering.
  2. **Steward sign-off friction:** After reviewing how students actually prototype, forcing an artificial in-app Steward Sign-Off lock before students could mark steps complete added friction instead of value. In **PR #11 (`dd755d0`)**, we removed the Steward Sign-Off workflow so students can freely check off steps while keeping safety reminders clear (`87/87` tests passing).
  3. **Next-generation product realizations (Wally v2 Roadmap)**:
     - Students need an **interactive discovery interview** first (Wally asks clarifying questions about constraints before generating a plan), followed by a **Plan Overview mode** (with a visual **Block Diagram** + **external reference guides**) and a focused **Step-by-Step Build Mode** (`Next Step` button + per-step Q&A + `"N/M done"` progress tracking).
     - Students want **ChatGPT-style polish**: an always-visible chat bar when scrolling up, **Highlight-to-Ask** quoting, and **forkable chat paths** (e.g., branching an Electrical question thread vs. a Mechanical thread from the same step).
     - Clicking **Sync** currently exposes projects across all users &rarr; need **private user accounts/login** and **group project collaboration** (teammate section ownership + motivational progress bar).
     - Hardware guidance should pull **live HMC Makerspace (`https://make.hmc.edu/`) & Machine Shop (`https://sites.google.com/g.hmc.edu/hmc-machine-shop/home`)** stock/machines and **DigiKey API** pricing, availability, and datasheet pinouts for external parts.

---

## 2026-11-28: Wally v2 — Phase 1 (Always-Anchored Chat Bar & Highlight-to-Ask)

- **Branch**: `feat/phase-1-sticky-chat-highlight-ask`
- **Deliverables Implemented**:
  - **Fixed disappearing chat bar on scroll (`app/static/css/style.css`)**: Locked `.center-workspace` to `height: 100dvh; overflow: hidden;` and made `.center-response-frame` the sole independently scrollable flex child (`flex: 1; min-height: 0; overflow-y: auto;`) so `.workspace-topbar` and `.chatbar-dock` stay permanently anchored regardless of scroll position.
  - **Highlight-to-Ask (`app/templates/index.html`, `app/static/js/app.js`, `app/static/css/style.css`)**: Added a zero-`<div>` floating semantic popover (`<aside id="highlight-ask-popover">`) that appears above highlighted text inside steps or assistant replies and quotes the selection directly into `#chat-input` on click.
  - Bumped static asset cache tags to `?v=9`.
- **Verification**:
  - Added `test_phase1_sticky_chatbar_and_highlight_to_ask_elements` in `tests/frontend/test_slice3_ui.py`.
  - Full test suite: **88/88 passed in 2.08s** (including zero `<div>` tags in HTML/JS and zero page-load LLM calls).

---

## 2026-11-28: Wally v2 — Phase 2 (User Accounts, Login & Private Projects)

- **Branch**: `feat/phase-2-auth-private-projects`
- **Problem Fixed**:
  - Previously, clicking **Sync** (`#btn-refresh-projects`) fetched all rows from `GET /api/projects`, exposing queries across every student using Wally, and `ensureStudentUser()` auto-reused/created a shared `"student@hmc.edu"` fallback account.
- **Deliverables Implemented**:
  - **Session Auth & Password Hashing (`app/services/auth.py`, `app/routers/auth.py`, `app/models/domain.py`, `app/database.py`, `app/models/schemas.py`)**:
    - Added nullable `password_hash` column on `User` plus an idempotent `init_db()` migration (`ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)`) for live Railway Postgres deployments.
    - Implemented stdlib PBKDF2-SHA256 password hashing (`200,000` iterations + random salt) and HMAC-SHA256 signed `HttpOnly` session cookies (`wally_session`, secret loaded from `os.getenv`).
    - Mounted `/api/auth/register`, `/api/auth/login`, `/api/auth/logout`, and `/api/auth/me`.
  - **Private Project Scoping (`app/routers/projects.py`)**:
    - Scoped `GET /api/projects` to the signed-in user and enforced `401` on `GET /api/projects?mine=true` when unauthenticated (preserving unauthenticated `200` on plain `GET /api/projects` for startup health/zero-LLM invariants).
    - Enforced `403 Forbidden` on cross-user access across `GET /api/projects/{id}`, `POST /api/projects/{id}/generate-steps`, and `POST /api/projects/{id}/chat`, and auto-bound `POST /api/projects` ownership to `current_user.id`.
  - **Semantic Auth UI (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added `#account-panel` in the sidebar footer and a native `<dialog id="auth-modal">` Sign In / Create Account modal (zero `<div>` tags, `44px` mobile touch targets, bumped static asset cache tags to `?v=10`).
    - Updated `loadCurrentUser()`, `syncMyProjects()` (`Sync`), `ensureStudentUser()`, and `#btn-logout` to scope sidebar history strictly to the signed-in user without issuing any LLM calls on page load.
- **Verification**:
  - Added 4 backend tests in `tests/backend/test_auth.py` (registration/cookie/duplicate `409`, login/logout/`/api/auth/me`/`401`, cross-user privacy isolation + `403`/`401`, and idempotent SQLite `init_db()` migration) plus `test_phase2_auth_modal_and_account_panel_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified JavaScript syntax (`node --check app/static/js/app.js`) and full test suite: **93/93 passed in 2.78s**.

---

## 2026-11-28: Wally v2 — Phase 3 (Discovery Interview, Plan Overview & Step-by-Step Build Mode)

- **Branch**: `feat/phase-3-discovery-plan-build-modes`
- **Deliverables Implemented**:
  - **Persistence & Migrations (`app/models/domain.py`, `app/database.py`, `app/models/schemas.py`, `tests/conftest.py`)**:
    - Added `plan_summary`, `discovery_notes`, and `current_step_order` fields to `Project` and `ProjectRead`, plus idempotent `init_db()` `ALTER TABLE projects ADD COLUMN ...` migrations for live Postgres and test DB setup (`clean_tables` calls `init_db()`).
  - **3-Stage Backend Flow (`app/services/gemini.py`, `app/routers/projects.py`)**:
    - Stage 1 (**Discovery Interview**): added `GeminiDiscoveryOutput`, `GeminiService.generate_discovery_questions()`, and `POST /api/projects/discover` to create/update a `DRAFT` project and ask 3–5 targeted clarifying questions about constraints, budget, timeline, and HMC shop tooling before generating a plan.
    - Stage 2 (**Plan Overview**): updated `POST /api/projects/{id}/generate-steps` to accept optional `{discovery_answers}`, persist `discovery_notes` + `plan_summary`, reset `current_step_order = 1`, and request 5–10 granular sequential build steps.
    - Stage 3 (**Step-by-Step Build Mode**): added `PATCH /api/projects/{id}/progress` with ownership and bounds validation, and updated `POST /api/projects/{id}/chat` + `GeminiService.project_chat(..., active_step=...)` to focus answers on the student's active step (`step_id`).
  - **Semantic Frontend Stage Machine (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added `#workspace-mode-nav` (`Plan Overview` | `Step-by-Step Build`), `#discovery-stage`, `#plan-overview-section`, `#manufacturing-flow-section` (with `"Build This Step →"` buttons), and `#build-mode-section` (`<progress>` tracker, single active step reader, informational safety callout without Steward locks, and `Previous` / `Ask About This Step` / `Complete & Next Step` controls) with zero `<div>` tags and `?v=11` asset versioning.
- **Verification**:
  - Added 9 backend tests in `tests/backend/test_phase3_workflow.py` (discovery parsing/errors, step-scoped chat prompt context, `/discover` draft creation & cross-user `403`, clarified `discovery_notes` durability across `reset_engine()`, `/progress` validation/persistence, `step_id` forwarding, and idempotent `projects` migration) plus `test_phase3_discovery_plan_and_build_mode_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified JavaScript syntax (`node --check app/static/js/app.js`) and full test suite: **103/103 passed in 3.57s**.

---

## 2026-11-28: Wally v2 — Phase 4 (Visual Block Diagram & External Reference Guides)

- **Branch**: `feat/phase-4-block-diagram-reference-guides`
- **Deliverables Implemented**:
  - **Persistence & Sanitization (`app/models/domain.py`, `app/database.py`, `app/models/schemas.py`, `app/services/gemini.py`, `app/routers/projects.py`)**:
    - Added `block_diagram_mermaid` and `external_guides_json` columns to `Project` (plus idempotent `init_db()` migrations) and `block_diagram_mermaid` + `external_guides: list[ExternalGuideRead]` to `ProjectRead`.
    - Extended `GeminiProjectPlanOutput` with optional `block_diagram_mermaid` and `external_guides`, plus pure helpers `sanitize_mermaid_diagram()` (strips markdown code fences), `build_fallback_block_diagram()` (synthesizes safe `flowchart LR` from steps when omitted), and `sanitize_external_guides()` (permits only `http(s)://` URLs and deduplicates entries).
  - **Visual Block Diagram & Guide Cards (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added semantic `<figure id="project-block-diagram">` (with toggleable Mermaid code fallback) and `<section id="plan-guides-section">` inside Plan Overview, plus `<section id="drawer-guides-section">` in the right-hand drawer (`?v=12`).
    - Added lazy on-demand `mermaid@11` ESM loader (`securityLevel: "strict"`, dark/gold HMC MAKE theme) with offline source fallback, enriched built-in preset projects with flowcharts and real reference guides, and verified zero page-load LLM/CDN side effects and zero `<div>` tags.
- **Verification**:
  - Added 7 backend tests in `tests/backend/test_phase4_diagrams_guides.py` (Mermaid/guide sanitization, fallback flowchart generation, Gemini structured output parsing, DB persistence across `reset_engine()`, and idempotent Phase 4 DB migration) plus `test_phase4_block_diagram_and_external_guides_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified JavaScript syntax (`node --check app/static/js/app.js`) and full test suite: **111/111 passed in 3.86s**.

---

## 2026-11-30: Wally v2 — Phase 5 (Forkable Multi-Path Chats)

- **Branch**: `feat/phase-5-forkable-chat-branches`
- **Deliverables Implemented**:
  - **Multi-Branch Chat Persistence (`app/models/domain.py`, `app/models/__init__.py`, `app/models/schemas.py`, `tests/conftest.py`)**:
    - Added `ChatThread` and `ChatMessage` relational tables (`parent_thread_id`, indexed `fork_from_message_id`, `subsystem_focus`, `step_id`, `label`) and registered them in `app/models/__init__.py` + `tests/conftest.py` (`TRUNCATE`).
    - Added `ChatMessageRead` (`is_inherited`), `ChatThreadRead` (`message_count`), `ChatThreadDetailResponse`, `ChatForkRequest`, `ChatThreadMessageCreate`, and `ChatThreadMessageResponse`.
  - **Lineage-Aware Fork Router & Subsystem Focus Lens (`app/routers/chat.py`, `app/main.py`, `app/services/gemini.py`)**:
    - Mounted `/api/projects/{project_id}/threads`, `/api/threads/{thread_id}/messages` (`GET`/`POST`), and `/api/threads/{thread_id}/fork` (`POST`), resolving ancestor chains cleanly up to each fork point without leaking messages across sibling branches.
    - Extended `GeminiService.project_chat(..., subsystem_focus=...)` so discipline branches (`electrical`, `mechanical`, `firmware`, `assembly`, `aesthetic`) focus answers on that subsystem while retaining full inherited context.
  - **Branch Switcher & Fork Dialog (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added semantic `#chat-branch-nav`, `#chat-branch-context`, inherited-context divider (`.chat-fork-divider`), `"Fork from here"` action on persisted chat bubbles, and `<dialog id="fork-chat-modal">` (`?v=13`) with zero `<div>` tags and zero page-load LLM calls.
- **Verification**:
  - Added 4 backend tests in `tests/backend/test_phase5_chat_forks.py` (subsystem focus prompt injection, auto-`Main` zero-LLM initialization + `403` isolation, multi-path parallel & nested fork lineage durability across `reset_engine()`, and `404`/`503` error handling) plus `test_phase5_forkable_chat_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified JavaScript syntax (`node --check app/static/js/app.js`) and full test suite: **116/116 passed in 4.52s**.

---

## 2026-12-02: Wally v2 — Phase 6 (Group Projects, Teammate Assignment & Motivation Progress Bar)

- **Branch**: `feat/phase-6-group-projects-progress`
- **Deliverables Implemented**:
  - **Team & Step-Assignment Persistence (`app/models/domain.py`, `app/models/__init__.py`, `app/database.py`, `app/models/schemas.py`, `tests/conftest.py`)**:
    - Added `Project.invite_code` (6-char uppercase share code), `ProjectStep.assigned_to_user_id`, and `ProjectMember` table (`project_id`, `user_id`, `role`, `subsystem_focus`), plus idempotent `init_db()` migrations and test `TRUNCATE` cleanup.
    - Extended `ProjectStepRead` (`assigned_to_user_id`, `assigned_to_name`), `ProjectRead` (`invite_code`, `members`), and added `ProjectMemberRead`, `StepAssignRequest`, `ProjectMemberAddRequest`, `ProjectMemberUpdateRequest`, and `ProjectJoinByCodeRequest`.
  - **Team Access Control & Subsystem-Aware AI Guidance (`app/routers/projects.py`, `app/routers/steps.py`, `app/routers/chat.py`, `app/services/gemini.py`)**:
    - Added `POST /api/projects/join`, `GET`/`POST`/`PATCH`/`DELETE /api/projects/{id}/members`, and `PATCH /api/steps/{id}/assign` with member-aware `_get_authorized_project()` authorization (`403` for non-members), automatic subsystem step assignment (`_auto_assign_subsystem_steps`), and shared projects appearing in teammate `GET /api/projects?mine=true` (`Sync`).
    - Extended `GeminiService.project_chat(..., team_context=...)` and chat/plan endpoints (`discover`, `generate-steps`, `project_chat`, `post_thread_message`) with `_build_team_context()` so Wally tailors instructions and cross-subsystem handoffs to the active teammate's section ownership.
  - **Motivation Progress Bar & Team Drawer UI (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added persistent semantic `#project-progress-strip` (`<progress>` + encouragement milestones + per-subsystem mini pills), `#drawer-team-section` (copyable invite code, teammate invite form, join-by-code form, subsystem lead dropdowns, member removal), per-step owner assignment dropdowns, and `All Team Steps` | `My Assigned Steps` toggle in Build Mode (`?v=14`, zero `<div>` tags, zero page-load LLM calls, `>= 44px` mobile touch targets).
- **Verification**:
  - Added 3 backend tests in `tests/backend/test_phase6_group_projects.py` (`team_context` prompt injection, full invite/join-code/step-assign/member-remove/shared-Sync/`403`-outsider/`reset_engine()` lifecycle, and idempotent Phase 6 SQLite column migration) plus `test_phase6_group_projects_and_progress_bar_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified JavaScript syntax (`node --check app/static/js/app.js`) and full test suite: **120/120 passed in 5.86s**.

---

## 2026-12-02: Pod Feedback Session (Lecture 25 — Video, Portfolio Site & Live App)

- **Pod Feedback Worksheets Collected**:
  1. **Hunter** — ![Pod feedback worksheet — Hunter](process/pod_feedback_worksheet_1_hunter.jpg)
     - *Watch the video:* Most effective: *"The extra guides and the walkthrough."* Most confusing: ***"Who is Wally???"***
     - *Read the website:* After a first glance: *"5C students, website/chatbot assistant for makers"*; found the app easily (`Yes, easily`). Suggested edit: ***"Login just add support for google accounts."***
     - *Try the app:* Main task: Yes; checked *"It broke or showed an error"* — ***"Step-by-step build button did nothing."***
     - *Talk:* Liked database integration (*"Yeah, database integration is pretty cool."*). Most helpful change: ***"Stress-test the bot and make the safety stuff less aggressive. Some makers here are advanced and it refused a more advanced electrical project."***
  2. **Ishita Raje** — ![Pod feedback worksheet — Ishita Raje](process/pod_feedback_worksheet_2_ishita_raje.jpg)
     - *Watch the video:* Most effective: *"The example project is useful to see how the website asks follow-up questions, gives references to the makerspace, machine shop + stockroom."* Most confusing: *"At the end the BOM is on the right but initially on top. I was confused as to how we got to that point, explaining that would make it clearer in the video."*
     - *Read the website:* Clear it is for students trying to build & prototype; found the app easily (`Yes, easily`). Liked showing the different prototypes and versions; suggested trimming down some of the longer wording.
     - *Try the app:* Main task: Yes (*"yes the website is easy to use and prompting is understandable"*); checked *"A label or button was unclear"*. Confirmed the link to the makerspace, stockroom, and Eng Machine Shop was clear.
- **What Changed Because of Pod Feedback**:
  - **"Who is Wally???" (Hunter):** Added the **Meet Wally** mascot intro dialog (`Let's build ->`) and contextual Wally illustrations across the build stages in **PR #26 (`ec92f43`)**.
  - **"Login just add support for google accounts" (Hunter):** Implemented **Google/Gmail OAuth 2.0 Sign-In**, pre-signup Gmail teammate invites, and guest mode with a bottom-left save warning in **PR #28 (`e535bc5`)**.
  - **"Step-by-step build button did nothing" (Hunter) & unclear button/label (Ishita):** Fixed stage navigation, replaced confusing labels with a persistent 4-stage tracker (`Describe -> Questions -> Plan -> Build`), and verified every workflow button end-to-end in headless Chrome in **PR #24 (`3be5b01`)**.
  - **Over-aggressive refusal on advanced electrical projects (Hunter):** Tuned adaptive `beginner` / `intermediate` / `advanced` calibration in discovery & planning (**PR #18 `5a40a8c`**) and kept shop safety as prominent non-blocking warnings rather than hard refusals so experienced builders aren't blocked.
  - **Video & portfolio site polish (Ishita):** Clarified the BOM drawer walkthrough flow and noted concise copy trimming on `wally-site`.

---

## 2026-12-05: Wally v2 — Phase 7 (Live HMC Makerspace/Machine Shop Scraper & DigiKey API)

- **Branch**: `feat/phase-7-hmc-scraper-digikey`
- **Deliverables Implemented**:
  - **Live HMC Shop Scraper (`app/integrations/hmc_scraper.py`, `app/models/domain.py`, `app/routers/integrations.py`, `app/routers/projects.py`)**:
    - Added `MachineEquipment` table and `HMCScraperService`, fetching public Makerspace tool certifications from `https://make.hmc.edu/api/v3/certification` (22 live tools) plus Metal Shop (11 machines) and Wood Shop (13 machines) equipment from `https://sites.google.com/g.hmc.edu/hmc-machine-shop/`, while honestly reporting `HTTP 401` on SSO-gated `/api/v3/inventory` unless `HMC_MAKERSPACE_COOKIE` is supplied.
    - Added `GET /api/integrations/hmc/equipment` (DB-only read) and explicit-trigger `POST /api/integrations/hmc/sync`, and injected `build_live_shop_context()` into `generate-steps` for Gemini plan generation.
  - **DigiKey Product Information v4 Integration (`app/integrations/digikey.py`, `app/database.py`, `app/models/schemas.py`, `app/routers/projects.py`)**:
    - Built `DigiKeyService` using OAuth2 client credentials + v4 Keyword Search (`DIGIKEY_CLIENT_ID`, `DIGIKEY_CLIENT_SECRET`, `DIGIKEY_USE_SANDBOX` via env vars only) to fetch DigiKey part numbers, unit pricing, stock counts, product/datasheet PDF URLs, and pinout/electrical summaries.
    - Added 7 nullable enrichment columns to `ProjectBOMItem` with idempotent `init_db()` migrations and `POST /api/projects/{id}/bom/enrich-digikey` (returning honest `503 DIGIKEY_NOT_CONFIGURED` when keys are absent).
  - **Semantic UI Updates (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added **"Lookup External Parts on DigiKey"** + per-row **"Lookup on DigiKey"** buttons, datasheet/pinout metadata in the BOM table, and **"Sync Live HMC Shops"** + live equipment cards in the Campus Stockroom tab (`?v=15`, zero `<div>` tags).
- **Verification**:
  - Added 4 backend tests in `tests/backend/test_phase7_integrations.py` and `test_phase7_hmc_scraper_and_digikey_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified live HMC scraper against `make.hmc.edu` and `sites.google.com/g.hmc.edu/hmc-machine-shop` (**46 live tools/machines** synced cleanly).
  - Verified JavaScript syntax (`node --check app/static/js/app.js`) and full test suite: **125/125 passed in 5.89s**.

---

## 2026-12-06: UI/UX Review — Workflow Clarity, Next Steps, Mobile & Accessibility

- **Branch**: `feat/ui-review-fixes` (PR #24)
- **Focus**: A `/ui-review` pass over the live workspace, checking the welcome, plan, build, drawer and error screens in headless Chrome at 390×844 and 1440×900. The main finding: the discovery → plan → build model is sound, but students often couldn't tell **what to do next**, and the UI showed everything at once.
- **Decisions & Trade-offs**:
  - **First-run guidance over a blank prompt**: added idea chips that *pre-fill* the prompt and never auto-send (this keeps the "LLM only on explicit user action" directive), plus cards for the three built-in sample plans, whose `PRESET_PROJECTS` had become unreachable from the UI. Removed the duplicate system welcome bubble; the chat section now appears only once it has a message or an error. The assistant is called "Wally" everywhere instead of "Gemini 2.0".
  - **Persistent stage tracker** (Describe → Questions → Plan → Build) replaces the Plan/Build toggle, which only appeared after a plan existed. It reuses `#workspace-mode-nav`, `#btn-mode-plan` and `#btn-mode-build` so existing wiring and tests still apply, and marks the current stage with `aria-current="step"`.
  - **Honest empty states over demo data**: removed the hard-coded solar-tracker BOM rows and the fabricated CAD "PASS" telemetry from the drawer. A sourcing-status legend keeps the `[IN_STOCK_ON_CAMPUS]` / `[EXTERNAL_PURCHASE_NEEDED]` tags explained.
  - **One progress display, one primary action**: dropped the plan card's duplicate step-count badge and subsystem pills. On ≤959px screens, added a sticky "Start Step-by-Step Build" button above the chat bar, put "Complete & Next" first, and made step-list "Build This Step" full width with a quieter "Mark done" toggle.
  - **Build-mode closure**: the primary button previews the next step's title. Completing a step shows a toast with **Undo**. The end-of-build banner offers *Ask Wally for final checks* (pre-fills, never sends), *Download build log* (client-side `.txt`, no new endpoint), and *Back to plan*. Step completion now goes through one `setStepCompleted()` helper, and failures show a toast instead of `alert()`.
  - **Safety by default**: every step in a known facility (machine shop, wood shop, makerspace, electronics) shows a generic "Before you start" checklist, plus any step-specific note. The wording is deliberately generic shop-safety guidance, not a claim about HMC policy.
  - **Drawer re-scoped** to "Parts, Team & Shop": the subsystem filter moved to chips above the step list it filters. Bulk CSV upload now sits in a collapsed "Steward tools" `<details>`, keeping the placeholder in place while steward workflow discussions are pending. It is not role-gated, because `AUTH_ENABLED=false` for the demo.
  - **Plain-language failures**: chat and plan errors lead with what happened and what to do; the raw error code and detail stay visible underneath, which still satisfies the honest-failure directive. Replaced jargon: Dispatch → Send, Fork → Branch, Focus Lens → Focus On, "Build Steps". Removed the developer-only Health API and Users footer links.
  - **Aesthetic directive updated**: CLAUDE.md (AGENTS.md is a symlink to it) now describes the make.hmc.edu gold-on-black theme actually in use instead of the old black-and-white Greek theme. A darker sidebar was suggested but deferred as a branding decision.
- **Bugs Found & Fixed**:
  - **Mobile chat bar wasn't docked**: below 960px, `body` had no definite height, so `main` (`flex: 1`, basis 0%) grew to its content and pushed the "docked" chat bar to the end of the page. Fixed by pinning `body.app-shell` to `100dvh`.
  - **`hidden` ignored by flex containers**: "Sign In / Create Account" showed with `AUTH_ENABLED=false`, and the team-scope toggle and owner row showed on unsaved sample plans. Added a global `[hidden] { display: none !important }` rule. Sync no longer opens a sign-in modal when auth is off.
  - New Project didn't clear the previous BOM or conversation.
  - Static asset version bumped to `?v=16`.
- **Accessibility**: Escape closes the popover, then the drawer (returning focus to its toggle), then the overlay sidebar. Drawer tabs follow the WAI-ARIA tabs pattern with Arrow, Home and End keys. Sync and footer links meet 44px touch targets. The drawer toggle reads "Tools" under 960px instead of being clipped. The review's "missing chat focus ring" finding was wrong: `.chat-fieldset:focus-within` already shows a gold border.
- **Verification**:
  - Full test suite: **130/130 passed**. Two frontend assertions moved from the template to `app.js` (`chat-message`, `chat-bubble`, `<time class="chat-time">`), because message bubbles are rendered by JS now that the static welcome bubble is gone. No other test changes.
  - `node --check app/static/js/app.js` passes.
  - Headless Chrome (CDP) walkthroughs at 390×844 and 1440×900, run on a throwaway SQLite DB with no LLM keys, with no horizontal overflow at either width:
    - welcome and starters
    - sample plan → plan → build
    - complete, undo and finish
    - build-log export
    - drawer tabs and Escape handling
    - the `GEMINI_NOT_CONFIGURED` error
    - the discovery screen, with the discover endpoint stubbed in the browser
  - **Not verified**: real Gemini discovery and plan generation end to end, and team/assignment flows on a saved multi-member project.
- **Next Steps**:
  - Review and merge PR #24, then smoke-test on Railway with real Gemini keys, especially discovery → plan on a phone.
  - Run a short usability check with 2–3 students: can they get from a blank screen to their first build step without help?
  - Decide on the sidebar color, and whether CSV upload should be role-gated once accounts are re-enabled.

---

## 2026-12-06: Live-API Verification of the UI Review Changes

- **Branch**: `feat/ui-review-fixes` (PR #24)
- **Focus**: The earlier review ran with no LLM keys. This pass used the real Gemini and DigiKey keys from `.env` against a throwaway SQLite database. Every feature was driven in headless Chrome at 390×844 and 1440×900 to confirm the UI stays clean and clear with real model output.
- **Exercised live**:
  - Idea → Gemini discovery questions, including empty-answer validation and "I don't know".
  - Gemini plan generation: 6–7 steps, BOM, block diagram, guides.
  - Reopening saved projects; build mode; a step-scoped question to Wally.
  - Complete/undo persisted on the server.
  - Chat branching.
  - Team invite (unknown and known email), subsystem leads, auto-assigned owners, member removal.
  - DigiKey enrichment.
  - Live HMC shop sync: 46 tools; inventory API honestly reports HTTP 401 behind SSO.
  - CSV import, stockroom search, and the CAD placeholder.
- **Bugs Found & Fixed**:
  - **Team (pre-existing Phase 6 frontend/backend mismatches)**:
    - The UI sent `subsystem_focus`, but the API expects `assigned_subsystem`, so chosen leads were silently dropped.
    - The UI read `user_name`/`user_email` instead of `name`/`email`, so everyone displayed as "Teammate".
    - The invite-by-email form was never un-hidden.
    - The member-card markup didn't match the CSS class names.
    - All fixed; removing a teammate now asks for confirmation.
  - **DigiKey matched nothing**: LLM part names like "Capacitive Soil Moisture Sensor v1.2" return zero results, while simpler keywords match. `search_part()` now falls back through simplified keywords (`keyword_candidates()`, unit-tested), taking enrichment from 0/3 to 2/3 external parts. Because keyword search can return a plausible but wrong part, the UI labels results "Closest DigiKey match — check before ordering".
  - **Parts list overflowed the 440px drawer**: now stacked cards, with the always-empty Subsystem column removed. A visually hidden `thead` escaping the drawer made the page taller; fixed by anchoring it in a positioned container and clipping the app shell (`overflow: clip`).
  - **CAD tab overclaimed** "active and connected" for a placeholder bridge. It now says no CAD tool is connected.
  - **Rendering and copy**: raw `###` headings in Wally replies now render as headings. Leftover "Fork from here" wording changed to "Branch". CSV import uses its status line instead of `alert()`.
- **Workflow Polish from Live Use**:
  - Sticky mobile primary action in every stage: Generate Full Plan → Start Build → Done · Next.
  - The toast moves to the top on phones so it never covers that button.
  - An Aesthetic filter chip, because generated plans use that subsystem.
  - The sidebar lists newest first and labels abandoned discoveries "DRAFT • QUESTIONS PENDING".
  - The team-steps toggle and owner dropdowns are hidden on solo projects.
  - The drawer toggle hides while the drawer is open on desktop, so the top bar doesn't wrap.
- **Verification**: **131/131 tests passed** (one new DigiKey keyword test), and `node --check` passes. Final sweep at both widths: no horizontal overflow and no page shift with the drawer open.
- **Next Steps**:
  - Consider asking Gemini for DigiKey-friendly part names (manufacturer part numbers) when generating the BOM.
  - Decide whether discovery should create a saved project before the plan exists, since abandoned drafts accumulate in the sidebar.

---

## 2026-12-06: Save Projects Only After Plan Generation; DigiKey-Friendly Part Names

- **Branch**: `feat/ui-review-fixes` (PR #24)
- **Decisions** (requested after the live-API pass):
  - **Deferred save**: `POST /api/projects/discover` no longer creates a DRAFT project for a new idea. It returns an unsaved `draft` (title, idea, vision summary) that the frontend keeps in memory during the questions stage. The new `POST /api/projects/generate-plan` creates the project and its plan together and saves nothing if Gemini fails. `/{id}/generate-steps` remains for regenerating saved projects, and re-running discovery on a saved project still updates it. Plan persistence is shared via `_persist_generated_plan()`.
  - **Trade-off**: closing the tab during the questions stage loses the answers. This was accepted to avoid sidebar clutter from abandoned ideas.
  - **DigiKey-friendly naming**: the plan prompt now requires one purchasable part per BOM line, with the manufacturer part number first when a real, common one exists (never invented). No "A or B" alternatives or version tags go in `part_name`; substitutes go in `external_purchase_note`.
  - **Exact matching**: the DigiKey lookup tries part-number tokens first, accepted only on an exact match, and the parser prefers DigiKey `ExactMatches` over keyword ranking (previously "A000005" resolved to a USB plug).
- **Verification**:
  - **136/136 tests passed**. New tests cover: discovery saves nothing, a failed generation saves nothing, regenerate still works, the prompt naming rules, part-number token extraction, and the exact-match preference.
  - Each commit was checked on its own.
  - Live Gemini + DigiKey on a fresh scratch DB:
    - Discovery and an abandoned idea left the sidebar empty; generating saved exactly one project.
    - Across two live plans, 6 of 7 external parts matched and 5 were the intended part: Arduino Nano A000005, ESP32-DevKitC-32E, DFRobot SEN0193, TCRT5000, plus the L298N chip rather than a breakout module.
    - A generic "TT DC gear motor" still matched a bracket, which is why results stay labelled "closest match — check before ordering".
- **Next Steps**: consider letting students mark a DigiKey match as wrong or pick from the top 3 results.

---

## 2026-12-07: Demo Day Practice Feedback (Lecture 26)

- **Summary Across 4 Practice Cards**:
  - `4/4` visitors tried the app themselves, `4/4` could read the screen clearly, and `4/4` confirmed the QR code took them cleanly to the portfolio site; `3/4` reported the app worked live smoothly while `1/4` ran into a hiccup around sign-in and group collaboration.
- **Feedback Cards Collected**:
  1. **Christian** — ![Demo Day practice feedback card — Christian](process/demo_day_practice_card_1_christian.jpg)
     - *In one sentence:* "A guided prototyping assistant at Mudd"
     - *Live / Try / Screen / QR:* Yes / Yes / Yes / Yes
     - *What landed:* "It worked smoothly I got to see everything"
     - *Q&A:* "How specific can build instructions be? He answered well about Gemini API"
     - *Fix for Demo Day:* "Allow all process buttons to be clickable to demo whole workflow"
  2. **Ishita Raje** — ![Demo Day practice feedback card — Ishita Raje](process/demo_day_practice_card_2_ishita_raje.jpg)
     - *In one sentence:* "Any 5C builder, beginner and advanced"
     - *Live / Try / Screen / QR:* Yes / Yes / Yes / Yes
     - *What landed:* "Worked well, I liked the chatbot page"
     - *Q&A:* "Which API keys are used and why? Good explanation for Digikey API"
     - *Fix for Demo Day:* "Cut down the one-minute spiel, add McMaster Carr API if there is one to have both mechanical and electronics support"
  3. **William** — ![Demo Day practice feedback card — William](process/demo_day_practice_card_3_william.jpg)
     - *In one sentence:* "For students with access to machine shop - make projects for portfolio"
     - *Live / Try / Screen / QR:* Yes / Yes / Yes / Yes
     - *What landed:* "Works well, has safety measures"
     - *Q&A:* "There will be a way to sign in soon - in progress"
     - *Fix for Demo Day:* "Have an easy way to access the dashboard, make the 'MAKE' clickable"
  4. **Hunter Wilson** — ![Demo Day practice feedback card — Hunter Wilson](process/demo_day_practice_card_4_hunter_wilson.jpg)
     - *In one sentence:* "Makerspace assistant"
     - *Live / Try / Screen / QR:* With a hiccup / Yes / Yes / Yes
     - *Where he got stuck:* "Group-thing and signin"
     - *Q&A:* "When collab? Later was answer"
     - *Fix for Demo Day:* "Fix logins and groups. Kinda buggy."
- **What Changed Immediately After Demo Day Practice**:
  - Prioritized William's and Hunter's #1 blocker right away in **PR #28** (`feat/google-oauth-guest-mode`: Google/Gmail OAuth sign-in, guest mode with bottom-left save warning so users don't lose work before logging in, strict private Sync isolation, and pre-signup Gmail teammate invites) and **PR #29** (`feat/forgot-password`: Forgot Password & email reset flow).
  - Planned to trim the spoken intro pitch down to a tighter 1-minute script per Ishita's feedback; logged making the `MAKE` wordmark clickable to return to the dashboard (William), allowing stage-tracker tabs to jump freely during demos (Christian), and investigating mechanical hardware lookup (McMaster-Carr alongside DigiKey, Ishita) as post-course roadmap items.

---

## 2026-12-07: Google/Gmail OAuth Sign-In, Frictionless Guest Mode & Private Sync Isolation

- **Branch**: `feat/google-oauth-guest-mode`
- **Deliverables Implemented**:
  - **Google OAuth 2.0 Sign-In (`app/services/google_oauth.py`, `app/routers/auth.py`, `app/models/domain.py`, `app/database.py`, `app/services/auth.py`)**:
    - Added `User.google_sub` + idempotent `init_db()` column migration, defaulted `AUTH_ENABLED` to `true`, and implemented `GET /api/auth/providers`, `GET /api/auth/google/login`, and `GET /api/auth/google/callback` with `HttpOnly` CSRF state validation and session cookies.
  - **Guest Mode + Auto-Save on Sign-In (`app/routers/projects.py`, `app/models/schemas.py`, `app/static/js/app.js`)**:
    - Guests can use Wally immediately without logging in via `POST /api/projects/discover`, `POST /api/projects/preview-plan` (zero DB writes), and `POST /api/projects/guest-chat`; signing in automatically persists any stashed guest build privately via `POST /api/projects/save-guest`.
  - **Strict Project Sync Privacy & Pre-Signup Gmail Team Invites (`app/routers/projects.py`)**:
    - Unauthenticated `GET /api/projects` now returns `[]` and private user projects return `401`/`403` to non-members so Sync only shows projects owned by or shared with the signed-in user.
    - Inviting a teammate's Gmail (`POST /api/projects/{id}/members`) before they have signed in creates a placeholder account with auto-assigned steps and automatically links their real name and `google_sub` when they sign in with Google.
  - **Bottom-Left Save Warning & Semantic Google Buttons (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added `#guest-save-warning` (`"Not signed in — builds won't save"` -> switches to `"Unsaved build — sign in to save"` once a guest generates a plan), `#btn-google-signin`, and `#btn-modal-google-signin` (`?v=19`, zero `<div>` tags).
- **Verification**:
  - Added `tests/backend/test_google_oauth_guest.py` and `test_google_oauth_and_guest_warning_ui_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified `node --check app/static/js/app.js` and full pytest suite: **149/149 passed in 6.99s**.

---

## 2026-12-08: Forgot Password & Email Reset Flow

- **Branch**: `feat/forgot-password`
- **Deliverables Implemented**:
  - **Reset Token Schema & Idempotent Migration (`app/models/domain.py`, `app/database.py`)**:
    - Added `User.reset_token_hash` (SHA-256 hash of 32-byte URL-safe token, never plaintext) and `User.reset_token_expires_at` (15-minute TTL).
    - Updated `init_db()` to add both columns idempotently, creating `reset_token_expires_at` as `TIMESTAMP WITH TIME ZONE` and automatically upgrading any existing PostgreSQL `timestamp without time zone` column to `TIMESTAMP WITH TIME ZONE` (`USING reset_token_expires_at AT TIME ZONE 'UTC'`).
  - **Zero-Extra-Dependency Email Delivery (`app/services/email_service.py`, `.env.example`)**:
    - Implemented `EmailService` supporting Resend HTTP API (`RESEND_API_KEY` + optional `EMAIL_FROM`, using existing `httpx`) or standard SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, using Python stdlib `smtplib` for Gmail App Passwords or any SMTP relay).
    - Returns honest `503 EMAIL_NOT_CONFIGURED` directing Gmail/`@g.hmc.edu` users to "Continue with Google" when neither provider is configured.
  - **Auth Endpoints (`app/routers/auth.py`, `app/models/schemas.py`)**:
    - Added `POST /api/auth/forgot-password` (non-enumerating `200` on valid email config, sends `/?reset_token=...` link) and `POST /api/auth/reset-password` (verifies hashed token & UTC expiry, hashes new password, clears single-use token, and sets `wally_session` cookie).
  - **Semantic Frontend UI (`app/templates/index.html`, `app/static/css/style.css`, `app/static/js/app.js`)**:
    - Added `forgot` and `reset` modes inside `<dialog id="auth-modal">` (`?v=20`, zero `<div>` tags), `#btn-auth-forgot` link on Login view, `#btn-auth-back-login` toggle, `#auth-success-msg`, and automatic `?reset_token=` query parameter handling on load.
- **Technical Catch**:
  - SQLModel `0.0.48` maps `datetime` fields to `UTCDateTime` (`DateTime(timezone=True)`), which requires timezone-aware `datetime.now(timezone.utc)` values on bind and `TIMESTAMP WITH TIME ZONE` on PostgreSQL; a naive `TIMESTAMP` column shifts values by the local Postgres session timezone (`America/Los_Angeles`) on round-trip. Keeping `TIMESTAMP WITH TIME ZONE` plus an SQLite-safe naive-to-UTC fallback avoids timezone drift across both Postgres and SQLite.
- **Verification**:
  - Added `tests/backend/test_password_reset.py` (3 backend tests covering `503` unconfigured behavior, full Resend/reset/replay/restart lifecycle, and idempotent migration) and `test_forgot_password_ui_elements` in `tests/frontend/test_slice3_ui.py`.
  - Verified `node --check app/static/js/app.js` and full pytest suite: **153/153 passed in 7.88s**.
