from __future__ import annotations

import os


def read_env_or_secret(
    env_name: str,
    *,
    project_id: str = "",
    secret_id: str | None = None,
    use_secret_manager: bool = False,
) -> str | None:
    """Read a config value from the environment, then optionally Secret Manager.

    Local runs never call Secret Manager. Production sets USE_SECRET_MANAGER=true
    and grants the runtime service account roles/secretmanager.secretAccessor.
    """
    value = os.getenv(env_name)
    if value:
        return value
    if not use_secret_manager:
        return None
    if not project_id or not secret_id:
        raise RuntimeError("Secret Manager lookup requires a project id and secret id")
    try:
        from google.cloud import secretmanager
    except ImportError as exc:  # pragma: no cover - optional production dependency
        raise RuntimeError(
            "google-cloud-secret-manager is required when USE_SECRET_MANAGER=true"
        ) from exc
    client = secretmanager.SecretManagerServiceClient()
    name = f"projects/{project_id}/secrets/{secret_id}/versions/latest"
    response = client.access_secret_version(request={"name": name})
    return response.payload.data.decode("utf-8")
