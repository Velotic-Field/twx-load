# twx-load

**How to use: see [how-to-use.md](how-to-use.md)** for every step type, the options, and how to run it with `uv` behind Zscaler.

`load.py` imports into and exports from a ThingWorx server, step by step, from one YAML control file:
- import extensions, entity XML and data;
- upload and download FileRepository files and folder trees;
- export entities and projects;
- call REST services;
- run local commands and wait for a server.

It is a single standalone script (PEP 723): `uv` installs its only dependency, PyYAML, by itself.

## Quick start

```bash
# on a development server you can throw away (see "Try it" in how-to-use.md)
cd samples
cp .env.example .env                                  # fill in TWX_URL and TWX_APPKEY
uv run ../load.py -c round-trip.yaml                  # dry-run: print the plan
uv run ../load.py -c round-trip.yaml --apply          # run it
```

Or run the latest release straight from GitHub, without cloning:

```bash
uv run https://github.com/Velotic-Field/twx-load/releases/latest/download/load.py -c plan.yaml --apply
```

| Path | What it is |
| --- | --- |
| `load.py` | the loader |
| `how-to-use.md` | how to use it |
| `samples/` | a round trip for a development server you can throw away; it deletes the fixed names it uses |
| `tests/` | offline tests: `uv run --with pyyaml python -m unittest discover -s tests` |
| `CHANGELOG.md` | changes by version |

<!-- VELOTIC-LEGAL-START (INTERIM) -->
### Disclaimer
This sample code is not a Velotic product, is not supported by Velotic, and has not been reviewed for security. Velotic will not accept support cases for it and has no obligation to maintain, update or fix it. It was written for specific product versions at a specific point in time and may not work with other versions. You assume all risk of using it, including security risk.

### License
MIT License

Copyright (c) 2026 InnovatePro Management USA LLC d/b/a Velotic

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
<!-- VELOTIC-LEGAL-END -->
