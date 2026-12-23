# Security Policy

## Supported Versions

Security fixes are applied to the latest version on the `main` branch.

## Reporting a Vulnerability

Please report suspected vulnerabilities privately through GitHub's private
vulnerability reporting for this repository when it is available
(Security tab -> Report a vulnerability).

If private reporting is not available, open an issue that describes the
affected component and the general impact only. Do not include passwords,
tokens, keys, personal data, or other sensitive details in a public issue.

Please include, where possible:

- The affected file or component
- Steps to reproduce the issue with harmless test data
- The expected and actual behavior
- The potential impact

## Handling Secrets

Never commit passwords, API keys, tokens, private keys, or `.env` files.
If a secret is ever committed, rotate or revoke it immediately; removing it
from the latest commit alone is not sufficient.
