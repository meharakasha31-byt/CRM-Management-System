# DeepVision CRM Implementation Plan

## Inspection Findings

- The top-level `frontend` is the active Vite/React application. `frontend/frontend` is a separate unused starter and must not be used as the app entry point.
- The top-level frontend now contains the DeepVision role-selection/authentication UI, responsive workspace shell, and API-backed initial HR/project/collaboration/report pages.
- The backend now contains FastAPI routes, SQLAlchemy models, Alembic migrations, and tests. The configured PostgreSQL connection has been verified, and the schema is populated through the current Alembic head.
- `details/ModuleAction-Employee-Admin-CEO.csv` is the initial permission reference. It lists Employee, Admin, and CEO; the requested Team Lead role must be added explicitly. The master prompt is authoritative where requirements differ.
- The supplied image is a CRM dashboard screenshot used as a layout reference (sidebar, KPI strip, charts, and work table), not a team photograph or reusable brand asset.
- The workspace has no Git metadata. Existing files are being preserved; no rollback/history-based assumptions are safe.

## Delivery Phases

- [x] Phase 1: Inspect project files, dependencies, database connectivity/schema, role matrix, and supplied visual reference.
- [x] Phase 2: Backend foundation: settings and secret handling, SQLAlchemy, PostgreSQL health check, Alembic, startup instructions, and migration verification.
- [~] Phase 3: Identity/security foundation is implemented: four database roles, permission tables/overrides, Argon2 passwords, role-verified login, TOTP enrollment/verification, recovery codes, refresh rotation/replay revocation, secure cookies/CSRF, login history, rate limits, and self-service password change. Password-reset delivery, session-management UI, MFA reset/trusted devices, and production secret setup remain.
- [~] Phase 4: Organization/people foundation is implemented: users, departments, teams, designations, profiles, directory privacy, profile theme, Admin account creation, deactivation/session revocation, intern onboarding/mentor scope/evaluations/certificates. Full organization settings CRUD, reporting hierarchy, emergency contacts, document uploads, and offboarding reassignment remain.
- [~] Phase 5: Attendance/leave foundation is implemented: self check-in/out, shift-based late calculation, Admin shift and holiday configuration, correction requests/review, leave types/balances/requests, delegated Admin/Team Lead decisions, and personal records. Attendance policies/scheduled absence calculation, attachments, complete team/month reports, and broader approval workflows remain.
- [~] Phase 6: Project/task foundation is implemented: clients, projects/members/milestones, tasks/subtasks/comments/history, scoped access, employee time-log approval, audited Admin project archiving, approval-based Team Lead closure requests, workload views, and dashboards. Deliverables/risks/templates, attachment upload, and reminders remain.
- [~] Phase 7: Collaboration foundation is implemented: meetings/participants/invitations/notes/action items, scoped announcements/read state, notifications, and multi-step approval records. Recurrence, email delivery, complete action workflows, and some executive approval policies remain.
- [~] Phase 8: Responsive role-aware auth/workspace UI, light/dark/system preferences, API-backed HR/project/task/intern/meeting/announcement/approval/report pages, and empty states are implemented. Several Admin/Team Lead configuration and approval views, profile fields, and end-to-end account scenarios remain.
- [~] Phase 9: Scoped real-data reports, attendance CSV export/audit, access-management APIs, append-only audit log, and financial unconfigured state are implemented. PDF exports, full filter set, backup/integration/security settings, file storage endpoints, audit coverage for every sensitive action, and access review remain.
- [~] Phase 10: Focused API tests and local PostgreSQL integration tests exist; current backend suite passes, frontend build/lint pass. Complete four-role acceptance coverage, browser workflow tests, security review, production configuration, and final documentation remain.

## Acceptance Gates

- A phase is not complete until its persistence, API authorization, user-facing states, and focused tests are verified.
- No default/demo data is presented as real company information. Any demo seeding must be explicit and separate from production startup.
- Backend permissions and resource scopes are authoritative; hiding frontend navigation is never treated as authorization.
- Historical records remain retained through archival/deactivation workflows. Sensitive exports and administrative changes are audited.
- Final acceptance requires all four roles, MFA policy, PostgreSQL persistence, protected APIs, responsive role dashboards, and passing focused tests/builds.

## Current Work

- Foundation and several major API/UI slices are implemented, but no phase beyond inspection/database foundation is fully accepted end to end.
- See [planning/STATUS_SUMMARY.md](planning/STATUS_SUMMARY.md) for verified tests, environment prerequisites, a detailed done/remaining list, and ordered next steps.
- Do not mark the product complete until all four roles have real provisioned accounts, production secrets are configured, and the remaining acceptance gates pass.