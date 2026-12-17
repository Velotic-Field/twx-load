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

**Calls to ThingWorx check the server's certificate**, like the downloads above. For a server with a self-signed
certificate, the better way is to trust its CA: add it to the system store on Windows, or to the `SSL_CERT_FILE`
bundle. Only if that is not possible, add `--insecure`: the certificate is then not checked, and load.py prints a
warning. Plain `http://` servers, such as a local `http://localhost:8080`, need neither.

A ThingWorx call follows a redirect only to the same scheme, host and port. A redirect anywhere else, including from
`https://` to `http://`, fails the step, so the app key and session cookies never leave the server you named.

## 3 Connect to the server

load.py reads two variables, from the process environment or from a `.env` file **in the folder you run it from**
(the process environment wins):

```bash
# TWX_URL works with or without /Thingworx
TWX_URL=http://localhost:8080/Thingworx
TWX_APPKEY=<application key>
```

Put a comment on its own line: text after a value, `# …` included, becomes part of the value.

Never commit `.env`. `samples/.env.example` is a template.

**Another file instead of `.env`.** `--env-file FILE` reads FILE in place of `.env`, for everything `.env` supplies:
`TWX_URL`, `TWX_APPKEY`, the app keys named by `USE_KEY` and the placeholder values (section 7). A path is relative to
the current folder, and the file must exist. Use it when one file serves several tools, for example a Docker Compose
env file:

```bash
uv run load.py -c plan.yaml --env-file compose.env.local --apply
```

`.env` is then not read at all. The process environment still wins over the file, as it does over `.env`.

## 4 Run it

```bash
uv run load.py -c plan.yaml                       # dry-run: print the numbered plan, check local inputs; no ThingWorx call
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
| `--env-file FILE` | read FILE instead of `.env` (section 3); it must exist |
| `--from-env FILE` | an extra env file for `{{{env:NAME}}}` placeholders (section 7); repeat it, later files win |
| `--continue-on-406` | when ThingWorx refuses an extension (HTTP 406), go on and list it at the end (section 8) |
| `--insecure` | do not check the ThingWorx server certificate (section 2); self-signed development servers only |

**Without cloning.** Run the latest release straight from GitHub:

```bash
uv run https://github.com/Velotic-Field/twx-load/releases/latest/download/load.py -c plan.yaml --apply
```

Each release attaches `load.py`. A new release keeps working with the control files of the earlier ones: step
types, their keys and the command-line options are only added, never removed or changed in meaning. A change that
breaks this is marked **Breaking** in the [CHANGELOG](CHANGELOG.md) and raises the minor version while the version is
below 1.0, the major version after. When a run must be repeatable, for example an acceptance run, name the release
instead of `latest`:

```bash
uv run https://github.com/Velotic-Field/twx-load/releases/download/v0.19.0/load.py -c plan.yaml --apply
```

Relative paths in the control file still resolve from your current folder, and `.env` (or `--env-file`) is still read from there.

**A URL run needs the network every time**: uv downloads the script again on each run. To work offline, download a
release's `load.py` once, check it against the SHA-256 shown on the release page, run it once while online so uv
caches Python and PyYAML, then use `uv run --offline load.py …`. Files the control file itself downloads (section 7)
still need the network.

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
placeholders in the XML are filled at import time (section 7); `encrypt` (section 7) puts server-encrypted values
into PASSWORD fields. For each XML file whose root is `Entities`, the number of entities per collection is printed.

The step first gathers all its inputs (downloads, unpacked `.tar.gz` files, folder listings) and then imports them
in order. So a later file that cannot be fetched stops the step before its first import, all temporary files of the
step exist at the same time, and nothing is rolled back if an import fails part way.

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
are filled (section 7); `encrypt` (section 7) needs `payload_file`, because an inline `payload` is not filled. A
failing call stops the plan.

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
`.env` (or the `--env-file` file), then the process environment. Other `{{...}}` text is left as it is. `TWX_URL` and `TWX_APPKEY` are not
changed by `--from-env`.

**Encrypted values.** ThingWorx stores a PASSWORD field (for example a Persistence Provider's database password) only
as text encrypted with the server's own key; plain text sent through REST or an entity XML is not stored. List such
placeholders under `encrypt` on a `rest_call` or an `import_file` step:

```yaml
- action: rest_call
  service: /Thingworx/PersistenceProviders/MyProvider/Services/SetConfigurationTable
  payload_file: provider-connection.json  # "password": "{{{env:DB_PASSWORD}}}"
  encrypt: [DB_PASSWORD]
