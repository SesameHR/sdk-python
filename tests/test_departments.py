from conftest import Recorder, make_sdk


def test_list_calls_the_public_core_rest_endpoint():
    recorder = Recorder({"data": [{"id": "dep-1", "name": "Sales", "numberEmployees": 3}]})
    sdk = make_sdk(recorder)

    departments = sdk.departments.list()

    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/public/core/v3/departments"
    assert recorder.last.url.query == b""
    assert departments[0].name == "Sales"
    assert departments[0].model_extra == {"numberEmployees": 3}


def test_list_forwards_query_params():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.departments.list(params={"search": "sales"})

    assert recorder.last.url.params.multi_items() == [("search", "sales")]
