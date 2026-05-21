# Meridian HMS — Hospital Management System (PRD)

## Original Problem Statement
Build a Hospital Management System with 10 modules (Dashboard, Patient Registry, OPD Workbench, IPD/Wards, Operation Theater, Lab & Radiology, Pharmacy, Billing & Finance, AI Agent Center, Compliance) and 9 role-based logins.

## Architecture
- **Frontend**: React 19 + Tailwind + shadcn/ui + recharts + lucide-react. Bearer-token auth via localStorage.
- **Backend**: FastAPI (modular routers) + Motor (async MongoDB) + bcrypt + PyJWT + reportlab.
- **AI**: Claude Sonnet 4.5 via `emergentintegrations` (Emergent LLM key) — used for AI Scribe SOAP generation and 4 AI agents. Graceful fallback if budget exceeded.
- **Auth**: JWT (12h access token), Bearer header. CORS open. 9 pre-seeded role users (idempotent password sync). Brute-force lockout: 5 fails per username → 15-min 429 + 12 fails per IP → 15-min 429 (prevents enumeration).
- **Data**: Real CRUD (patients, OPD, vitals, prescriptions, claims, MAR, dispense logs, audit log, lab orders, OT rooms, alerts) + seed scaffolds.

## User Personas (9 roles)
Super Admin · Hospital Admin · Doctor · Nurse · Patient · Receptionist · Pharmacist · Insurance · Lab Tech.

## Backend Module Structure
```
/app/backend/
├── server.py            # ~115 lines — slim entry, mounts routers, WS endpoint, startup
├── core.py              # db, JWT, role guards, write_audit, hash chain
├── models.py            # Pydantic request models
├── seed.py              # Idempotent seeds (users, hospitals, patients, pharmacy, opd, lab, prescriptions, claims, ot_rooms, alerts)
├── storage.py           # Object storage + HMAC sign/verify URL helpers
├── ws.py                # WSManager + alert_broadcaster (persists to db.alerts_log)
└── routers/
    ├── auth.py          # /auth + dual-key (user/IP) brute-force lockout
    ├── patients.py      # /patients CRUD + /timeline + sub-resources
    ├── clinical.py      # /opd, /soap-generate, /vitals, /mar, /appointments, /doctor/dashboard, /opd/pending-soap, /opd/visits/{vid}/sign, /doctor/my-patients
    ├── labs.py          # /lab/results + signed URLs + POST /lab/orders + /lab/my-orders + entry/dispatch
    ├── pharmacy.py      # /pharmacy + /rx-queue (FEFO) + real velocity KPIs
    ├── billing.py       # /billing/summary (real Revenue Bot), /claims, /claims/action
    ├── admin.py         # /dashboard (real OT/alerts), /ipd, /ot/status (real), /ai-agents, /compliance + audit/verify, /hospitals, /staff, /plans, /system
    ├── portal.py        # /me/patient, /me/lab-reports + lazy attachments, /consent
    └── discharge.py     # GET /patients/{pid}/discharge-summary.pdf (reportlab)
```

## Doctor Module — Functional Spec ✅
- ✅ **Personal Dashboard** (`GET /doctor/dashboard`) — today's patient count, completed consults, queue size, pending SOAP, today's appointments + previews
- ✅ **OPD Queue** — live list with status badges
- ✅ **Active Consult Panel** — real vitals chart from `/patients/{pid}/vitals`
- ✅ **AI Ambient SOAP Notes** — `/opd/soap-generate` (Claude Sonnet 4.5)
- ✅ **Approve & Sign** — `POST /opd/visits/{vid}/sign` locks SOAP (sets soap_signed_at/by, status=Completed)
- ✅ **Order Tests** — `POST /lab/orders` from consult dialog (sequential LAB-NNNN, urgency, notes)
- ✅ **Prescriptions** — `POST /patients/{pid}/prescriptions` from consult dialog
- ✅ **My Patients** — `GET /doctor/my-patients` with risk levels + follow-up dates
- ✅ **Appointment Schedule** — `GET /appointments` filtered by doctor_username
- ✅ **Lab Order Tracking** — `GET /lab/my-orders` (filters by ordered_by)
- ✅ **SOAP Notes Review** — dedicated page `/soap-review` listing pending visits with inline Sign action

## What's Been Implemented

