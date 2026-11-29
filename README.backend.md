# Backend developer notes

See backend/API.md for the frontend-facing API contract.

## Local development
1. Create a virtual environment and install: python -m pip install -e ".[dev]".
2. Copy .env.example to .env and configure ORCA_API_KEY, ORCA_BASE_URL and ORCA_MODEL.
3. Start the API: uvicorn backend.api:app --reload.
4. Run tests: pytest.

Project workspaces persist under ORCA_WORKSPACE_ROOT/projects and are isolated by project ID. Agent command execution is not exposed in V1; run tests through a trusted external runner.
