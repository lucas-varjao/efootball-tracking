-- Fluid formation: a team that lines up differently with and without the ball.
-- With it, <side>_formation holds the attacking formation and
-- <side>_def_formation the defensive one; without it def_formation stays ''.
ALTER TABLE sheets ADD COLUMN own_fluid INTEGER NOT NULL DEFAULT 0 CHECK (own_fluid IN (0, 1));
ALTER TABLE sheets ADD COLUMN own_def_formation TEXT NOT NULL DEFAULT '';
ALTER TABLE sheets ADD COLUMN opp_fluid INTEGER NOT NULL DEFAULT 0 CHECK (opp_fluid IN (0, 1));
ALTER TABLE sheets ADD COLUMN opp_def_formation TEXT NOT NULL DEFAULT '';
