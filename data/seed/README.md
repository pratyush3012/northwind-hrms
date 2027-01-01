# Seed data

The brief mentions attached seed files (employee list, holiday list, policy PDF, job description
and 5 resumes). Those files weren't received with the brief, so this folder holds a realistic,
made-up set for Northwind Labs. Every person in them is fictional.

| What | File | Notes |
|---|---|---|
| Employees | `employees.csv` | 40 people, 6 departments, one HR admin, 5 managers, one deactivated, two joining later in 2027 |
| Holidays | `holidays_2027.csv` | 12 company holidays for 2027 |
| Policy | `northwind_hr_policy.pdf` | Employee handbook with numbered sections, used by the policy assistant |
| Job description | `job_description_senior_backend_engineer.pdf` | Has a "Requirements" list |
| Resumes | `resumes/` | 5 resumes, PDF and Word, from a strong match to a poor one |

`data/make_seed.py` is the script that made the PDF and Word files.

## Using other files

To use the official files, delete these and drop the new ones here, then run `python run.py --reset`
(this deletes local data and loads the seed files again). The loader finds files by name:

| What | File name must contain | Formats |
|---|---|---|
| Employees | `employee` | CSV, XLSX, JSON |
| Holidays | `holiday` | CSV, XLSX, JSON |
| Policy document | `policy` | PDF, DOCX, TXT, MD |
| Job description | `job` or `jd` | PDF, DOCX, TXT, MD |
| Resumes | put them in `resumes/` | PDF, DOCX, TXT, MD |

Column names are matched loosely, for example `Full Name`, `Employee Name` or `name`.
See `hrms/seed.py` for the full list.
