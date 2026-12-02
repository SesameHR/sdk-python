import pytest
from conftest import Recorder, make_sdk

import sesamehr


def test_directories_lists_company_directories_from_the_public_api():
    recorder = Recorder({"data": [{"id": "dir-1", "name": "Contracts"}]})
    sdk = make_sdk(recorder)

    directories = sdk.documents.directories()

    assert recorder.last.url.path == "/public/document/v1/directories"
    assert recorder.last.url.query == b""
    assert directories[0].name == "Contracts"


def test_directories_forwards_query_params():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.documents.directories(search="contracts", include_shared_folders=True, params={"page": 2})

    assert sorted(recorder.last.url.params.multi_items()) == [
        ("includeSharedFolders", "true"),
        ("page", "2"),
        ("search", "contracts"),
    ]


def test_directory_fetches_by_id():
    recorder = Recorder({"data": {"id": "dir-1", "name": "Root"}})
    sdk = make_sdk(recorder)

    directory = sdk.documents.directory("dir-1")

    assert recorder.last.url.path == "/api/v3/directories/dir-1"
    assert directory.name == "Root"


def test_list_calls_documents_endpoint_with_pagination():
    recorder = Recorder(
        {
            "data": [{"id": "doc-1", "name": "payroll.pdf"}],
            "meta": {"total": 1, "page": 2, "lastPage": 2, "perPage": 10},
        }
    )
    sdk = make_sdk(recorder)

    page = sdk.documents.list(limit=10, page=2)

    assert recorder.last.url.path == "/api/v3/documents"
    assert sorted(recorder.last.url.params.multi_items()) == [
        ("limit", "10"),
        ("page", "2"),
        ("viewerReferenceId", "employee-1"),
        ("viewerReferenceType", "employee"),
    ]
    assert page.data[0].name == "payroll.pdf"
    assert page.meta.last_page == 2


def test_upload_sends_multipart():
    recorder = Recorder({"id": "doc-2"})
    sdk = make_sdk(recorder)

    result = sdk.documents.upload(
        directory_id="dir-1",
        file=b"pdf-bytes",
        file_name="contract.pdf",
        name="Contract",
        notify_employee=True,
    )

    request = recorder.last
    assert request.url.path == "/api/v3/directories/dir-1/documents"
    assert request.headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="document"; filename="contract.pdf"' in request.content
    assert b'name="notifyEmployee"' in request.content
    assert b'name="originalDate"' not in request.content
    assert result == {"id": "doc-2"}


def test_download_url_extracts_url_from_response():
    recorder = Recorder({"data": {"url": "https://cdn.example.com/file.pdf"}})
    sdk = make_sdk(recorder)

    assert sdk.documents.download_url("doc-1") == "https://cdn.example.com/file.pdf"
    assert recorder.last.url.path == "/api/v3/documents/doc-1/url"


def test_download_url_falls_back_to_top_level_url():
    sdk = make_sdk(Recorder({"url": "https://cdn.example.com/top.pdf"}))

    assert sdk.documents.download_url("doc-1") == "https://cdn.example.com/top.pdf"


def test_download_url_raises_on_missing_url():
    sdk = make_sdk(Recorder({"data": {}}))

    with pytest.raises(sesamehr.SesameError, match="Invalid download URL response"):
        sdk.documents.download_url("doc-1")
