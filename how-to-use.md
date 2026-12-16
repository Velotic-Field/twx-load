# How to use load.py

`load.py` runs the steps of a YAML control file against one ThingWorx server, in order. Without `--apply` it only
prints the plan. Back to the [README](README.md).

- [1 Install uv](#1-install-uv)
- [2 Behind Zscaler (or another TLS-inspecting proxy)](#2-behind-zscaler-or-another-tls-inspecting-proxy)
- [3 Connect to the server](#3-connect-to-the-server)
- [4 Run it](#4-run-it)
- [5 The control file](#5-the-control-file)
- [6 Step types](#6-step-types)
- [7 Placeholders, remote files and app keys](#7-placeholders-remote-files-and-app-keys)
- [8 When something fails](#8-when-something-fails)

## 1 Install uv

[uv](https://docs.astral.sh/uv/) runs the script and installs its one dependency (PyYAML) and, if needed, Python 3.12 or later.

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
# Windows (PowerShell)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Check with `uv --version`. Nothing else is installed by hand.

## 2 Behind Zscaler (or another TLS-inspecting proxy)

Zscaler replaces the certificates of HTTPS sites with its own. The Zscaler root certificate is in your operating
system's certificate store (your IT installs it there), but uv does not read that store by default. The symptom:

```text
invalid peer certificate: UnknownIssuer
hint: Consider enabling use of system TLS certificates with the `--system-certs` command-line flag
```

**Tell uv to use the system certificate store**, once per command or once for good:

| Where | Once per command | For good |
| --- | --- | --- |
| any shell | `uv run --system-certs load.py …` | — |
| Git Bash, macOS, Linux | `UV_SYSTEM_CERTS=1 uv run load.py …` | add `export UV_SYSTEM_CERTS=1` to `~/.bashrc` or `~/.zshrc` |
| Windows CMD | `set UV_SYSTEM_CERTS=1 && uv run load.py …` | `setx UV_SYSTEM_CERTS 1` (new windows only) |
| PowerShell | `$env:UV_SYSTEM_CERTS=1; uv run load.py …` | `[Environment]::SetEnvironmentVariable("UV_SYSTEM_CERTS","1","User")` |

This needs uv 0.13 or later; `uv self update` brings an older uv up to date.

This covers everything uv downloads: Python itself, PyYAML, and the script when you run it from a URL (section 4).

**Downloads made by load.py itself.** Some steps download files over HTTPS (a GitHub release ZIP, for example, see
section 7). Those use Python's own certificate check:
- **Windows**: Python reads the Windows certificate store, so the Zscaler root is trusted. Nothing to do.
- **macOS and Linux**: if such a download fails with `CERTIFICATE_VERIFY_FAILED`, point Python at a PEM file that
  contains the Zscaler root certificate as well as the public roots: `export SSL_CERT_FILE=/path/to/bundle.pem`. Your
  IT can provide the Zscaler root; on macOS you can also export it from Keychain Access.

**Calls to ThingWorx do not check the server's certificate**, so a development server with a self-signed certificate
works. Use load.py with development and test servers.

## 3 Connect to the server

load.py reads two variables, from the process environment or from a `.env` file **in the folder you run it from**
(the process environment wins):

```bash
TWX_URL=http://localhost:8080/Thingworx    # with or without /Thingworx
TWX_APPKEY=<application key>
```

Never commit `.env`. `samples/.env.example` is a template.

## 4 Run it

```bash
uv run load.py -c plan.yaml                       # dry-run: print the numbered plan; no ThingWorx call
uv run load.py -c plan.yaml --apply               # run every step
uv run load.py -c plan.yaml --apply --resume 7    # after a failure: start again at step 7
uv run load.py -c plan.yaml --apply -l run.log    # also append the output to run.log
```

| Option | Meaning |
| --- | --- |
| `-c`, `--config-file FILE` | the control file (required) |
| `--apply` | run the steps; without it, only the plan is printed |
| `--resume N` | start at step N (the number shown as `[N/M]`); earlier steps are skipped |
| `-l`, `--log-file FILE` | also append the same timestamped lines to FILE (parent folders are created) |
| `--from-env FILE` | an extra env file for `{{{env:NAME}}}` placeholders (section 7); repeat it, later files win |
| `--continue-on-406` | when ThingWorx refuses an extension (HTTP 406), go on and list it at the end (section 8) |

**Without cloning.** Run the latest release straight from GitHub:

```bash
uv run https://github.com/Velotic-Field/twx-load/releases/latest/download/load.py -c plan.yaml --apply
```

Each release attaches `load.py`. A new release keeps working with the control files of the earlier ones: step
types, their keys and the command-line options are only added, never removed or changed in meaning. When a run must
be repeatable exactly, for example an acceptance run, name the release instead of `latest`:

```bash
uv run https://github.com/Velotic-Field/twx-load/releases/download/v0.16.0/load.py -c plan.yaml --apply
```

Relative paths in the control file still resolve from your current folder, and `.env` is still read from there.

## 5 The control file

```yaml
root_folder: ./workspace     # optional: the base of relative local paths

import_order:                # or export_order: the same step list, for export-only files; use one of the two
  - action: import_extension
    files: [extensions/MyExtension.zip]
  - action: import_file
    files: [entities/Things_MyThing.xml]
```

- **`root_folder`**: relative local paths in the steps resolve from it; a relative `root_folder` resolves from the
  current folder. It is a convenience base, not a boundary (`..` may leave it). It never changes server paths.
- **`import_order`** / **`export_order`**: the list of steps, run from top to bottom. Each step has an `action`.
- **Entity names** in `get` and the export steps are `Collection:Name`, for example `Things:MyThing`,
  `DataShapes:MyShape`, `Users:Administrator`. A bare `MyThing` means `Things:MyThing`.

## 6 Step types

Every step may also set `USE_KEY` (section 7).

### import_extension: install extension ZIPs

```yaml
- action: import_extension
  files:
    - extensions/MyExtension.zip
    - https://github.com/<owner>/<repo>/releases/download/v1.2.0/my-extension-*.zip
```

`files`: local ZIPs or URLs (section 7). An HTTP 406 stops the plan unless `--continue-on-406` is given (section 8).

### import_file: import entity XML

```yaml
- action: import_file
  files:
    - entities/Things_MyThing.xml
    - bundles/more-entities.tar.gz        # every .xml member is imported, in path order
  folders:
    - name: entities/generated
      recursively: true                   # default false: only the folder's own .xml files
  pause: 2                                # optional: seconds between imports
```

`files` and `folders` may be used alone or together. A `.zip` in `files` is posted as one file. `{{{env:NAME}}}`
placeholders in the XML are filled at import time (section 7). For each XML file whose root is `Entities`, the
number of entities per collection is printed.

### import_data: import data (.twx)

```yaml
- action: import_data
  files: [data/my_data.twx]
  files_zipped: data/export.zip           # optional: one .zip or .tar.gz of .twx files (local or URL)
  timeout: 900                            # seconds, optional
```

Members of `files_zipped` are imported first, in path order. `.twx.chk` members are ignored; other members are
skipped with a warning.

### upload_file: upload files into a FileRepository

```yaml
- action: upload_file
  file_repository: SystemRepository
  path: /documents                        # default /
  files: [files/manual.pdf]
```

### upload_file_tree: upload a folder

```yaml
- action: upload_file_tree
  source: ./widgets                       # a folder, a local .zip, or a .zip URL
  target: SystemRepository/widgets        # Repository/path
  cleanup: true                           # optional: empty the remote folder first
```

The folder structure is kept. A zip is extracted locally and each member is uploaded at its path in the archive.

### download_file_tree: download a folder

```yaml
- action: download_file_tree
  source: SystemRepository/widgets        # Repository/path
  target: ./downloads/widgets
  cleanup: true                           # optional: empty the local folder first (hidden files stay)
  use_zip: false                          # optional: true downloads one zip (faster for large trees)
```

### get: save an entity as JSON

```yaml
- action: get
  entity: Things:MyThing                  # or entities: [...]
  output: ./backup/MyThing.json           # or outputs: [...], same length; default <Collection>_<Name>.json
```

Fields that change on every read (`lastModifiedDate`, `owner`, the `effective…` bindings) are removed.

### export_entity: export an entity as XML

```yaml
- action: export_entity
  entities: [Things:Thing1, Things:Thing2]
  outputs: [./exports/Thing1.xml, ./exports/Thing2.xml]   # default <Collection>_<Name>.xml
```

### export_project: export a project as XML

```yaml
- action: export_project
  project: MyProject                      # or projects: [...]
  output: ./exports/MyProject.xml         # or outputs: [...]; default <Project>.xml
```

### rest_call: call a REST service

```yaml
- action: rest_call
  service: /Thingworx/Things/MyThing/Services/MyService
  method: POST                            # default POST
  payload: {param1: value1}               # or payload_file: payloads/body.json
  timeout: 120                            # seconds, optional
```

`service` is a path from the server root, including `/Thingworx`. `{{{env:NAME}}}` placeholders in `payload_file`
are filled (section 7). A failing call stops the plan.

### shell: run a local command

```yaml
- action: shell
  command: docker compose up -d
  timeout: 600                            # optional: kill the command and fail the step after this many seconds
- action: shell
  command: python seed.py
  async: true                             # start it and go on (no timeout then)
```

### wait_http: wait until a URL answers

```yaml
- action: wait_http
  url: /Thingworx/health                  # a path is joined to the ThingWorx server root; a full URL also works
  expect: 200                             # default 200
  timeout: 300                            # total seconds, default 300
  interval: 5                             # seconds between attempts, default 5
```

The request carries no app key. Connection failures are retried until the timeout.

## 7 Placeholders, remote files and app keys

**Placeholders.** `{{{env:NAME}}}` (three braces, an uppercase name) in a `rest_call` `payload_file` or in an
`import_file` XML is replaced at `--apply` time. Values come from the `--from-env` files (later files win), then
`.env`, then the process environment. Other `{{...}}` text is left as it is. `TWX_URL` and `TWX_APPKEY` are not
changed by `--from-env`.

**Remote files.** `files`, `payload_file`, `files_zipped` and the `upload_file_tree` `source` accept an
`http(s)` URL; the file is downloaded first. A GitHub release URL may use `*` in the file name only, for example
`.../releases/download/v1.2.0/my-extension-*.zip` or `.../releases/latest/download/my-extension-*.zip`; it must
match exactly one asset of the release. Dry-run checks these URLs without downloading.

**App keys per step.** A step uses `TWX_APPKEY` unless it sets `USE_KEY` to the name of another variable:

```yaml
- action: import_extension
  USE_KEY: INSTALLER_KEY                  # read INSTALLER_KEY from the environment or .env
  files: [extensions/MyExtension.zip]
- action: rest_call                       # back to TWX_APPKEY
  service: /Thingworx/Things/MyThing/Services/Check
```

**Cookies.** All ThingWorx calls of one run share their cookies (for example a load balancer's), downloads from
GitHub and elsewhere do not.

## 8 When something fails

- A failing step stops the plan and prints the step number. Fix the cause, then `--apply --resume <N>`.
- **HTTP 406 on `import_extension`**: ThingWorx refused the extension (for example, a newer version is installed).
  load.py reads the server's ApplicationLog and prints the reason. Without `--continue-on-406` the plan stops; with
  it, the plan goes on and ends with `PLAN COMPLETE WITH n WARNING(S)`, listing each refused file.
- **`invalid peer certificate: UnknownIssuer`** from uv: section 2.
- **`CERTIFICATE_VERIFY_FAILED`** from a load.py download on macOS or Linux: section 2, `SSL_CERT_FILE`.

## Try it: the round-trip sample

`samples/round-trip.yaml` waits for the server, imports a Thing, reads it back as JSON and XML, uploads and downloads
a folder, then deletes the folder and the Thing again. Use a development server.

```bash
cd samples
cp .env.example .env        # fill in TWX_URL and TWX_APPKEY
uv run ../load.py -c round-trip.yaml            # the plan
uv run ../load.py -c round-trip.yaml --apply    # the round trip; results in samples/out/
```
