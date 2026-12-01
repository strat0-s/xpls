import pytest

from bird_helpers import post_bird
from didac_app import bird, flows
from didac_app.models import Lead
from didac_app.server import app

real_read_documents = flows.read_documents  # the autouse fixture replaces it

STAFF = "whatsapp:+919800000001"  # the admin from conftest
VISITOR = "whatsapp:+919811111111"
CARD = {"fields": {"name": "Asha Rao", "org": "Sunrise School", "role": "Principal", "phone": "9845011111", "email": "asha@sunrise.edu", "organisation_type": "SCHOOL"},
        "check": ["phone digits unclear"]}


@pytest.fixture(autouse=True)
def fake_io(monkeypatch):
    """No bucket, no OpenAI: a stored photo is just its URL tail, and a read returns whatever `reads` holds."""
    monkeypatch.setattr(flows, "fetch_media", lambda config, url, content_type, number: (f"k/{url.rsplit('/', 1)[-1]}", "heard: call me" if content_type.startswith("audio/") else ""))
    reads = {"result": CARD, "calls": []}
    monkeypatch.setattr(flows, "read_documents", lambda config, photos, kind, products=(): reads["calls"].append((len(photos), kind)) or reads["result"])
    return reads


def say(number, body="", media=()):
    return post_bird(app.test_client(), number, body, list(media))


def photo(name):
    return [(f"https://media.bird.com/{name}", "image/jpeg")]


def save_scan(number):
    """Save asks for a priority before it stores the lead."""
    say(number, "Save")
    say(number, "High")
    say(number, "No")


def last(sent):
    return sent[-1][1], [label for label, _ in sent[-1][2]]


def test_staff_menu_is_a_four_row_list_and_hi_creates_no_lead(store, sent):
    say(STAFF, "menu")
    assert last(sent) == ("Hi Test. You are at DIDAC 2026. What would you like to do?\n\nType menu any time. Type cancel to stop.", ["Contact form", "Other docs", "Event badge / QR", "Send event photos", "Brochures", "Add a note"])
    say(VISITOR, "hi")
    assert store.list_leads() == []


def test_visitor_menu_is_a_list_without_demo_or_badge(sent):
    say(VISITOR, "menu")
    text, rows = last(sent)
    assert rows == ["Download brochure", "Share my requirement", "Schedule a demo", "Feedback / voice note"]
    assert "reply with a number" not in text
    say(VISITOR, "Book a demo")
    assert last(sent)[1] == rows  # no longer an option: the menu is shown again


def test_document_with_two_photos_edit_then_save(store, sent, fake_io):
    say(STAFF, "Other docs")
    say(STAFF, "", photo("front"))
    assert "Photo 1 received" in last(sent)[0]
    say(STAFF, "", photo("back"))
    assert "Photo 2 received" in last(sent)[0]
    say(STAFF, "done")
    text, labels = last(sent)
    assert fake_io["calls"] == [(2, "document")]
    assert "Name: Asha Rao" in text and "Type: School" in text and "Check: phone digits unclear" in text
    assert labels == ["Save", "Edit", "Retake", "Cancel"]
    say(STAFF, "Edit")
    say(STAFF, "Phone: 98450 11112")
    text, labels = last(sent)
    assert "Phone: 98450 11112" in text and "Check:" not in text and labels == ["Save", "Edit", "Retake", "Cancel"]
    save_scan(STAFF)
    lead = store.list_leads()[0]
    assert (lead.org, lead.phone, lead.doc_type, lead.captured_by, lead.review_reason) == ("Sunrise School", "98450 11112", "other", "Test Admin", "")
    assert "Phone: 9845011111" in lead.raw_message  # the scanner's first reading is kept apart from the correction
    assert [m["local_path"] for m in store.list_media(lead.id)] == ["k/back", "k/front"]
    assert f"Saved as #{lead.id}, Sunrise School (High priority)." in last(sent)[0]
    say(STAFF, "", photo("next"))  # stays in the flow for the next document
    assert "Photo 1 received" in last(sent)[0]


def test_edit_can_be_ended_with_back_or_a_button_tap(store, sent, fake_io):
    say(STAFF, "Other docs")
    say(STAFF, "", photo("a"))
    say(STAFF, "done")
    say(STAFF, "Edit")
    say(STAFF, "back")  # ends the edit, summary shown again
    assert last(sent)[1] == ["Save", "Edit", "Retake", "Cancel"] and "Name: Asha Rao" in last(sent)[0]
    say(STAFF, "Edit")
    say(STAFF, "Retake")  # a stale button tap while editing is not read as a correction
    assert "Photos cleared" in last(sent)[0]
    say(STAFF, "", photo("b"))
    assert "Photo 1 received" in last(sent)[0]


def test_saving_with_a_check_left_shows_the_badge(store, sent):
    say(STAFF, "Other docs")
    say(STAFF, "", photo("a"))
    say(STAFF, "DONE")
    save_scan(STAFF)
    assert store.list_leads()[0].review_reason == "phone digits unclear"
    assert "Check badge" in last(sent)[0]


def test_contact_form_is_filed_as_a_form(store, sent, fake_io):
    fake_io["result"] = {"fields": {"name": "Meera Iyer", "org": "Bright School", "notes": "Students: PUC 81; Remarks: Call back Friday"}, "check": ["student count is handwritten"]}
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    assert fake_io["calls"] == [(1, "form")]
    save_scan(STAFF)
    lead = store.list_leads()[0]
    assert lead.doc_type == "form" and "PUC 81" in lead.notes


def test_nothing_is_shortened_in_the_scan_summary(store, sent, fake_io):
    short_notes = "Remarks: " + "wants a science lab for every school in the district " * 5  # fits one button message
    fake_io["result"] = {"fields": {"name": "Meera Iyer", "notes": short_notes}, "check": []}
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    assert short_notes in sent[-1][1] and "..." not in sent[-1][1] and [label for label, _ in sent[-1][2]] == ["Save", "Edit", "Retake", "Cancel"]

    long_notes = "Remarks: " + "wants a science lab for every school in the district " * 30  # too long for a button message
    fake_io["result"] = {"fields": {"name": "Meera Iyer", "notes": long_notes}, "check": []}
    say(STAFF, "cancel")
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    assert long_notes in sent[-2][1] and sent[-2][2] == [] and [label for label, _ in sent[-1][2]] == ["Save", "Edit", "Retake", "Cancel"]
    save_scan(STAFF)
    assert store.list_leads()[0].notes == long_notes


def test_a_document_type_starts_a_scan_by_its_menu_label(store, sent):
    say(STAFF, "Other docs")
    assert "Send photos of the document" in last(sent)[0]
    say(STAFF, "cancel")
    say(STAFF, "Other docs")
    assert "Send photos of the document" in last(sent)[0]


def test_priority_can_be_set_in_edit_and_then_save_does_not_ask(store, sent, fake_io):
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    say(STAFF, "Edit")
    say(STAFF, "Priority: urgent")
    assert "I could not read a correction" in last(sent)[0]
    say(STAFF, "Priority: medium")
    assert "Priority: Medium" in last(sent)[0]
    say(STAFF, "Save")
    assert last(sent) == ("Add a photo with the visitor?", ["Yes", "No"]) and store.list_leads() == []
    say(STAFF, "No")
    assert "Saved as #" in last(sent)[0] and [lead.priority for lead in store.list_leads()] == ["Medium"]


