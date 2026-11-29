# ADR-010: Uncertain tier and a lower capture win floor

A photo that names a published corpus artifact other than the hidden one no longer gets a low rarity. It stores tier `U` (Uncertain) so the phone can show an Uncertain badge instead of Common. Wins and unknown objects keep the usual N–UR scale.

Capture wins use `near_miss_aggregate = 6.0`. Between 6 and 9 the title must match the hidden names by identity (`win_identity`) or by a folded SequenceMatcher ratio (`win_fuzzy = 0.80`). Guesses use the same fuzzy floor. The certain line stays at 9.0. The contract change is additive.
