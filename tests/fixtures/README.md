These synthetic fixtures follow the raw REST JSON documented by Google, read on
2026-11-27. They are not responses captured from a live generation. The media bytes
are short sentinels so tests distinguish model output from echoed user input.

- https://aistudio.google.com/api-reference/interactions-api
- https://aistudio.google.com/docs/omni#rest-response-schema

The REST API returns `steps[].content`; SDK convenience properties such as
`output_video` are not part of these fixtures.