def test_save_asks_for_a_priority_and_stores_it(store, sent, fake_io):
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    assert "Priority: (not set, asked on Save)" in sent[-1][1]
    say(STAFF, "Save")
    assert last(sent) == ("How important is this lead?", ["High", "Medium", "Low"]) and store.list_leads() == []
    say(STAFF, "maybe")
    assert last(sent)[0] == "Please tap High, Medium or Low." and store.list_leads() == []
    say(STAFF, "Low")
    assert last(sent) == ("Add a photo with the visitor?", ["Yes", "No"]) and store.list_leads() == []
    say(STAFF, "maybe")
    assert last(sent)[0] == "Please tap Yes or No."
    say(STAFF, "No")
    assert [lead.priority for lead in store.list_leads()] == ["Low"] and store.list_media(store.list_leads()[0].id)[0]["purpose"] == ""


def test_a_photo_with_the_visitor_is_kept_apart_from_the_scan(store, sent, fake_io):
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    say(STAFF, "Save")
    say(STAFF, "Low")
    say(STAFF, "Yes")
    assert "Send the photo of you with the visitor" in last(sent)[0]
    say(STAFF, "blah")
    assert "Send the photo" in last(sent)[0] and store.list_leads() == []
    say(STAFF, "", photo("me"))
    [lead] = store.list_leads()
    assert sorted(row["purpose"] for row in store.list_media(lead.id)) == ["", "visitor"] and "Saved as #" in last(sent)[0]
    assert store.get_session(STAFF)["step"] == "photos"


def test_skipping_the_visitor_photo_saves_the_lead(store, sent, fake_io):
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "DONE")
    say(STAFF, "Save")
    say(STAFF, "Low")
    say(STAFF, "Yes")
    say(STAFF, "skip")
    assert [row["purpose"] for row in store.list_media(store.list_leads()[0].id)] == [""]


def test_visitor_leads_start_unclassified_and_staff_tag_them(store, sent):
    say(VISITOR, "Share my requirement")
    say(VISITOR, "Name: Asha\nEmail: asha@sunrise.edu\nOrganisation: Sunrise School\nNeed: Science labs")
    lead = store.list_leads()[0]
    assert lead.priority == ""
    client = app.test_client()
    assert "Not set" in client.get("/dashboard").data.decode()
    from conftest import csrf
    client.post(f"/leads/{lead.id}", data={"csrf": csrf(client), "name": "Asha", "priority": "High", "doc_type": "other"})
    assert store.get_lead(lead.id).priority == "High" and 'chip high">High' in client.get("/dashboard").data.decode()


def test_all_tab_is_the_default_and_lists_every_type(store, sent):
    store.create_lead(flows.Lead(name="A Form", doc_type="form"))
    store.create_lead(flows.Lead(name="A Badge", doc_type="badge"))
    store.create_lead(flows.Lead(name="A Card"))
    client = app.test_client()
    page = client.get("/dashboard").data.decode()
    assert all(name in page for name in ("A Form", "A Badge", "A Card"))
    assert "A Card" not in client.get("/dashboard?type=form").data.decode()


def test_repeat_scan_merges_and_name_org_match_is_flagged(store, sent, fake_io):
    def scan(fields):
        fake_io["result"] = {"fields": fields, "check": []}
        say(STAFF, "Other docs")
        say(STAFF, "", photo("p"))
        say(STAFF, "DONE")
        summary_text = last(sent)[0]  # the summary shown before Save
        save_scan(STAFF)
        return summary_text

    assert "already saved" not in scan({"name": "Kavya Nair", "org": "Dedupe Academy", "phone": "9845033333"}).lower()
    first = store.list_leads()[0]
    shown = scan({"name": "Kavya N", "phone": "+91 98450 33333", "email": "kavya@dedupe.edu"})
    assert f"Already saved as #{first.id}" in shown and "adds any new details" in shown  # said before Save, not after
    assert f"Already saved as #{first.id}" in last(sent)[0] and "added the new details" in last(sent)[0]
    assert len(store.list_leads()) == 1 and store.get_lead(first.id).email == "kavya@dedupe.edu"
    scan({"name": "Kavya Nair", "phone": "+91 98450 33333"})  # nothing new
    assert "nothing new" in last(sent)[0] and len(store.list_leads()) == 1
    scan({"name": "Tara Menon", "org": "Flag School", "phone": "9845055555"})
    shown = scan({"name": "Tara Menon", "org": "Flag School", "phone": "9845066666"})
    assert "Looks like #" in shown and "marked Check" in shown
    assert store.list_leads()[0].review_reason.startswith("possible duplicate of #")


def test_a_photo_with_no_menu_choice_is_read_and_saved_with_no_questions(store, sent, fake_io):
    say(STAFF, "", photo("one"))
    lead = store.list_leads()[0]
    assert (lead.name, lead.capture_context, lead.priority, lead.captured_by) == ("Asha Rao", flows.AUTO_CONTEXT, "", "Test Admin")
    assert fake_io["calls"] == [(1, "form")] and [m for m in sent if "kind of document" in m[1]] == []
    assert last(sent)[0].startswith(f"Saved as #{lead.event_no}, Sunrise School") and "Priority is not set yet." in last(sent)[0]
    assert [row["local_path"] for row in store.list_media(lead.id)] == ["k/one"] and store.get_session(STAFF) is None


def test_a_blurry_photo_is_its_own_not_scanned_lead_never_attached_to_another(store, sent, fake_io):
    say(STAFF, "", photo("good"))
    fake_io["result"] = {"fields": {}, "check": ["could not read the photos"], "unclear": True}
    say(STAFF, "", photo("blur"))
    leads = store.list_leads()
    assert len(leads) == 2 and sorted(lead.review_reason == flows.NOT_SCANNED for lead in leads) == [False, True]


def test_the_kind_of_a_photo_picks_the_reader_and_the_document_type(store, sent, fake_io, monkeypatch):
    for answer, reader, doc_type in (("badge", "badge", "badge"), ("none", "document", "other"), ("form", "form", "form"), ("", "form", "form")):
        fake_io["calls"].clear()
        monkeypatch.setattr(flows, "classify_document", lambda config, photo, types, answer=answer: answer)  # "" = the model could not tell
        fake_io["result"] = {"fields": {"name": f"Person {answer or 'unknown'}", "phone": "98450" + str(abs(hash(answer)))[:5]}, "check": []}
        say(STAFF, "", photo(f"x{answer}"))
        assert fake_io["calls"] == [(1, reader)] and store.list_leads()[0].doc_type == doc_type


