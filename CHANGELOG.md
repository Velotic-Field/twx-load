# Changelog

## [0.16.0] - 2026-12-15

First version in this repository. It continues the `load.py` of the earlier local-dev project (0.15.0), together
with the HTTP 406 handling added to a later copy.

- `USE_KEY`: a step may name the environment variable that holds its app key; the default is `TWX_APPKEY`.
- HTTP 406 on `import_extension`: the reason is read from the ApplicationLog and printed. The plan stops, unless
  `--continue-on-406` is given; then it goes on and ends with `PLAN COMPLETE WITH n WARNING(S)`.
- Remote downloads identify themselves as `twx-load`.
- New: `how-to-use.md`, a synthetic round-trip sample in `samples/`, and offline tests in `tests/`.
