-- Which model produced a tile's result (see live_model.model_id).
-- Nullable on purpose: rows finished before this column existed stay NULL, because we
-- cannot know which model made them.
ALTER TABLE tiles ADD COLUMN model_id text;
