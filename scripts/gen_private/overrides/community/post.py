"""Overrides merged into sesamehr/private/community/post.py."""

import json

from ..._unset import UNSET
from .._base import form_field, form_file, js_get, parse


class CommunityPostModule:
    def create(self, *args, **kwargs):
        # With a `file`, the post goes out as multipart (fields in TS order, `document` last);
        # without one, as JSON.
        if file:
            parts = [form_field("channel", channel)]
            optional = [
                ("content", content),
                ("urlLink", url_link),
                ("type", type),
                ("schemaVersion", schema_version),
            ]
            parts += [form_field(name, value) for name, value in optional if value is not UNSET]
            if data is not UNSET:
                parts.append(form_field("data", json.dumps(data, separators=(",", ":"), ensure_ascii=False)))
            parts += [form_field(name, value) for name, value in [("companyId", company_id), ("createdBy", created_by)] if value is not UNSET]
            parts.append(form_file("document", file, file_name))
            return parse(CommunityIdResponse, js_get(self._upload_parts("/post", parts), "data"))
        return parse(CommunityIdResponse, self._post_data("/post", _params))
