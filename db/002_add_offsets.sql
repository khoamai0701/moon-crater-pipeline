ALTER TABLE tiles 
    ADD COLUMN source_image text,
    ADD COLUMN x_offset integer CHECK (x_offset >= 0), 
    ADD COLUMN y_offset integer CHECK (y_offset >= 0),
    ADD CHECK (num_nulls(source_image, x_offset, y_offset) IN (0, 3));

