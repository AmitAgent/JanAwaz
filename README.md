# JanAwaz (जनआवाज़)

**हर नागरिक की आवाज़, सही व्यवस्था तक।**\
**From citizen problem to documented resolution.**

JanAwaz is an independent, citizen-first grievance assistance platform.
It helps people understand government decisions, organize evidence,
prepare factual complaints, identify appropriate official channels, and
track what happens after submission.

The goal is not simply to generate complaint letters. JanAwaz aims to
reduce the information and process gap between citizens and public
institutions.

> **Core principle:** A citizen should not need political influence,
> technical knowledge, or personal connections to understand a
> government decision, question an incorrect action, or seek
> accountability. They should have access to information, evidence, and
> a clear process.

JanAwaz is independent. It is not a government portal, does not
represent any department or electricity distribution company, and cannot
guarantee that an authority will accept or resolve a complaint.

## Contents

1.  [The problem](#1-the-problem)
2.  [Product vision](#2-product-vision)
3.  [Product principles](#3-product-principles)
4.  [Target users](#4-target-users)
5.  [Initial scope](#5-initial-scope)
6.  [Core product modules](#6-core-product-modules)
7.  [End-to-end citizen journey](#7-end-to-end-citizen-journey)
8.  [Case status and evidence model](#8-case-status-and-evidence-model)
9.  [AI capabilities and safeguards](#9-ai-capabilities-and-safeguards)
10. [Knowledge and official-source
    system](#10-knowledge-and-official-source-system)
11. [Proposed architecture](#11-proposed-architecture)
12. [Data and privacy](#12-data-and-privacy)
13. [Current implementation status](#13-current-implementation-status)
14. [Development roadmap](#14-development-roadmap)
15. [Local setup](#15-local-setup)
16. [Configuration](#16-configuration)
17. [API overview](#17-api-overview)
18. [Testing](#18-testing)
19. [Security and responsible use](#19-security-and-responsible-use)
20. [Success metrics](#20-success-metrics)
21. [Contributing](#21-contributing)
22. [Limitations](#22-limitations)
23. [What makes JanAwaz different](#23-what-makes-janawaz-different)
24. [Trust, provenance, and verification model](#24-trust-provenance-and-verification-model)
25. [Release gates and pilot plan](#25-release-gates-and-pilot-plan)
26. [Non-goals](#26-non-goals)
27. [Product priorities](#27-product-priorities)

## 1. The problem

Citizens often face several obstacles when dealing with public-service
issues:

-   **Unclear decisions:** An application may be rejected with a short
    remark that does not explain the applicant-specific reason.
-   **Difficult documents:** Bills, notices, inspection reports, orders,
    and technical forms may be hard to understand.
-   **Scattered evidence:** Applications, receipts, emails, photographs,
    call notes, and reports are stored in different places.
-   **Unclear procedures:** Citizens may not know which department,
    office, portal, grievance body, or appeal process is relevant.
-   **Informal assurances:** A verbal promise may not result in a
    written record or completed action.
-   **Weak follow-up visibility:** An email being sent does not
    necessarily mean it was delivered, acknowledged, acted upon, or
    resolved.
-   **Access barriers:** Language, digital literacy, disability, age,
    and lack of technical knowledge can make the process harder.
-   **Fear of making mistakes:** Citizens may be unsure what to write,
    sign, share, or challenge.

A complaint generator addresses only a small part of this journey.
JanAwaz is designed around the complete case lifecycle.

## 2. Product vision

### Mission

Make public-service grievance processes easier to understand, document,
navigate, and follow up on.

### Vision

A citizen can start with a voice message, document, rejected
application, or simple description and receive a clear, evidence-based
path toward the appropriate next step.

### Product promise

JanAwaz helps citizens:

-   Understand what a document or decision says.
-   Separate confirmed facts from assumptions and unanswered questions.
-   Keep case information and evidence organized.
-   Find relevant procedures and official channels.
-   Prepare clear, factual communications.
-   Review and approve every external action.
-   Track submissions, responses, promises, and documentary proof of
    completion.

JanAwaz does not promise a favourable outcome, replace an authority, or
act as a lawyer.

## 3. Product principles

1.  **Citizen remains in control.** AI may explain, summarize, classify,
    and draft. The citizen decides what is accurate and what to submit.
2.  **Evidence before allegations.** Distinguish citizen statements,
    document-supported facts, officially verified facts, inferences, and
    unknowns.
3.  **No invented rules or deadlines.** A deadline, tariff, legal
    provision, recipient, or escalation route must be backed by a
    relevant source.
4.  **Explicit approval before submission.** The citizen reviews and
    approves the exact content, recipient, and attachments.
5.  **Sent is not resolved.** Track submission, provider acceptance,
    delivery, acknowledgement, department response, action, and
    citizen-confirmed resolution separately.
6.  **Privacy by design.** A consumer number or application number alone
    must not grant access to another person's case.
7.  **Accessible by default.** Support clear language, Hindi and
    English, voice input, and assisted workflows.
8.  **No pressure or unnecessary escalation.** Help citizens understand
    options without encouraging aggressive or legally inappropriate
    escalation.

## 4. Target users

-   Citizens applying for public utilities or government services.
-   Consumers disputing bills, service categories, meter readings, or
    connection records.
-   Applicants whose applications are delayed, rejected, or cancelled.
-   People who receive official notices or inspection documents they do
    not understand.
-   Senior citizens and people who need help from an authorized family
    member.
-   Community volunteers assisting citizens with consent.
-   Citizens who need to maintain a reliable record of follow-ups.

## 5. Initial scope

### First domain: Electricity grievances in Bihar

The initial MVP focuses on electricity-related grievances involving:

-   South Bihar Power Distribution Company Limited (SBPDCL)
-   North Bihar Power Distribution Company Limited (NBPDCL)

Initial categories:

-   New connection application and status.
-   Application rejection or cancellation.
-   Delay in connection release.
-   Consumer details and connection records.
-   Billing and payment disputes.
-   Meter installation, replacement, or reading issues.
-   Load and tariff-category questions.
-   Inspection reports and notices.
-   Disconnection and restoration questions.
-   Complaint acknowledgement and follow-up.

A records request, billing complaint, tariff-category question, and
statutory assessment proceeding may require different routes. The system
must not treat them as interchangeable.

### Expansion strategy

Add another department only after its official sources, jurisdiction,
workflows, document types, and escalation procedures have been reviewed.
Potential future domains include water supply, municipal services, land
and revenue records, education services, and public distribution.

## 6. Core product modules

### 6.1 Citizen Case Workspace

A case workspace is the central record for one public-service problem.

**Capabilities**

- Create a case with title, department, issue category, jurisdiction, and description.
- Link a relevant service connection or application where applicable.
- Store related complaints, applications, documents, evidence, and communications.
- Maintain a chronological event timeline.
- Record office visits, calls, submissions, and follow-ups.
- Track open questions and missing records.
- Export a case summary and evidence index.

One case may contain several related interactions, but separate legal or
administrative proceedings should remain distinguishable.

### 6.2 Evidence and Document Vault

A secure place to organize PDFs, documents, photographs, audio, video,
email copies, acknowledgements, receipts, and citizen notes.

**Evidence metadata**

- Original filename and file type.
- Upload time and uploader.
- Document date, if visible.
- Issuing organization, if known.
- Related case event.
- Citizen description.
- Processing status.
- Cryptographic hash, where appropriate, to help detect file changes.

**Future capabilities**

- OCR and text extraction.
- Duplicate detection.
- Document classification.
- Page-level references to extracted information.
- Missing-document checklist.
- Evidence export with a manifest.

The original file must remain preserved. AI-generated text must not
replace or modify original evidence.

### 6.3 Official Document Explainer

Helps a citizen understand a bill, notice, inspection report,
application status, order, or other official document.

**Workflow**

1. Citizen uploads a document or image.
2. System extracts readable text and metadata.
3. System identifies document type and issuing authority where possible.
4. System explains the content in plain Hindi or English.
5. System extracts dates, reference numbers, requested actions, amounts, and stated reasons.
6. System highlights unclear or missing information.
7. System suggests questions the citizen may ask the issuing office.
8. Citizen checks the explanation against the original document.

**Output**

- Simple-language summary.
- What the document explicitly says.
- Important dates and references.
- Action requested from the citizen, if any.
- Consequences stated in the document.
- Information not provided.
- Page/source references where available.
- Clear uncertainty warning.

AI interpretation must not be presented as an official legal
determination.

### 6.4 Application Rejection Decoder

Helps citizens understand rejected, cancelled, returned, or pending
applications.

-   Upload a screenshot, PDF, or status text.
-   Extract the exact status and remark.
-   Explain the remark in plain language.
-   Separate the stated reason from possible interpretations.
-   Identify any referenced authority, order, or circular.
-   Search verified knowledge for the relevant procedure.
-   Identify missing information.
-   Draft a request for clarification, reconsideration, or records.

For example, if an application is cancelled under a general
administrative direction, JanAwaz should not guess the
applicant-specific reason. It should help request the direction, date
and number, applicable criteria, and why the particular application was
included.

### 6.5 Evidence-Based Complaint Builder

Transforms a citizen's description and case evidence into a structured
draft.

-   Accept text or voice input.
-   Build a factual chronology.
-   Identify the responsible office using verified jurisdiction data.
-   Separate facts, allegations, assumptions, and questions.
-   Link supporting evidence to relevant statements.
-   Generate a concise subject and structured complaint.
-   Suggest clear requested actions or records.
-   Support Hindi, English, and Hinglish drafting.
-   Allow editing before approval.

**Quality checks:** unsupported allegations, missing dates or
references, contradictory statements, unclear requested outcome,
unnecessary sensitive information, and attachments mentioned but not
selected.

### 6.6 Promise vs Proof Tracker

A citizen accountability feature that records what was promised and what
was demonstrably completed.

**Record a commitment**

- Date and approximate time.
- Office or department.
- Person or designation, only if known.
- What was said or promised.
- Expected completion date, if explicitly stated.
- Supporting call note, email, visit note, or other evidence.
- Whether the commitment is verbal or written.

**Track fulfilment**

- Not yet due.
- Due for follow-up.
- Partially completed.
- Citizen reports completion.
- Documentary proof received.
- Verified against requested outcome.
- Disputed or still incomplete.

A verbal assurance must never be represented as an official order. A
citizen's statement that work is complete must not automatically close
the case.

### 6.7 Grievance Route Navigator

-   Identify the relevant department, service provider, jurisdiction,
    and office.
-   Distinguish a service complaint from a records request, appeal,
    statutory objection, or public grievance.
-   Display verified portals, office addresses, and contact channels.
-   Explain prerequisites and supporting documents.
-   Show the next escalation route only when supported by current
    official material.
-   Explain when a route is uncertain or requires human/legal review.

Recommend a route with reasons and sources, not merely a list of links.

### 6.8 Accountability and Follow-up Engine

Track separately:

- Draft prepared.
- Citizen approved.
- Submission attempted.
- Email provider accepted.
- Delivery confirmed, if provider evidence exists.
- Bounce or failure received.
- Acknowledgement received.
- Department response recorded.
- Action or document received.
- Citizen confirms outcome.

Use only verified deadlines or citizen-entered follow-up dates. Explain
the source of every calculated deadline. Never invent a response period
or automatically send an escalation. Generate a draft for citizen
review.

### 6.9 Family and Assisted Citizen Mode

-   Case owner invites an assistant or trusted family member.
-   Permission levels: view, upload, prepare draft, or manage case.
-   Important actions are recorded in an audit history.
-   Case owner can revoke access.
-   Consent and authorization are explicit.
-   Applicant, consumer, case owner, and helper may be different people.

Possession of an application number, consumer number, or OTP must not be
treated as proof of authorization.

### 6.10 Citizen-Friendly Voice Interface

-   Voice-to-text for describing a problem.
-   Plain-language spoken summaries.
-   Hindi and English support, with Hinglish input where practical.
-   Confirmation before saving extracted facts.
-   Text alternative for every voice workflow.
-   No requirement to record video when a reasonable alternative exists.

### 6.11 Case Export and Personal Records

-   Download a case summary.
-   Export a chronological timeline.
-   Export selected original evidence.
-   Include an attachment index and file hashes where implemented.
-   Export correspondence and acknowledgements.
-   Label AI-generated summaries as summaries, not original records.

## 7. End-to-end citizen journey

1.  **Start a case:** Select a department and describe the problem.
2.  **Identify the service:** Add a connection, application, consumer
    reference, or other identifier where relevant.
3.  **Collect evidence:** Upload bills, notices, screenshots, receipts,
    photographs, audio, or video.
4.  **Understand the situation:** JanAwaz extracts information and
    explains documents.
5.  **Build the timeline:** Citizen confirms important dates and events.
6.  **Identify unknowns:** System lists missing records and unanswered
    questions.
7.  **Find the appropriate route:** Use verified official rules and
    channels.
8.  **Prepare a draft:** AI suggests a factual complaint or records
    request.
9.  **Review:** Citizen checks every statement and attachment.
10. **Approve:** Approval is bound to the exact content and evidence
    reviewed.
11. **Submit:** Citizen confirms recipient and explicitly authorizes
    submission.
12. **Track:** Record provider status, delivery events,
    acknowledgements, and replies separately.
13. **Follow up:** Use verified deadlines or a citizen-selected date.
14. **Verify outcome:** Compare received documents or actions with the
    original request.
15. **Close or continue:** Citizen decides whether the case is resolved,
    partially resolved, or still open.

## 8. Case status and evidence model

Suggested lifecycle:

| Status | Meaning |
|---|---|
| Draft | Citizen is preparing the case |
| Evidence collection | Supporting information is being added |
| Ready for review | Draft and evidence are ready for citizen review |
| Approved | Citizen approved the exact content |
| Submitted | Submission provider accepted the message |
| Delivery uncertain | Delivery is not confirmed |
| Delivered | Delivery evidence is available |
| Acknowledged | An acknowledgement was received or recorded with evidence |
| Response received | Department response has been added |
| Action pending | Further action or records are awaited |
| Partially resolved | Some requested outcomes are complete |
| Resolution claimed | Citizen reports the issue is resolved |
| Documentarily verified | Supporting documents or records have been reviewed |
| Closed by citizen | Citizen chooses to close the case |

Not every integration will provide every status. Never display a
stronger status than the available evidence supports.

Every timeline event should record event type, event time, actor,
related case or document, source, verification type (system-generated,
citizen-reported, or externally verified), and relevant
reference/evidence.

## 9. AI capabilities and safeguards

### AI tasks

-   Speech transcription.
-   Document text extraction and summarization.
-   Document classification.
-   Entity and date extraction.
-   Timeline suggestions.
-   Contradiction and missing-information detection.
-   Complaint drafting.
-   Translation and plain-language explanations.
-   Search over verified department knowledge.
-   Follow-up draft generation.

### Required safeguards

1.  AI outputs are labelled as suggestions.
2.  Important extracted facts can be confirmed by the citizen.
3.  Rule-based answers expose source and effective date.
4.  Unverified legal interpretations are clearly marked.
5.  AI does not invent recipients, deadlines, tariff rates, order
    numbers, or legal provisions.
6.  AI cannot approve, submit, or close a case.
7.  Low-confidence extraction requests human confirmation.
8.  Original files and source text are preserved.
9.  Sensitive data is minimized before sending content to external AI
    providers.
10. Provider errors do not silently create successful-looking results.

Suggested structured response fields: `summary`, `explicit_statements`,
`extracted_fields`, `source_references`, `possible_interpretations`,
`unknowns`, `recommended_questions`, `confidence`, and
`requires_human_review`.

## 10. Knowledge and official-source system

Create a separate knowledge pack for each department, jurisdiction, and
service category.

Each source record should include:

- Title and issuing authority.
- Document type.
- Official source URL.
- Jurisdiction.
- Publication or issue date.
- Effective-from and effective-to dates, if known.
- Date last checked.
- Relevant section or page.
- Reviewer and verification status.
- Superseded-by reference, where applicable.

**Source hierarchy**

1. Acts, rules, regulations, and official gazette notifications.
2. Current orders and circulars from the competent authority.
3. Official department procedures and service charters.
4. Official portals and published forms.
5. Written responses from the responsible authority.
6. Other sources only as contextual material, clearly labelled.

A search result or third-party article must not be treated as the final
authority for a legal deadline or statutory requirement.

Knowledge lifecycle: Collected → Awaiting verification → Verified →
Published → Review due → Superseded/Archived.

## 11. Proposed architecture

The existing project uses a **modular monolith**. Keep this approach
while the product is early. Clear modules and interfaces are more
valuable than premature microservices.

```mermaid
flowchart TD
    U[Citizen / Authorized Helper] --> FE[Next.js Web Application]
    FE --> API[FastAPI Backend]
    API --> AUTH[Authentication and Access Control]
    API --> CASE[Case Management]
    API --> EVID[Evidence and Document Service]
    API --> AI[AI Orchestration and Provider Adapters]
    API --> KNOW[Verified Knowledge Service]
    API --> SUB[Review and Submission Service]
    API --> TRACK[Timeline and Follow-up Service]
    AUTH --> DB[(PostgreSQL)]
    CASE --> DB
    TRACK --> DB
    SUB --> DB
    EVID --> STORE[Evidence Storage]
    AI --> EXT[AI / Speech Providers]
    KNOW --> SOURCES[Verified Official Sources]
    SUB --> MAIL[Email Provider]
    TRACK --> JOBS[Scheduled Reminder Jobs]
```

### Repository layout

```text
backend/    FastAPI app (api, services, models, adapters), Alembic migrations, tests
frontend/   Next.js + TypeScript (login, dashboard, complaint editor; more screens in progress)
docs/       Project context, build status, decisions, API contract, data model, phase notes
```

Inside `backend/`: `app/api` (HTTP), `app/services` (rules and adapters), `app/models` (SQLAlchemy),
`app/jobs` (manual or cron jobs such as `send_reminders`), `app/data` (the verified recipients and rules
files), and `migrations/` (Alembic, `0001` to `0008`).

### Backend responsibilities

-   Authentication and authorization.
-   Case and connection ownership.
-   Evidence metadata and file access.
-   Document-processing orchestration.
-   AI provider adapters.
-   Verified knowledge retrieval.
-   Citizen review and approval.
-   Submission and acknowledgement records.
-   Timeline and reminders.
-   Audit events.

### Frontend responsibilities

-   Accessible onboarding.
-   Case dashboard.
-   Case creation and evidence upload.
-   Document explanation and confirmation.
-   Timeline and missing-information view.
-   Complaint editor and approval screen.
-   Submission preview.
-   Follow-up and outcome tracking.
-   Assisted-access management.

### Architectural rules

-   Keep domain logic in services, not HTTP route handlers.
-   Keep provider integrations behind adapters.
-   Use database constraints for critical invariants.
-   Use background jobs for slow document and media processing.
-   Keep external calls observable and retry-safe.
-   Never let an AI provider directly mutate case approval or submission
    state.
-   Avoid a separate service unless scale, security, or operational
    needs justify it.

## 12. Data and privacy

JanAwaz may handle sensitive documents and personal identifiers. Privacy
and security are product requirements.

-   Collect only information required for the case.
-   Separate identity/authentication data from case content where
    practical.
-   Enforce ownership and authorization on every case and media
    endpoint.
-   Do not expose records merely because someone knows a CA number or
    application number.
-   Use short-lived, authorized access to evidence files.
-   Keep secrets outside source control.
-   Encrypt traffic in transit and protect stored data using platform
    controls.
-   Define retention and deletion policies before public launch.
-   Provide a way to export citizen records.
-   Avoid logging complaint text, OTPs, tokens, or sensitive document
    contents.

Before using an external AI or speech provider, explain what content
will be sent, why it is needed, and which provider processes it. Obtain
appropriate consent.

Family access must require explicit invitation or authorization, display
permission scope, record important actions, and allow revocation.

Audit events should record action identifiers, timestamps, actor
identifiers, and relevant hashes or short codes, not full complaint
text or sensitive evidence.

## 13. Current implementation status

This section reflects the repository's documented status. Update it as
implementation changes. Planned features must not be presented as
shipped.

### Implemented and tested (backend)

| Phase | Area | Current status |
|---|---|---|
| 0 | Repository foundation | FastAPI backend, Next.js frontend structure, tests and linting |
| 1 | Persistence | PostgreSQL, Alembic migrations, users, contacts, complaints and audit events |
| 2 | Electricity connections | DISCOM and CA Number association with access rules |
| 3 | Evidence | Video, audio and document upload, listing and deletion; fresh-video rules; assisted-alternative request |
| Auth | Authentication | One-time-code login and bearer sessions (console sender for development, email over SMTP for real use; no SMS) |
| 4 | AI drafting and speech | Provider adapters, complaint drafting, voice to text. Slices 1-2 done; document and video understanding and evaluation still open |
| 5 | Citizen approval | Review, explicit approval bound to the exact content, locking and reopen |
| 6 | Submission | Verified recipient file, email adapter, preview and confirm, idempotent send, citizen-reported acknowledgements |
| 7.1 | Verified rules | Rules file and loader; fail closed; empty by default |
| 7.2 | Reminders | Notice to the citizen only; manual or cron job |
| 7.3 | Escalation | Next-level draft through the same approval and idempotent send; needs a verified rule and a verified recipient for the next level |
| 7.4 | Security review | Code review with fixes: startup checks, headers, per-address login limit, AI input fencing, abuse caps. See `docs/SECURITY_REVIEW.md`; not a penetration test |
| 7.5 | Pilot tooling | Invite list, send kill switch, readiness check, status command, [runbook](docs/PILOT_RUNBOOK.md). The pilot itself has not started |

The frontend has screens for all five slices (see `docs/phases/frontend.md`). Migrations run from `0001` to `0008`.

### Not yet complete or requiring real-world validation

- SMS login codes, and a live test of email login codes.
- Real provider credentials and live end-to-end delivery testing. The SMTP sender has been tested only
  against a mocked server.
- A first verified recipient and a first verified rule (deadline). The packaged files are empty, so
  nothing can be sent, reminded or escalated until a person adds verified entries.
- Frontend citizen workflows after slice 1 (evidence, review and approve, send, tracking); Hindi text review by a native speaker; checks on real phones and with a screen reader.
- Document understanding and evaluation.
- Video understanding and evaluation.
- Hindi quality evaluation on real recordings.
- Assisted-alternative reviewer workflow.
- Email delivery and bounce callbacks (the service records provider events, but there is no signed
  callback endpoint yet).
- Inbound email and reply processing.
- Sharing video evidence with an authority; the email flow attaches documents only.
- Escalation gaps: no reminders for levels above 1, no "unhappy with a reply" path (a recorded reply
  blocks escalation), and the escalation email wording is a first draft that someone who knows DISCOM
  offices should review.
- A scheduler for the reminder job, and a reconcile step for a `pending` submission or reminder left
  behind by a crash.
- Supervised pilot (Phase 7.5), and the open items of the security review (`docs/SECURITY_REVIEW.md`).
- Consent and privacy text in the user interface: complaint text goes to the AI provider and voice
  recordings go to the speech provider.
- Production deployment, monitoring, backups, retention, and incident-response validation.

For exact phase checks and the latest test results, see [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md).
For implementation decisions and endpoint details, see the other documents in `docs/`.

### How a complaint moves today

```mermaid
flowchart LR
    A[Draft] -->|citizen reviews and approves<br/>exact content| B[Approved<br/>locked]
    B -->|citizen reopens| A
    B -->|citizen confirms recipient<br/>and sends| C[Submitted<br/>level 1]
    C -.->|citizen reports reply| D[Acknowledgement<br/>citizen-reported]
    C -->|verified deadline passed,<br/>no reply recorded| E[Escalation draft<br/>level 2+]
    E -->|approve, preview,<br/>confirm and send| F[Escalation submitted]
```

## 14. Development roadmap

The phases below (A to H) describe the product roadmap. They are not the same as the numbered build
phases (0 to 7) tracked in [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md): the backend for build phases 0
to 7.3 is done, and most of what is left here is frontend, document understanding and real-world
validation.

### Phase A: Complete the foundation

-   [ ] Complete frontend authentication and case dashboard.
-   [ ] Build case creation and evidence upload screens.
-   [ ] Build case timeline and evidence viewer.
-   [ ] Implement loading, error, retry, and empty states.
-   [ ] Add user-facing privacy and consent explanations.
-   [ ] Validate authorization and ownership end to end.

### Phase B: Document understanding

-   [ ] Add OCR and PDF text extraction.
-   [ ] Add document classification.
-   [ ] Extract dates, application numbers, amounts, issuing authority,
    and stated reasons.
-   [ ] Display page-level source references.
-   [ ] Add citizen confirmation for extracted facts.
-   [ ] Evaluate Hindi and English document quality.
-   [ ] Add rejection-remark explanation with explicit uncertainty.

### Phase C: Evidence-first case workspace

-   [ ] Add structured case events.
-   [ ] Build a chronological timeline.
-   [ ] Link documents and evidence to events.
-   [ ] Add missing-information checklist.
-   [ ] Add contradiction and duplicate-document warnings.
-   [ ] Add case summary and evidence export.

### Phase D: Promise vs Proof

-   [ ] Record verbal and written commitments separately.
-   [ ] Store the source of each commitment.
-   [ ] Add citizen-entered follow-up dates.
-   [ ] Track partial completion.
-   [ ] Require supporting evidence for documentarily verified
    completion.
-   [ ] Keep citizen-reported and externally verified states distinct.

### Phase E: Verified grievance navigation

-   [ ] Create the Bihar electricity knowledge pack.
-   [ ] Verify official recipients and jurisdiction.
-   [ ] Add source metadata and review dates.
-   [ ] Add a source-aware route navigator.
-   [ ] Add a records-request workflow.
-   [ ] Add grievance and appeal guidance after legal/process review.

### Phase F: Reliable communications

-   [ ] Integrate a production authentication provider.
-   [ ] Integrate and test a production email provider.
-   [ ] Add delivery and bounce callbacks.
-   [ ] Improve acknowledgement and reply tracking.
-   [ ] Add safe retries and operational alerts.
-   [x] Keep external submissions behind citizen approval (enforced in the backend).

### Phase G: Safety and pilot

-   [ ] Complete threat modelling and security review.
-   [ ] Test access control and file authorization.
-   [ ] Review data retention and deletion.
-   [ ] Evaluate AI hallucination and extraction errors.
-   [ ] Conduct a supervised pilot with informed participants.
-   [ ] Measure task completion, citizen comprehension, and error rates.
-   [ ] Fix critical issues before broader release.

### Phase H: Expand carefully

-   [ ] Interview citizens about other public-service problems.
-   [ ] Select another department based on validated demand.
-   [ ] Build and review its knowledge pack.
-   [ ] Add department-specific forms and workflows.
-   [ ] Evaluate accuracy before public availability.

## 15. Local setup

### Prerequisites

-   Python 3.11 or newer.
-   Node.js and npm.
-   Docker.
-   Git.

### Clone

```bash
git clone https://github.com/AmitAgent/JanAwaz.git
cd JanAwaz
```

### Start PostgreSQL 16

The repository's documented local setup uses PostgreSQL in Docker:

```bash
docker run -d \
  --name janawaz-db \
  -p 5433:5432 \
  -e POSTGRES_USER=janawaz \
  -e POSTGRES_PASSWORD=janawaz \
  -e POSTGRES_DB=janawaz \
  postgres:16
```

For persistent local development, use a named Docker volume and retain
it between container recreations:

```bash
docker volume create janawaz-postgres-data

docker run -d \
  --name janawaz-db \
  -p 5433:5432 \
  -e POSTGRES_USER=janawaz \
  -e POSTGRES_PASSWORD=janawaz \
  -e POSTGRES_DB=janawaz \
  -v janawaz-postgres-data:/var/lib/postgresql/data \
  postgres:16
```

If an existing `janawaz-db` container already contains data, inspect it
before replacing or recreating it. Do not attach a new empty volume and
assume it contains the old database.

### Environment files

```bash
cp .env.example .env
cp .env.example backend/.env
```

Review both files and change development credentials if needed. Never
commit `.env` files or real secrets.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```

-   Health: `http://127.0.0.1:8000/health`
-   API docs: `http://127.0.0.1:8000/docs`

### Frontend

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Frontend: `http://localhost:3000`

With `APP_ENV=development`, fake adapters may print login codes and
outgoing email content in backend logs. This is local testing; it does
not mean a real SMS or email was sent.

## 16. Configuration

The exact supported settings are defined in `.env.example` and the backend
settings code. The backend reads `backend/.env` for the database, login, AI, email and
recipients, and the repo-root `.env` for CORS, so copy the example to both.

| Setting | Purpose |
|---|---|
| `APP_ENV` | `development` allows the fake adapters. Anything else needs real ones |
| `DATABASE_URL` | PostgreSQL connection |
| `AUTH_SECRET` | Signs login codes. Must be a long random value outside development |
| `OTP_SENDER` | Login code delivery (`console` in development, or `email` over SMTP) |
| `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL` | Complaint drafting (`fake` or `anthropic`) |
| `SPEECH_PROVIDER`, `SPEECH_API_KEY`, `SPEECH_BASE_URL` | Voice to text (`fake` or `openai_whisper`; any Whisper-compatible server) |
| `EMAIL_SENDER`, `EMAIL_FROM`, `EMAIL_REPLY_TO`, `SMTP_*` | Sending complaints (`console` or `smtp`) |
| `RECIPIENTS_FILE` | JSON file of verified official recipients (default: the empty packaged file) |
| `RULES_FILE` | JSON file of verified response deadlines and escalation levels (default: the empty packaged file) |
| `MEDIA_ROOT` | Where evidence files are stored (local disk for now) |

### Verified recipients

The packaged recipient file is intentionally empty. Before a real
submission, an authorized maintainer must verify the recipient against
an official source and add the required metadata:

-   `id`
-   `discom`
-   `categories`
-   `name`
-   `email`
-   `official_source_url`
-   `verified_on`
-   `verified_by`
-   `active`
-   `level` (optional whole number 1 to 5, default 1; use 2 or more for an escalation office)

Incomplete entries are ignored. For testing only, an entry with `"test_only": true` works when
`APP_ENV=development`. The format and rules are in [`docs/DECISIONS.md`](docs/DECISIONS.md) (Phase 6).

### Verified rules

The packaged rules file is intentionally empty. Do not populate it with
guessed response periods or escalation levels. Each rule should be
checked against an official source and include jurisdiction, category,
source URL, verification date, effective date where known, and reviewer
information.

Escalation needs both a verified rule and a verified recipient for the next level. With either missing,
the escalation-eligibility endpoint lists the blockers and nothing can be created or sent.

### Sending reminders

A reminder is a notice to the citizen that a verified response time has passed. It never contacts an
authority. Nothing runs on its own yet: run the job by hand or from cron.

```bash
cd backend && source .venv/bin/activate
python -m app.jobs.send_reminders --dry-run   # lists what would be reminded, changes nothing
python -m app.jobs.send_reminders             # creates the reminders and emails the citizens
```

With no verified rule in the rules file, no reminder is ever created. Details are in
[`docs/DECISIONS.md`](docs/DECISIONS.md) (Phase 7).

## 17. API overview

All endpoints except login and `/health` require:

```http
Authorization: Bearer <token>
```

The backend should not reveal another user's records. Cross-user access
should return a not-found response rather than disclose whether a
private record exists.

Full request and response definitions are maintained in
[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md).

| Area | Endpoints |
|---|---|
| Authentication | `POST /auth/otp/request`, `POST /auth/otp/verify`, `POST /auth/logout`, `GET /auth/me` |
| Connections | `POST /connections/validate`, `POST /connections`, `GET /connections`, `GET /connections/{id}/complaints` |
| Complaints | `POST /complaints`, `GET /complaints`, `GET /complaints/{id}`, `PATCH /complaints/{id}` |
| Evidence | `POST /complaints/{id}/media`, `GET /complaints/{id}/media`, `GET /media/{id}/content`, `DELETE /media/{id}` |
| Evidence workflow | `POST /complaints/{id}/evidence-exception`, `GET /complaints/{id}/evidence` |
| AI suggestions | `POST /complaints/{id}/ai/draft`, `POST /media/{id}/ai/transcribe` |
| Review and approval | `GET /complaints/{id}/review`, `POST /complaints/{id}/approve`, `POST /complaints/{id}/reopen` |
| Submission | `GET /complaints/{id}/submission-preview`, `POST /complaints/{id}/submissions`, `GET /complaints/{id}/submissions` |
| Acknowledgements | `POST /complaints/{id}/acknowledgements` (recorded as citizen-reported) |
| Reminders | `GET /reminders`, `GET /complaints/{id}/reminders` |
| Escalation | `GET /complaints/{id}/escalation-eligibility`, `POST /complaints/{id}/escalations`, `GET /complaints/{id}/escalations`, `GET /escalations/{id}`, `PATCH /escalations/{id}`, `POST /escalations/{id}/approve`, `POST /escalations/{id}/reopen`, `GET /escalations/{id}/submission-preview`, `POST /escalations/{id}/submissions` |

Sending uses an `Idempotency-Key` header: the same key never sends twice. Escalation goes through the
same approval and send steps as the first complaint, and nothing is created, approved or sent except by
the citizen's own request.

Do not infer that a feature exists merely because it appears in the
product vision. Check the API contract and build status before depending
on it.

## 18. Testing

Backend checks:

```bash
cd backend
pytest -q
ruff check .
ruff format --check .
```

Frontend checks:

```bash
cd frontend
npm run lint
npm run typecheck
npm run build
```

Important scenarios to test:

-   User A cannot access User B's case or evidence.
-   A consumer or application identifier alone cannot grant access.
-   AI output cannot approve or submit a complaint.
-   Changing approved content or attachments invalidates prior approval.
-   Duplicate submission requests do not send the same complaint twice.
-   An unverified recipient cannot be used.
-   An unverified deadline cannot create an escalation reminder.
-   An escalation needs a verified rule and a verified recipient for the next level.
-   A recorded reply blocks escalation, and an approved escalation cannot be edited.
-   Provider failure is visible and does not appear as success.
-   A sent email is not automatically marked acknowledged.
-   A citizen-reported acknowledgement is labelled as such.
-   File access requires authorization.
-   Development fake providers cannot accidentally run in production.

## 19. Security and responsible use

Before public use, complete a security and privacy review covering:

-   Authentication, session expiry, and account recovery.
-   Authorization and object-level access control.
-   Upload validation, file size limits, malware scanning, and safe file
    serving.
-   Rate limits for login and expensive AI operations.
-   Secret management and environment separation.
-   Database backups and restore tests.
-   Encryption in transit and at rest.
-   Audit logging and sensitive-data redaction.
-   Provider data handling and consent.
-   Retention, export, and deletion.
-   Abuse reporting and incident response.
-   Human review for high-impact or legally sensitive guidance.

Never ask citizens to share passwords, OTPs, or another person's
credentials. Do not encourage unofficial payments, threats, fabricated
evidence, impersonation, harassment, or publication of private personal
information.

## 20. Success metrics

Measure whether JanAwaz reduces the burden on citizens.

**Citizen experience**

- Time required to create a complete case.
- Percentage of users who understand the next recommended step.
- Percentage of drafts corrected by citizens before submission.
- Accessibility and language task-completion rates.

**Evidence quality**

- Percentage of cases with a usable timeline.
- Percentage of extracted facts confirmed by the citizen.
- Document extraction error rate.
- Percentage of unsupported claims detected before submission.

**Process reliability**

- Submission success and failure rates.
- Bounce and delivery-event coverage.
- Duplicate submission prevention.
- Reminder accuracy.
- Percentage of case statuses supported by evidence.

**Outcome visibility**

- Percentage of cases with a recorded official response.
- Percentage with documentary evidence of requested action.
- Time from case creation to first meaningful response.
- Percentage of cases correctly labelled open, partial, or resolved.

Do not measure success only by the number of complaints generated or
sent. High volume of low-quality complaints is not the goal.

## 21. Contributing

Contributions should improve accuracy, accessibility, privacy,
reliability, and citizen control.

Before opening a pull request:

1.  Explain the citizen problem being solved.
2.  Identify the relevant module and expected behaviour.
3.  Add or update tests.
4.  Update API or product documentation where needed.
5.  Avoid adding unverified legal rules, recipients, or deadlines.
6.  Keep secrets and real citizen data out of commits and test fixtures.
7.  Document any new external provider and its data-handling
    implications.

For legal or department-specific knowledge, include the official source
and its verification date.

## 22. Limitations

JanAwaz is an independent assistance tool. It is not affiliated with,
endorsed by, or operated by a government department, regulator, or
electricity distribution company.

-   JanAwaz cannot guarantee complaint acceptance, a response, or a
    particular outcome.
-   AI-generated explanations and drafts may contain errors and must be
    checked.
-   Official rules and procedures can change; always check the current
    source.
-   A portal status, email submission, or verbal assurance is not
    necessarily proof of final action.
-   JanAwaz is not a substitute for a qualified lawyer or an official
    authority.
-   Citizens remain responsible for reviewing information and deciding
    what to submit.
-   Do not use JanAwaz to fabricate evidence, impersonate another
    person, harass officials, or publish private information.

## 23. What makes JanAwaz different

JanAwaz should be more than a tool that turns a paragraph into a complaint
email. Its value is the reliable case record it helps a citizen build and
maintain over time.

### 23.1 From complaint generation to case continuity

A citizen's issue may involve an application, a service connection, an
inspection, a bill, several office visits, multiple emails, and more than
one response. JanAwaz should connect these events without collapsing
different applications or proceedings into one ambiguous record.

### 23.2 Promise vs Proof

Record what an office or representative said would happen, when it was
said, whether it was verbal or written, and what evidence exists. Track
completion separately from the promise. A verbal assurance is not an
official order, and a citizen-reported completion is not automatically a
verified outcome.

### 23.3 Explain the gap between a decision and its reasons

When a status message gives a generic reason, JanAwaz should show:

- The exact wording present in the source.
- What the wording explicitly establishes.
- What it does not explain about the individual case.
- Which referenced order, rule, or record is missing.
- A neutral set of questions the citizen can ask for clarification.

It must not invent the authority's motive or claim that a decision is
unlawful without adequate evidence and qualified review.

### 23.4 Evidence-linked communication

Where practical, important statements in a draft should be traceable to a
citizen-confirmed event or a specific document/page. The citizen should be
able to see which statements are supported, which are their own account,
and which remain uncertain before approving a submission.

### 23.5 Submission is a chain of distinct events

JanAwaz should not compress the communication lifecycle into a single
"sent" or "resolved" label. Preserve separate records for citizen
approval, submission attempt, provider acceptance, delivery or bounce,
acknowledgement, official response, action taken, and outcome verification.

These capabilities are product direction unless explicitly marked as
implemented in the implementation-status section and confirmed in the
build documentation.

## 24. Trust, provenance, and verification model

Every important piece of case information should make clear where it came
from and how it is known.

| Information class | Meaning | Example |
|---|---|---|
| Citizen-reported | Supplied by the citizen or authorized helper | "I visited the office on Monday." |
| Document-supported | Visible in an uploaded source | A date printed on a notice |
| System-recorded | Captured by JanAwaz from its own operation | Submission request created |
| Provider-confirmed | Confirmed by an external service | Email provider accepted a message |
| Authority-issued | Received from an official department channel | Written reply or order |
| Independently verified | Checked against a defined authoritative source or review process | A rule checked against the current official notification |
| Inference | A possible interpretation, not an established fact | A likely explanation for a status code |
| Unknown | Information not available in the case record | The applicant-specific reason for cancellation |

Do not silently promote one class into another. For example, a citizen's
call note must not be displayed as an authority-issued decision.

### Source record requirements

For official material, store the issuing authority, title, document type,
source URL or source file, jurisdiction, issue/publication date, effective
date where known, date checked, reviewer, and verification status. Record
supersession or expiry when known. If the current validity cannot be
confirmed, label the source as needing review rather than presenting it
as current law or policy.

### Evidence integrity

Preserve original uploads. Keep extracted text and AI summaries as
separate derived records. Where implemented, use cryptographic hashes to
detect changes and retain processing metadata. A hash can help show that
a file has not changed inside the system; it does not prove that the
original document is authentic or was issued by the claimed authority.

### Approval integrity

A citizen's approval must refer to the exact complaint text, recipient,
and attachments reviewed at that time. Any material change should
invalidate the previous approval and require a fresh review. The system
must make the final submission preview understandable before the citizen
confirms it.

## 25. Release gates and pilot plan

Do not move directly from a working local demo to a public launch. Use
small, testable release gates.

### Gate 1 — Reliable local workflow

- [ ] A citizen can create and retrieve their own case.
- [ ] Ownership and object-level authorization tests pass.
- [ ] Evidence upload, retrieval, and deletion behave as documented.
- [ ] Approval is invalidated when approved content or attachments change.
- [ ] Duplicate submission requests are safely handled.
- [ ] Development fake providers cannot be enabled accidentally in production.

### Gate 2 — Safe, real integrations

- [ ] Production authentication provider is configured and tested.
- [ ] Email provider is tested end to end with delivery and bounce handling where available.
- [ ] Recipient records are verified against official sources and reviewed periodically.
- [ ] No production submission can use an unverified recipient.
- [ ] Provider outages and retries are visible and do not create false success states.

### Gate 3 — Citizen-facing usability and privacy

- [ ] Core frontend flows are implemented, not represented by placeholder screens.
- [ ] Consent, privacy, retention, export, and deletion explanations are visible.
- [ ] Hindi and English workflows are tested with real users who consent to participate.
- [ ] Keyboard and mobile usability are reviewed.
- [ ] A citizen can understand what data is shared with external providers.

### Gate 4 — Supervised pilot

- [ ] Pilot scope is limited to a small, clearly stated set of Bihar electricity use cases.
- [ ] Participants understand that JanAwaz is independent and cannot guarantee outcomes.
- [ ] No live case is submitted without citizen review and explicit approval.
- [ ] A human support/review path exists for uncertain or high-impact outputs.
- [ ] Errors, user confusion, security issues, and complaints can be reported.
- [ ] Pilot findings are reviewed before expanding the user base or adding departments.

A pilot should measure whether citizens understand their next step and
can maintain a more accurate record—not whether the platform generates
the maximum number of complaints.

## 26. Non-goals

JanAwaz is not intended to:

- Replace official grievance portals, regulators, courts, or public offices.
- Guarantee that a complaint will be accepted or resolved.
- Automatically accuse an official or infer misconduct from an incomplete record.
- Submit complaints, appeals, or legal notices without the citizen's explicit approval.
- Generate legal deadlines, statutory rights, recipient details, or escalation routes without verified sources.
- Encourage mass complaints, harassment, threats, public shaming, or disclosure of private information.
- Treat every disagreement as a legal violation.
- Collect more personal information than the workflow needs.
- Expand to many departments before the first domain is accurate and usable.

## 27. Product priorities

The recommended order is deliberately conservative:

1. **Trustworthy case foundation:** ownership, permissions, evidence,
   audit history, and reliable persistence.
2. **Citizen-facing core workflow:** create a case, upload evidence,
   review an AI draft, approve exact content, and track submission.
3. **Reliable communication:** real authentication and email providers,
   delivery/bounce events, verified recipients, and safe retries.
4. **Document understanding:** OCR, extraction, page references, citizen
   confirmation, and Hindi/English quality evaluation.
5. **Case intelligence:** chronology, missing-information checks,
   evidence-linked statements, and contradiction warnings.
6. **Promise vs Proof:** commitments, follow-up, partial completion,
   and evidence-backed outcome tracking.
7. **Verified navigation:** department-specific source packs and
   carefully reviewed grievance routes.
8. **Expansion:** only after a supervised pilot demonstrates that the
   initial electricity workflow is safe, understandable, and useful.

Avoid adding multiple autonomous agents, complex microservices, or
unnecessary integrations before the above workflow is dependable. A
simple system that preserves evidence and tells the truth about status is
more valuable than a sophisticated system that overstates what it knows.

## Project documentation

-   [`docs/PROJECT_CONTEXT.md`](docs/PROJECT_CONTEXT.md) - project
    principles and context.
-   [`docs/BUILD_STATUS.md`](docs/BUILD_STATUS.md) - implementation
    status and checks.
-   [`docs/DECISIONS.md`](docs/DECISIONS.md) - architectural and
    product decisions.
-   [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) - API request and
    response contract.
-   [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) - data model.
-   [`docs/phases/`](docs/phases/) - phase-specific implementation
    notes.

## Repository

<https://github.com/AmitAgent/JanAwaz>

**JanAwaz: हर नागरिक की आवाज़, सही व्यवस्था तक।**