def test_someone_already_saved_at_another_event_is_a_new_lead_in_the_live_one(store, sent, fake_io):
    old = store.create_event("Last year")
    earlier = store.create_lead(Lead(name="Asha Rao", org="Sunrise School", phone="9845011111", email="asha@sunrise.edu", event_id=old))
    say(STAFF, "", photo("again"))
    fresh = [lead for lead in store.list_leads() if lead.id != earlier.id]
    assert len(fresh) == 1 and fresh[0].event_id == store.live_event()["id"] and fresh[0].event_no == 1
    assert last(sent)[0].startswith("Saved as #1") and store.get_lead(earlier.id).media_local_paths == ""


def test_a_photo_that_cannot_be_read_is_kept_as_not_scanned(store, sent, fake_io):
    fake_io["result"] = {"fields": {}, "check": ["could not read the photos"], "failed": "error", "reason": "boom"}
    say(STAFF, "", photo("blur"))
    lead = store.list_leads()[0]
    assert lead.review_reason == flows.NOT_SCANNED and [row["local_path"] for row in store.list_media(lead.id)] == ["k/blur"]
    assert "could not read the photo" in last(sent)[0] and "Not scanned" in last(sent)[0]


FORM_ANSWERS = {"fields": {"curriculum": "CBSE", "students": "450", "demo_interest": "At school, December", "workshop": "Yes"}, "check": []}
CARD_ONLY = {"fields": {"name": "Ravi Kumar", "org": "Test School", "phone": "9845022222", "email": "ravi@test.edu"}, "check": []}


def test_a_form_and_its_card_queued_one_after_the_other_become_one_lead(store, sent, fake_io):
    for order, name in ((0, "a"), (1, "b")):  # form first, then card; and the other way round
        first, second = (FORM_ANSWERS, CARD_ONLY) if order == 0 else (CARD_ONLY, FORM_ANSWERS)
        fake_io["result"] = first
        say(STAFF, "", photo(f"{name}1"))
        fake_io["result"] = second
        say(STAFF, "", photo(f"{name}2"))
        live = store.list_leads()
        assert len(live) == 1 and (live[0].name, live[0].curriculum, live[0].students, live[0].demo_interest) == ("Ravi Kumar", "CBSE", "450", "At school, December")
        assert sorted(row["local_path"] for row in store.list_media(live[0].id)) == [f"k/{name}1", f"k/{name}2"]
        assert last(sent)[0].startswith(f"Added to #{live[0].event_no}") and "joined with the photo you sent just before" in last(sent)[0]
        store.update_lead_fields(live[0].id, deleted_at="2026-01-01")  # clear the stage for the second order


def test_the_back_of_a_card_joins_its_front_but_the_next_visitor_does_not(store, sent, fake_io):
    fake_io["result"] = CARD_ONLY
    say(STAFF, "", photo("front"))
    fake_io["result"] = {"fields": {"website": "www.test.edu", "city": "Pune"}, "check": []}  # the back: nothing that names a person
    say(STAFF, "", photo("back"))
    (lead,) = store.list_leads()
    assert (lead.name, lead.website, lead.city) == ("Ravi Kumar", "www.test.edu", "Pune") and len(store.list_media(lead.id)) == 2
    fake_io["result"] = {"fields": {"name": "Next Person", "phone": "9845033333"}, "check": []}
    say(STAFF, "", photo("next"))
    assert len(store.list_leads()) == 2


def test_two_forms_or_two_cards_are_never_joined_and_a_crowd_is_flagged(store, sent, fake_io):
    fake_io["result"] = FORM_ANSWERS
    say(STAFF, "", photo("f1"))
    say(STAFF, "", photo("f2"))
    assert len(store.list_leads()) == 2  # a form with no contact details does not pair with another form
    fake_io["result"] = CARD_ONLY
    say(STAFF, "", photo("c1"))  # two forms are waiting for a card: not guessed
    cards = [lead for lead in store.list_leads() if lead.name == "Ravi Kumar"]
    assert len(store.list_leads()) == 3 and cards[0].review_reason.startswith("may go with #")


def test_photo_limit_done_without_photos_and_menu_discards(store, sent):
    say(STAFF, "Other docs")
    say(STAFF, "DONE")
    assert last(sent)[0] == "No photos yet. Send a photo first."
    for index in range(11):
        say(STAFF, "", photo(f"p{index}"))
    assert "limit of 10 photos" in last(sent)[0]
    say(STAFF, "menu")
    assert sent[-2][1] == "Discarded 10 photo(s) that were not saved."
    assert store.get_session(STAFF) is None and store.list_leads() == []


def test_idle_session_times_out(store, sent):
    say(STAFF, "Other docs")
    say(STAFF, "", photo("p"))
    with store.connect() as conn:
        conn.execute("UPDATE sessions SET updated_at = now() - interval '25 hours'")
    say(STAFF, "DONE")
    assert last(sent)[0] == "That scan timed out and was not saved. Type menu to start again."
    assert store.get_session(STAFF) is None


def test_photos_in_one_batch_are_appended_atomically(store):
    store.put_session(STAFF, "document", "photos", {"photos": []})
    counts = [store.add_session_photo(STAFF, {"key": f"k{i}"}, 3) for i in range(5)]
    assert counts == [1, 2, 3, None, None]


def test_note_goes_to_the_last_lead_and_voice_is_transcribed(store, sent):
    lead = store.create_lead(flows.Lead(from_number=STAFF, name="Meera", org="Bright School"))
    say(STAFF, "Add a note")
    assert f"#{lead.event_no} Meera · Bright School" in last(sent)[0]
    say(STAFF, f"#{lead.event_no}")
    assert f"added to #{lead.id}, Bright School" in last(sent)[0]
    say(STAFF, "Principal wants a callback")
    say(STAFF, "", [("https://media.bird.com/v1", "audio/ogg")])
    noted = store.get_lead(lead.id)
    assert "callback" in noted.text_notes and noted.audio_transcript == "heard: call me"
    assert f"Added to #{lead.id}" in last(sent)[0]
    assert any(m["content_type"] == "audio/ogg" and m["extracted_text"] == "heard: call me" for m in store.list_media(lead.id))


def test_note_without_a_recent_lead_needs_a_name_or_phone(store, sent):
    say(STAFF, "Add a note")
    assert "Send a note with a name or phone number" in last(sent)[0]
    say(STAFF, "just chatting")
    assert "name or a phone number" in last(sent)[0] and store.list_leads() == []
    say(STAFF, "Name: Ravi Menon\nPhone: 9845099999")
    lead = store.list_leads()[0]
    assert lead.name == "Ravi Menon" and lead.review_reason == "note only"


def test_visitor_gives_their_details_in_one_message_then_says_what_they_need(store, sent, monkeypatch):
    monkeypatch.setattr(flows, "requirement_read", lambda text: '{"name": "Anil Kumar", "email": "Anil@GVT.org", "org": "Green Valley Trust", "organisation_type": "SCHOOL_CHAIN", "city": "Pune", "state": "Maharashtra"}')
    say(VISITOR, "Share my requirement")
    assert last(sent)[0] == flows.DETAILS_ASK and last(sent)[1] == []
    say(VISITOR, "Anil Kumar, Green Valley Trust, Pune Maharashtra, anil@gvt.org")
    assert last(sent)[0] == flows.NEED_ASK and store.list_leads() == []  # the need is asked in its own message, nothing is saved yet
    say(VISITOR, "STEM labs for 12 schools")
    assert last(sent)[0].startswith("Thanks Anil.")
    lead = store.list_leads()[0]
    assert (lead.name, lead.org, lead.organisation_type, lead.city, lead.state, lead.schools_count) == ("Anil Kumar", "Green Valley Trust", "SCHOOL_CHAIN", "Pune", "Maharashtra", "12")
    assert lead.email == "anil@gvt.org"
    assert lead.phone == "+919811111111" and lead.captured_by == "" and store.get_session(VISITOR) is None
    assert [f["body"] for f in store.list_feedback(lead.id)] == ["STEM labs for 12 schools"]


