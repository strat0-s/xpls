from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


NOT_SCANNED = "Not scanned"  # review_reason of a lead saved with its photos while reading was not working; it is read later, or filled in by hand


@dataclass
class Lead:
    id: int | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    updated_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    source_channel: str = "whatsapp"
    from_number: str = ""
    staff_number: str = ""
    captured_by: str = ""
    capture_context: str = ""
    first_name: str = ""
    last_name: str = ""
    name: str = ""
    org: str = ""
    organisation_type: str = ""
    role: str = ""
    designation: str = ""
    curriculum: str = ""
    medium_of_instruction: str = ""
    city: str = ""
    district: str = ""
    pincode: str = ""
    address: str = ""
    phone: str = ""
    email: str = ""
    website: str = ""
    google_maps_url: str = ""
    qr_url: str = ""
    qr_page_text: str = ""
    udise_code: str = ""
    parent_organisation_id: str = ""
    lead_type: str = ""
    interest: str = ""
    products: str = ""  # products of interest from the admin list, "; " apart
    demo_interest: str = ""  # one line: yes/no or a mode, with the date or time frame next to it
    workshop: str = ""  # interested in teacher workshops: Yes / No
    students: str = ""
    budget: str = ""
    timeline: str = ""
    schools_count: str = ""
    grades: str = ""
    state: str = ""
    notes: str = ""  # what people wrote about the lead
    document_remarks: str = ""  # what the form or card itself says (its Remarks box, other phones, visitor category)
    system_notes: str = ""  # merge history and the reader's comments on legibility; kept so nothing is lost, shown folded
    text_notes: str = ""
    audio_transcript: str = ""
    feedback_notes: str = ""
    tags: str = ""
    status: str = "New"
    priority: str = ""  # High / Medium / Low; blank = unclassified until staff tag it
    lead_owner: str = ""  # the team member written on top of the contact form; blank when nobody is, or NOT_LISTED when the name is not on the team
    media_urls: str = ""
    media_local_paths: str = ""
    raw_message: str = ""
    doc_type: str = ""
    review_reason: str = ""
    export_checked: str = ""  # "Yes" once someone has gone through the lead and found it fine to export
    updated_by: str = ""
    deleted_at: str = ""
    event_id: int | None = None  # the event that was live when the lead was captured
    event_no: int | None = None  # the lead's number within its event (1, 2, 3...), the one people see and say; id is only for links


@dataclass(frozen=True)
class MediaAttachment:
    url: str
    content_type: str = ""
    local_path: str = ""
