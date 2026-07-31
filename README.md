# AI Job Apply Automation Framework

An automated Python framework designed to run end-to-end job application lifecycles. It automates scraping job postings, evaluating candidate relevance using AI models, applying to matched jobs via Playwright browser actions, and maintaining local execution logs and telemetry reports.

---

## 🏗️ System Architecture

The project enforces strict separation of concerns between core automation logic, AI decision-making components, and local storage layers.

### System Components Diagram
```mermaid
graph TD
    subgraph Interface Layer
        CLI[Typer CLI - main.py]
        Pipeline[Unified Pipeline - run_pipeline.py]
    end

    subgraph Core Orchestration
        Scheduler[APScheduler - scheduler/job_scheduler.py]
        ScraperEng[Scraper Engine - scrapers/naukri.py]
        MatchEng[AI Matcher - matcher/ai_score.py]
        ApplyEng[Auto-Apply Engine - apply/easy_apply.py]
        AIEng[Question Answerer - ai/answer_generator.py]
    end

    subgraph Data & Infra
        Playwright[Playwright Async Browser]
        LLM[Gemini API]
        SQLite[SQLite DB - utils/database.py]
        Alerts[Telegram / Slack / Email - utils/notifier.py]
        Reports[Report Generator - reports/generator.py]
    end

    CLI --> Pipeline
    Scheduler --> Pipeline
    Pipeline --> ScraperEng
    Pipeline --> MatchEng
    Pipeline --> ApplyEng
    ScraperEng --> Playwright
    MatchEng --> LLM
    ApplyEng --> Playwright
    ApplyEng --> AIEng
    AIEng --> LLM
    Pipeline --> SQLite
    Pipeline --> Reports
    Pipeline --> Alerts
```

### Database Entity-Relationship (ER) Diagram
```mermaid
erDiagram
    JOB {
        int id PK
        string title "Job Title"
        string company "Company Name"
        string location "Job Location"
        string experience "Experience Needed"
        string salary "Offered Salary Range"
        string job_url UK "Url of posting"
        string posted_date "Posted age text"
        string skills "Required skills list"
        string description "Full job description text"
        string recruiter "Recruiter details text"
        bool easy_apply_available "Naukri direct apply flag"
        datetime scraped_at "Timestamp of scrape"
        string platform "naukri, linkedin, indeed"
        float match_score "AI match score percentage"
        string status "new, matched, skipped, applied, failed"
    }
    APPLICATION {
        int id PK
        int job_id FK "Reference to JOB table"
        string status "applied, failed, skipped"
        datetime applied_at "Timestamp of apply"
        string cover_letter "Custom generated letter text"
        string answers "JSON of submitted questionnaire answers"
        string error_message "Error exception details if failed"
        string screenshot_path "Local path to success/failure screenshot"
    }
    JOB ||--o| APPLICATION : "has one"
```

### Automation Sequence Diagram
```mermaid
sequenceDiagram
    autonumber
    participant U as User / Scheduler
    participant P as Pipeline (run_pipeline.py)
    participant SC as Naukri Scraper
    participant M as AI Matcher Engine
    participant A as Auto-Apply Engine
    participant DB as SQLite Database
    
    U->>P: 1. Start execution
    P->>SC: 2. Check early access roles & click 'Share interest'
    P->>SC: 3. Search and scrape job listings
    SC->>DB: 4. Save raw job metadata (status="new")
    P->>M: 5. Trigger job matching for 'new' jobs
    M->>M: 6. Match JD vs Resume profile (Local Heuristics / LLM)
    M->>DB: 7. Update match score & status ("matched" / "skipped")
    P->>A: 8. Trigger Auto-Apply on "matched" jobs
    A->>A: 9. Perform Playwright Easy Apply (answers forms & uploads resume)
    A->>DB: 10. Record application log & save confirmation screenshot
    P->>DB: 11. Synchronize backup JSON lists
    P->>DB: 12. Compile PDF/Excel/CSV reports
```

---

## 🤖 Advanced Auto-Apply Features & Q&A Cache

The Auto-Apply engine uses a sequential browser automation handler specifically optimized for Naukri chatbot screening panels:

1. **Contextual Q&A Caching (`data/qa_answers.json`)**:
   - Every screening question answered (manually or dynamically) is normalized and saved to a persistent cache file.
   - **Fuzzy Matching**: When a new question is encountered, the framework uses stop-word filtering and Jaccard-overlap similarity checks. If a matching question exists in the cache with a similarity score of $\ge 75\%$, it automatically retrieves and enters the answer without prompting the user.

2. **Custom Chatbot Controls & Element Handling**:
   - **Rich Editable Divs**: Seamlessly handles web chat textareas, standard textboxes, and custom editable layouts like `div[contenteditable="true"]` or `[role="textbox"]`.
   - **Custom Radio/Checkbox Inputs**: Detects and clicks styled labels or parent elements of radio/checkbox buttons to avoid Playwright click-outside viewport exceptions.
   - **Save / Next Button Navigation**: Automatically discovers panel submission widgets through case-insensitive hierarchical regex match on buttons, spans, divs, or roles.

3. **Fallback & Manual Assistance Mode**:
   - For unrecognized widgets or complex security checks, the terminal halts execution and prompts the user to perform the action in the browser, continuing instantly once they press Enter in the terminal.

4. **Robust Success Confirmation**:
   - Concurrently monitors browser tab titles (for `"Apply Confirmation"`), redirect URLs, and success banner elements to capture application completion screenshots and update logs.

5. **Support for Alternative Apply Buttons**:
   - Detects and clicks primary buttons or links containing `"I am interested"` or `"Interested"` on walk-in or direct interest-declaration listings, preventing them from being skipped.

