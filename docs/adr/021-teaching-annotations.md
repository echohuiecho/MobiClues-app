# ADR 021 — Inline teaching annotations

An educator can enable **Show teaching annotations** in Settings → Educator tools. The preference is stored on the device for the signed-in educator and server. In Chat, short, read-only tags appear beneath their originating messages. Each tag wraps and the row grows vertically to fit translated labels and larger text sizes.

FastAPI verifies the educator role and the same session ownership and visibility boundaries used by the learning sessions library. It projects saved probes, assessments, effective retrieval routes, passage counts, scores and optional agents onto message IDs. Labels use a fixed vocabulary. The endpoint omits private prompts, evidence text, target identity and model rationales. Empty or missing traces produce no corresponding tag. The display reads revision 013 data and makes no model calls.
