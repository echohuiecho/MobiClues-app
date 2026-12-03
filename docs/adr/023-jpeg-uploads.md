# ADR 023 — JPEG uploads through Expo fetch

Camera captures, library imports, and teacher artifact images use `preparePhoto` once before upload. It decodes formats supported by the device, encodes JPEG, strips metadata, and checks the result. A failed conversion stops the upload. The learner outbox stores the reviewed JPEG so retries send the same bytes with the same idempotency key.

On Android and iOS, append the sanitized Expo File to FormData. Expo fetch reads its bytes, filename, and MIME type and supplies the multipart boundary. A plain object containing a URI, name, and type triggered `Unsupported FormDataPart implementation` before the request reached the server. Web uploads use a browser Blob.
