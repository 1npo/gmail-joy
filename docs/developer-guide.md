# Developer guide

This guide covers maintaining `gmail-joy`: setup, design, changes, testing and release. To install and use it, see the [user guide](user-guide.md).

## Contents

- [Overview](#overview)
- [Getting started](#getting-started)
- [Repository layout](#repository-layout)
- [Architecture](#architecture)
- [How to make changes](#how-to-make-changes)
- [Testing](#testing)
- [Code conventions](#code-conventions)
- [Configuration and environment](#configuration-and-environment)
- [Build, release and deploy](#build-release-and-deploy)
- [Debugging](#debugging)
- [Gotchas](#gotchas)
- [LLM prompts](#llm-prompts)

## Overview

`gmail-joy` labels Gmail messages: it fetches each one, anonymizes the body, asks [Jev](ABOUT_JEV.md) for a category and applies a label. It is a synchronous Python 3.13 CLI that also runs as a systemd user service on Linux, managed with [uv](https://docs.astral.sh/uv/) and built with [Hatchling](https://hatch.pypa.io/).

## Getting started

You need git, uv and Python 3.13. Tests need no Google account or API key.

```sh
git clone https://github.com/1npo/gmail-joy.git
cd gmail-joy
uv sync                          # the first time downloads about 400 MB of language model
uv run pytest -q                 # a few seconds; all pass, with a coverage check
uv run ruff check .
uv run ruff format --check .
uv run gmail-joy --help          # run your working copy
```

To run it against real mail, follow the user guide from [Set up Google Cloud](user-guide.md#4-set-up-google-cloud). A working copy uses the same files in `~/.config/gmail-joy` and `~/.local/state/gmail-joy` as an installed one, so point `--config` and `--state-db` elsewhere if a service is running on the machine.

## Repository layout

```text
src/gmail_joy/
  cli.py              commands, flags, exit codes
  app.py              builds objects from the config
  config.py           settings and their precedence
  service.py          listener loop and watch renewal
  pipeline.py         fetch, anonymize, classify, decide, label
  anonymize.py        Presidio and spaCy
  criteria.py         criteria file format and the starter example
  models.py           dataclasses passed between steps
  state.py            SQLite state
  output.py           JSON and CSV results
  files.py            all file reads and writes
  errors.py           exception types
  logging_setup.py    log format and secret redaction
  _version.py         the version
  google_api/         auth, Gmail, labels, message parsing, Pub/Sub, quota
  typesafe_api/       Jev classifier
tests/                mirrors src/; shared fixtures in conftest.py
scripts/label-inbox.sh   batch-labels the inbox through the CLI
docs/
  criteria.json       example criteria for users
  deploy/systemd/     the unit file users download
  plans/, sessions/   history, not guidance
```

`uv.lock` is generated; do not edit it by hand. `workspace/` is ignored by git and holds local secrets and personal data.

## Architecture

```mermaid
flowchart LR
  Shell[Shell or systemd] --> CLI[cli.py]
  CLI --> App[app.py]
  App --> Service[service.py]
  App --> Pipeline[pipeline.py]
  Service --> PubSub[google_api/pubsub.py]
  Service --> Pipeline
  Service --> State[(state.py)]
  Pipeline --> Gmail[google_api/gmail.py]
  Pipeline --> Anon[anonymize.py]
  Pipeline --> Jev[typesafe_api/classifier.py]
```

### The pipeline

`Pipeline.process` in [pipeline.py](../src/gmail_joy/pipeline.py) is the center of the program. `label` and `listen` both use it, and it takes its collaborators (Gmail client, label manager, anonymizer, classifier, criteria) as arguments, so tests replace each with a mock.

It returns a `PipelineResult` for every message. A failure in one email becomes a result with status `error`, so one bad email does not stop the others. `AuthError` and `ConfigError` are the exceptions that propagate, because no later email can succeed either.

### Layers

| Layer | Modules | What belongs there |
|---|---|---|
| Interface | `cli.py`, `output.py` | Arguments, printing, exit codes |
| Wiring | `app.py` | Constructing objects from `AppConfig` |
| Logic | `service.py`, `pipeline.py`, `criteria.py`, `anonymize.py` | Behavior |
| Adapters | `google_api/`, `typesafe_api/`, `state.py`, `files.py` | One external system each, and mapping its errors |
| Shared | `models.py`, `errors.py` | Data and exceptions; they import nothing else from the package |

Imports point down this table. The exception is that `cli.py` also calls adapters directly for `auth` and `watch`. Put code that calls an external library in an adapter, and decisions about what to do with the result in the logic layer.

### Inputs

Settings are merged in [config.py](../src/gmail_joy/config.py) into one frozen `AppConfig`; the user guide [lists the precedence and every key](user-guide.md#5-configure). The TypeSafe key is resolved separately by `resolve_typesafe_api_key` and is rejected inside config JSON.

### External systems

| System | Module | Notes |
|---|---|---|
| [Gmail API](https://developers.google.com/workspace/gmail/api/guides) | `google_api/gmail.py` | Calls are paced by `google_api/quota.py` |
| [Cloud Pub/Sub](https://cloud.google.com/pubsub/docs) | `google_api/pubsub.py` | Unary pull |
| Google OAuth | `google_api/auth.py` | One user token for Gmail and Pub/Sub |
| [TypeSafe (Jev)](https://docs.typesafe.ai/) | `typesafe_api/classifier.py` | Through `typesafe-sdk` |
| [Presidio](https://microsoft.github.io/presidio/) and [spaCy](https://spacy.io/) | `anonymize.py` | Local; the models load on first use |
| SQLite | `state.py` | History cursor, watch info, per-message status |

### Design decisions

- **Synchronous, with a unary Pub/Sub pull loop.** A mailbox sends at most about one notification a second, so a single thread that is easy to test is enough. The drawback: emails are processed one at a time.
- **One desktop OAuth flow, no service account.** Pub/Sub is called with the same user credentials as Gmail, so the user sets up one credential. Changing `SCOPES` forces every user to run `auth` again.
- **The service renews the Gmail watch itself**, at startup and daily, so there is no separate timer unit.
- **Notifications are only triggers.** The service asks Gmail what changed since its stored history cursor, so duplicate or late notifications are harmless.
- **Never label twice.** The service skips message IDs in the state database, and the pipeline skips emails that already carry a label from the criteria file.
- **`en_core_web_lg` is a direct dependency**, so a plain install includes it. It finds names more reliably than `en_core_web_md`, at about 400 MB instead of 33 MB.

## How to make changes

End every change with:

```sh
uv run pytest -q && uv run ruff check . && uv run ruff format --check .
```

### Add a command or option

1. `cli.py`: add it in `build_parser`. For a new command, write `_cmd_<name>` and add it to `_COMMANDS`.
2. `cli.py`: if the flag overrides a setting, add it with `_add_flag` so that an omitted flag does not override the config.
3. `app.py`: only if new objects need building.
4. Add tests to `tests/test_cli.py`, then update the [user guide](user-guide.md#all-commands) and, for headline usage, the [README](../README.md#usage).

Example to copy: `criteria list --table` (commit `b014084`).

### Add a setting

1. `config.py`: add the field to `AppConfig`, `_SCHEMA` and `_defaults`, and to `_RANGES` if it has limits.
2. `app.py` or the module that uses it: pass the value through.
3. `tests/conftest.py`: add it to the `app_config` fixture, or every test that uses the fixture fails.
4. Add tests to `tests/test_config.py` and a row to the [config reference](user-guide.md#config-reference).

A secret does not go in `_SCHEMA`: follow `resolve_typesafe_api_key`, and call `register_secret` so that logs redact it.

### Change the criteria format

1. `criteria.py`: update `_TOP_KEYS` or `_CATEGORY_KEYS`, the dataclasses, the parsing, and `EXAMPLE_CRITERIA`.
2. `docs/criteria.json`: keep it valid: `uv run gmail-joy criteria validate --criteria-file docs/criteria.json`.
3. `scripts/label-inbox.sh`: its `jq` code rebuilds label names from the file on its own. If label naming changes and the script does not, it reclassifies labelled mail, and no test catches this.
4. Add tests to `tests/test_criteria.py` and update [Fields](user-guide.md#fields).

Users have their own criteria files, and unknown keys are errors, so renaming a key breaks every existing file.

### Change a result field

1. `models.py`: change the dataclass, `to_dict` and `from_dict`.
2. `pipeline.py`: set it in `Pipeline._result`.
3. `output.py`: update `CSV_COLUMNS` and `_csv_row`.
4. Update `tests/test_models.py`, `tests/test_output.py` and [Results](user-guide.md#results).

If you change the summary line in `output.py`, also change `scripts/label-inbox.sh`, which parses it.

### Change the state database

Edit `SCHEMA` and the methods in `state.py`, and add tests to `tests/test_state.py`. There are no migrations: `CREATE TABLE IF NOT EXISTS` leaves an existing database unchanged, so a new column fails on machines that already ran the service. Write a migration, or tell users to [reset the state](user-guide.md#12-maintenance).

### Call a new Gmail method

Add the method to `GmailClient` in `google_api/gmail.py` using `_execute`, and add its quota cost to `COSTS` in `google_api/quota.py`. Test it in `tests/google_api/test_gmail_client.py`.

### Change the default language model

Commit `0a3d34a` is the example. It changes the dependency in `pyproject.toml`, `uv.lock`, the defaults in `config.py` and `anonymize.py`, the tests and the user guide.

### Add a dependency

```sh
uv add <package>          # runtime
uv add --dev <package>    # tests and tooling
```

Commit `pyproject.toml` and `uv.lock` together.

### Change the service unit or exit codes

The exit codes are constants at the top of `cli.py`. The unit in `docs/deploy/systemd/` does not restart after codes 2 and 3. Keep the two in step, and update [Exit codes](user-guide.md#exit-codes). Users download the unit from `main` and do not get changes until they download it again.

## Testing

```sh
uv run pytest -q                                      # everything, with coverage
uv run pytest tests/test_cli.py --no-cov              # one module
uv run pytest tests/test_cli.py -k criteria --no-cov  # matching tests
```

Without `--no-cov`, a partial run fails the coverage gate (95%, branches included).

- **Tests cannot touch the disk or network.** `pytest-socket` blocks sockets, and an autouse fixture in `tests/conftest.py` blocks file writes, file reads outside the Python libraries, and SQLite files. Mock `gmail_joy.files`, and use `StateStore(':memory:')`.
- **Fixtures** in `conftest.py` provide fake clients (`gmail_client`, `gmail_service`, `typesafe_client`, `label_manager`, `anonymizer`), data (`email_message`, `criteria`, `make_raw_message`, `make_pulled`), `fake_clock`, `memory_state` and `app_config`.
- **Layout:** `tests/test_<module>.py`, with `google_api/` and `typesafe_api/` subfolders matching `src/`.

Not tested automatically: real Gmail, Pub/Sub, Jev and spaCy, `scripts/label-inbox.sh` and the systemd unit. Check them by hand with `gmail-joy label --count 5`, `bash scripts/label-inbox.sh --dry-run`, and the [end-to-end check](user-guide.md#411-check-your-setup).

## Code conventions

- [Ruff](https://docs.astral.sh/ruff/) formats and lints: single quotes, 90-column lines. The rules are in `pyproject.toml`.
- Public classes and functions have type hints and a short docstring. Nothing enforces this.
- Raise a subclass of `LabelerError` from `errors.py`, and set `transient=True` if retrying later may work. Adapters translate library exceptions into these.
- Never log email bodies or secrets. Nothing enforces this for bodies; secrets passed to `register_secret` are redacted.
- Read and write files only through `files.py`.
- Import heavy NLP libraries inside functions, so that commands that do not anonymize start quickly.

## Configuration and environment

Users' settings and secrets are described in the user guide under [Configure](user-guide.md#5-configure). Development needs none. `.gitignore` excludes `credentials.json`, `token.json`, `.env`, SQLite files and `workspace/`; keep it that way.

## Build, release and deploy

There is no CI and no package index. Users install from the default branch with `uv tool install git+https://github.com/1npo/gmail-joy.git`, so whatever is on `main` is what a new install or `uv tool upgrade` gets. Run the checks before you push.

To release a new version:

1. On a branch from `main`, bump the version and the lockfile. `<part>` is `major`, `minor` or `patch`:

   ```sh
   uvx hatch version <part>
   uv lock
   ```

2. Commit as `Bump version to X.Y.Z`.
3. Merge into `main` with `git merge --no-ff <branch>`, then `git push origin main`.

To update a running service:

```sh
uv tool upgrade gmail-joy
systemctl --user restart gmail-joy
```

`uv build` makes a wheel and source archive in `dist/`, if you need them.

## Debugging

- **Detailed logs:** add `--log-level DEBUG`. Logs go to stderr; for the service, use `journalctl --user -u gmail-joy -f`.
- **One email:** `gmail-joy label --id <message-id> --force` runs the whole pipeline on it without changing Gmail. The `error` field names the step that failed.
- **Listener without labelling:** `gmail-joy listen --dry-run --state-db /tmp/state.sqlite3`. Stop the service first, or the two share the subscription's notifications.
- **Resolved settings:** `gmail-joy config show`.
- **Common failures:** see [Troubleshooting](user-guide.md#13-troubleshooting).

## Gotchas

- **A dry run of `listen` still advances the history cursor.** Those emails are not labelled later. Use a separate `--state-db`, as above; the notifications are still consumed.
- **`label-inbox.sh` has its own copy of the label naming rules.** See [Change the criteria format](#change-the-criteria-format).
- **`LabelManager` caches the label list.** A label deleted in Gmail stays cached until the process restarts.
- **The service needs `~/.config/gmail-joy/env` to exist**, even when the key comes from a file.
- **The unit runs `~/.local/bin/gmail-joy`**, not your working copy.
- **A new quota cost is required for a new Gmail call.** `COSTS[cost_key]` raises `KeyError` without it.

## LLM prompts

Copy one and fill in the blanks.

**Fix a failing test**

```text
Read docs/developer-guide.md (Testing, Architecture) and tests/conftest.py. The test <name> fails with: <output>. Find the cause and fix it. Tests must not touch disk or network. Done when `uv run pytest -q`, `uv run ruff check .` and `uv run ruff format --check .` pass.
```

**Add a feature**

```text
Read docs/developer-guide.md (Architecture, How to make changes, Code conventions). Add: <feature>. Follow the matching recipe and keep imports pointing down the layer table. Add tests, and update docs/user-guide.md and README.md. Done when `uv run pytest -q` (95% coverage) and both ruff commands pass.
```

**Review a change**

```text
Read docs/developer-guide.md (Architecture, Code conventions, Gotchas). Review `git diff main`. Report bugs, leaks of email bodies or secrets to logs, and docs that the change makes wrong. Cite file and line.
```

**Investigate a bug**

```text
Read docs/developer-guide.md (Architecture, Debugging) and docs/user-guide.md (Troubleshooting). Symptom: <symptom>. Log: <log, with personal details removed>. Explain the cause with file and line, and reproduce it in a test before fixing it. Do not read workspace/, credentials.json or token.json.
```

**Update the docs**

```text
Read README.md, docs/user-guide.md and docs/developer-guide.md. Compare them with `git diff main` and fix whatever the change made wrong. Take flags, defaults and messages from the code or `--help`, not from memory.
```