def test_a_visitor_who_already_said_what_they_need_is_not_asked_again(store, sent):
    say(VISITOR, "Share my requirement")
    say(VISITOR, "Name: Anil Kumar\nOrganisation: Green Valley Trust\nNeed: STEM labs")
    assert last(sent)[0].startswith("Thanks Anil.") and store.list_leads()[0].interest == "STEM labs"


def test_missing_name_or_need_is_asked_for_and_nothing_else(store, sent, monkeypatch):
    monkeypatch.setattr(flows, "requirement_read", lambda text: '{"org": "Green Valley Trust", "interest": "STEM labs"}')
    say(VISITOR, "Share my requirement")
    say(VISITOR, "Green Valley Trust, STEM labs")
    assert last(sent)[0] == "What is your name?"
    say(VISITOR, "Anil Kumar")
    assert last(sent)[0].startswith("Thanks Anil.")
    lead = store.list_leads()[0]
    assert (lead.name, lead.org, lead.interest, lead.email) == ("Anil Kumar", "Green Valley Trust", "STEM labs", "")
    monkeypatch.setattr(flows, "requirement_read", lambda text: '{"name": "Ravi Menon"}')
    other = "whatsapp:+919811111112"  # a number we do not hold yet
    say(other, "Share my requirement")
    say(other, "I am Ravi Menon")
    assert last(sent)[0] == flows.NEED_ASK
    say(other, "Teacher training")
    assert store.list_leads()[0].interest == "Teacher training" and last(sent)[0].startswith("Thanks Ravi.")


def test_details_are_understood_without_the_reading_service(store, sent):
    say(VISITOR, "Share my requirement")
    say(VISITOR, "Name: Anil Kumar\nEmail: anil@gvt.org\nCity: Pune\nNeed: STEM labs")
    lead = store.list_leads()[0]
    assert (lead.name, lead.email, lead.city, lead.interest) == ("Anil Kumar", "anil@gvt.org", "Pune", "STEM labs")
    other = "whatsapp:+919811111112"
    say(other, "Share my requirement")
    say(other, "labs please, mail me at x@y.org")  # a plain sentence: kept as the need, the email is still found
    assert last(sent)[0] == "What is your name?"
    say(other, "Rao")
    assert store.list_leads()[0].email == "x@y.org" and "labs please" in store.list_leads()[0].interest


def test_a_reply_to_the_follow_up_lands_on_the_scanned_lead(store, sent):
    say(STAFF, "Contact form")
    say(STAFF, "", photo("card"))
    say(STAFF, "DONE")
    save_scan(STAFF)
    scanned = store.list_leads()[0]
    number = "+919845011111"  # CARD's phone, so the visitor replies from the number on the card
    store.claim_followup(number, scanned.id)
    visitor = f"whatsapp:{number}"
    event = store.live_event()
    store.add_brochure(event["id"], "TiQer", "https://x/tiqer.pdf")
    say(visitor, "Download brochure")
    say(visitor, "TiQer")
    say(visitor, "Share my requirement")
    assert last(sent)[0] == f"Thanks Asha. {flows.NEED_ASK}"  # a lead we already hold is not asked for name, email or organisation again
    say(visitor, "STEM labs for 12 schools")
    leads = store.list_leads()
    assert len(leads) == 1 and leads[0].id == scanned.id
    assert "TiQer" in leads[0].interest and "STEM labs for 12 schools" in leads[0].interest
    assert leads[0].name == "Asha Rao" and leads[0].captured_by == "Test Admin"
    assert "STEM labs for 12 schools" in [f["body"] for f in store.list_feedback(scanned.id)]
    visitor_chat = store.chat_with(number, scanned.id)
    assert {row["direction"] for row in visitor_chat} == {"in", "out"}  # they asked, the bot answered
    assert any(row["direction"] == "in" and row["body"] == "STEM labs for 12 schools" for row in visitor_chat)
    assert any(row["direction"] == "out" and row["body"].startswith("Thanks Asha.") for row in visitor_chat)
    team_chat = store.chat_with("+919800000001", scanned.id)
    assert any(row["direction"] == "out" for row in team_chat) and not any(row["body"] == "STEM labs for 12 schools" for row in team_chat)  # two separate chats
    page = app.test_client().get(f"/leads/{scanned.id}").data.decode()
    assert "Team chat" in page and "Visitor chat" in page and "STEM labs for 12 schools" in page
    assert store.reply_flags().keys() == {scanned.id}  # they texted back: it is flagged until someone answers
    assert "This visitor texted back" in page and "Texted back" in app.test_client().get("/").data.decode()
    from conftest import csrf
    client = app.test_client()
    client.post(f"/leads/{scanned.id}/replied", data={"csrf": csrf(client)})
    assert store.reply_flags() == {}
    say(STAFF, "menu")  # the team chatting is not a visitor texting back
    assert store.reply_flags() == {}


def test_visitor_brochure_and_feedback(store, sent, monkeypatch):
    event = store.live_event()
    for row in store.list_brochures(event["id"]):
        store.set_brochure_active(row["id"], False)
    store.add_brochure(event["id"], "TiQer", "https://x/tiqer.pdf")
    say(VISITOR, "Download brochure")
    assert last(sent)[1] == ["TiQer"]
    say(VISITOR, "TiQer")
    assert "https://x/tiqer.pdf" in last(sent)[0]
    say(VISITOR, "Feedback / voice note")
    say(VISITOR, "Really useful demo stall")
    say(VISITOR, "", [("https://media.bird.com/fb", "audio/ogg")])
    lead = store.list_leads()[0]
    assert "TiQer" in lead.interest and lead.feedback_notes == "Really useful demo stall" and lead.audio_transcript == "heard: call me"


def test_tapping_the_menu_inside_a_visitor_flow_switches_flow(store, sent):
    say(VISITOR, "Share my requirement")
    say(VISITOR, "Feedback / voice note")
    assert store.get_session(VISITOR)["flow"] == "feedback"


def test_deactivated_staff_get_the_visitor_menu_and_lose_their_scan(store, sent, admin):
    other = store.get_user(flows.auth.add_user(store, "Ravi Kumar", "9845000001", "", "long-enough-pw"))
    number = "whatsapp:+919845000001"
    say(number, "Other docs")
    store.set_user_active(other["id"], False)
    say(number, "DONE")
    assert last(sent)[1][0] == "Download brochure"


