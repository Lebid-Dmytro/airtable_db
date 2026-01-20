# airtable_db

## Quick start

1) Clone the repo:

```
git clone https://github.com/Lebid-Dmytro/airtable_db.git
cd airtable_db
```

2) Create a `.env` file in the project root:

```
AIRTABLE_TOKEN=your_personal_access_token
AIRTABLE_BASE_ID=appXXXXXXXXXXXXXX
```

3) Run the script:

```
python3 fetch_airtable_data.py
```

## Checking

- After running, the script generates `weekly_report.json` and `weekly_report.csv`.