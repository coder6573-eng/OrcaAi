# Backend developer notes

See backend/API.md for the frontend-facing API contract.

## Local development
1. Create a virtual environment and install: python -m pip install -e ".[dev]".
2. Copy .env.example to .env and configure ORCA_API_KEY, ORCA_BASE_URL and ORCA_MODEL.
3. Start the API: uvicorn backend.api:app --reload.
4. Run tests: pytest.

The workspace is isolated under ORCA_WORKSPACE_ROOT. Command execution is disabled by default;
enable it only for a trusted local workspace by setting ORCA_ENABLE_COMMANDS=true.