def test_slash_commands_are_for_staff_only(sent):
    say(STAFF, "/summary")
    assert sent[-1][1].startswith("Footfall summary")
    say(VISITOR, "/summary")
    assert not sent[-1][1].startswith("Footfall summary")
    say(STAFF, "/followups")
    assert sent[-1][1].startswith("Unknown command")


def test_bird_message_bodies():
    assert bird.message_body("hi") == {"type": "text", "text": {"text": "hi"}}
    buttons = bird.message_body("Pick", [("Save", ""), ("Edit", "")])
    assert buttons["text"]["actions"] == [{"type": "reply", "reply": {"text": "Save"}}, {"type": "reply", "reply": {"text": "Edit"}}]
    listing = bird.message_body("Pick", [("School", "A single school")], as_list=True)
    assert listing["type"] == "list"
    assert listing["list"]["items"] == [{"title": "Choose an option", "actions": [{"type": "postback", "postback": {"text": "School", "payload": "School", "description": "A single school"}}]}]


def test_a_failed_read_is_reported_as_a_failure_not_a_summary(monkeypatch):
    monkeypatch.setattr(flows.blobstore, "download", lambda config, key: (_ for _ in ()).throw(RuntimeError("bucket down")))
    result = real_read_documents(flows.DidacConfig(), [{"key": "k", "ct": "image/jpeg"}], "document")
    assert result["failed"] == "error" and result["fields"] == {} and result["reason"].startswith("unexpected error")


def test_voice_note_with_no_menu_choice_goes_to_the_last_lead(store, sent):
    lead = store.create_lead(flows.Lead(from_number=STAFF, name="Meera"))
    say(STAFF, "", [("https://media.bird.com/v2", "audio/ogg")])
    assert store.get_lead(lead.id).audio_transcript == "heard: call me"
    assert f"Added to #{lead.id}" in last(sent)[0]


def test_event_badge_is_its_own_type_and_flags_a_missing_qr(store, sent, fake_io):
    fake_io["result"] = {"fields": {"name": "Nisha Rao", "org": "Expo Org", "qr_page_text": "EXB0987"}, "check": []}
    say(STAFF, "Event badge / QR")
    assert "QR code in view" in last(sent)[0]
    say(STAFF, "", photo("badge"))
    say(STAFF, "DONE")
    assert fake_io["calls"] == [(1, "badge")] and "QR text: EXB0987" in last(sent)[0]
    save_scan(STAFF)
    lead = store.list_leads()[0]
    assert lead.doc_type == "badge" and lead.qr_page_text == "EXB0987"
    assert "Send the next event badge / QR" in last(sent)[0]
    assert "Event badge / QR · 1" in app.test_client().get("/dashboard?type=badge").data.decode()


def test_badge_without_a_decodable_qr_gets_a_check(monkeypatch):
    monkeypatch.setattr(flows.blobstore, "download", lambda config, key: b"x")
    monkeypatch.setattr(flows, "vision_read", lambda paths, kind, products=(): '{"name": "Nisha Rao", "org": "Expo Org"}')
    monkeypatch.setattr(flows, "append_qr_details", lambda path, text: "")
    badge = real_read_documents(flows.DidacConfig(), [{"key": "k", "ct": "image/jpeg"}], "badge")
    assert badge["fields"]["name"] == "Nisha Rao" and "QR code could not be scanned" in badge["check"][0]
    assert real_read_documents(flows.DidacConfig(), [{"key": "k", "ct": "image/jpeg"}], "document")["check"] == []


def test_lead_page_shows_texts_kept_only_on_the_lead(store):
    from didac_app import ui

    lead = store.create_lead(flows.Lead(from_number=VISITOR, text_notes="Wants a callback", raw_message="New lead\nName: Asha\nOrg: Sunrise"))
    store.add_feedback(VISITOR, "Wants a callback; thanks", lead.id, feedback_type="text_message")
    texts = [item["text"] for item in ui.lead_items(lead, store, {}) if item["kind"] == "text"]
    assert texts == ["Wants a callback; thanks", "Name: Asha\nOrg: Sunrise"]  # the callback text is not repeated; the typed lead is added
    page = app.test_client().get(f"/leads/{lead.id}").data.decode()
    assert "Name: Asha" in page


def test_staff_typed_lead_is_kept_as_a_text_item(store, sent):
    say(STAFF, "New lead\nName: Ravi\nOrg: Expo School")
    lead = store.list_leads()[0]
    assert [f["body"] for f in store.list_feedback(lead.id)] == ["New lead\nName: Ravi\nOrg: Expo School"]


def test_gallery_filters_team_and_visitor_leads(store):
    store.create_lead(flows.Lead(from_number=STAFF, name="Team Capture", doc_type="form"))
    store.create_lead(flows.Lead(from_number=VISITOR, name="Visitor Person", doc_type="form"))
    client = app.test_client()
    everyone = client.get("/dashboard?type=forms").data.decode()
    team = client.get("/dashboard?type=forms&who=team").data.decode()
    visitors = client.get("/dashboard?type=forms&who=visitors").data.decode()
    assert "Team Capture" in everyone and "Visitor Person" in everyone
    assert "Team Capture" in team and "Visitor Person" not in team
    assert "Visitor Person" in visitors and "Team Capture" not in visitors


def test_export_includes_incomplete_leads_and_says_what_is_missing(store):
    store.create_lead(flows.Lead(name="No Org Person"))
    client = app.test_client()
    page = client.get("/export").data.decode()
    assert "<b>1</b> lead in the file" in page and "1 without an organisation name" in page
    assert b"No" in client.get("/export/orbit.csv").data


def test_unknown_field_doubts_are_not_checks():
    from didac_app.flows import NOT_ON_DOCUMENT
    for noise in ("udise_code unknown", "district not printed", "curriculum missing", "budget N/A", "qr_url unreadable (QR content not decoded)"):
        assert NOT_ON_DOCUMENT.search(noise)
    for real in ("phone digits unclear", "district unclear (Basavanagudi is a locality)"):
        assert not NOT_ON_DOCUMENT.search(real)


def test_form_with_a_visiting_card_is_one_read_and_one_lead(store, sent, fake_io):
    fake_io["result"] = {"fields": {"name": "Meera Iyer", "org": "Bright School", "role": "Principal", "email": "meera@bright.edu"}, "check": []}
    say(STAFF, "Contact form")
    for name in ("form-p1", "form-p2", "card"):
        say(STAFF, "", photo(name))
    say(STAFF, "DONE")
    assert fake_io["calls"] == [(3, "form")]  # form pages and the card go through one read
    save_scan(STAFF)
    leads = store.list_leads()
    assert len(leads) == 1 and leads[0].doc_type == "form" and leads[0].email == "meera@bright.edu"
    assert len(store.list_media(leads[0].id)) == 3


