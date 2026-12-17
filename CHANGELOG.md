# Changelog

## [0.19.0] - 2026-12-17

- New `encrypt: [NAME, ...]` on `rest_call` (with `payload_file`) and `import_file`: at `--apply` time each listed
  placeholder value is encrypted with the target server's key (`EncryptPropertyValue`) and the encrypted text
  replaces `{{{env:NAME}}}` in that step. ThingWorx keeps PASSWORD fields only in that form, so a Persistence
  Provider's password can now be set by one plan. A listed name that the step does not use, an inline `payload`,
  an empty or missing `encrypt` list, an empty value, or a failed encryption stops the plan. For `import_file`, every
  .xml of the step is read with an XML parser before any request; a file that uses an `encrypt` name must carry the
  exporting platform version (`majorVersion`, `minorVersion`, `revision`, 8.2.0 or later) on its `<Entities>` root
  and no `universal="password"` (which already takes plain text) or source-control flag. Values are never printed, and an `encrypt` step
  prints only the status of its requests, never a response body. Without `encrypt` nothing changes.
- `import_file` now gathers all inputs of a step (downloads, unpacked archives, folder listings) before its first
  import, with or without `encrypt`: a later file that cannot be fetched stops the step before any import, and the
  step's temporary files exist together. Import order and `pause` are unchanged; nothing is rolled back.
- The dry run (and `--apply`, before the first step) checks that local inputs exist: `files`, `payload_file`,
  `files_zipped` and the `import_data` `files` next to it, `import_file` folders and the `upload_file_tree` `source`,
  resolved as the steps resolve them;
  remote references are skipped. After a `shell`, `get`, `export_*` or `download_file_tree` step a missing input is
  only noted, because that step may create it.

## [0.18.0] - 2026-12-16

- New `--env-file FILE`: read FILE instead of `.env`, for `TWX_URL`, `TWX_APPKEY`, `USE_KEY` app keys and placeholder
  values, so one file (for example a Docker Compose `compose.env.local`) can serve both. The file must exist. Without
  the option nothing changes.

## [0.17.0] - 2026-12-15

- **Breaking**: ThingWorx calls check the server certificate. For a self-signed development server, trust its CA
  (preferred) or add the new `--insecure` option, which turns the check off and prints a warning. Plain `http://`
  servers are not affected.
- ThingWorx calls follow a redirect only to the same scheme, host and port; any other redirect, an HTTPS to HTTP
  downgrade included, fails the step, so the app key and session cookies are not sent elsewhere.
- Docs: the quick start runs the sample from `samples/`; the sample's fixed names and what it deletes; URL runs need
  the network, and how to run offline; comments in `.env` go on their own line.

## [0.16.0] - 2026-12-15

First version in this repository. Version numbers continue from 0.15.0, the last version before it moved here.

- `USE_KEY`: a step may name the environment variable that holds its app key; the default is `TWX_APPKEY`.
- HTTP 406 on `import_extension`: the reason is read from the ApplicationLog and printed. The plan stops, unless
  `--continue-on-406` is given; then it goes on and ends with `PLAN COMPLETE WITH n WARNING(S)`.
- Remote downloads identify themselves as `twx-load`.
- New: `how-to-use.md`, a synthetic round-trip sample in `samples/`, and offline tests in `tests/`.