- action: rest_call                       # enables the provider if it can connect
  service: /Thingworx/PersistenceProviders/MyProvider/Services/ActivatePersistenceProvider
- action: rest_call                       # opens the connection pool (activation does not)
  service: /Thingworx/PersistenceProviders/MyProvider/Services/ConnectDataSource
```

Both services answer HTTP 200 with a `result` that may be `false`; check the provider (`IsConnected`) afterwards.

At `--apply` time each listed value is read as usual, sent to the server's
`Resources/EncryptionServices/Services/EncryptPropertyValue` with the step's app key, and the returned text
replaces the placeholder in that step only; other placeholders are filled as usual. Each step encrypts again,
because the key belongs to the server. Neither the value nor the encrypted text is printed, and an `encrypt` step
prints only the status of its requests, never a response body (a service may echo what it received); dry-run only
lists the names. `encrypt` must list at least one name (`encrypt:` with nothing after it is an error, not "none").
An empty value stops the plan; spaces inside a value are kept. A listed name that no placeholder of the step uses
stops the plan before any request. The encrypted text is plain characters, so a value with `"`, `\` or `<` cannot
break the JSON or XML around it.

For `import_file`, the ThingWorx Importer reads the exporting platform version from the `<Entities>` root
(`majorVersion`, `minorVersion`, `revision`; an export writes them). For a version without protected passwords, or a
root without the version, it treats the value as an old-format password and it is lost. A root with
`universal="password"` takes plain text instead, and the platform encrypts it on import (an encrypted value there
would be encrypted again): use a plain placeholder there, not `encrypt`.

load.py's own rule for a file that uses an `encrypt` name is stricter than the platform: all three version
attributes as integers, 8.2.0 or later (some older patch releases also work, and 10.x accepts a missing `revision`,
but load.py does not rely on that), and no `universal` password or source-control flag (`sourceControl`,
`multiPartSourceControl`; `encrypt` is not meant for source-control exports). The easiest template is a current
export of the entity. Before any request of the step, load.py reads every .xml of the step with an XML parser and
stops if such a file breaks the rule. All listed values are checked before the first encryption request.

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
- **`CERTIFICATE_VERIFY_FAILED`** from a ThingWorx call: the server's certificate is not trusted; section 2 (trust its
  CA, or `--insecure` for a self-signed development server).
- **`Refused redirect to another origin`**: the server sent the request to another scheme, host or port. Check
  `TWX_URL`; an `http://` URL that redirects to `https://` needs `TWX_URL` set to the `https://` address.

## Try it: the round-trip sample

`samples/round-trip.yaml` waits for the server, imports a Thing, reads it back as JSON and XML, uploads and downloads
a folder, then deletes the folder and the Thing.

**Use a server you can throw away.** The sample uses fixed names and deletes what has them, without asking:
- the Thing `TwxLoadSample`;
- the folder `/twx-load-sample` in `SystemRepository`, emptied before the upload and deleted at the end;
- the local folder `samples/out/`, emptied before the download.

If any of them already exists, stop: do not run the sample. A step that fails leaves what earlier steps created;
delete it by hand, or run again with `--resume`.

```bash
cd samples
cp .env.example .env        # fill in TWX_URL and TWX_APPKEY
uv run ../load.py -c round-trip.yaml            # the plan
uv run ../load.py -c round-trip.yaml --apply    # the round trip; results in samples/out/
```

The plan does not compare files. To check the round trip, compare `samples/tree/` with `samples/out/tree/` yourself.
