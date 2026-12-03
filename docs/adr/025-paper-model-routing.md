# ADR 025 — Match OpenAI model assignments to the MobiClues paper

Accepted 3 December 2026.

The paper describes creation and scoring separately in the Discovery Engine, assigns a shared model to the tutoring agents, and reports better tier stability for Terra in its preliminary scorer comparison. The previous shared text default sent every OpenAI role to GPT-4.1.

| Work | Server role | OpenAI model |
| --- | --- | --- |
| Describe a photograph and its visible features | `curator` | `gpt-5.6-luna` |
| Combine two descriptions | `alchemist` | `gpt-5.6-luna` |
| Render the fusion | `image` | `gpt-image-2` |
| Score either kind of item against the private reference | `assessor` | `gpt-5.6-terra` |
| Diagnose, scaffold, gate, refine queries, answer, simulate peers and guide reflection | `tutor` | `gpt-5.6-luna` |

The app's private disclosure review shares the tutor model. Vector retrieval still uses the configured embeddings and Qdrant. Auxiliary roles outside this paper workflow, including teacher authoring, retain the existing text fallback. Mock and Gemini selection stay available. The score cache already includes the model ID, so changing the scorer separates new results from old entries.

[Configuration](../../server/config/default.toml) declares role overrides and model-specific request settings. Luna and Terra use provider defaults for sampling. The server omits temperature and seed on those requests. Historical and new audit rows retain the configured role temperature, which is only a requested setting. The provider estimates successful text call costs using reported input and output tokens at standard uncached rates. Cached reads, cache writes, long contexts and provider billing adjustments can change the invoice. Review [Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna), [Terra](https://developers.openai.com/api/docs/models/gpt-5.6-terra) and [GPT-4.1](https://developers.openai.com/api/docs/models/gpt-4.1) rates when updating models.

[Deployment verification](../DEPLOYMENT.md) covers the hosted service. [Knowledge Checker transcripts](../knowledge-checker-live-test.md) compare the opening dialogue before and after the change. The live evaluation covers tutoring. The [provider tests](../../server/tests/test_openai.py) verify routing and cost calculations offline.
