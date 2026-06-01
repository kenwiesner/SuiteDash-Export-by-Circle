# SuiteDash Export by Circle

Export SuiteDash contacts with the `Client` role into one CSV per Circle.

## Setup

SuiteDash credentials are available in SuiteDash under Integrations > Secure API.

Option 1: export them in your shell:

```sh
export SUITEDASH_PUBLIC_ID="your-public-id"
export SUITEDASH_SECRET_KEY="your-secret-key"
```

Option 2: create a local `.env` file:

```sh
SUITEDASH_PUBLIC_ID=your-public-id
SUITEDASH_SECRET_KEY=your-secret-key
```

`.env` is ignored by git.

## Run

```sh
python3 export_clients_by_circle.py
```

CSV files are written to `exports/` by default.

## Options

```sh
python3 export_clients_by_circle.py --output-dir circle_exports
python3 export_clients_by_circle.py --include-uncircled
python3 export_clients_by_circle.py --fields uid,first_name,last_name,email,phone,circles,tags
```

Contacts in multiple Circles are written to each matching Circle CSV. The script only exports contacts whose SuiteDash `role` is `Client`.

## Disclaimer

This code is provided as-is, without warranty or guarantee of any kind. You are responsible for reviewing, testing, and using it appropriately for your SuiteDash account and data.
