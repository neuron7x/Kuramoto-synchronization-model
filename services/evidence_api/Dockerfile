# Evidence protocol HTTP surface.
#
# Deliberately small: the service performs no code execution, so it needs no
# git, no compiler and no CUDA — the heavy dependency set that the repository's
# CI installs is irrelevant here. A verification service that ships a build
# toolchain is a build service wearing a different label.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EVIDENCE_API_HOST=0.0.0.0 \
    EVIDENCE_API_PORT=8080

WORKDIR /app

# Only what the endpoint actually imports. Pinned, because an unpinned
# verification service can change its verdicts between deploys.
RUN pip install --no-cache-dir \
      "fastapi==0.135.2" \
      "pydantic==2.12.5" \
      "uvicorn==0.49.0"

# The protocol modules and the service. No repository checkout is copied: the
# endpoint never resolves a falsifier or reproduces a run, and shipping the tree
# would imply it could.
COPY tools/evidence_protocol /app/tools/evidence_protocol
COPY tools/__init__.py /app/tools/__init__.py
COPY services/evidence_api /app/services/evidence_api
RUN touch /app/services/__init__.py

# Unprivileged, read-only-friendly: nothing is written at runtime. The COPYed
# tree is owned by root with the source tree's own permissions, so the runtime
# user must be granted read access explicitly — otherwise the container starts
# and dies on PermissionError at import, which is how this was found.
RUN useradd --system --uid 10001 evidence \
 && chmod -R a+rX /app
USER 10001

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health').status==200 else 1)"

CMD ["python", "-m", "services.evidence_api.app"]
