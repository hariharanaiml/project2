# CareerOS AI

Adaptive Career Intelligence & Employability Platform.

CareerOS AI is a data-driven career development platform that helps students discover technology careers, evaluate real technical skills through objective assessments, identify weighted skill gaps, calculate career readiness, and receive transparent recommendations.

## Architecture

```
project 2/
  backend/           FastAPI, SQLAlchemy 2.0, PostgreSQL, Alembic, JWT, Argon2
  frontend/          React 18, Vite, TypeScript, Tailwind CSS, shadcn-style UI
  docker-compose.yml PostgreSQL 16 (published on host port 5433)
```

- **Frontend** connects to the backend through typed API client functions (`frontend/src/lib/api.ts`, `frontend/src/lib/phase2Api.ts`).
- **Secrets** remain strictly in backend `.env` variables (`SECRET_KEY`, `DATABASE_URL`, optional `LLM_API_KEY`). The frontend only needs `VITE_API_BASE_URL`.
- **Modularity:** Monolithic backend organized into domain modules (`auth`, `students`, `careers`, `skills`, `assessments`, `intelligence`).

---

## Phase 2: Career Exploration & Skill Intelligence

### 1. Database Models & Schema
- **`career_roles`**: 6 canonical technology roles (`full-stack-developer`, `backend-developer`, `data-analyst`, `data-engineer`, `ai-ml-engineer`, `cloud-engineer`), with responsibilities, prerequisites, typical tools, and example projects.
- **`skills`**: 25 canonical technical skills categorized across Frontend, Backend, Data, AI/ML, and Cloud/DevOps.
- **`role_skills`**: Weighted association linking roles to skills with `required_proficiency` (1-5) and `importance_weight` (0.1 - 1.0).
- **`assessments`**: Role-specific technical assessments with estimated completion times.
- **`assessment_questions`**: 48 structured multiple-choice questions (8 per role) with difficulty levels (1-4). Correct answers and explanations are stored securely on the backend and are **never exposed** through public question retrieval endpoints.
- **`assessment_attempts`**: Tracks student attempts, statuses, correct counts, and timestamps.
- **`assessment_answers`**: Persists student question responses, correctness, and timestamped submissions.
- **`student_skills`**: Tracks student competency levels (1.0 - 5.0), verified flags (`is_verified`), evidence sources (`assessment`, `self_reported`, `mixed`), and last assessed dates.

### 2. Proficiency Scale (1 - 5)
- **1 — Beginner:** Foundational awareness of basic concepts and syntax; requires structured guidance.
- **2 — Basic:** Can implement small, isolated components or scripts with documentation.
- **3 — Intermediate:** Independently builds production-quality features, handles error cases, and debugs issues.
- **4 — Advanced:** Designs scalable architectures, optimizes performance, and mentors others.
- **5 — Expert:** Deep domain mastery, complex system troubleshooting, and technical strategy.

### 3. Evidence Hierarchy
1. **Assessment Evidence (Strong / Verified):** Demonstrates objective competency via timed multiple-choice assessments graded securely on the backend (`is_verified = True`, `evidence_source = "assessment"` or `"mixed"`).
2. **Self-Reported Evidence (Baseline / Unverified):** Declared during onboarding or profile editing. Treated conservatively as baseline (`proficiency_level = 1.5`, `is_verified = False`, `evidence_source = "self_reported"`). Never claimed to be verified without assessment evidence.
3. **Missing Evidence (Unknown):** Handled explicitly as `proficiency_level = None` and `evidence_source = "unknown"`. Missing evidence is **never silently treated as zero proficiency**.

### 4. Deterministic Calculation Formulas

#### Assessment Proficiency Calculation
$$\text{Weighted Accuracy} = \frac{\sum_{i \in \text{correct}} \text{difficulty}_i}{\sum_{i \in \text{all}} \text{difficulty}_i}$$
$$\text{Proficiency} = \text{clamp}(1.0 + 4.0 \times \text{Weighted Accuracy}, 1.0, 5.0)$$

#### Career Matching Formula
$$\text{Match Score} = 0.75 \times \text{SkillAlignment} + 0.15 \times \text{InterestAlignment} + 0.10 \times \text{PreferredCareerBonus}$$
- **SkillAlignment (0 - 100):** Weighted average ratio $\min(1.0, \frac{\text{Current Proficiency}}{\text{Required Proficiency}})$ across all role skills.
- **InterestAlignment (0 - 100):** Overlap ratio between student profile interests and role domain keywords.
- **PreferredCareerBonus (0 - 100):** 100 if preferred career matches role title/slug, 50 if category matches, else 0.
- *Notice:* The match score reflects current skill alignment and declared trajectory, **not an employment probability**.

