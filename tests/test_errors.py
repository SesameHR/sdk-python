from sesamehr import SesameApiError, SesameConnectionError, SesameError


def test_nested_error_message():
    error = SesameApiError(422, {"error": {"message": "Validation failed"}})
    assert error.message == "Validation failed"
    assert error.status == 422


def test_flat_message_priority():
    assert SesameApiError(400, {"message": "flat"}).message == "flat"
    assert SesameApiError(400, {"error": "broken"}).message == "broken"
    assert SesameApiError(400, {"error_description": "oauth-ish"}).message == "oauth-ish"


def test_message_priority_order():
    error = SesameApiError(400, {"message": "first", "error": "second"})
    assert error.message == "first"


def test_fallback_message_on_non_object_body():
    assert SesameApiError(500, None).message == "Sesame API error: HTTP 500"
    assert SesameApiError(502, "plain text").message == "Sesame API error: HTTP 502"


def test_array_messages_flattened():
    error = SesameApiError(422, {"message": ["one", ["two", "three"], None]})
    assert error.message == "one, two, three"


def test_errors_list_extracted():
    error = SesameApiError(422, {"error": {"message": "bad", "errors": ["a", "b"]}})
    assert error.errors == ["a", "b"]

    flat = SesameApiError(422, {"message": "bad", "errors": [{"field": "x"}]})
    assert flat.errors == [{"field": "x"}]

    none = SesameApiError(422, {"message": "bad"})
    assert none.errors == []


def test_connection_error_is_sesame_error():
    error = SesameConnectionError("boom")
    assert isinstance(error, SesameError)
    assert str(error) == "Connection failed: boom"


# --- 422 validation payloads (mirrors src/errors.test.ts at beta.10) ---------
# Wire shape from HttpJsonResponseFactory::errorJson() + ValidationException::errors():
# errors is an object map keyed by Symfony property path, never a JSON array.


def body422(errors):
    return {"error": {"status": 422, "message": "Unprocessable entity", "errors": errors}}


def test_422_object_map_normalized_to_field_entries():
    error = SesameApiError(422, body422({"companyId": ["This value should not be null."]}))
    assert error.errors == [{"field": "companyId", "message": "This value should not be null."}]
    assert error.message == "Unprocessable entity: companyId: This value should not be null."
    assert str(error) == error.message


def test_422_several_messages_for_one_field():
    error = SesameApiError(422, body422({"email": ["Not blank.", "Not valid."]}))
    assert error.errors == [
        {"field": "email", "message": "Not blank."},
        {"field": "email", "message": "Not valid."},
    ]
    assert error.message == "Unprocessable entity: email: Not blank., email: Not valid."


def test_422_nested_list_paths_flattened():
    error = SesameApiError(422, body422({"items": [{"name": ["Required."]}]}))
    assert error.errors == [{"field": "items.0.name", "message": "Required."}]


def test_422_object_keyed_nested_form():
    error = SesameApiError(422, body422({"items": {"3": {"name": ["Required."]}}}))
    assert error.errors == [{"field": "items.3.name", "message": "Required."}]


def test_422_top_level_errors_placement():
    error = SesameApiError(422, {"errors": {"companyId": ["Not null."]}})
    assert error.errors == [{"field": "companyId", "message": "Not null."}]


def test_422_nested_errors_win_over_top_level():
    error = SesameApiError(
        422,
        {"errors": {"top": ["ignored"]}, "error": {"message": "Unprocessable entity", "errors": {"nested": ["kept"]}}},
    )
    assert error.errors == [{"field": "nested", "message": "kept"}]


def test_422_genuine_array_passes_through_and_message_untouched():
    error = SesameApiError(422, body422([{"field": "email"}]))
    assert error.errors == [{"field": "email"}]
    assert error.message == "Unprocessable entity"


def test_422_genuine_array_with_field_and_message_is_appended_like_ts():
    # The TS doc says only object-map entries are appended, but the code filters
    # every entry by shape; Python mirrors the code.
    error = SesameApiError(422, body422([{"field": "email", "message": "Bad."}]))
    assert error.message == "Unprocessable entity: email: Bad."


def test_422_empty_forms():
    assert SesameApiError(422, body422([])).errors == []
    assert SesameApiError(422, body422({})).errors == []
    assert SesameApiError(422, body422({})).message == "Unprocessable entity"


def test_non_object_errors_value_ignored():
    error = SesameApiError(500, {"error": {"status": 500, "message": "Unknown error", "errors": "unknown_error"}})
    assert error.errors == []
    assert error.message == "Unknown error"


def test_null_nested_errors_do_not_fall_back_to_top_level():
    error = SesameApiError(422, {"errors": {"top": ["x"]}, "error": {"message": "m", "errors": None}})
    assert error.errors == []


def test_message_caps_field_errors_but_keeps_every_entry():
    errors = {f"field{i}": ["Required."] for i in range(12)}
    error = SesameApiError(422, body422(errors))
    assert len(error.errors) == 12
    assert error.message.endswith(", (+2 more)")
    assert "field0: Required." in error.message
    assert "field10" not in error.message


def test_field_error_leaves_stringified_like_js():
    error = SesameApiError(422, body422({"a": [1, True, None, 1.0, 2.5], "b": False}))
    assert error.errors == [
        {"field": "a.0", "message": "1"},
        {"field": "a.1", "message": "true"},
        {"field": "a.3", "message": "1"},
        {"field": "a.4", "message": "2.5"},
        {"field": "b", "message": "false"},
    ]


def test_field_errors_follow_js_object_key_order():
    # Object.entries lists integer-like keys first (ascending), then the rest.
    error = SesameApiError(422, body422({"b": ["B"], "10": ["ten"], "a": ["A"], "2": ["two"], "01": ["zero-one"]}))
    assert [entry["field"] for entry in error.errors] == ["2", "10", "b", "a", "01"]


def test_messages_stringified_like_js():
    assert SesameApiError(400, {"error": {"message": None}}).message == "null"
    assert SesameApiError(400, {"message": True}).message == "true"
    assert SesameApiError(400, {"message": 1.0}).message == "1"
    assert SesameApiError(400, {"message": {"nested": 1}}).message == "[object Object]"
    assert SesameApiError(400, {"message": [{"a": 1}, 2, False, ""]}).message == "[object Object], 2, false"
    # body.error is an object without `message`: it becomes the flat message.
    assert SesameApiError(400, {"error": {"code": 1}}).message == "[object Object]"


def test_validation_error_type_is_exported():
    from sesamehr import SesameValidationError

    entry: SesameValidationError = {"field": "x", "message": "y"}
    assert SesameApiError(422, {"errors": {"x": ["y"]}}).errors == [entry]
