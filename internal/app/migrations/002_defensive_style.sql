-- Since eFootball v6.0.0 a player has an attacking and a defensive playing
-- style: style holds the attacking one, def_style the defensive one.
ALTER TABLE sheet_players ADD COLUMN def_style TEXT NOT NULL DEFAULT '';