#### Skill Gap Calculation
$$\text{Gap} = \max(0, \text{Required Proficiency} - \text{Current Proficiency})$$
$$\text{Priority Score} = \text{Importance Weight} \times \text{Gap}$$
$$\text{Overall Gap Score} = \frac{\sum (\text{Importance Weight} \times \text{Gap})}{\sum (\text{Importance Weight} \times \text{Required Proficiency})} \times 100$$
$$\text{Readiness Alignment} = \max(0, 100 - \text{Overall Gap Score})$$

### 5. AI Integration & Deterministic Fallbacks
- An optional configurable LLM provider (`LLM_API_KEY`, `LLM_MODEL`) generates natural-language insights (assessment summaries, skill gap guidance).
- **Strict Guardrail:** LLM is strictly prohibited from calculating, altering, or inventing scores, gaps, questions, or achievements.
- All AI responses are validated using strict Pydantic schemas. If the LLM call fails, times out, or produces invalid output, the system seamlessly falls back to deterministic rule-based explanations.

---

## API Endpoints (v1)

### Authentication & Profile
- `POST /api/v1/auth/register` — Register a new student account
- `POST /api/v1/auth/login` — Authenticate and receive JWT access token
- `GET /api/v1/auth/me` — Authenticated user details
- `POST /api/v1/auth/logout` — Client token invalidation acknowledgment
- `GET /api/v1/students/me` — Authenticated student profile
- `PUT /api/v1/students/me` — Update student profile
- `GET /api/v1/students/me/onboarding-status` — Check onboarding completion
- `POST /api/v1/students/me/complete-onboarding` — Submit onboarding wizard

### Career Catalogue & Skills
- `GET /api/v1/careers` — List all 6 career roles (supports `?search=` and `?category=`)
- `GET /api/v1/careers/{career_id}` — Full career role details, projects, and requirements
- `GET /api/v1/careers/{career_id}/skills` — Required skills and weights for a role
- `GET /api/v1/skills` — Canonical catalogue of 25 technical skills
- `GET /api/v1/students/me/skills` — Authenticated student's tracked skills & evidence sources

### Technical Assessments
- `GET /api/v1/careers/{career_id}/assessment` — Fetch assessment questions (answers redacted)
- `POST /api/v1/assessments/{assessment_id}/attempts` — Start a new assessment attempt
- `GET /api/v1/assessments/attempts/{attempt_id}` — Retrieve attempt results
- `POST /api/v1/assessments/attempts/{attempt_id}/submit` — Grade answers and update skill proficiencies
- `GET /api/v1/assessments/attempts` — Student's assessment attempt history

### Career Intelligence & Matching
- `GET /api/v1/students/me/career-matches` — Deterministic ranked career recommendations
- `GET /api/v1/students/me/career-matches/{career_id}/skill-gaps` — Weighted skill gap analysis

---

## Phase 3: Personalised AI Learning Roadmaps

### 1. Database Models & Schema
- **`roadmaps`**: User-scoped learning plans targeting a `CareerRole` with `duration_weeks`, `weekly_learning_hours`, `status` (`draft`, `active`, `completed`, `archived`), and `generation_method`.
- **`roadmap_phases`**: Sequential phases (`sequence_number`, `start_week`, `end_week`, `status`) organizing learning into Foundations, Core Architecture, Advanced Optimization, and Capstone Synthesis.
- **`roadmap_items`**: Actionable tasks (`concept`, `practice`, `assessment`, `project`) linked to `skills`, with `learning_objective`, `estimated_hours`, `difficulty` (1-5), `due_date`, `status` (`pending`, `in_progress`, `completed`, `skipped`), and `completed_at`.
- **`roadmap_resources`**: Verified official documentation URLs (`is_verified=True`, `verification_status="verified"`) or clearly labeled suggested exercises (`url=None`, `verification_status="suggested"`). URLs are validated (`https://` + domain allowlist) before saving.
- **`roadmap_adaptation_logs`**: Audit trail capturing `reason`, `trigger_type`, `changes_summary`, and `affected_skills` whenever a roadmap adapts.
- **`roadmap_revisions`**: Snapshot-based revision history (`revision_number`, `previous_snapshot`, `updated_snapshot`, `change_reason`).
- **`roadmap_events`**: Immutable lifecycle event log (`roadmap_generated`, `task_started`, `task_completed`, `task_skipped`, `task_reopened`, `roadmap_adapted`, `roadmap_status_changed`).

