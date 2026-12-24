ALTER TABLE notice_attachment ADD COLUMN context_json TEXT;
CREATE INDEX notice_attachment_by_digest ON notice_attachment (raw_sha256, id);

PRAGMA user_version = 4;
