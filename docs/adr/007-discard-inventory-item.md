# ADR-007: Discard an inventory item

A player can throw an item away for good. The phone calls `DELETE /v1/items/{id}`. The server marks `discarded_at` and keeps the row, so fusion parents, scores, chat attachments, and past trades still resolve. The inventory list, item detail, image, fuse, evaluate, trade offer, and chat attach paths only accept items that are still active. Open trades that mention the discarded item are cancelled in the same short transaction. A second delete by the same owner is a no-op `204`. The contract change is additive.