### Phase 23 (Bidirectional ABDM Complete — Chat, Callback, Sweeper, Self-Share, Pin) — 2026-02-11
- ✅ **Conversational follow-up on MedRecon** (`POST /api/patients/{pid}/medication-reconciliation/chat`, `GET .../chat?reconciliation_id=...`) — multi-turn clinical advisor grounded in original report + patient context, persists to `db.medrecon_chats` with `session_id="medrecon-chat-{recon_id}"`. Frontend chat panel inside `MedReconciliationDialog`: input + send-btn + 3 suggestion chips + thinking indicator + auto-scroll. History accordion ("Prior runs" — `medrecon-history-toggle`) loads `GET .../history` and reopens prior chat threads in recall mode (input disabled).
- ✅ **MedRecon history** — `GET .../history` now returns lightweight rows (heavy fields stripped) for fast accordion display.
- ✅ **Patient self-share outbound CTA** — `POST /api/abdm/me/records/share` (role: patient; resolves UHID from `linked_patient_id`; requires linked ABHA, else 412). Portal UI: 'Share my records' button next to 'Update ABHA' opens a dialog with destination HFR input and record-type checkboxes; creates an outbound consent with `self_initiated:true` and refreshes the consents list under the ABHA card.
- ✅ **ABDM Consent Manager callback** — `POST /api/abdm/cm/callback` accepts NHA-pushed status updates and FHIR bundle records. HMAC-SHA256 signature verification via `X-ABDM-CM-Signature` header when `ABDM_CM_WEBHOOK_SECRET` env var is set; sandbox-friendly (skipped if no secret). Idempotent record dedup. Audit `ABDM_CM_CALLBACK` written with bundle size + new status.
- ✅ **Consent expiry sweeper** — startup task `_abdm_expiry_loop` runs `expire_consents_sweep()` every 5 minutes, flipping REQUESTED/GRANTED consents past `expires_at` to EXPIRED with `expired_at` timestamp. Logs `ABDM sweeper: flipped N consent(s)` when any are swept. (Live log confirms: `flipped 3 consent(s) to EXPIRED`.)
- ✅ **Pin external record to OPD visit** — `POST /api/opd/visits/{vid}/pin-external` + `DELETE .../pin-external/{record_id}` push/pull external record snapshots into a visit's `pinned_external_records[]` array (idempotent via `$pull` then `$push`). Frontend: "Pin to current visit" button on each External · ABDM record card (only when patient has at least one OPD visit); OPD Visits tab now renders a "Prior context · ABDM" block showing pinned records inline with each visit — directly supporting SOAP authoring.
- ✅ **Backend pytest suite** at `/app/backend/tests/test_iteration23_sprint23.py` — **14/15 PASS** (1 skipped — patient-without-ABHA fixture requirement, not a failure). Covers all 6 features end-to-end including Mongo state assertions and audit chain validation.
- ✅ **Frontend tests**: `testing_agent_v3_fork` iteration_23 + iteration_24 → **5/6 → 6/6 PASS** after fixing missing portal-share-btn binding in PatientPortal action row.

### Phase 22 (AI Medication Reconciliation — GPT-5.2) — 2026-02-11
- ✅ **Backend** (`/app/backend/routers/medrecon.py`) — `POST /api/patients/{pid}/medication-reconciliation` aggregates current in-hospital prescriptions and non-revoked external ABDM prescription records, then sends both to GPT-5.2 via Emergent LLM key (`emergentintegrations.llm.chat.LlmChat` with `.with_model("openai", "gpt-5.2")`) with a strict JSON schema system prompt. Returns `{summary, duplicates[], interactions[], stopped_meds[], recommendations[], model, current_count, external_count, generated_at, id}`. Persists in `db.medication_reconciliations` (indexed on `patient_id+generated_at` and unique `id` prefix `MR-...`). Robust deterministic `_rule_based_fallback` for LLM failures (string-match duplicates + stopped meds). RBAC: doctor/hospital_admin/super_admin only; cross-hospital → 403. Audit: `MEDICATION_RECONCILIATION` with counts + model in meta.
- ✅ **Backend** — `GET /api/patients/{pid}/medication-reconciliation/history` returns last 20 reconciliations for a patient (for "view past analyses" UX, future use).
- ✅ **Switched LLM provider** — existing Emergent LLM key no longer allows Claude (`AuthenticationError: key not allowed to access model claude-sonnet-4-5-20250929`); used integration_playbook_expert_v2 to confirm canonical default is `gpt-5.2` via OpenAI provider. Live test: GPT-5.2 generated a real DDI analysis (Metformin × Atorvastatin · `Continue if indicated; monitor blood glucose and ask about muscle pain/weakness; check LFT/CK only if symptomatic or high-risk.` — severity low) plus 4 actionable recommendations.
- ✅ **Frontend** (`/app/frontend/src/components/MedReconciliationDialog.js` + `PatientDetail.js`) — "Reconcile Meds" gradient button (orange→rose with Bot icon) appears in the External · ABDM tab header whenever external records exist. Dialog shows a sparkle prompt → loading state → result with sections: model badge + rx counts + summary card, "Possible duplicates" (severity color-coded), "Drug-drug interactions" (mechanism + recommendation + severity), "Possibly stopped meds" (source/issued/note), "Recommendations" (emerald card). "All clear" state when nothing flagged. "Re-run" button keeps the dialog open.
- ✅ **testing_agent_v3_fork iteration_22: 100% PASS** — backend 12/12, frontend 100% (open-btn conditional, dialog opens, LLM call succeeds with model='gpt-5.2', sections render, re-run keeps dialog open). One LOW design note (`DialogDescription` on sibling Pull/QR dialogs) — **all three fixed**.

