"""Thin sync client for the Mistral Libraries API.

Endpoint shapes verified against the deployment in November 2026:

- POST /v1/libraries                                        create (body: name, description)
- GET  /v1/libraries                                        list
- GET  /v1/libraries/{library_id}                           fetch one
- GET  /v1/libraries/{library_id}/documents                 list documents (paginated)
- POST /v1/libraries/{library_id}/documents                 upload (multipart field "file")
- GET  /v1/libraries/{library_id}/documents/{doc}/status    processing status
- GET  /v1/libraries/{library_id}/documents/{doc}/text_content   extracted text
- GET  /v1/skills                                           list skills (cloudera-presentation lives here)

Configuration comes from the environment (load the repo .env before running):
- MISTRAL_API_KEY   app key with Editor permission on the target libraries
- MISTRAL_BASE_URL  e.g. https://api.mistral.cloudera-applied-ai.com
"""

from __future__ import annotations

import os

import httpx


class LibraryApiError(RuntimeError):
    """A Libraries API call failed, carrying the HTTP status and response body."""


def base_url() -> str:
    url = os.environ["MISTRAL_BASE_URL"].strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        # AMP install often drops the scheme; default to HTTPS.
        url = f"https://{url}"
    return url


def headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {os.environ['MISTRAL_API_KEY']}",
        "accept": "application/json",
    }


def _raise(response: httpx.Response, action: str) -> None:
    if response.status_code >= 400:
        raise LibraryApiError(f"{action} failed: HTTP {response.status_code}: {response.text[:500]}")


def _client() -> httpx.Client:
    # Generous: document uploads can be multi-MB PDFs on slow links, and
    # server-side processing handshakes add latency. 300s per request.
    return httpx.Client(timeout=300, follow_redirects=True)


def create_library(name: str, description: str = "") -> dict:
    with _client() as client:
        response = client.post(
            f"{base_url()}/v1/libraries",
            headers={**headers(), "content-type": "application/json"},
            json={"name": name, "description": description},
        )
        _raise(response, f"create library {name!r}")
        return response.json()


def list_libraries() -> list[dict]:
    with _client() as client:
        response = client.get(f"{base_url()}/v1/libraries", headers=headers())
        _raise(response, "list libraries")
        return response.json().get("data", [])


def get_library(library_id: str) -> dict:
    with _client() as client:
        response = client.get(f"{base_url()}/v1/libraries/{library_id}", headers=headers())
        _raise(response, f"get library {library_id}")
        return response.json()


def find_library_by_name(name: str) -> dict | None:
    for library in list_libraries():
        if library.get("name") == name:
            return library
    return None


def list_documents(library_id: str) -> list[dict]:
    documents: list[dict] = []
    cursor: str | None = None
    with _client() as client:
        while True:
            url = f"{base_url()}/v1/libraries/{library_id}/documents?limit=100"
            if cursor:
                url += f"&page_cursor={cursor}"
            response = client.get(url, headers=headers())
            _raise(response, f"list documents of library {library_id}")
            body = response.json()
            documents.extend(body.get("data", []))
            pagination = body.get("pagination") or {}
            cursor = body.get("next_page_cursor") or pagination.get("next_page_cursor")
            if not cursor:
                return documents


def upload_document(library_id: str, file_name: str, content: bytes, content_type: str = "application/pdf") -> dict:
    with _client() as client:
        response = client.post(
            f"{base_url()}/v1/libraries/{library_id}/documents",
            headers=headers(),
            files={"file": (file_name, content, content_type)},
        )
        _raise(response, f"upload {file_name!r} to library {library_id}")
        return response.json()


def document_status(library_id: str, document_id: str) -> dict:
    with _client() as client:
        response = client.get(
            f"{base_url()}/v1/libraries/{library_id}/documents/{document_id}/status",
            headers=headers(),
        )
        _raise(response, f"get status of document {document_id}")
        return response.json()


def document_text(library_id: str, document_id: str) -> str:
    with _client() as client:
        response = client.get(
            f"{base_url()}/v1/libraries/{library_id}/documents/{document_id}/text_content",
            headers=headers(),
        )
        _raise(response, f"get text content of document {document_id}")
        return str(response.json().get("text") or "")


def wait_for_document(library_id: str, document_id: str, label: str = "", poll_seconds: int = 5, max_polls: int = 40) -> str:
    """Poll until processing leaves Running/Pending; returns the final status string."""
    import time

    for _ in range(max_polls):
        time.sleep(poll_seconds)
        status = document_status(library_id, document_id).get("processing_status")
        if status not in (None, "Running", "Pending"):
            print(f"  {label or document_id}: {status}")
            return str(status)
    print(f"  {label or document_id}: still processing after {max_polls} polls")
    return "Running"


def list_skills() -> list[dict]:
    with _client() as client:
        response = client.get(f"{base_url()}/v1/skills", headers=headers())
        _raise(response, "list skills")
        return response.json().get("data", [])


MIME_BY_SUFFIX = {
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".pdf": "application/pdf",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def mime_for(path) -> str:
    return MIME_BY_SUFFIX.get(path.suffix.lower(), "application/octet-stream")
