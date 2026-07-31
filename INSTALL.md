# Installation Guide

This guide provides step-by-step instructions to set up the **AI Job Apply Automation Framework** locally.

---

## Prerequisites
1. **Python**: Python 3.11, 3.12, or 3.13.
2. **Pip**: Standard Python package manager.
3. **Google Chrome / Chromium**: Auto-installed by Playwright.

---

## 1. Local Environment Set Up

### Step 1: Clone the Repository
Navigate to your project root folder where the workspace files reside.

### Step 2: Create a Python Virtual Environment
```bash
# Windows
python -m venv .venv

# macOS/Linux
python3 -m venv .venv
```

### Step 3: Activate the Virtual Environment
```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# Windows (Command Prompt)
.venv\Scripts\activate.bat

# macOS/Linux
source .venv/bin/activate
```

### Step 4: Install Python Dependencies
```bash
pip install -r requirements.txt
```

### Step 5: Install Playwright Browsers & System Dependencies
```bash
playwright install chromium
playwright install-deps chromium
```

---

## 2. Configuration (`.env` & `config/`)

### Step 1: Configure Environment Variables
Copy or create a `.env` file in the root directory (refer to the existing template):
- Fill in your `SECRET_KEY` (used for cookie encryption).
- Provide API Keys: `GEMINI_API_KEY` (highly recommended for dynamic matching/questions answering).
- Provide platform credentials (e.g. `NAUKRI_USERNAME` and `NAUKRI_PASSWORD`).
- Configure Slack/Telegram credentials if you want system run alerts.

### Step 2: Configure Candidate Resume Profile
Modify [resume.json](file:///d:/Projects/JobAutomation/config/resume.json):
- Enter your email, phone, location, skills, CTC parameters, target roles, preferred locations, and work modes.

---

## 3. Running the Automation (Unified Command)
To launch the direct sequential scrape-match-apply pipeline:
```bash
# Activate the virtual environment first
.venv\Scripts\Activate.ps1

# Run the unified pipeline
python run.py
```
This single script executes:
1. Playwright browser initialization.
2. Direct headful/headless login.
3. Live card scrape based on search parameters from `resume.json`.
4. Gemini AI matching score calculation.
5. In-context dynamic application form-filling and resume submission (for scores >= 80%).

---

## 4. Verification & Testing
To run the framework's test suite and check pipeline integration:
```bash
python -m pytest
```
All tests should compile and pass successfully.

---

## 5. Scaling & VPS Production Deployment (Docker & CD)

To deploy the application in production on a VPS (like `techpanda.job.com`) supporting high multi-user concurrency (up to 100 simultaneous users), follow these instructions:

### Containerized Deployment (Recommended)
We provide a multi-container `docker-compose.yml` defining the FastAPI dashboard service and a PostgreSQL database.

1. **Build and Start Containers**:
   ```bash
   docker compose up -d --build
   ```
   This compiles the Playwright Python runtime, fetches system libraries, initiates a PostgreSQL DB, runs database auto-migrations, and exposes the app on port `8000`.

2. **Configure Scale Settings (`.env` or Docker env)**:
   - **`DATABASE_URL`**: Set to your PostgreSQL connection string:
     `postgresql://postgres:password@db:5432/job_automation_db`
   - **`MAX_CONCURRENT_BROWSERS`**: Controls how many Chromium browsers can run in parallel globally (default `5`). If more users start automation, their browser sessions queue up safely, preventing memory/CPU exhaustion.

3. **Google Sign-In Domain Setup**:
   To authenticate users on `techpanda.job.com`, add your VPS host address to your Google Cloud Console JavaScript Origins & Redirect URIs:
   - Authorized Javascript origins: `http://techpanda.job.com` (and `https://techpanda.job.com`)
   - Authorized redirect URIs: `http://techpanda.job.com/` (and `https://techpanda.job.com/`)

### Continuous Deployment (CI/CD)
The `.github/workflows/deploy.yml` deployment script runs automatically on pushes to the `main` branch. 

To enable this, configure the following secrets in your GitHub repository (**Settings > Secrets and variables > Actions**):
- **`VPS_HOST`**: Host domain or IP (e.g., `techpanda.job.com`).
- **`VPS_USER`**: SSH login username (e.g., `root`).
- **`VPS_SSH_KEY`**: The SSH private key associated with the server.
