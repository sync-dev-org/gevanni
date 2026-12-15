# Changelog

## 0.49.1

### Bug fixes

- fal.ai and Topaz HTTP failures whose error body carries a non-string `code`,
  `message`, or request ID (for example an object or a list) now raise
  `APIError` with the HTTP status and the retry classification preserved.
  Values of an unexpected type are left out, so `APIError.code` is a string, an
  integer, or `None`, and `APIError.message` and `APIError.request_id` are
  strings or `None`.

## 0.49.0

### Breaking changes

- Applications that write job records can use
  `Model.parameters_for_writeback(parameters, target="record")` to obtain an
  independent JSON copy with the declared fields omitted. For image metadata,
  pass `target="image"`. Use `Model.excluded_parameter_paths` to inspect the
  locations of omitted fields in a JSON mapping.
- Remove imports of `redact`, `redact_value`, `redact_result`, `redact_reference`,
  `public_error`, and `parameter_secrets`. Use typed failures raised by
  `Session` and keep provider-returned details as supplied. Applications can
  apply their own display or retention policy to provider details.
- Remove calls to `Session.register_secrets`, reads of `Session.secrets`, overrides
  of `Provider.known_secrets` and `Provider.config_secrets`, and model methods
  named `configured_secret_values`. Provider adapters still supply authentication
  through their request headers. The model's declarations control job write-back.
- Replace adapter reads and writes of `Provider.secrets` with request headers for
  authentication and model declarations for fields omitted from records.
- Drop the `secrets=` argument to `build_result_record`, `write_result_json`, and
  `embed_result_metadata`. Call `validation_error` with the exception alone.
- When using a custom registry, pass the selected model class as `model=` to
  `build_result_record`, `write_result_json`, and `embed_result_metadata`.
  The supplied model applies even when the record lacks `app_id`. Without
  `model=`, these helpers use `app_id` and the provider name, when available,
  to look up the model in the default registry.
- Float fields of every provider's models reject infinity and NaN. Job and
  matrix values that contain them fail validation with a field location before
  the job is accepted. Replace them with finite numbers.
- Topaz records omit `presigned_url` from external inputs and destinations.
  Embedded PNG and JPEG records also omit `role_arn` and `external_id`. Supply
  the values required by the model when preparing a new job from a record.
