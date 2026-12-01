from __future__ import annotations

from difflib import SequenceMatcher

from didac_app.auth import normalize_email, normalize_phone
from didac_app.models import Lead
from didac_app.storage import LeadStore

# Fields a merge may fill when blank on the existing lead; everything else (ids, timestamps, sender, status, media, flags) is left alone.
FILLABLE = [
    "first_name", "last_name", "name", "org", "organisation_type", "role", "designation", "curriculum",
    "medium_of_instruction", "address", "city", "district", "pincode", "phone", "email", "website", "google_maps_url",
    "qr_url", "qr_page_text", "udise_code", "lead_type", "interest", "products", "demo_interest", "workshop", "students", "budget", "timeline", "schools_count",
    "grades", "state", "notes", "document_remarks", "system_notes", "priority", "lead_owner",
]


TITLES = {"dr", "mr", "mrs", "ms", "miss", "prof", "shri", "smt", "sri"}


def names_compatible(a: str, b: str) -> bool:
    """True if either name is blank or the names agree token by token, allowing initials ("Kavya N" ~ "Kavya Nair")."""
    ta = [t for t in a.lower().replace(".", " ").split() if t not in TITLES]
    tb = [t for t in b.lower().replace(".", " ").split() if t not in TITLES]
    return not ta or not tb or all(x.startswith(y) or y.startswith(x) or SequenceMatcher(None, x, y).ratio() >= 0.8 for x, y in zip(ta, tb))  # a misread letter is still the same person


def find_duplicate(store: LeadStore, new: Lead, skip_id: int = 0) -> tuple[Lead, bool] | None:
    """(existing lead, certain). Email or phone match is certain unless both names are present and disagree (an office
    phone or info@ address shared by colleagues); name+organisation alone, or a contact match with a different name, is only possible.
    ponytail: scans every live lead in Python (phones are stored un-normalised); index a normalised column if volume grows past a few thousand."""
    email, phone = normalize_email(new.email), normalize_phone(new.phone)
    name, org = new.name.strip().lower(), new.org.strip().lower()
    possible = None
    event = new.event_id or (store.live_event() or {}).get("id")  # leads are scoped by event: someone seen at last year's event is a new lead at this one
    for lead in store.list_leads("event_id IS NOT DISTINCT FROM %s", (event,)):
        if lead.id == skip_id:
            continue
        shared_contact = (email and normalize_email(lead.email) == email) or (phone and normalize_phone(lead.phone) == phone)
        if shared_contact and names_compatible(lead.name, new.name):
            return lead, True
        if possible is None and (
            shared_contact or (name and org and lead.name.strip().lower() == name and lead.org.strip().lower() == org)
        ):
            possible = lead
    return (possible, False) if possible else None


def fill_blanks(existing: Lead, new: Lead) -> list[str]:
    """Copy values from `new` into blank fields of `existing`; returns the names of the fields filled."""
    filled = []
    for name in FILLABLE:
        if not getattr(existing, name) and getattr(new, name):
            setattr(existing, name, getattr(new, name))
            filled.append(name)
    return filled


def fold(keep: Lead, drop: Lead) -> None:
    """Fold `drop` into `keep` in memory: blanks are filled, notes are joined, and a value that disagrees is kept in the notes ("Also on #7: phone ...") so nothing is lost."""
    for name in ("notes", "text_notes", "document_remarks", "system_notes"):
        a, b = getattr(keep, name), getattr(drop, name)
        if a and b and b not in a:
            setattr(keep, name, f"{a}; {b}")
    for name in FILLABLE:
        a, b = getattr(keep, name), getattr(drop, name)
        if name not in ("notes", "document_remarks", "system_notes") and a and b and a.strip().lower() != b.strip().lower():
            keep.system_notes = "; ".join(filter(None, [keep.system_notes, f"Also on #{drop.event_no}: {name.replace('_', ' ')} {b}"]))
    fill_blanks(keep, drop)
    keep.text_notes = keep.text_notes or drop.text_notes
