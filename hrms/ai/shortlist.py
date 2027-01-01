"""AI resume shortlisting for a job's candidates.

The LLM judges each requirement with the same prompt and quote check as resume screening.
Plain code then scores it and suggests a shortlist. The AI never moves a candidate: HR does."""
import json
from datetime import datetime

from .. import recruitment
from ..errors import PermissionDenied, ValidationError
from ..permissions import is_hr
from . import llm
from .screening import RESULT_SCHEMA, SYSTEM, check_resume_result

SHORTLIST_AT = 0.6   # share of requirements met (partial counts half)
MAYBE_AT = 0.35


def suggestion(score: float | None) -> str | None:
    if score is None:
        return None
    if score >= SHORTLIST_AT:
        return "Shortlist"
    if score >= MAYBE_AT:
        return "Maybe"
    return "Not a match"


def screen_applicant(conn, job, applicant, force: bool = False) -> dict:
    requirements = recruitment.requirement_list(job)
    if not requirements:
        raise ValidationError("This job has no requirements to screen against.")
    text = applicant["resume_text"] or ""
    if len(text.strip()) < 40:
        raise ValidationError(f"{applicant['name']}'s resume has no readable text.")
    numbered = "\n".join(f"{i}. {r}" for i, r in enumerate(requirements, start=1))
    key = "screen:" + llm.cache_key(llm.model(), numbered, text)
    row = conn.execute("SELECT value FROM ai_cache WHERE key = ?", (key,)).fetchone()
    if row and not force:
        raw = json.loads(row["value"])
    else:
        raw = llm.call_json(SYSTEM, f"<requirements>\n{numbered}\n</requirements>\n\n"
                                    f"<resume candidate=\"{applicant['id']}\">\n{text}\n</resume>",
                            RESULT_SCHEMA, max_tokens=6000)
        conn.execute("INSERT OR REPLACE INTO ai_cache (key, value) VALUES (?, ?)", (key, json.dumps(raw)))
    rows = check_resume_result(raw, requirements, text)
    supported = sum(r["verdict"] == "supported" for r in rows)
    partial = sum(r["verdict"] == "partial" for r in rows)
    score = round((supported + 0.5 * partial) / len(rows), 3)
    result = {"rows": rows, "supported": supported, "partial": partial, "total": len(rows), "score": score,
              "suggestion": suggestion(score), "model": llm.model(),
              "checked_at": datetime.now().isoformat(timespec="minutes"),
              "quotes_rejected": sum(1 for r in rows if r.get("rejected_quote"))}
    conn.execute("UPDATE applicants SET ai_result = ?, ai_score = ? WHERE id = ?",
                 (json.dumps(result), score, applicant["id"]))
    conn.commit()
    return result


def shortlist_job(conn, user, job_id: int, force: bool = False) -> dict:
    """Screen every candidate still at Applied or Shortlisted who hasn't been screened yet (all of them with force)."""
    if not is_hr(user):
        raise PermissionDenied("Only HR runs the AI shortlist.")
    if not llm.enabled():
        raise llm.AIDisabled(llm.status()["message"])
    job = recruitment.job_get(conn, job_id)
    done, errors = 0, []
    for a in recruitment.applicants_for(conn, user, job_id):
        if a["stage"] not in ("applied", "shortlisted") or (a["ai_result"] and not force):
            continue
        try:
            screen_applicant(conn, job, a, force)
            done += 1
        except (llm.AIFailed, ValidationError) as e:
            errors.append(f"{a['name']}: {e.message}")
    return {"screened": done, "errors": errors}


def accept_suggestions(conn, user, job_id: int) -> int:
    """HR's one click: move every Applied candidate the AI suggests to Shortlisted."""
    if not is_hr(user):
        raise PermissionDenied("Only HR can shortlist.")
    n = 0
    for a in recruitment.applicants_for(conn, user, job_id, "applied"):
        if suggestion(a["ai_score"]) == "Shortlist":
            recruitment.move(conn, user, a["id"], "shortlisted")
            n += 1
    return n
