# External service integrations

Clients in this package own external service protocols: authentication, HTTP/gRPC requests, response parsing, and service errors. They must not import `backend` or read backend business configuration. Callers supply settings and decide when to invoke a service.

| Package | Responsibility | Backend adapter / policy |
| --- | --- | --- |
| `strm.client` | `run_strm_generation(base_url, api_key, directory_id)` calls the external STRM generation endpoint; preserves result excerpts and API-key redaction. | `scraping/strm.py` maps configuration; `scraping/trigger.py` owns scheduling and downstream scans. |
| `jellyfin.client` | `JellyfinClient` reads users/libraries/items and requests refreshes; item types and fields are supplied by the caller. | `jellyfin/client.py` retains root-user selection and Movie/Path query policy; sync, refresh and scheduling stay in backend. |
| `storage_providers/clouddrive2` | CloudDrive2 protocol and storage operations. | Backend storage workflows. |

The backend adapter entry points remain compatible with their existing callers. Client tests use `httpx.MockTransport` and do not require running external services:

```sh
python -m pytest shared/tests/test_media_service_clients.py backend/tests/test_scraping_strm_client.py backend/tests/test_jellyfin_client.py -q
```
