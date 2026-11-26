# document-intake-service

Receives a supplier invoice as text, extracts its fields with an LLM, validates them in code, and stores the result (accepted or rejected, with reasons) in PostgreSQL.

## Run

```bash
cp .env.example .env    # fill in the values
make up                 # api + db in Docker; http://localhost:8090
make check              # lint, types, unit tests (local, via uv)
make test               # full test suite in the container
```