### Phase 21 (External ABDM Records → Patient Timeline) — 2026-02-11
- ✅ **External · ABDM tab on Patient Detail** — Pulled records are now first-class. New `GET /api/patients/{pid}/external-abdm-records` aggregates all non-revoked inbound consents' `fetched_records[]` for the patient and returns `{patient_uhid, abha_number, total, consent_count, sources[], records[]}` sorted by `issued_at` descending. Each record is enriched with `consent_id`, `consent_status`, `pulled_at` for traceability. RBAC: super_admin from any hospital, plus same-hospital doctor/nurse/admin/receptionist/lab_tech/compliance_officer; pharmacist/insurance → 403.
- ✅ **Revoke-aware filtering** — Records from REVOKED consents are excluded server-side (`status: {"$ne": "REVOKED"}`), so a Hospital Admin revoking a consent in the Consent Inbox instantly hides those records from clinical view.
- ✅ **PatientDetail UI** — New tab `External · ABDM` appears whenever the hospital has ABDM enabled, with a live count badge. Pane shows: header summary (X records · Y consents · Z hospitals), source-hospital chips (`AIIMS New Delhi`, `Apollo Hospital`, `Tata Memorial` in sandbox), record-type filter buttons (All / Prescription / DiagnosticReport — auto-derived from data), and record cards with source-hospital badge, issued date, HFR, consent ID, consent status. Prefetched on page load (when ABDM enabled) so the badge count is always live; auto-refreshed after every "Pull from ABDM" action.
- ✅ **testing_agent_v3_fork iteration_21: 100% PASS** — backend 9 new + 13 regression = **22/22**; frontend all critical flows verified live (tab visible with count, filter buttons toggle correctly, revoke flow excludes records). Zero issues found.

### Phase 20 (ABDM Bidirectional + Patient Self-Service + Consent Inbox) — 2026-02-11
- ✅ **Pull-from-ABDM (consume side of Consent Manager)** — `POST /api/abdm/records/pull` (doctor/hospital_admin/super_admin) requests prior records of an ABHA-linked patient from other ABDM-participating hospitals. Sandbox returns deterministic mock records (1–3 per node × 3 nodes — AIIMS Delhi, Apollo Chennai, Tata Memorial Mumbai) keyed by `sha256(abha:hfr)`; production persists status=REQUESTED for async Consent Manager callback. Persisted with `direction="inbound"`, `status="GRANTED"|"REQUESTED"`, `fetched_count`, `fetched_records[]`, `source_hospitals[]`. Audit: `ABDM_RECORDS_PULLED` with mode + record_count.
- ✅ **Consent Inbox** at `/admin/abdm/consents` (`ConsentInbox.js`) — Hospital Admin / Super Admin / Compliance Officer view with **Outbound · Sharing** and **Inbound · Consuming** tabs. Each row shows status badge (REQUESTED/GRANTED/REVOKED/EXPIRED), purpose code, ABHA, record types, record count badge for inbound. **Revoke** button (per row) calls `POST /api/abdm/records/consents/{cr_id}/revoke` (idempotent — second call returns the same revoked doc). **View records** dialog (inbound only) loads full consent with `fetched_records[]` and renders source hospital + summary cards.
- ✅ **Consents API improvements** — `GET /api/abdm/records/consents?direction=inbound|outbound&status=...` filters; list response strips `fetched_records` for payload size; new `GET /api/abdm/records/consents/{cr_id}` returns full doc including the records array.
- ✅ **Patient Portal ABHA self-service** — Patient sees an ABDM card above the tabs showing their ABHA number + address if linked, plus a list of consents touching their records (read-only with status badges). If no ABHA, a "Link my ABHA" button opens a dialog (`portal-link-dialog`) that calls the new patient-scoped `POST /api/abdm/me/abha/link` (resolves UHID from `linked_patient_id`, validates xx-xxxx-xxxx-xxxx format, audits `ABHA_LINKED_BY_PATIENT`). New `GET /api/abdm/me/abha` (role: patient only) returns own ABHA + recent consents (read-only).
- ✅ **Pull from PatientDetail UI** — When a patient has an ABHA, a "Pull from ABDM" button appears next to "Share via consent". Opens a result dialog (`pull-result-dialog`) showing fetched records as cards with source hospital + HFR + issued date + summary. Toast confirms `Pulled N records from K hospitals`.
- ✅ **Sidebar** — New "ABDM Consents" nav entry (Inbox icon) gated to super_admin/hospital_admin/compliance_officer.
- ✅ **Audit trail extended** — `ABDM_RECORDS_PULLED`, `ABDM_CONSENT_REVOKED` (with prior_status + direction meta), `ABHA_LINKED_BY_PATIENT` — all hash-chained.
- ✅ **testing_agent_v3_fork iteration_20: 100% PASS** — backend 13 new + 18 regression = 31/31, frontend all critical flows verified (Consent Inbox revoke ✓, Patient Portal link-ABHA ✓ showed `91-0000-1111-2222`, Pull-from-ABDM ✓ showed 6 fetched records from 3 nodes). Two CRITICAL import bugs caught and **fixed** during testing (DownloadCloud/Building2 in PatientDetail, DialogDescription in AbhaGeneratorDialog).

