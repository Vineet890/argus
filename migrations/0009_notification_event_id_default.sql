-- 0009: event_id default for DBs that applied 0008 before the default was added.
ALTER TABLE notification_events
    ALTER COLUMN event_id SET DEFAULT gen_random_uuid();
