# Security and Privacy

This repository is a **sanitized public showcase** of personal workflows I run on
[OpenClaw](https://github.com/openclaw/openclaw), an open-source project I did not create. It
was written from scratch for publication. It is not an export of my private setup, and it
contains no OpenClaw or Hermes Agent source code.

## What is intentionally excluded

- API keys, tokens, passwords, cookies, session data, and environment variables
- Messaging-platform user IDs, server or channel names, usernames, and private messages
- Email addresses and personal account details
- Absolute local file paths and machine-specific configuration
- Raw logs, screenshots, raw browser text, and private conversations
- Agent system prompts, private configuration, internal tool schemas, scheduler identifiers,
  and infrastructure details
- Real market prices or listings collected by the private monitors
- Internship search configuration and tracker contents: target companies, locations,
  personal eligibility details, application statuses, and the tools used to store them
- Media library contents, download links, network addresses, drive identifiers, and the
  media workflow's real code

## What is included

- Architecture descriptions written at a level safe to publish
- A small, standard-library-only demo that makes **no network calls**, uses **no credentials**,
  and sends **no messages**
- Example reports and an incident write-up that use **fictional, clearly labeled simulated data**

## Safety properties of the real workflows (described, not shipped)

- **Read-only collection**: the game-market monitor reads pages. It does not post, reply,
  message anyone, or buy anything.
- **No applying**: the internship search finds and tracks roles. It never applies, submits
  forms, or contacts companies or recruiters, and it does not get around sites that block
  scripted requests. It follows robots rules, budgets its requests, and backs off after
  repeated refusals.
- **Media workflow, least privilege**: the agent can only queue a download link I sent and
  read status. It never searches for downloads, deletes files, or changes the download
  client's settings, and downloads never seed. Drive temperatures are read through a sudo rule
  that allows exactly one read-only command.
- **No trading**: the stock observer produces research notes. It has no brokerage access and
  does not place orders.
- **Validation before external action**: delivery runs only after validation passes.
- **Least privilege for the debugging agent**: Hermes reviews evidence and proposes repairs.
  It does not expose credentials and does not change systems without explicit authorization.

## If you fork this

- Keep secrets in environment variables or a secret manager, never in the repository.
  `.gitignore` already excludes common secret and local-state files.
- Respect the terms of service of any site you automate. Keep automation read-only unless you
  have permission to do more.

## Reporting

If you find anything here that looks like a real credential or private identifier, please open
an issue on this repository without quoting the value, and it will be removed.