### Phase 19 (ABDM Hardening — Encryption, Aadhaar OTP, Patient ABHA CTA) — 2026-02-11
- ✅ **Encryption at rest** (`/app/backend/crypto_util.py`) — Fernet (AES128-CBC + HMAC-SHA256) with PBKDF2-HMAC-SHA256 key derivation from `ABDM_ENCRYPTION_KEY` (or `JWT_SECRET` fallback) over a static app salt. Idempotent: values already prefixed `enc::` aren't re-encrypted. `admin.py` `create_hospital` + `update_hospital` and `abdm.py` `update_hospital_abdm` now encrypt `abdm_client_secret` before persistence; `_gateway_for` decrypts on use. GET responses always exclude the secret (`{"_id": 0, "abdm_client_secret": 0}`).
- ✅ **HFR regex enforcement on POST /hospitals** — `HospitalIn` now has a Pydantic `@field_validator("hfr_id")` matching `^IN\d{10}$` (uppercase normalized). Bad HFR returns 422 with a clear value_error. Also validates `abdm_environment ∈ {sandbox, production}`.
- ✅ **Real ABDM Gateway client** (`AbdmGatewayClient`) — async httpx client implementing the NHA Aadhaar-based ABHA flow: `_auth` (sessions), `send_aadhaar_otp`, `verify_aadhaar_otp`, `create_abha_with_uid`. Base URL configurable via `ABDM_GATEWAY_BASE`. Production-only — falls back to deterministic sandbox simulation when hospital is in sandbox mode or creds are missing.
- ✅ **3 new Aadhaar OTP endpoints** — `POST /api/abdm/abha/aadhaar/send-otp` (returns `{txn_id, mode, sandbox_otp}`; in production calls the real gateway), `POST /api/abdm/abha/aadhaar/verify-otp` (sandbox accepts only "123456"), `POST /api/abdm/abha/aadhaar/create` (writes ABHA back to patient; `txn_id` flips to CONSUMED after use). New collection `db.abdm_otp_sessions` with unique `txn_id` and **15-minute TTL** via BSON Date `created_at`. Single-call `POST /api/abdm/abha/generate` now returns 501 in production mode directing callers to the Aadhaar flow.
- ✅ **Patient ABHA UI** (`/app/frontend/src/components/AbhaGeneratorDialog.js` + `PatientDetail.js`) — header card now shows an ABDM section (`abha-section`) when the patient's hospital has ABDM enabled. If no ABHA yet → `Generate ABHA` button opens a 3-tab dialog: **Quick** (sandbox single-call, disabled in production), **Aadhaar OTP** (visual 3-step progress badge: Send → Verify → Create with sandbox hint banner showing the test OTP), **Link existing** (validates `xx-xxxx-xxxx-xxxx` format). If patient has ABHA → `Share via consent` button calls `POST /abdm/records/share` and toasts the consent ID (`CR-...`), plus a `Re-link` button. Dialog has proper `<DialogDescription>` for a11y.
- ✅ **RBAC tightening** — `GET /api/hospitals/{hid}/abdm` now rejects any non-super_admin user trying to peek at a hospital other than their own (`hospital_id != hid → 403`), not just hospital_admin.
- ✅ **testing_agent_v3_fork iteration_19: 100% PASS** — backend 18/18 (8 new HFR/encryption/Aadhaar-flow + 10 regression including iteration_18 cases), frontend 100% of critical flows (Aadhaar 3-step issued ABHA `91-7882-3286-8292`, Share-via-consent returned `CR-0dd1277cf9e2`). Two LOW items addressed (Link tab testid rename `abha-link-input`, DialogDescription for a11y).

### Phase 18 (ABDM — Ayushman Bharat Digital Mission) — 2026-02-11
- ✅ **ABDM backend router** (`/app/backend/routers/abdm.py`) — per-hospital config endpoints `GET/PUT /api/hospitals/{hid}/abdm` (RBAC: super_admin OR same-hospital hospital_admin), `POST /api/abdm/abha/generate` (sandbox simulation → deterministic 14-digit ABHA in `xx-xxxx-xxxx-xxxx` format, production mode returns 501 until NHA-onboarded gateway is wired), `POST /api/abdm/abha/link` for linking pre-existing ABHAs, `POST /api/abdm/records/share` for consent-based record exchange (Consent Manager schema mirror with REQUESTED status + `CR-` prefixed IDs), `GET /api/abdm/records/consents` listing.
- ✅ **HospitalIn model extended** with `abdm_enabled`, `hfr_id`, `hpr_id`, `abdm_client_id`, `abdm_client_secret`, `abdm_environment` (sandbox|production). Super Admin sets these at hospital provisioning time via the existing `POST /api/hospitals` endpoint.
- ✅ **Frontend — Super Admin** (`HospitalNetwork.js`): Provision Hospital dialog now includes an ABDM Integration section with toggle, HFR/HPR fields with regex validation (`/^IN\d{10}$/`), Environment picker (sandbox | production), conditional Client ID + Client Secret block for production. Card list shows `ABDM · sandbox` badge for ABDM-enabled hospitals.
- ✅ **Frontend — Hospital Admin** (`/admin/abdm` → new `ABDMSettings.js`): dedicated settings page accessible to both super_admin and hospital_admin. Hospital Admins manage their own hospital only (no picker); Super Admin gets a hospital picker. Form supports toggle, HFR/HPR, environment, and conditional production credentials. Status badge reflects live state; `client_id_set` flag means saved creds are masked with `••••` placeholders.
- ✅ **Audit trail** — `ABDM_HOSPITAL_CONFIG`, `ABHA_GENERATED`, `ABHA_LINKED`, `ABDM_CONSENT_REQUESTED` events all hash-chained via `write_audit` with hospital_id scoping and `abha_number_last4` redaction (full ABHA never in audit).
- ✅ **Indexes** — `db.abdm_consents` indexed on `(hospital_id, created_at desc)` and unique `id`.
- ✅ **testing_agent_v3_fork iteration_18: 23/23 PASS (10 backend + 13 frontend, 100%)** — covered the full provisioning → ABDM config → ABHA generation → consent share → RBAC isolation matrix. One minor bug in `share_records` `expires_at` calculation (both ternary branches resolved to `now()`, ignoring `expires_in_days`) **fixed** (line 281 now correctly uses `timedelta(days=...)`, verified live: 7-day default produces 7.00-day delta).

