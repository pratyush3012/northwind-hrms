# Seed data

The app loads these files the first time it starts (when `instance/hrms.db` doesn't exist yet).
To load them again after a change, run `python run.py --reset` (this deletes local data).

| What | File name must contain | Formats |
|---|---|---|
| Employees | `employee` | CSV, XLSX, JSON |
| Holidays | `holiday` | CSV, XLSX, JSON |
| Policy document | `policy` | PDF, DOCX, TXT, MD |
| Job description | `job` or `jd` | PDF, DOCX, TXT, MD |
| Resumes | put them in `resumes/` | PDF, DOCX, TXT, MD |

Column names are matched loosely, for example `Full Name`, `Employee Name` or `name`.
See `hrms/seed.py` for the full list.

Files whose name contains `PLACEHOLDER` are stand-ins made before the real files arrived.