def test_form_read_merges_card_details_and_the_prompt_asks_for_it(monkeypatch):
    from didac_app import openai_services

    assert "visiting card" in openai_services.FORM_PROMPT and "the form wins" in openai_services.FORM_PROMPT
    seen = {}
    monkeypatch.setattr(flows.blobstore, "download", lambda config, key: b"x")
    monkeypatch.setattr(flows, "append_qr_details", lambda path, text: "")
    monkeypatch.setattr(flows, "vision_read", lambda paths, kind, products=(): seen.update(n=len(paths), kind=kind) or '{"name": "Meera Iyer", "org": "Bright School", "role": "Principal", "email": "meera@bright.edu", "remarks": "call Friday"}')
    result = real_read_documents(flows.DidacConfig(), [{"key": k, "ct": "image/jpeg"} for k in ("form", "card")], "form")
    assert seen == {"n": 2, "kind": "form"}
    assert result["fields"]["role"] == "Principal" and result["fields"]["email"] == "meera@bright.edu"
    assert result["fields"]["document_remarks"] == "call Friday" and "notes" not in result["fields"]


def test_one_filter_controls_who_and_priority(store, sent):
    store.create_lead(flows.Lead(name="Hot Lead", priority="High", captured_by="Test Admin"))
    store.create_lead(flows.Lead(name="Cold Visitor", priority="Low"))
    store.create_lead(flows.Lead(name="Open Visitor"))
    client = app.test_client()

    def names(query):
        page = client.get(f"/dashboard?{query}").data.decode()
        return {n for n in ("Hot Lead", "Cold Visitor", "Open Visitor") if n in page}

    page = client.get("/dashboard").data.decode()
    assert 'chip high">High' in page and ">Not set<" in page
    assert names("") == {"Hot Lead", "Cold Visitor", "Open Visitor"}
    assert names("prio=High") == {"Hot Lead"}
    assert names("prio=none") == {"Open Visitor"}
    assert names("who=visitors") == {"Cold Visitor", "Open Visitor"}
    assert names("who=visitors&prio=Low") == {"Cold Visitor"}
    assert names("prio=bogus") == {"Hot Lead", "Cold Visitor", "Open Visitor"}


def test_photo_rotation_is_saved_per_photo(store, sent):
    from conftest import csrf

    lead = store.create_lead(flows.Lead(name="Rotated"))
    media_id = store.add_media(lead.id, "https://x/y.jpg", "image/jpeg", "k/y.jpg")
    client = app.test_client()
    turn = lambda direction: client.post(f"/media/{media_id}/rotate", data={"csrf": csrf(client), "dir": direction}).get_json()["rotation"]
    assert [turn("right"), turn("right"), turn("left"), turn("left"), turn("left")] == [90, 180, 90, 0, 270]
    page = client.get(f"/leads/{lead.id}").data.decode()
    assert 'data-rot="270"' in page
    assert client.post("/media/99999/rotate", data={"csrf": csrf(client)}).status_code == 404


def test_team_chat_leaves_out_exchanges_sent_for_another_lead(store):
    """A note or voice note sent for the previous lead arrives after it was saved, so it falls in the next lead's stretch of the chat."""
    from datetime import datetime, timedelta

    number = "whatsapp:+919800000002"
    first = store.create_lead(flows.Lead(name="Rakesh", from_number=number))
    store.add_inbound_event(number, "note for Rakesh", 0, [], {}, message_id="m1")
    store.add_inbound_event(number, "Other docs", 0, [], {}, message_id="m2")
    second = store.create_lead(flows.Lead(name="Prateek", from_number=number))
    with store.connect() as conn:
        conn.execute("UPDATE inbound_events SET lead_ids=%s WHERE body='note for Rakesh'", (str(first.id),))
        conn.execute("UPDATE leads SET created_at=%s WHERE id=%s", ((datetime.now().astimezone() - timedelta(minutes=5)).isoformat(), first.id))
    store.log_outbound(number, "Noted for Rakesh", [first.id])
    store.log_outbound(number, "Send the next document", [])
    since = datetime.fromisoformat(store.previous_lead_time(number, second.id))
    rows = store.chat_with(number, second.id, since, datetime.now().astimezone() + timedelta(minutes=1))
    bodies = [row["body"] for row in rows]
    assert "Other docs" in bodies and "Send the next document" in bodies
    assert "note for Rakesh" not in bodies and "Noted for Rakesh" not in bodies
    assert "note for Rakesh" in [row["body"] for row in store.chat_with(number, first.id, since - timedelta(hours=1), datetime.now().astimezone() + timedelta(minutes=1))]


def test_same_sitting_stops_at_a_long_pause_but_keeps_notes_after_the_save():
    from datetime import UTC, datetime, timedelta

    from didac_app.ui import same_sitting

    saved = datetime(2026, 11, 18, 4, 40, tzinfo=UTC)
    row = lambda body, at: {"body": body, "created_at": at.replace(tzinfo=None).isoformat(sep=" ")}  # the database stores naive UTC text
    rows = [row("old test", saved - timedelta(hours=19)), row("Hi", saved - timedelta(minutes=3)), row("DONE", saved - timedelta(seconds=20)), row("note", saved + timedelta(minutes=2))]
    assert [r["body"] for r in same_sitting(rows, saved)] == ["Hi", "DONE", "note"]


def test_each_scan_shows_only_the_messages_of_its_own_conversation(store, sent, fake_io):
    from didac_app.ui import lead_chats

    def scan(marker, fields):
        fake_io["result"] = {"fields": fields, "check": []}
        say(STAFF, marker)
        say(STAFF, "Other docs")
        say(STAFF, "", photo("p"))
        say(STAFF, "DONE")
        save_scan(STAFF)
        return max(store.list_leads(), key=lambda lead: lead.id)

    def team_chat(lead):
        return " | ".join(row["body"] or "" for row in lead_chats(store, lead, {})[0]["rows"])

    first = scan("marker-A", {"name": "Rakesh Rao", "org": "IDFC", "phone": "6361790365"})
    say(STAFF, "late note for A")  # arrives after A was saved and starts the next conversation
    second = scan("marker-B", {"name": "Prateek Kaul", "org": "Gift Abled", "phone": "9845066661"})
    assert store.lead_convo(first.id) and store.lead_convo(first.id) != store.lead_convo(second.id)
    assert "marker-A" in team_chat(first) and "marker-B" not in team_chat(first)
    assert "marker-B" in team_chat(second) and "marker-A" not in team_chat(second)


def test_org_only_back_of_a_card_is_folded_into_its_front():
    front = flows.lead_fields({"name": "Bijit Roy", "org": "One Billion Lives Foundation (OBLF)", "phone": "7503216682", "email": "ceo@oblf.org", "photos": [1]})
    back = flows.lead_fields({"name": "One Billion Lives Foundation", "org": "One Billion Lives Foundation", "phone": "8792977628", "notes": "Chandapura 560099", "photos": [2]})
    (card,) = flows.merge_org_backs([front, back])
    assert card["fields"]["name"] == "Bijit Roy" and card["fields"]["phone"] == "7503216682"
    assert "Other phone: 8792977628" in card["fields"]["document_remarks"] and "Chandapura" in card["fields"]["document_remarks"] and card["photos"] == [1, 2]
    other = flows.lead_fields({"name": "Asha Rao", "org": "ABC School", "photos": [2]})
    assert len(flows.merge_org_backs([front, other])) == 2  # a different organisation stays its own lead