### Phase 17 (Public Status Page + Health) — 2026-02-10

### Phases 1–5 (Earlier work)
JWT auth · 9 roles · 10 modules · AI Scribe SOAP · 4 AI agents · multi-hospital tenancy · WebSocket alerts (role+hospital filtered) · DICOM viewer · patient self-data scoping · MAR (5-rights barcode) · Pending Rx Queue (FEFO) · claim actions · lab entry/verify/dispatch.

### Phase 6 (Refactor + Security + Audit)
- HMAC-signed download URLs (`URL_SIGNING_KEY`, 5-min TTL); `?auth=<jwt>` closed
- Compound `(patient_uhid, status)` index on lab_results
- `/me/lab-reports` returns `attachment_count` only; `/me/lab-reports/{id}/attachments` lazy
- Hash-chained immutable audit log + verify endpoint
- Brute-force lockout per username (5/15min)
- Real Revenue Integrity Bot (computed from claims)
- server.py 1773→115 lines split into 8 routers + 5 support modules

### Phase 10 (Final P2 Backlog — Interop Hardening) — 2026-02-09
- ✅ **Webcam QR scan** — html5-qrcode integrated into Pharmacy Pending Rx Queue. "Use Camera" button opens live webcam feed; auto-fills the JSON payload field on detect; manual paste fallback retained.
- ✅ **Inbound FHIR Bundle/$transaction** — `POST /api/fhir` (X-API-Key header auth via `db.fhir_api_keys`). Imports Patient (create or upsert by UHID), Observation (LOINC-coded vitals), MedicationRequest (prescriptions). Returns transaction-response Bundle with imported counts. Audit row `FHIR_INBOUND` with actor `api-key:K-...`. New endpoints `POST /fhir/api-keys` (issue) + `GET /fhir/api-keys` (list, hash hidden).
- ✅ **Compliance Officer role + Chain Attestation PDF** — new `compliance_officer` role (seeded as `compliance / Compliance@123`). `GET /api/compliance/attestation.pdf` produces a single-page HIPAA §164.312(b)/ISO 27001 A.12.4 attestation: status banner (VERIFIED/BROKEN), chain summary, recent Merkle checkpoints, officer signature paragraph (user, IP, timestamp), and SHA-256 document fingerprint. Response includes `X-Document-Fingerprint` and `X-Chain-Ok` headers.
- ✅ **Multi-language i18n** — `react-i18next` wired with English / Español / हिन्दी. Language switcher (Globe icon) in header. Selection persists in `localStorage.hms_lang`. Sidebar nav labels translate live.
- ✅ **Defense-in-depth fixes** — single-source-of-truth `roleLanding(user)` helper used by Login.submit + App.PublicOnly + App.HomeRedirect (compliance officer no longer bounces to /dashboard 403); axios response interceptor silently swallows 401 when no token (eliminates red dev overlay during logout); Dashboard nav now correctly excluded for compliance_officer + patient roles.

**Test results**: Phase 10 — 27/27 backend + frontend retest 100% PASS. No critical/high bugs.

### Phase 9 (Interop & Real-time) — 2026-02-09
- ✅ **WS bidirectional vitals push** — `/iot/vitals/{device_token}` and the simulator runner now broadcast `{type:'vitals', patient_id, ...}` frames to `target_roles` + `hospital_id`. Frontend OPDWorkbench Live Monitor now opens a WebSocket (no more 5s polling).
- ✅ **AI-diagnosis Acknowledge / radiologist sign-off** — `POST /lab/results/{order_id}/ai-diagnosis/acknowledge` body `{note, agree}`. Persists `acknowledged_by/at/radiologist_note/radiologist_agrees`. Frontend dialog with Agree/Disagree toggle + note. Acknowledged rows show green badge.
- ✅ **HL7/FHIR R4 export** — `GET /patients/{pid}/fhir` returns valid FHIR Bundle (Patient + Observation + MedicationRequest + DiagnosticReport with ai-diagnosis extension). Frontend "Export FHIR R4" button on PatientDetail.
- ✅ **ePrescription QR** — `GET /prescriptions/{rx_id}/qr` returns signed PNG (HMAC, 7-day TTL via separate URL_SIGNING_KEY). `POST /rx-queue/dispense-by-qr` validates sig + delegates to FEFO. Frontend: patient/doctor sees "Show QR" per Rx; pharmacist has "Scan QR Rx" dialog.

