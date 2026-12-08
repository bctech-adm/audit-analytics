-- C6: planned audit report date (nullable; set via PATCH /engagements/{id}, logged). Drives the
-- "days to report date" column of the partner portfolio.
ALTER TABLE engagements ADD COLUMN report_date date;
