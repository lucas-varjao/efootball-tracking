-- The game offers "Primeiro volante" (Anchor Man) in both the attacking and the
-- defensive list; the first seed had it only in the attacking one. Fix an
-- existing catalogue, unless the item was already changed in the app. An empty
-- catalogue (a new database) is seeded after the migrations, with the fix.
UPDATE catalog SET grp = 'both'
WHERE kind = 'player_style' AND key = 'anchor_man' AND grp = 'attack';
