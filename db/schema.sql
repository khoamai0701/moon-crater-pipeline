-- Job queue for crater detection: one row per tile.
--

CREATE TABLE tiles (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    image_path  text NOT NULL UNIQUE,
    center_lat  double precision NOT NULL
        CHECK(center_lat >= -90 AND center_lat <= 90 ),
    center_lon  double precision NOT NULL
        CHECK(center_lon >= 0 AND center_lon <= 360),
    m_per_px    double precision NOT NULL
        CHECK(m_per_px > 0),
    status      text NOT NULL DEFAULT 'pending' 
        CHECK (status IN ('pending', 'processing', 'done', 'failed')),
    attempts     integer NOT NULL DEFAULT 0,
    claimed_by  text,
    claimed_at  timestamptz,
    last_error  text,
    result      jsonb,
    created_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    CHECK (status <> 'done' OR result IS NOT NULL)

);