### 2. Deterministic Planning & Workload Allocation
- **Prerequisite Ordering:**
  - Tier 1 (Foundations): Programming Languages, Engineering Foundations, HTML & CSS -> Phase 1.
  - Tier 2 (Core Domain): Backend, Data & Analytics, Data Engineering, AI/ML -> Phase 2.
  - Tier 3 (Production & Ops): Cloud, DevOps, Security, Testing -> Phase 3.
  - Tier 4 (Capstone): Practical Portfolio Project & Final Readiness Evaluation -> Phase 4.
- **Skill Prioritisation Formula:** Within each tier, skills are ranked by:
  $$\text{Priority} = \text{Importance Weight} \times \text{Gap} \times (1.0 + (1.0 - \text{Evidence Confidence}) \times 0.25)$$
  where Evidence Confidence is `1.0` (verified assessment), `0.7` (self-reported), or `0.5` (unknown).
- **Workload Budgeting:** Each phase's hour budget is `phase_weeks * weekly_learning_hours`; tasks never exceed the student's available weekly hours. Missing essential inputs (`weekly_learning_hours`, `target_timeline_weeks`) are explicitly requested (`422`) rather than silently invented.
- **Idempotency:** `POST /api/v1/roadmaps/generate` supports `Idempotency-Key` header / field so retries do not create duplicate roadmaps.

### 3. Progress Calculations
- `completion_percentage = round((completed_items / total_items) * 100.0, 1)` (skipped tasks are **never** counted as completed).
- `completed_hours = sum(estimated_hours for completed items)`.
- `remaining_hours = sum(estimated_hours for pending or in_progress items)`.
- Task completion updates roadmap progress only; verified skill proficiency requires objective assessment or project evidence.

### 4. Adaptive Roadmap Rules
- Triggered automatically on assessment submission or manually via `POST /api/v1/roadmaps/{roadmap_id}/adapt`.
- **Completed tasks are strictly preserved** (`status` and `completed_at` remain untouched).
- Pending concept tasks for newly mastered skills are accelerated; pending practice tasks for skills with remaining gaps are converted to targeted boosters.
- Every adaptation records an explainable `RoadmapAdaptationLog`.

### 5. Roadmap API Endpoints (v1)
- `POST /api/v1/roadmaps/generate` — Generate a personalised roadmap (archives prior active roadmap for the same role)
- `GET /api/v1/roadmaps` — List student's roadmaps
- `GET /api/v1/roadmaps/active` — Retrieve currently active roadmap
- `GET /api/v1/roadmaps/{roadmap_id}` — Full roadmap detail, phases, tasks, resources, revisions, events, and progress
- `GET /api/v1/roadmaps/{roadmap_id}/phases` — Ordered learning phases for a roadmap
- `PATCH /api/v1/roadmaps/{roadmap_id}/status` — Update roadmap status
- `POST /api/v1/roadmaps/{roadmap_id}/archive` — Archive roadmap
- `GET /api/v1/roadmaps/{roadmap_id}/tasks` — Filterable task list
- `PATCH /api/v1/roadmap-items/{item_id}/status` — Update task status (`pending`, `in_progress`, `completed`, `skipped`)
- `POST /api/v1/roadmap-items/{item_id}/complete` — Mark task completed
- `POST /api/v1/roadmaps/{roadmap_id}/adapt` — Adapt roadmap to latest skill evidence
- `GET /api/v1/roadmaps/{roadmap_id}/history` — Retrieve adaptation audit logs

---

## Getting Started

### 1. Start PostgreSQL
```powershell
docker compose up -d db
```
The compose file publishes PostgreSQL on **host port 5433**.

### 2. Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
*Note: Phase 2 catalogue and assessment seed data runs idempotently on application startup.*

### 3. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Automated Tests

### Backend Tests
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### PostgreSQL Integration Tests (Optional)
These tests use an isolated test database and never the development database. If `TEST_DATABASE_URL` is not set, they are skipped.
```powershell
docker compose -f docker-compose.test.yml up -d
cd backend
$env:TEST_DATABASE_URL = "postgresql+psycopg://careeros_test:careeros_test@localhost:55432/careeros_test"
.\.venv\Scripts\python.exe -m pytest tests/postgres -v
```
Do not run `docker compose down -v` and do not point `TEST_DATABASE_URL` at `careeros`.

### Frontend Tests & Production Build
```powershell
cd frontend
npm test
npm run build
```