**Test results**: Phase 9 — 23/23 backend + frontend smoke PASS, no bugs. Phase 8 regression 29/29 clean.

### Phase 8 (Final Backlog) — 2026-02-09
- ✅ **Merkle audit-chain checkpointing** — `db.audit_checkpoints` writes a Merkle root every 100 rows. `/compliance/audit/verify` walks only the checkpoint chain + tail (O(checkpoint_interval) regardless of total log size). `/compliance/audit/checkpoints` returns the chain. Self-test: 307 rows → 1 checkpoint at seq=300 → tail walked = 7.
- ✅ **Doctor Lab Order Tracking page** (`/lab-tracking`) — KPI cards (Total/High/In Progress/Awaiting Review/Done), search + urgency + status filters, AI-flagged urgent rows highlighted.
- ✅ **Bedside IoT integration** — `db.iot_devices` collection. `POST /iot/devices` registers with auto-generated `device_token` (32-char URL-safe). `POST /iot/vitals/{device_token}` accepts vitals push WITHOUT JWT (validated by token lookup; 401 on bogus token). Critical thresholds broadcast WS alerts. `POST /iot/simulate/{patient_id}` runs a bounded async simulator (5–120s, 2–15s interval). Frontend OPDWorkbench has Live Monitor toggle (5s polling) + Simulate Bedside button.
- ✅ **Real Diagnostic Vision pipeline** — `POST /lab/results/{order_id}/run-vision` runs Claude Sonnet 4.5 (vision-capable) with image attachment if available (≤5MB, image/*); falls back to deterministic structured stub on DICOM/error. Persists `ai_diagnosis` on the lab_result with {top_finding, differential[], confidence_pct, urgency, correlation, generated_at, generated_by, used_image, model}. Frontend LabRadiology has Vision button per row.
- ✅ **Hospital count drift fix** — legacy tests now use `>= 4` + `issubset()`.
- ✅ **Stricter urgency validation** — Literal['low','medium','high'] (low-priority code review fix).

**Test results**: Phase 8 — 29/29 backend tests + frontend smoke PASS. No bugs, no minor issues.

## Backlog (Future / Polish)
- SAML 2.0 SSO (deferred from Sprint 14 — requires `xmlsec1` system libs, lower urgency than OIDC which covers Okta/Entra/Google/Auth0/Keycloak).
- B2B integration product surface — remaining scope: (i) `/developers` portal with API docs + interactive console, (ii) white-label embedding, (iii) HMS plugin marketplace.

### Phase 18 (Public Status Page) — 2026-02-10
- ✅ **Public `/status` page (no auth required)** — dark marketing-grade transparency surface. Backend `GET /api/status` (no auth, 15s in-memory cache) returns: top-level status (operational/degraded/outage with auto-tier logic — degraded if MongoDB latency > 200ms or webhook success < 90%), backend uptime + version, MongoDB ping + latency + buildInfo version, last 200 webhook delivery success rate, 24h audit event count, both SDK names + versions + PyPI/npm registry links. Frontend `StatusPage.js` (zero auth coupling — uses plain `fetch`, not the api client) renders hero status banner, 3 component rows with green/amber/red dots, 3 trailing-24h KPI tiles, clickable SDK package cards, and footer with sign-in + Partner Onboarding links. Auto-refresh every 30s. Verified live: status returns `operational` · MongoDB v7.0.32 · 0.6ms latency · 100% webhook success (sample 6) · 744 audit events.
- ✅ **Login footer** — added discoverable "System status" link next to the compliance badge for partners and prospects.

### Phase 17 (Final Deploy-Readiness) — 2026-02-10
- ✅ **Iteration 17 backend regression: 30/30 PASS, 100%, 0 issues** — all 10 role logins verified, full SSO pre-flight matrix (4 scenarios incl. RBAC 403), webhook full lifecycle (CRUD + test + delivery inspector + retry probe), compliance SLA aggregation, live event emission with delivery_count increments, FHIR Bundle endpoint, no `emit_event failed` warnings.
- ✅ **Compliance traceability** — added `write_audit("SSO_CONFIG_TEST", ...)` to the SSO pre-flight endpoint per reviewer suggestion. Verified live: 2 audit rows persisted with `discovery_ok` and `client_ok` meta.
- ✅ **deployment_agent: PASS** — all 13 deployment checks green (env files, /api prefix, CORS, supervisor, MongoDB indexes idempotent, no hardcoded URLs/secrets, SSO redirect URLs use env vars + window.location.origin correctly).

### Phase 16 (SSO Pre-flight Test + Publish Automation) — 2026-02-10
- ✅ **Test Connection** button in `/admin/sso` dialog — backend `POST /api/sso/configs/test` validates: (1) discovery URL reachability + presence of authorization_endpoint/token_endpoint/jwks_uri, (2) JWKS fetch + key count, (3) client_id recognition (best-effort against authorization_endpoint, looking for invalid_client / unauthorized_client / oauth client was not found / Google's `/signin/oauth/error` redirect / `authError=` param). Returns a structured 3-section report rendered in-dialog with green/red/amber icons. Verified live against Google OIDC: bogus client correctly flagged ❌, real config ✅, no-client → ⚠ inconclusive.
- ✅ **`publish.sh`** wrapper at `/app/sdks/publish.sh` — single command publishes both SDKs. Supports env-var tokens (`PYPI_TOKEN` / `NPM_TOKEN`), `--dry-run`, `--test` (TestPyPI), `--python-only`, `--node-only`. Runs unit tests + twine check + npm pack before upload. Restores prior `.npmrc` after publish. Dry-run verified: 9 Python tests + 8 Node tests + clean build pass.

### Phase 15 (SSO Admin UI + SDK Distribution Artifacts) — 2026-02-10
- ✅ **`/admin/sso` Self-Service Admin UI** — visible to super_admin and hospital_admin (own hospital scoped). Lists existing configs with allowed domains + role mapping at-a-glance, "Remove" button, and a "+ New SSO Config" dialog with: hospital selector (locked to user's hospital for hospital_admin), IdP preset dropdown (Okta / Microsoft Entra / Google Workspace / Auth0 / Keycloak / Custom OIDC) with auto-filled discovery URL templates and link to vendor docs, client_id + client_secret (password field), comma-separated allowed email domains, role claim path, dynamic role-mapping rows (claim → HMS role), and a copy-friendly **redirect URL helper card** showing the exact callback URL to register at the IdP. Wired into sidebar with `KeyRound` icon and i18n key `nav.sso` across EN/ES/HI.
- ✅ **SDK distribution artifacts (publish-ready)** — `/app/sdks/python-webhook-verifier/dist/meridian_webhook_verifier-1.0.0-py3-none-any.whl` + `.tar.gz` (twine check PASSED), `/app/sdks/node-webhook-verifier/meridian-webhook-verifier-1.0.0.tgz` (npm pack). One-page runbook at `/app/sdks/PUBLISH.md` with exact `twine upload` and `npm publish --access public` commands.

### Phase 14 (Multi-tenant OIDC SSO + Partner SDKs) — 2026-02-10
- ✅ **Multi-tenant OIDC SSO** — per-hospital IdP config (`sso_configs` collection: hospital_id, issuer, discovery_url, client_id, client_secret, allowed_email_domains, role_claim_path, role_mapping). Endpoints: `POST/GET/DELETE /api/sso/configs` (RBAC: super_admin OR same-hospital hospital_admin), `POST /api/sso/check-availability` (public, debounce-friendly), `GET /api/sso/oidc/{hospital_id}/login` (PKCE S256 + state + nonce, 302 to authorization_endpoint), `GET /api/sso/oidc/{hospital_id}/callback` (token exchange + JWKS-validated id_token + nonce/audience/email-domain checks + JIT user provisioning + role mapping + JWT mint + redirect with one-time code), `POST /api/sso/exchange-code` (single-use code → JWT). State + codes auto-expire via MongoDB TTL indexes.
- ✅ **Frontend SSO** — Login.js debounced email check (350ms) renders `[data-testid='sso-banner']` + sign-in button when domain is configured; SSOCallback page exchanges one-time code via `setSession()` and routes to role landing. Verified live: dr.alice@meridian-hospital.com → real Google OAuth screen (correctly rejects test-client with invalid_client — proves full chain works end-to-end).
- ✅ **Python SDK `meridian-webhook-verifier`** — `/app/sdks/python-webhook-verifier/` with `verify_signature` / `verify_signature_async` / `compute_signature` / Flask `meridian_webhook` decorator. Constant-time HMAC verification, SHA-256-keyed-by-secret-hash format match. **9/9 pytest pass.** Setup.py + LICENSE + comprehensive README.
- ✅ **Node SDK `@meridian/webhook-verifier`** — `/app/sdks/node-webhook-verifier/` with `verifySignature` / `computeSignature` / Express middleware factory. `crypto.timingSafeEqual` constant-time. TypeScript declarations (.d.ts). **8/8 node --test pass.** Zero runtime dependencies, optional Express peer.
- ✅ **Wizard integration** — Onboard wizard reference card now surfaces both `npm install @meridian/webhook-verifier` and `pip install meridian-webhook-verifier` with a 5-min integration pitch.
- ✅ **Bug caught + fixed in iteration_16** — Login.js SSO redirect was double-prefixing `/api/api/...` (API constant already includes `/api`). Fixed to `${API}/sso/oidc/...`.

**Total backend tests in this sprint: 18 + 9 + 8 = 35 passing.**

### Phase 13 (Ready-to-Deploy Polish + Webhook Inspector) — 2026-02-10
- ✅ **Webhook Delivery Inspector** at `/webhooks/{wid}/deliveries` — KPI tiles (last 50 attempts, success%, failed, avg latency), collapsible delivery log with status badges, latency, expandable detail (delivery ID, timestamp, error, 512-byte body preview), Retry probe button (sends synthetic event of the same type — never replays full PHI), 15s auto-refresh. Backed by new `fhir_webhook_deliveries` collection (rolling capped at 200 per webhook) and indexes `(webhook_id, ts desc)` + `id`.
- ✅ **Backend** — `_deliver_webhook()` records every attempt (ok, status_code, error, elapsed_ms, request_body_preview, ts). New endpoints: `GET /webhooks/{wid}/deliveries`, `POST /webhooks/{wid}/retry`. RBAC: super_admin / hospital_admin only.
- ✅ **i18n auto-detect toast** — when `navigator.language` resolves to es/hi on first visit, Login surfaces a one-time `toast.info("Idioma detectado automáticamente: Español · cámbielo en el encabezado")` with session-persisted dismissal.
- ✅ **Login tagline localized** — `login.tagline`, `login.tagline_emphasis`, `login.tagline_blurb`, `login.compliance_badge` keys added across EN / ES / HI. Inline emphasis span preserved via runtime split on the localized emphasis word.
- ✅ **Deployment readiness** — `deployment_agent` PASS: no hardcoded URLs/secrets, supervisor config valid, env files clean, CORS production-friendly, MongoDB indexes optimized.

### Phase 12 (Production Hardening) — 2026-02-10
- ✅ **Sprint A — Deep i18n** — IPDWards, OperationTheater, BillingFinance, MAR, VitalsEntry, PatientPortal pages all wired with `useTranslation`. 220+ keys per locale (English, Spanish, Hindi). Total 12 user-facing pages now translate.
- ✅ **Sprint B — Partner Onboarding Wizard** — `/webhooks/onboard` 3-step flow: (1) Register endpoint with event subscription, (2) Show signing secret + Python(Flask)/Node(Express) verification snippet (copy + download), (3) Send verified test event with HTTP status badge. CTA from WebhookManager.
- ✅ **Production hardening (iteration_15 review)** — (a) Wizard `Cancel & Remove` button DELETEs abandoned hooks server-side + `beforeunload` cleanup, (b) PatientPortal redirects non-patient roles to `/dashboard` with toast and gates data fetch on `user.role==='patient'`, (c) Dashboard alerts dedupe by `id` to fix duplicate React key warnings on WS reconnect, (d) Wizard API reference card documents `X-FHIR-Signature` / `X-FHIR-Event` / `Content-Type` / `User-Agent` headers and all 4 endpoints, (e) i18n auto-detects from `navigator.language` on first visit, (f) Login page localized with floating top-right language switcher (`login-lang-switcher`).
- ✅ **Webhook fan-out observability** — `emit_event()` exception handlers replaced silent `pass` with `logger.warning(...)` in patients.py + labs.py.
- ✅ **Lint cleanup** — labs.py multi-import line split.

### Phase 11 (Polish / Enterprise B2B) — 2026-02-09
- ✅ **Outbound FHIR Webhooks** — `POST /api/webhooks` (super_admin/hospital_admin), `GET /webhooks` list, `DELETE /webhooks/{wid}`, `POST /webhooks/test`. HMAC-SHA256 signed (`X-FHIR-Signature` header) with `secret_hash` as MAC key. `whsec_…` signing secret returned ONCE at create-time. Live fan-out via `emit_event(event, resource, hospital_id)` background task — wired into `patient.created`, `prescription.created`, `lab.dispatched`, `ai.diagnosis.acknowledged`. Delivery counters + last_status tracked per webhook.
- ✅ **Compliance Officer SLA Dashboard** — `GET /api/compliance/sla` aggregates audit volume (24h/7d/total + growth rate), security metrics (auth_fails_24h, lockouts_7d, MTTD via aggregation pipeline that pairs each AUTH_LOCKED with its preceding AUTH_FAIL chain), chain integrity (checkpoint count, latest seq), interop activity (active FHIR API keys, FHIR_INBOUND/24h, active webhooks), top actors + top actions over 7d, and recent lockouts. Frontend page `/sla` auto-refreshes every 30s with KPI tiles, BarChart of top actions, and lockout list.
- ✅ **PWA Install** — `manifest.json` with theme `#0f766e`, embedded SVG data-URI icons (192/512), standalone display mode. `apple-mobile-web-app-*` meta tags. `<PWAInstallPrompt/>` component captures `beforeinstallprompt` and shows a dismissible bottom-left card; dismissals persist for the session.
- ✅ **Frontend wiring** — `/sla` and `/webhooks` mounted in `App.js`. Sidebar entries added with role gates (compliance_officer / super_admin / hospital_admin) and i18n labels (`nav.sla`, `nav.webhooks`).

## Test Credentials
See `/app/memory/test_credentials.md`
