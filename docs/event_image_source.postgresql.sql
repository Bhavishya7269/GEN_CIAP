BEGIN;
--
-- Add image_source column to campus_event and backfill existing rows
--
ALTER TABLE "campus_event" ADD COLUMN "image_source" varchar(16) DEFAULT 'fallback' NOT NULL;
ALTER TABLE "campus_event" ALTER COLUMN "image_source" DROP DEFAULT;
COMMIT;
