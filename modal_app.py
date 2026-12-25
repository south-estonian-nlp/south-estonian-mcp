"""Modal deployment of the MCP server. See DEPLOY.md.

Runs on the full Docker image, which has every dependency: built from this checkout, or a
published one named in `MCP_IMAGE`. The data and models live in a Modal volume, filled by `hydrate_release`.
"""

import os
from pathlib import Path

import modal

APP_NAME = os.getenv("MODAL_APP_NAME", "south-estonian-mcp")
VOLUME_NAME = os.getenv("MODAL_VOLUME_NAME", "south-estonian-mcp-data")
SECRET_NAME = os.getenv("MODAL_SECRET_NAME", "south-estonian-mcp-secret")
IMAGE = os.getenv("MCP_IMAGE")

image = (
    (modal.Image.from_registry(IMAGE) if IMAGE
     else modal.Image.from_dockerfile("Dockerfile", build_args={"EXTRAS": "local-mt,semantic"}))
    .dockerfile_commands("USER root", "ENTRYPOINT []")  # Modal starts its own process
    .env({"PYTHONPATH": "/app/src", "VRO_DATA_DIR": "/data"})
    .add_local_dir("src", "/app/src")
)

app = modal.App(APP_NAME)
data = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)


@app.function(image=image, volumes={"/data": data}, cpu=2.0, memory=8192, timeout=3600)
def hydrate_release_data(edition: str, revisions: dict[str, str], force: bool = False):
    """Run `south-estonian-mcp setup` on the volume, and again when the release changes."""
    os.environ.update(revisions)
    from vro_mcp import installer

    marker = Path("/data/.dataset-release")
    release = f"hf://datasets/{installer.DATA_REPO}@{installer.DATA_REVISION}/{edition}"
    if force or not marker.exists() or marker.read_text().strip() != release:
        installer.main(["--data", "--edition", edition, "--force"])
        marker.write_text(release + "\n")
        data.commit()
    installer.main(["--giella", "--mt", "--semantic", *(["--force"] if force else [])])
    data.commit()


@app.function(image=image, volumes={"/data": data}, cpu=2.0, memory=4096, timeout=1800)
def prepare_vectors():
    """Write the exact-search vector files next to the database so cold starts stay short."""
    from vro_mcp import exact_vectors

    data.reload()
    exact_vectors.main(["/data/south_estonian_public.db"])
    data.commit()


@app.local_entrypoint()
def hydrate_release():
    names = ("VRO_DATA_HF_REPO", "VRO_DATA_REV", "VRO_GIELLA_HF_REPO", "VRO_GIELLA_HF_REVISION")
    hydrate_release_data.remote(
        edition=os.getenv("VRO_DATA_EDITION") or "research",
        revisions={name: os.environ[name] for name in names if os.getenv(name)},
        force=os.getenv("FORCE_DATA", "0") == "1",
    )
    prepare_vectors.remote()


@app.function(
    image=image,
    volumes={"/data": data},
    # Holds MCP_PATH=/<random>/mcp -> the unguessable secret URL segment.
    secrets=[modal.Secret.from_name(SECRET_NAME)],
    # The models need memory only while they are in use.
    cpu=(0.5, 4.0),
    memory=(512, 8192),
    min_containers=0,  # scale to zero when idle
    scaledown_window=60,
    timeout=180,
)
@modal.concurrent(max_inputs=50)
@modal.asgi_app()
def serve():
    from vro_mcp.server import create_server

    return create_server().streamable_http_app()