---

## 🚀 Early Access Recommended Roles & Evasion

* **Early Access Checking**: Automatically scans the Naukri homepage after login for the `"Early access roles from top companies"` section. If present, it navigates to the list page and clicks all available `"Share interest"` buttons dynamically using a list-shift-aware algorithm.
* **Fresh Context Execution**: Session cookies are cleared on every startup. The framework deletes existing cached session JSON files and starts a completely clean browser context on every run to guarantee fresh recommendations and bypass anti-bot mechanisms.

---

## 📁 Data Input & Output Areas

### 📥 Input Files (Configure These)
* **`config/resume.json`**: Primary candidate details configuration. Stores experience years, current/expected CTC, target job titles, search locations, notice period days, and resume upload files. Used by scrapers, matchers, and pipelines.
* **`config/settings.json`**: Controls browser setup and AI scoring:
  - `ai_matcher` (boolean): Set to `true` to enable deep LLM semantic matching, or `false` to skip AI scoring and apply directly for all filtered jobs.
  - `ai_model` (string): The identifier of the active AI model to use for scoring (e.g. `gemini-3.5-flash`).
  - `headless` (boolean): Run Chrome browser in headful (`false`) or headless (`true`) mode.
  - `enable_easy_apply` (boolean): Enable or disable automated Playwright form filling.
* **`config/keywords.json`**: Custom keyword maps for heuristic resume score checking.

### 📤 Output Files & State (Do Not Track in Git)
* **`data/jobs.db`**: Main SQLModel/SQLite database of all scraped job postings, match scoring logs, and status entries (`new`, `matched`, `skipped`, `applied`, `failed`).
* **`data/qa_answers.json`**: Cumulative cache mapping normalized screening questions to validated responses. Build a personal automated Q&A bank.
* **`data/applied_jobs.json` / `failed_jobs.json`**: High-level JSON flat files backing up database logs.
* **`screenshots/`**: Directory containing confirmation screenshots of successful or failed Easy Apply attempts.
* **`data/manual_applications.txt`**: Logs jobs with high match scores that require application external to Naukri (direct site redirect).

---

## 📁 Project Structure

```
AI-Job-Automation/
│
├── config/
│   ├── resume.json         # Candidate resume profile config (skills, CTC, preferred location)
│   ├── settings.json       # Browser headless mode, timeouts, AI models settings
│   └── keywords.json       # Keyword semantic maps (strong, soft, role targets)
│
├── data/
│   ├── jobs.db             # Primary SQLite relational database
│   ├── applied_jobs.json   # Backup JSON list of successfully applied jobs
│   └── failed_jobs.json    # Backup JSON list of failed applications
│
├── logs/                   # Loguru execution logs rotated by file size
├── screenshots/            # Action screenshots taken on application success/failure
│
├── browser/
│   ├── playwright_manager.py # Async Playwright Chrome driver engine with anti-bot evasion
│   ├── login.py            # Platform authentication manager (manual OTP fallback)
│   └── captcha_handler.py  # CAPTCHA challenge detection and manual solver pause loop
│
├── scrapers/
│   ├── base_scraper.py     # Abstract Base scraper defining job scraping interfaces
│   ├── naukri.py           # Naukri-specific scraper (roles, locations, exp search)
│   ├── linkedin.py         # Pluggable LinkedIn scraper stub
│   └── indeed.py           # Pluggable Indeed scraper stub
│
├── matcher/
│   ├── resume_matcher.py   # Heuristic matching engine (salary, location, exp checks)
│   └── ai_score.py         # Gemini LLM semantic matcher (computes detailed score & reasons)
│
├── apply/
│   ├── easy_apply.py       # Modal clicker and apply completion coordinator
│   ├── form_filler.py      # Playwright helpers to fill text, radio, upload files
│   └── questionnaire.py    # Standard screening question matching mapper
│
├── ai/
│   ├── cover_letter.py     # Generates custom cover letters using Gemini
│   └── answer_generator.py # Formulates answers to application questions dynamically
│
├── scheduler/
│   └── job_scheduler.py    # APScheduler cron executor (Runs at 9AM, 12PM, 3PM, 6PM)
│
├── reports/
│   └── generator.py        # Report compiler (Excel, PDF, CSV, JSON, HTML)
│
├── utils/
│   ├── logger.py           # Loguru rotation configuration
│   └── notifier.py         # Dispatch alerts to Slack / Telegram / SMTP Email
│
├── main.py                 # Typer CLI Command router
├── requirements.txt        # Full Python pip libraries list
└── INSTALL.md              # Setup and installation details
```

---

## 💻 CLI Usage Guide

Execute automation commands directly from your terminal:

* **Run Unified Pipeline**: Run real-time unified scrape-match-apply pipeline.
  ```bash
  python main.py run
  ```
* **Trigger Job Scraper**: Run browser scraper to fetch new postings.
  ```bash
  python main.py scrape
  ```
* **Trigger AI Matcher**: Run resume matching and compute relevance scores.
  ```bash
  python main.py match
  ```
* **Trigger Auto-Apply**: Run automated apply processes for matched jobs.
  ```bash
  python main.py apply
  ```
* **Start Cron Scheduler**: Run background daemon scheduler (9 AM, 12 PM, 3 PM, 6 PM).
  ```bash
  python main.py scheduler
  ```
* **Compile Reports**: Export application logs to reports folder.
  ```bash
  python main.py report
  ```

---

## 🔒 Security Best Practices
- **No Credentials Hardcoding**: All secrets, email configs, and API tokens are dynamically loaded from `.env` (which is excluded from Git via `.gitignore`).
- **Session Protection**: Session cookie JSON files are stored locally on your machine and are never shared or uploaded.