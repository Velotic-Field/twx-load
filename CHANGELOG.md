# Changelog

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
