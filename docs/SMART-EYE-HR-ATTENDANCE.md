# Smart Eye → HR attendance (staging only, 2 Jan 2027)

The existing Employees module had no attendance or payroll posting workflow. This adds a separate, human-reviewed HR attendance ledger attached to the existing `employees.id`; no changes to employee master records, contracts, payroll, shifts, overtime, deductions, sanctions, or existing records. Pending detector signals and rejected reviews never count as confirmed attendance. No biometric model is declared validated by this integration.

## Provisioning (operator only, disabled initially)

1. Apply migration `2027_01_02_0057_hr_attendance.sql` and the project's standard permission synchronization in an isolated ERP database first. New permissions are not assigned to any default role.
2. Explicitly grant `hr.attendance.view` and, to independent authorized reviewers only, `hr.attendance.review`. Both intersect with existing `hr.employees.view` and their record scopes. A linked employee cannot review their own signal. Use authorized HR reviewers, not camera-wall users.
3. On the private edge bridge, set:
   - `SE_ATTENDANCE_ENABLED=1`
   - `SE_ATTENDANCE_KEY`: separate 32–128 character URL-safe secret for the trusted candidate producer only.
   - `SE_ATTENDANCE_VIEW`: different 32–128 character URL-safe secret for the ERP server only. Both secrets must differ from each other and `SE_KEY`/`SE_VIEW`.
   - `SE_ATTENDANCE_GATES`: explicit camera-to-direction JSON, e.g. `{"1":"in","2":"out"}`. Substitute approved actual gate IDs; do not guess based on camera name or movement. Other cameras never generate attendance candidates.
4. ERP server only: `SE_ATTENDANCE_ENABLED=1`, `SE_URL` (private TLS endpoint; localhost HTTP allowed for synthetic tests), same `SE_ATTENDANCE_VIEW`. Neither attendance secret belongs in browser code, Git, or Telegram.
5. Extend the private gateway allowlist for GET `/smart-eye/api/attendance/candidates` and `/smart-eye/api/attendance/candidate` only from the ERP server. The write endpoint is private to the approved engine. Do not expose either attendance endpoint publicly. Use restricted network ACL and proper TLS for remote traffic. Keep the edge DB on private disks, restrict process/account access; schedule `python edge/attendance.py` daily with existing configured private `SE_DB` and `SE_CONFIG` to delete expired candidates. Reads/writes also purge expired candidates. Reviewed ERP records remain immutable and follow separately approved HR retention policy.
6. HR → Attendance review (`/hr/attendance`). Pick Cairo date. Review only after independently confirming identity and direction with authorized source records, not model scores, names or a tracker ID. The checkbox records reviewer acknowledgement; software cannot independently verify that manual source review occurred. A review reason is mandatory and no attachments/face data are copied into attendance. The ledger records reviewer ID, UTC timestamp, event hash and decision. The UI displays Cairo time.

## Candidate interface

POST `/smart-eye/api/attendance/candidates` with separate `Authorization: Bearer ...`:

```json
{
  "event_id":"demo-gate-edge-stable-id",
  "employee_id":11,
  "camera":1,
  "direction":"in",
  "observed_at":"2027-01-02T04:00:00.123456Z",
  "identity_status":"candidate"
}
```

Employee ID is numeric and must be mapped to the ERP employee ID by the separately approved enrollment/mapping procedure (not a login or local tracking ID). Both `candidate` and `verified` are only unapproved suggestions in this workflow. A verified label from the engine is not a proof of attendance. The write response is `{"duplicate":false,"review_required":true}` (true duplicate for exact retry). Reused ID with different payload => 409. Unknown identity labels, mismatched direction, out-of-window timestamps, invalid IDs, JSON bodies exceeding 2 KB and additional fields (images, templates, scores, employee names) are rejected. Edge signals must be within seven days and not in the future. Gate configuration is validated at process startup. Candidate list is paged; an empty scoped page does not imply no pending candidates across all pages.

The review form sends only event ID, server-derived digest, human decision and reason. The ERP re-fetches immutable candidate over the private HR-read service and compares the digest. It verifies active staff, hire date, reviewer/employee scopes and independent actor, then locks the employee row for serialized review. A second same-direction approved signal within ±30 s cannot be confirmed automatically; explicitly reject duplicate signals. Confirm/reject is immutable. Exact replay of same decision/event digest returns the original review ID without another audit row. Different decisions cannot silently replace reviewed records. Audit write and ledger insert are in one SQL transaction; audit failure rolls back the review.

## Acceptance tests and limitations

`PHP=/path/to/php python edge/test_attendance.py` exercises real private FastAPI HTTP from PHP and a synthetic ERP DB fixture (transaction mock). Verifies feature disabled, dedicated read/write keys, gate map, timestamp/identity validation, immutable candidate, no general event/alert leak, expiry; PHP permission/CSRF, scoped queue, independent confirmation and rejection, idempotency, duplicate suppression, audit rollback and escaped rendering.

Local isolated MariaDB 11.8.9 bootstrap (new fixture DB) compiled the existing employees migration and new attendance migration, inserted a synthetic record and executed the employee lock and duplicate-detection SELECT FOR UPDATE. The database rejected duplicate event key (1062), nonexistent employee (1452), and out-of-range camera (4025). A live MariaDB daemon could not start because the isolated test runner denied its Unix socket; real concurrent approval tests were not performed.

Before factory activation test concurrent approvals against the actual MariaDB staging instance, inspect reviewer access and enrollment mapping, independently validate gate-specific direction and face identity accuracy on authorized representative footage, confirm HR policy and local clock synchronization, and verify that no production attendance/payroll is impacted. Real identity accuracy, live camera feed and HR operational policy are separate acceptance criteria. This implementation uses no real employee data. No server deployment or migration was performed in a production environment.
