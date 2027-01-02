-- Human-confirmed Smart Eye attendance ledger. Candidate events never auto-post.
CREATE TABLE hr_attendance_reviews (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 source_event_id VARCHAR(120) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
 source_payload_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 employee_id INT UNSIGNED NOT NULL,
 camera TINYINT UNSIGNED NOT NULL,
 direction ENUM('in','out') NOT NULL,
 observed_at_utc DATETIME(6) NOT NULL,
 source_identity_status ENUM('candidate','verified') NOT NULL,
 decision ENUM('approved','rejected') NOT NULL,
 review_reason VARCHAR(500) NOT NULL,
 reviewed_by INT UNSIGNED NOT NULL,
 reviewed_at_utc DATETIME(6) NOT NULL,
 KEY idx_hr_attendance_employee_time (employee_id, observed_at_utc, direction, decision),
 KEY idx_hr_attendance_time (observed_at_utc, decision),
 FOREIGN KEY (employee_id) REFERENCES employees(id),
 FOREIGN KEY (reviewed_by) REFERENCES users(id),
 CHECK (camera BETWEEN 1 AND 25)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
