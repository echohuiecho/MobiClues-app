# ADR-001: Python over a second backend language

The course allows a Node or Python backend. MobiClues uses one language, Python, on the Mac.

FastAPI writes the OpenAPI file the iPhone already decodes. Pydantic checks every model reply before it is stored. The face detector, the image tools, and the local MLX fallback are Python libraries. A second Node process would not change the contract and would add a service to keep alive during the demo.

The public API stays the HTTP contract in `server/contracts/openapi.yaml`.