def test_cancel_at_the_summary_drops_the_scan_without_saving(store, sent):
    say(STAFF, "Other docs")
    say(STAFF, "", photo("front"))
    say(STAFF, "done")
    assert last(sent)[1][-1] == "Cancel"
    say(STAFF, "Cancel")
    assert last(sent)[0].startswith("Cancelled") and store.list_leads() == [] and store.get_session(STAFF) is None


def test_lead_owner_written_on_the_form_is_matched_to_the_team(store, sent, fake_io):
    flows.auth.add_user(store, "Magesh Kumar AP", "9845000002", "", "long-enough-pw")
    assert flows.team_owner(store, "Magesh") == "Magesh Kumar AP" and flows.team_owner(store, "magesh kumar") == "Magesh Kumar AP"
    assert flows.team_owner(store, "Zorba") == flows.NOT_LISTED and flows.team_owner(store, "  ") == ""
    fake_io["result"] = {"fields": {**CARD["fields"], "lead_owner": "Magesh"}, "check": []}
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "done")
    assert "Lead owner: Magesh Kumar AP" in last(sent)[0]
    save_scan(STAFF)
    assert store.list_leads()[0].lead_owner == "Magesh Kumar AP"


def test_unknown_lead_owner_is_tagged_not_listed_and_none_stays_empty(store, sent, fake_io):
    fake_io["result"] = {"fields": {**CARD["fields"], "lead_owner": "Zorba"}, "check": []}
    say(STAFF, "Contact form")
    say(STAFF, "", photo("form"))
    say(STAFF, "done")
    text = last(sent)[0]
    assert f"Lead owner: {flows.NOT_LISTED}" in text and "lead owner written as Zorba" in text
    say(STAFF, "Retake")
    fake_io["result"] = CARD
    say(STAFF, "", photo("form2"))
    say(STAFF, "done")
    assert "Lead owner: (blank)" in last(sent)[0]  # shown even when empty, so staff see they can add one with Edit
    say(STAFF, "Edit")
    assert "Lead owner: Magesh" in last(sent)[0]


def test_visitor_schedules_an_online_demo_with_a_date(store, sent):
    say(VISITOR, "Schedule a demo")
    assert last(sent) == ("Would you like the demo online or offline?", ["Online", "Offline"])
    say(VISITOR, "Online")
    assert "DD/MM/YYYY" in last(sent)[0]
    say(VISITOR, "next friday")
    assert last(sent)[0].startswith("I could not read that date")
    say(VISITOR, "31/02/2099")
    assert last(sent)[0].startswith("I could not read that date")
    say(VISITOR, "01/01/2020")
    assert last(sent)[0].startswith("That date has passed")
    say(VISITOR, "5/12/2099")
    assert "online demo for 05/12/2099" in last(sent)[0] and store.get_session(VISITOR) is None
    lead = store.list_leads()[0]
    assert lead.demo_interest == "Online, 05/12/2099" and [f["body"] for f in store.list_feedback(lead.id)] == ["Demo requested: Online, 05/12/2099"]


def test_visitor_schedules_an_offline_demo_with_date_and_location(store, sent):
    say(VISITOR, "Schedule a demo")
    say(VISITOR, "maybe")
    assert last(sent)[1] == ["Online", "Offline"]
    say(VISITOR, "Offline")
    say(VISITOR, "05/12/2099, Greenfield School, Pune")
    assert "offline demo for 05/12/2099 at Greenfield School, Pune" in last(sent)[0]
    assert store.list_leads()[0].demo_interest == "Offline, 05/12/2099, Greenfield School, Pune"


def test_offline_demo_asks_for_the_location_when_only_a_date_came(store, sent):
    say(VISITOR, "Schedule a demo")
    say(VISITOR, "Offline")
    say(VISITOR, "05/12/2099")
    assert last(sent)[0] == "Where should the demo be? Type the location."
    say(VISITOR, "Our Pune office")
    assert store.list_leads()[0].demo_interest == "Offline, 05/12/2099, Our Pune office"


def test_demo_goes_on_the_lead_we_already_hold(store, sent):
    say(VISITOR, "Share my requirement")
    say(VISITOR, "Name: Anil Kumar\nNeed: STEM labs")
    say(VISITOR, "Schedule a demo")
    say(VISITOR, "Online")
    say(VISITOR, "05/12/2099")
    leads = store.list_leads()
    assert len(leads) == 1 and leads[0].interest == "STEM labs" and leads[0].demo_interest == "Online, 05/12/2099"


def test_note_can_go_to_any_lead_of_the_event_picked_from_one_message(store, sent):
    leads = [store.create_lead(flows.Lead(from_number=STAFF if n % 2 else "whatsapp:+919800000099", name=f"Person {n}", org="Bright School" if n == 2 else "")) for n in range(1, 11)]
    say(STAFF, "Add a note")
    text, options = last(sent)
    assert options == [] and text.splitlines()[2:4] == ["#10 Person 10", "#9 Person 9"] and "#2 Person 2 · Bright School" in text and text.endswith("#1 Person 1")  # everyone's leads in one message
    say(STAFF, "#2")  # a colleague's lead
    say(STAFF, "Wants the lab demo")
    assert store.get_lead(leads[1].id).text_notes == "Wants the lab demo"
    say(STAFF, "menu")
    say(STAFF, "Add a note")
    say(STAFF, "9")  # a bare number works too
    say(STAFF, "Call back Friday")
    assert store.get_lead(leads[8].id).text_notes == "Call back Friday"
    say(STAFF, "menu")
    say(STAFF, "Add a note")
    say(STAFF, "4000")
    assert "could not find that lead" in last(sent)[0]
    say(STAFF, "new")
    assert "name or phone number" in last(sent)[0]


def test_a_long_lead_list_for_a_note_still_fits_one_message(store, sent):
    for n in range(300):
        store.create_lead(flows.Lead(from_number=STAFF, name=f"A Rather Long Visitor Name {n}", org="An Equally Long Organisation Name"))
    say(STAFF, "Add a note")
    text = last(sent)[0]
    assert len(text) < 4096 and "older. Type any lead number." in text and "#300 " in text


def test_lead_owner_label_written_on_the_form_is_dropped():
    assert flows.lead_fields({"name": "Asha Rao", "lead_owner": "Lead owner: Magesh"})["fields"]["lead_owner"] == "Magesh"
    assert flows.lead_fields({"name": "Asha Rao", "lead_owner": "LEAD OWNER - Magesh"})["fields"]["lead_owner"] == "Magesh"
    assert flows.lead_fields({"name": "Asha Rao", "lead_owner": "LO: Magesh"})["fields"]["lead_owner"] == "Magesh"
    assert flows.lead_fields({"name": "Asha Rao", "lead_owner": "L.O.- Magesh"})["fields"]["lead_owner"] == "Magesh"
    assert flows.lead_fields({"name": "Asha Rao", "lead_owner": "Lokesh"})["fields"]["lead_owner"] == "Lokesh"  # a name that starts with Lo is not a label
    assert "lead_owner" not in flows.lead_fields({"name": "Asha Rao", "lead_owner": "Lead owner:"})["fields"]


