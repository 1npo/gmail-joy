# gmail-joy

Label your Gmail messages automatically, as they arrive, using [Jev](docs/ABOUT_JEV.md) (TypeSafe's fast text classifier).

A dry run reports the label each email would get, based on your **criteria file**: the list of categories you write, each with a Gmail label. Excerpt of `gmail-joy label --count 1`, with example data:

```text
[
  {
    "sender": "Shop <orders@shop.example>",
    "subject": "Your receipt",
    "status": "would_label",
    "classification": {"category": "receipt", "confidence": 0.97, ...},
    "decision": {"reason": "matched", "label_name": "receipt", ...},
    ...
  }
]
Processed 1 emails: 0 labelled, 1 would label, 0 no label, 0 skipped, 0 errors
```

## Content

- [What it does](#what-it-does)
- [How it works](#how-it-works)
- [Usage](#usage)
- [Requirements](#requirements)
- [Install](#install)
- [Quick start](#quick-start)
- [Privacy](#privacy)
- [Documentation](#documentation)
- [License](#license)

## What it does

- Watches your Gmail inbox and picks up new mail within seconds.
- Replaces personal details in each email body (names, phone numbers and so on) with placeholders.
- Asks Jev which of your categories the email belongs to.
- Applies the Gmail label you chose for that category.

You can also label existing mail by hand, as a dry run first, and save the results as JSON or CSV.

## How it works

Gmail sends a notification to Google Pub/Sub (a message queue) whenever mail arrives. The `listen` command pulls those notifications, fetches each new email, anonymizes it, sends it to Jev, and applies the label.

```mermaid
flowchart LR
  Mail[Gmail] --> PubSub[Pub/Sub] --> Listener[listener] --> Anon[anonymize] --> Jev --> Label[Gmail label]
```

Your categories and labels live in a small JSON file that you write.

## Usage

These commands need the [install](#install) and [setup](#quick-start) below.

```sh
# Dry run on your 20 newest inbox emails (prints JSON, changes nothing)
gmail-joy label --count 20

# Label matching emails and save a CSV report
gmail-joy label --query "from:shop.example newer_than:7d" --apply --output report.csv

# Check your criteria file
gmail-joy criteria validate

# Print your criteria as a table
gmail-joy criteria list --table

# Run the listener in the foreground
gmail-joy listen
```

Run `gmail-joy <command> --help` for all options.

## Requirements

- Python 3.13 and [uv](https://docs.astral.sh/uv/)
- A Google account and a Google Cloud project (free tier is enough)
- A TypeSafe API key
- Linux with systemd, to run it as a background service

## Install

```sh
uv tool install git+https://github.com/1npo/gmail-joy.git
```

## Quick start

1. [Set up Google Cloud](docs/user-guide.md#4-set-up-google-cloud): APIs, OAuth client, topic and subscription.
2. [Configure](docs/user-guide.md#5-configure) the config file and your TypeSafe API key.
3. [Authorize Gmail](docs/user-guide.md#6-authorize-gmail): `gmail-joy auth`.
4. [Write your criteria](docs/user-guide.md#7-write-your-email-criteria) and check them: `gmail-joy criteria validate`. [`docs/criteria.json`](docs/criteria.json) is a ready-made example to start from.
5. [Try a dry run](docs/user-guide.md#8-getting-started): `gmail-joy label --count 20`.
6. [Run it as a service](docs/user-guide.md#11-run-it-as-a-service) with systemd.

> **Publish the OAuth app.** Set the consent screen's publishing status to **In production**, not **Testing** ([4.10](docs/user-guide.md#410-publish-the-app)). In Testing, Google expires the refresh token after 7 days, and the service stops until you run `gmail-joy auth` again.

## Privacy

- TypeSafe receives the email headers (From, To, Reply-To, Date, Subject) and the anonymized, length-limited body. Anonymization only covers the body, so the headers are sent as they are.
- Google sees only your label changes and normal Gmail API calls.
- Your Google token and API key stay on your machine. Logs never contain email bodies or secrets.

## Documentation

For users, in the [user guide](docs/user-guide.md):

- [Getting started](docs/user-guide.md#8-getting-started)
- [Usage by task](docs/user-guide.md#10-usage-by-task)
- [Configure](docs/user-guide.md#5-configure)
- [Run it as a service](docs/user-guide.md#11-run-it-as-a-service)
- [Troubleshooting](docs/user-guide.md#13-troubleshooting)

For developers, in the [developer guide](docs/developer-guide.md):

- [Getting started](docs/developer-guide.md#getting-started)
- [Architecture](docs/developer-guide.md#architecture)
- [How to make changes](docs/developer-guide.md#how-to-make-changes)
- [Testing](docs/developer-guide.md#testing)
- [Build, release and deploy](docs/developer-guide.md#build-release-and-deploy)

Also:

- [Example criteria](docs/criteria.json): a full set of categories to copy and edit
- [About Jev](docs/ABOUT_JEV.md): what Jev is and how it works

## License

This project is licensed under the [MIT License](LICENSE).

