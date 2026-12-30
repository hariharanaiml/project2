# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary landing-page evaluator:** University instructors, academic advisors, and campus career-center leads evaluating CareerOS AI before introducing it to student cohorts.
- **Core platform end-user:** University and early-career computer science/engineering students discovering target roles, proving technical skills via assessments, analyzing weighted skill gaps, and following time-budgeted learning roadmaps.

## Product Purpose

CareerOS AI is an adaptive career intelligence and employability platform that benchmarks student technical competency against structured industry role requirements, exposes transparent skill gaps, and turns weekly study budgets into phased, milestone-tracked learning roadmaps that adapt as students complete verified assessments.

## Positioning

Unlike generic career quizzes or self-reported resume trackers, CareerOS AI enforces a strict three-tier evidence hierarchy—**Verified Assessment** (`is_verified = true`), **Self-Reported Baseline** (`1.5/5.0`, conservative unverified weight), and **Unknown** (`None`, never coerced to `0%`)—using deterministic scoring formulas (`Match Score`, `Weighted Gap Score`, `Readiness Alignment`) where optional LLM insights explain results but never fabricate or alter scores.

## Operating Context

- Cohort evaluation and onboarding flow: instructors/career centers review methodology, role coverage, and assessment transparency on `/`, then guide students to register (`/register`), complete baseline onboarding (`/onboarding`), take role assessments (`/assessments`), inspect weighted skill gaps (`/skills`, `/career-matches/:careerId/skill-gaps`), and track adaptive weekly learning roadmaps (`/roadmaps`).
- Existing web routes and FastAPI/PostgreSQL backend contracts remain authoritative; landing page improvements on `/` replace `OverviewPage` without modifying backend logic, database schemas, or API payloads.

## Capabilities and Constraints

- **Deterministic Backend Curriculum & Catalog:** 6 canonical technology career roles (`Full Stack Developer`, `Backend Developer`, `Data Analyst`, `Data Engineer`, `AI/ML Engineer`, `Cloud Engineer`), 25 canonical technical skills across 5 categories (Frontend, Backend, Data, AI/ML, Cloud/DevOps), and 48 multiple-choice assessment questions (8 per role, difficulty 1–4) with backend-redacted answer keys.
- **Explicit Guardrails:** Match scores measure current skill alignment, interest overlap, and preferred career trajectory—explicitly never "employment probability." AI narrative summaries have deterministic rule-based fallbacks.
- **Accessibility & Legibility:** Target WCAG AA text contrast (`>=4.5:1` body, `>=3:1` large) and clean responsive delivery across desktop and mobile viewports.

## Brand Commitments

- **Product Name:** CareerOS AI
- **Confirmed User Constraints:** Strictly avoid purple gradients, generic 3-card feature grids, and low-contrast grey text.

## Evidence on Hand

- Confirmed codebase capabilities documented in `README.md` (`6` career roles, `25` technical skills, `48` assessment questions, deterministic formulas, verified/self-reported/unknown evidence model, and live API endpoints `/api/v1/*`).
- **Absences (must never be fabricated):** No invented university logos, customer testimonials, institutional partner counts, hiring placement statistics, or pricing tiers exist in the repository.

## Product Principles

1. **Evidence Before Hype:** Distinguish assessed mastery from self-reported baselines and missing evidence everywhere scores appear.
2. **Deterministic Transparency:** Expose the exact criteria and formulas behind readiness and career matching; never imply job placement guarantees.
3. **Cohort-Ready Accountability:** Give instructors and advisors inspectable proof of how roles, assessments, and study budgets connect.
4. **Zero Mock Claims:** Present real shipped capabilities (6 roles, 25 skills, 48 questions) without synthetic testimonials or fake social proof.