def test_a_known_lead_with_no_interest_yet_can_reply_with_what_they_need(store, sent):
    known = store.create_lead(flows.Lead(name="Meera Nair", org="Greenfield School", phone="+919811111111", captured_by="Test Admin"))
    say(VISITOR, "Share my requirement")
    assert last(sent)[0] == f"Thanks Meera. {flows.NEED_ASK}"
    say(VISITOR, "Science lab for 20 schools")
    assert last(sent)[0].startswith("Thanks Meera.") and len(store.list_leads()) == 1
    assert store.get_lead(known.id).interest == "Science lab for 20 schools"


def test_a_name_that_is_just_the_lead_owner_is_not_kept_as_the_visitor():
    result = flows.lead_fields({"name": "Abhishek", "org": "EDUBIZ Networks", "lead_owner": "Abhishek"})
    assert "name" not in result["fields"] and result["fields"]["lead_owner"] == "Abhishek" and "name was not read" in result["check"][0]
    assert flows.lead_fields({"name": "Srijan Saha", "org": "EDUBIZ", "lead_owner": "Abhishek"})["fields"]["name"] == "Srijan Saha"


def test_state_is_split_from_the_city_and_a_city_is_never_left_in_the_state():
    from didac_app.places import tidy

    assert tidy("Bangalore Karnataka") == ("Bangalore", "Karnataka", "")
    assert tidy("Bengaluru \nKarnataka") == ("Bengaluru", "Karnataka", "")
    assert tidy("Mumbai, Maharashtra") == ("Mumbai", "Maharashtra", "")
    assert tidy("Gautam Buddha Nagar", "U.P.") == ("Gautam Buddha Nagar", "Uttar Pradesh", "")
    assert tidy("", "Bengaluru") == ("Bengaluru", "", "")
    assert tidy("Bengaluru", "Bengaluru Karnataka") == ("Bengaluru", "Karnataka", "")
    assert tidy("Hyderabad", "Telengana") == ("Hyderabad", "Telangana", "")
    assert tidy("Dhar - Indore") == ("Dhar - Indore", "", "")  # two cities stay as written
    assert tidy("Old Goa") == ("Old Goa", "", "")  # not a state at the end
    assert tidy("Delhi") == ("Delhi", "Delhi", "")


def test_a_scanned_lead_gets_its_city_and_state_apart():
    doc = flows.lead_fields({"name": "Madhu", "city": "Bengaluru\nKarnataka"})
    assert (doc["fields"]["city"], doc["fields"]["state"]) == ("Bengaluru", "Karnataka")


def test_form_fields_products_and_demo_are_kept_in_their_own_fields():
    listed = ["SIA", "TiQer", "PlayLab", "Xperimentor", "Math Max"]
    doc = flows.lead_fields({"name": "Asha Rao", "demo": "Yes, 2nd week of December", "workshop": "Yes", "students": "450", "remarks": "likes tiqer and robotics kits",
                             "products": ["Tiqer", "math max"], "other_products": ["Robotics kit"]}, products=listed)["fields"]
    assert doc["products"] == "TiQer; Math Max" and doc["demo_interest"] == "Yes, 2nd week of December" and doc["workshop"] == "Yes" and doc["students"] == "450"
    assert doc["document_remarks"] == "likes tiqer and robotics kits; Other products: Robotics kit" and "interest" not in doc


def test_the_product_list_is_seeded_and_admin_managed(store):
    assert [row["label"] for row in store.list_products()] == ["SIA", "TiQer", "PlayLab", "Xperimentor", "Math Max"]
    assert store.add_product("Robotics Kit") and not store.add_product("robotics kit".title()) and not store.add_product("SIA")
    row = store.list_products()[-1]
    assert store.rename_product(row["id"], "Robo Kit") and not store.rename_product(row["id"], "SIA")
    store.delete_product(row["id"])
    assert len(store.list_products()) == 5


def test_a_product_named_in_the_remarks_is_listed_even_when_the_reader_missed_it():
    doc = flows.lead_fields({"name": "Asha Rao", "remarks": "Wants SIA for grade 8", "products": []}, products=["SIA", "TiQer"])["fields"]
    assert doc["products"] == "SIA"


REAL_CLASSIFY = flows.classify_document  # conftest swaps the name for every test; this keeps the real one


def test_classify_document_returns_only_a_known_key_and_never_raises(monkeypatch):
    types = [{"key": "form", "label": "Contact form", "hint": "", "reader": "form"}, {"key": "badge", "label": "Badge", "hint": "", "reader": "badge"}]
    monkeypatch.setattr(flows.blobstore, "download", lambda config, key: b"x")
    photo_ = {"key": "k/a.jpg", "ct": "image/jpeg"}
    for answer, expected in (("badge", "badge"), ("none", "none"), ("a brochure", "")):
        monkeypatch.setattr(flows, "vision_classify", lambda image, options, answer=answer: answer)
        assert REAL_CLASSIFY(None, photo_, types) == expected
    monkeypatch.setattr(flows, "vision_classify", lambda image, options: (_ for _ in ()).throw(RuntimeError("down")))
    assert REAL_CLASSIFY(None, photo_, types) == ""


def test_a_photo_captioned_visitor_meet_is_kept_with_the_event_photos_and_never_read(store, sent, fake_io):
    say(STAFF, "Visitor Meet – DIDAC 2026\nName: Asha Rao\nSchool: Sunrise", photo("meet"))
    assert store.list_leads() == [] and fake_io["calls"] == []
    shots = store.list_event_photos(store.live_event()["id"])
    assert len(shots) == 1 and shots[0]["caption"].startswith("Visitor Meet") and shots[0]["uploaded_by"] == "Test Admin"
    assert last(sent)[0].endswith("saved to " + store.live_event()["name"] + ".")


def test_a_card_with_two_phone_numbers_keeps_the_first_mobile_and_notes_the_other():
    fields = flows.lead_fields({"name": "Asha Rao", "phone": "+91 99440 04169, 94428 84169", "email": "a@b.in"})["fields"]
    assert fields["phone"] == "+91 99440 04169" and "Other phone: 94428 84169" in fields["document_remarks"]
    landline = flows.lead_fields({"name": "Asha Rao", "phone": "080 2860 3163 / 98450 11111"})["fields"]
    assert landline["phone"] == "98450 11111" and "Other phone: 080 2860 3163" in landline["document_remarks"]
    assert flows.lead_fields({"name": "Asha Rao", "phone": "98450 11111"})["fields"]["phone"] == "98450 11111"


def test_the_address_from_a_card_is_its_own_field_not_a_note():
    out = flows.lead_fields({"name": "Rahul J", "phone": "98450 11111", "address": "Annapoorna Nivas, Plot No. 3682, Ramteerth Nagar", "city": "Belagavi", "state": "Karnataka", "pincode": "590016"})["fields"]
    assert out["address"] == "Annapoorna Nivas, Plot No. 3682, Ramteerth Nagar" and out["city"] == "Belagavi" and "Annapoorna" not in out.get("notes", "")


def test_a_stray_quote_after_the_handwritten_student_count_is_dropped():
    assert flows.lead_fields({"name": "Asha", "phone": "98450 11111", "students": "450'"})["fields"]["students"] == "450"
