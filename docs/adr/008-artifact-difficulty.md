# ADR-008: Easy and Hard artifacts

Each artifact has a `difficulty` of `easy` or `hard`. The 24 Hong Kong heritage artifacts are Hard. A second set of 24 everyday objects is Easy, with six objects in each of the same four themes, so difficulty and theme are separate choices. Easy objects use plainer clues and do not depend on Hong Kong knowledge. Their facts come from the cited encyclopedia pages.

`POST /v1/sessions` takes an optional `difficulty`. The server draws from that difficulty, then narrows the draw to the theme. A request without `difficulty` draws Hard, so older clients keep the heritage game. The idempotency hash leaves out an absent `difficulty`, so a retry from an older client still matches its first request. The session and the revealed card report their difficulty. The contract change is additive.

Migration `005` adds `artifacts.difficulty` with a server default of `hard`, so existing rows and drafts stay Hard. Admin create and edit accept the field.

Easy pictures start as colour-field placeholders. `make corpus-images` replaces them with FLUX renders on a Mac that has the weights, then changes the licence line. The phone remembers the player's last difficulty.
