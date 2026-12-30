-- Keep claiming fast when the queue is long. Without these, every claim reads the whole table.
-- Both list only unfinished tiles, so they shrink as the run goes on. The queries did not change.

-- For the claim: tiles that may still be claimed, oldest first, in the order of its ORDER BY.
CREATE INDEX tiles_open ON tiles (created_at, id)
    WHERE status IN ('pending', 'processing');

-- For expired claims: only the tiles being worked on, by the time they were claimed.
CREATE INDEX tiles_claimed ON tiles (claimed_at)
    WHERE status = 'processing';
