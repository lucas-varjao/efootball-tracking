-- The card (report database's cards.id) a sheet player is: playing styles are
-- known per card version, not per name. NULL for players typed in by hand.
ALTER TABLE sheet_players ADD COLUMN card_id INTEGER;
