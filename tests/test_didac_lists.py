"""The long lists: pages with numbers, the event filter, whole-row links, event photos, who the follow-up is going to."""
import re

from conftest import csrf, get_or_create_user
from didac_app import blobstore, flows, followup
from didac_app.models import NOT_SCANNED
from didac_app.pager import paginate
from didac_app.server import app


def test_paginate_shows_the_right_slice_and_numbers_with_gaps():
    page = paginate(list(range(312)), page=5, per=25)
    assert (page["pages"], page["first"], page["last"], page["total"]) == (13, 101, 125, 312)
    assert page["numbers"] == [1, None, 4, 5, 6, None, 13] and page["items"][0] == 100
    assert paginate([], 3)["pages"] == 1 and paginate([], 3)["first"] == 0
    assert paginate(list(range(5)), 99, 25)["page"] == 1 and paginate(list(range(30)), 1, 7)["per"] == 10  # a wild page or size falls back


def test_the_leads_list_shows_every_lead_a_page_at_a_time(store):
    for number in range(60):
        store.create_lead(flows.Lead(name=f"Person {number:02d}", phone=f"+9198000{number:05d}"))
    client = app.test_client()
    first = client.get("/dashboard").data.decode()
    assert "Showing 1–10 of 60" in first and "Person 59" in first and "Person 49" not in first  # newest first
    second = client.get("/dashboard?page=2").data.decode()
    assert "Showing 11–20 of 60" in second and "Person 49" in second and 'aria-current=page' in second
    assert "Showing 1–50 of 60" in client.get("/dashboard?per=50").data.decode()
    assert "Person 00" in client.get("/dashboard?page=6").data.decode()


def test_a_whole_row_is_one_link_to_the_lead(store):
    lead = store.create_lead(flows.Lead(name="Clickable Person", org="Some School"))
    html = app.test_client().get("/dashboard").data.decode()
    row = re.search(r'<a id="l%d" class="lead[^"]*" href="/leads/%d">(.*?)</a>' % (lead.id, lead.id), html, re.S)
    assert row and "Clickable Person" in row.group(1) and "Some School" in row.group(1) and "DIDAC 2026" in row.group(1)


def test_the_event_filter_defaults_to_the_live_event(store):
    first = store.live_event()
    store.create_lead(flows.Lead(name="At DIDAC"))
    second = store.create_event("Bett India 2027")
    store.start_event(second)
    store.create_lead(flows.Lead(name="At Bett"))
    client = app.test_client()
    live = client.get("/dashboard").data.decode()
    assert "At Bett" in live and "At DIDAC" not in live
    assert "At DIDAC" in client.get(f"/dashboard?event={first['id']}").data.decode()
    everything = client.get("/dashboard?event=all").data.decode()
    assert "At Bett" in everything and "At DIDAC" in everything


def test_type_tabs_come_from_the_events_document_types_and_a_check_filter_exists(store):
    store.create_lead(flows.Lead(name="Needs A Look", doc_type="form", review_reason="phone unclear"))
    store.create_lead(flows.Lead(name="All Fine", doc_type="form"))
    html = app.test_client().get("/dashboard").data.decode()
    assert "Contact form · 2" in html and "Other docs · 0" in html and "Only leads that need checking (1)" in html
    only = app.test_client().get("/dashboard?check=1").data.decode()
    assert "Needs A Look" in only and "All Fine" not in only


def test_event_photos_page_lists_them_and_serves_them_through_a_signed_link(store, monkeypatch):
    event = store.live_event()
    photo_id = store.add_event_photo(event["id"], "whatsapp:+919800000001", "Test Admin", "2026-11-16/x/a.jpg", "image/jpeg", "https://media/x")
    monkeypatch.setattr(blobstore, "signed_url", lambda config, key, expires_in=3600: f"https://bucket.example/{key}")
    client = app.test_client()
    page = client.get("/photos").data.decode()
    assert f"/event-photo/{photo_id}" in page and "Test Admin" in page and "Showing 1–1 of 1" in page
    assert client.get(f"/event-photo/{photo_id}").headers["Location"] == "https://bucket.example/2026-11-16/x/a.jpg"
    assert client.get("/event-photo/999").status_code == 404


def test_followup_says_who_is_waiting_who_is_skipped_and_why(store, admin):
    store.create_lead(flows.Lead(name="Gets It", phone="+919845011111"))
    store.create_lead(flows.Lead(name="Landline Lady", phone="+918023456789"))
    store.create_lead(flows.Lead(name="No Phone"))
    store.create_lead(flows.Lead(name="Unread", review_reason=NOT_SCANNED))
    store.create_lead(flows.Lead(name="Team Mate", phone=admin["phone"]))
    store.create_lead(flows.Lead(name="Said Stop", phone="+919845022222"))
    store.opt_out("+919845022222")
    waiting, skipped = followup.overview(store, flows.DidacConfig(followup_template_id="t"), store.live_event()["id"])
    assert [row["lead"].name for row in waiting] == ["Gets It"] and waiting[0]["next"]
    assert {row["lead"].name: row["why"] for row in skipped} == {"Landline Lady": "Landline", "No Phone": "No phone number", "Unread": "Not scanned", "Team Mate": "Team member", "Said Stop": "Replied STOP"}
    page = app.test_client().get("/followup").data.decode()
    assert "Will be sent · 1" in page and "Skipped · 5" in page and "Replied STOP" in page and "Next batch" in page


def test_export_filters_by_event_and_type_and_lists_every_row_in_pages(store):
    for number in range(30):
        store.create_lead(flows.Lead(name=f"Exporter {number:02d}", org=f"School {number:02d}", phone=f"+9198000{number:05d}", doc_type="form" if number % 2 else "other"))
    client = app.test_client()
    page = client.get("/export").data.decode()
    assert "Showing 1–10 of 30" in page and "Document type" in page
    assert "Showing 1–10 of 15" in client.get("/export?doc=form").data.decode()
    other = store.create_event("Bett India 2027")
    assert "No leads match these filters." in client.get(f"/export?event={other}").data.decode()
    assert client.get("/export/orbit.csv?doc=form").status_code == 200


def test_leads_list_and_lead_page_show_the_capture_date_with_the_time(store):
    from datetime import datetime

    from didac_app.ui import IST

    lead = store.create_lead(flows.Lead(name="Dated Person"))
    when = datetime.fromisoformat(lead.created_at).astimezone(IST)
    client = app.test_client()
    assert f"<b style=\"font-weight:600\">{when.strftime('%d %b')}</b><small>{when.strftime('%H:%M')}</small>" in client.get("/dashboard").data.decode()
    assert when.strftime("captured %d %b %Y, %H:%M") in client.get(f"/leads/{lead.id}").data.decode()


def test_lead_numbers_show_in_the_list_and_on_the_lead_page(store):
    lead = store.create_lead(flows.Lead(name="Numbered Person"))
    client = app.test_client()
    assert f"#{lead.id}</span> Numbered Person" in client.get("/dashboard").data.decode()
    assert f"#{lead.id}</small>" in client.get(f"/leads/{lead.id}").data.decode()


def test_lead_owner_is_a_column_in_the_leads_list(store):
    store.create_lead(flows.Lead(name="Owned Person", lead_owner="Magesh Kumar AP"))
    page = app.test_client().get("/dashboard").data.decode()
    assert "<span>Lead owner</span>" in page and "<span>Magesh Kumar AP</span>" in page


def test_the_admin_follow_up_report_counts_what_went_out_and_what_was_held_back(store, admin):
    store.create_lead(flows.Lead(name="Gets It", phone="+919845011111"))
    store.create_lead(flows.Lead(name="Half Number", phone="99024*****"))
    store.create_lead(flows.Lead(name="No Phone"))
    sent = store.create_lead(flows.Lead(name="Refused", phone="+919845033333"))
    store.claim_followup("+919845033333", sent.id)
    store.update_followup_status("+919845033333", "delivery_failed", "facebook: (code: 131049; title: not delivered)")
    page = app.test_client().get("/admin/followup").data.decode()
    assert "Number incomplete" in page and "No phone number" in page and "WhatsApp declined it" in page and "Not sent, by reason · 2" in page
    assert "When the number is corrected" in page


def test_the_admin_follow_up_report_has_a_row_for_every_lead(store, admin):
    store.create_lead(flows.Lead(name="Gets It", phone="+919845011111"))
    store.create_lead(flows.Lead(name="No Phone"))
    sent = store.create_lead(flows.Lead(name="Refused", phone="+919845033333"))
    store.claim_followup("+919845033333", sent.id)
    store.update_followup_status("+919845033333", "delivery_failed", "facebook: (code: 131026; title: x)")
    client = app.test_client()
    page = client.get("/admin/followup").data.decode()
    assert "Every lead" in page and "Number is not on WhatsApp" in page and "Waiting · 1" in page and "Failed · 1" in page
    only = client.get("/admin/followup?show=failed").data.decode()
    table = only.split('id="every"')[1].split("Failed after")[0]
    assert table.count('class="fr"') == 1 and "Refused" in table and "Captured" in table and "Sent " in table


def test_the_admin_follow_up_report_explains_states_on_hover_and_says_when_the_cap_is_reached(store, admin, monkeypatch):
    store.create_lead(flows.Lead(name="Half Number", phone="99024*****"))
    client = app.test_client()
    page = client.get("/admin/followup").data.decode()
    assert 'title="A number was read but it is not a full mobile number' in page and "Daily cap reached" not in page
    monkeypatch.setattr(store, "followups_last_day", lambda: 100)
    assert "Daily cap reached: 100 of 100" in client.get("/admin/followup").data.decode()


def test_leads_of_one_person_can_be_merged_into_one(store, admin):
    from didac_app.models import Lead
    first = store.create_lead(Lead(name="Gangineni Dhananjhay", phone="+919391319721", from_number="a", text_notes="Wants a demo"))
    second = store.create_lead(Lead(name="Dr. Gangineni D", org="Narayana Group", email="deanmba@narayanagroup.com", designation="Dean", phone="+919999999999", from_number="a", review_reason="possible duplicate of #1"))
    store.add_media(second.id, "http://u", "image/jpeg", "k/card.jpg", "")
    store.add_feedback("a", "Loved it", second.id)
    store.claim_followup("+919999999999", second.id)
    client = app.test_client()
    page = client.get(f"/leads/merge?ids={first.id},{second.id}").data.decode()
    assert "Merge 2 leads into one" in page and "deanmba@narayanagroup.com" in page and f'value="{second.id}" checked' in page  # the fuller lead is the default
    assert client.get(f"/leads/merge?ids={first.id}").status_code == 400 and client.get(f"/leads/merge?ids={first.id},999").status_code == 400
    done = client.post("/leads/merge", data={"csrf": csrf(client), "ids": f"{first.id},{second.id}", "keep": str(first.id)})
    assert done.status_code == 302
    kept = store.get_lead(first.id)
    assert store.get_lead(second.id) is None and kept.org == "Narayana Group" and kept.email == "deanmba@narayanagroup.com" and kept.phone == "+919391319721"
    assert "Also on #" in kept.system_notes and "+919999999999" in kept.system_notes and kept.text_notes == "Wants a demo" and kept.review_reason == ""
    assert len(store.list_media(first.id)) == 1 and [row["lead_id"] for row in store.list_followups() if row["phone"] == "+919999999999"] == [first.id]
    gallery = client.get("/dashboard").data.decode()
    assert "Select to merge" in gallery and 'class="sel"' in gallery


def test_the_leads_list_filters_by_who_created_the_lead_and_who_owns_it(store, admin):
    store.create_lead(flows.Lead(name="Made By Asha", captured_by="Asha", lead_owner="Ravi", from_number="a"))
    store.create_lead(flows.Lead(name="Made By Bina", captured_by="Bina", lead_owner="Ravi", from_number="b"))
    store.create_lead(flows.Lead(name="Nobody Owns", captured_by="Asha", from_number="a"))
    client = app.test_client()
    page = client.get("/dashboard").data.decode()
    assert 'id="fl-by"' in page and 'id="fl-owner"' in page and ">Ravi</option>" in page
    names = lambda html: [n for n in ("Made By Asha", "Made By Bina", "Nobody Owns") if n in html.split('class="grid"')[1]]
    assert names(client.get("/dashboard?by=Asha").data.decode()) == ["Made By Asha", "Nobody Owns"]
    assert names(client.get("/dashboard?owner=Ravi").data.decode()) == ["Made By Asha", "Made By Bina"]
    assert names(client.get("/dashboard?owner=none").data.decode()) == ["Nobody Owns"]
    assert names(client.get("/dashboard?by=Asha&owner=Ravi").data.decode()) == ["Made By Asha"]
    assert len(names(client.get("/dashboard?by=Nobody+Real").data.decode())) == 3  # an unknown name is ignored, not an empty list


def test_a_lead_page_returns_to_the_same_page_number_page_size_and_filters(store):
    for i in range(30):
        store.create_lead(flows.Lead(name=f"Person {i:02d}"))
    client = app.test_client()
    client.get("/dashboard?page=3&per=10&q=person")
    page = client.get("/leads/1").data.decode()
    assert 'href="/dashboard?page=3&amp;per=10&amp;q=person#l1"' in page and "All leads" in page  # and the row it left from is the landing spot
    assert 'id="l1"' in client.get("/dashboard?page=3&per=10&q=person").data.decode()
    assert client.post("/leads/1", data={"csrf": csrf(client), "name": "Person Edited", "export_checked": "Yes"}).status_code == 302
    assert 'href="/dashboard?page=3&amp;per=10&amp;q=person#l1"' in client.get("/leads/1").data.decode()  # saving does not lose the place
    assert client.post("/leads/1/delete", data={"csrf": csrf(client)}).headers["Location"].endswith("/dashboard?page=3&per=10&q=person")


def test_checked_for_export_turns_the_row_green_and_nothing_in_specific_is_a_product(store):
    lead = store.create_lead(flows.Lead(name="Greenable Person"))
    client = app.test_client()
    from didac_app.storage import DEFAULT_PRODUCTS

    assert "Nothing in specific" in DEFAULT_PRODUCTS  # a new install starts with it; an existing one gets the row added once
    client.post(f"/leads/{lead.id}", data={"csrf": csrf(client), "name": "Greenable Person", "export_checked": "Yes", "products": "Nothing in specific"})
    saved = store.get_lead(lead.id)
    assert saved.export_checked == "Yes" and saved.products == "Nothing in specific"
    assert re.search(r'class="lead\s+exp"[^>]*href="/leads/%d"' % lead.id, client.get("/dashboard").data.decode())
    client.post(f"/leads/{lead.id}", data={"csrf": csrf(client), "name": "Greenable Person"})  # unticked
    assert store.get_lead(lead.id).export_checked == ""


def test_export_for_campaign_has_only_checked_leads_one_row_per_mobile_number(store):
    def lead(name, phone, **kw):
        return store.create_lead(flows.Lead(name=name, phone=phone, export_checked="Yes", **kw))

    lead("Asha Rao", "+919845011111", email="Asha@Example.com")
    lead("", "+919845022222")  # no name: blank first name, the template falls back to its default
    lead("Same Phone Again", "+919845011111")
    lead("No Mobile", "")
    store.create_lead(flows.Lead(name="Not Checked", phone="+919845033333"))
    client = app.test_client()
    page = client.get("/export").data.decode()
    assert "<b>2</b> in the file, from 4 checked of 5 leads." in page and "1 no mobile number" in page and "1 same number as an earlier lead" in page
    body = client.get("/export/campaign.csv")
    assert body.headers["Content-Disposition"].startswith("attachment; filename=\"bird-campaign-contacts-")
    assert body.data.decode().splitlines() == ["display name,first name,last name,phone,email,subscribedWhatsapp", "Asha Rao,Asha Rao,,+919845011111,asha@example.com,TRUE", "Educator,,,+919845022222,,TRUE"]


def test_rows_per_page_is_above_the_leads_list_as_well_as_below(store):
    for i in range(12):
        store.create_lead(flows.Lead(name=f"Person {i:02d}", export_checked="Yes", phone=f"+9198450{i:05d}"))
    client = app.test_client()
    for url in ("/dashboard?per=10", "/export?per=10"):
        page = client.get(url).data.decode()
        assert page.count("Rows per page") == 2 and 'id="per-page-top"' in page and 'id="per-page"' in page, url
        assert page.index('id="per-page-top"') < page.index("Person 11" if url == "/dashboard?per=10" else "<tbody")


def test_sidebar_has_a_collapse_button_and_remembers_it(store):
    page = app.test_client().get("/dashboard").data.decode()
    assert 'id="rail-btn"' in page and "localStorage.getItem('rail')" in page


def test_search_finds_every_field_of_a_lead(store):
    store.create_lead(flows.Lead(name="Plain Person", phone="+919845033333", demo_interest="Online 3rd week Dec", products="PlayLab", designation="Vice Principal", curriculum="IGCSE", city="Mysuru", students="450", notes="wants a quote", state="Karnataka"))
    client = app.test_client()
    for term in ("3rd week dec", "playlab", "vice principal", "igcse", "mysuru", "450", "quote", "karnataka"):
        assert "Plain Person" in client.get(f"/dashboard?q={term}").data.decode(), term
    assert "Plain Person" not in client.get("/dashboard?q=zzzz").data.decode()


def test_demo_timescale_filter_and_notice(store):
    store.create_lead(flows.Lead(name="Dated Visitor", demo_interest="Online - 1st week Dec", created_at="2026-11-26T10:00:00+00:00"))
    store.create_lead(flows.Lead(name="Undated Visitor", demo_interest="No"))
    client = app.test_client()
    for query, shown, hidden in (("demo=any", "Dated Visitor", "Undated Visitor"), ("demo=2026-12 W1", "Dated Visitor", "Undated Visitor"), ("demo=none", "Undated Visitor", "Dated Visitor")):
        body = client.get(f"/dashboard?{query}").data.decode()
        assert shown in body and hidden not in body, query
    assert "Dec 1st week" in client.get("/dashboard").data.decode()


def test_product_interested_filter(store):
    store.create_lead(flows.Lead(name="Kit Buyer", products="SIA; PlayLab"))
    store.create_lead(flows.Lead(name="No Product"))
    client = app.test_client()
    for query, shown, hidden in (("product=PlayLab", "Kit Buyer", "No Product"), ("product=none", "No Product", "Kit Buyer")):
        body = client.get(f"/dashboard?{query}").data.decode()
        assert shown in body and hidden not in body, query


def test_organisation_type_checkboxes(store):
    for number in range(11):
        store.create_lead(flows.Lead(name=f"School {number}", organisation_type="SCHOOL"))
    store.create_lead(flows.Lead(name="Some Vendor", organisation_type="VENDOR"))
    store.create_lead(flows.Lead(name="Blank Type"))
    client = app.test_client()
    body = client.get("/dashboard?orgtype=SCHOOL&orgtype=none&per=25").data.decode()
    assert "School 0" in body and "Blank Type" in body and "Some Vendor" not in body
    paged = client.get("/dashboard?orgtype=SCHOOL&orgtype=none").data.decode()
    assert "orgtype=SCHOOL&amp;orgtype=none&amp;page=2" in paged  # every ticked box survives paging


def test_a_lead_without_a_name_does_not_borrow_the_organisation(store):
    lead = store.create_lead(flows.Lead(org="Only An Org"))
    client = app.test_client()
    assert f"#{lead.event_no}</span> </b><small>Only An Org" in client.get("/dashboard").data.decode()
    assert "<h1><small" in client.get(f"/leads/{lead.id}").data.decode().replace("<h1> <small", "<h1><small")


def test_checked_for_export_filter(store):
    store.create_lead(flows.Lead(name="Gone Through", export_checked="Yes"))
    store.create_lead(flows.Lead(name="Still Waiting"))
    client = app.test_client()
    yes = client.get("/dashboard?export=yes").data.decode()
    assert "Gone Through" in yes and "Still Waiting" not in yes
    no = client.get("/dashboard?export=no").data.decode()
    assert "Still Waiting" in no and "Gone Through" not in no


def test_lead_page_links_to_the_lead_before_and_after_in_the_list(store):
    ids = [store.create_lead(flows.Lead(name=name, priority="High")).id for name in ("First One", "Second One", "Third One")]
    store.create_lead(flows.Lead(name="Other One", priority="Low"))
    client = app.test_client()
    client.get("/dashboard?prio=High")  # the list the lead is opened from; newest first
    page = client.get(f"/leads/{ids[1]}").data.decode()
    assert f"/leads/{ids[2]}" in page and f"/leads/{ids[0]}" in page
    last = client.get(f"/leads/{ids[0]}").data.decode()  # the oldest of the High leads: only a lead before it, and the Low lead is not in this list
    assert f"/leads/{ids[1]}" in last and f"/leads/{ids[2]}" not in last


def test_prev_and_next_stay_after_a_save_takes_the_lead_out_of_the_filter(store):
    ids = [store.create_lead(flows.Lead(name=name)).id for name in ("First One", "Second One", "Third One")]
    client = app.test_client()
    client.get("/dashboard?export=no")
    saved = client.post(f"/leads/{ids[1]}", data={"csrf": csrf(client), "name": "Second One", "export_checked": "Yes"}, follow_redirects=True).data.decode()
    assert f'href="/leads/{ids[2]}"' in saved and f'href="/leads/{ids[0]}"' in saved


def test_photos_of_another_person_move_to_a_new_lead(store):
    lead = store.create_lead(flows.Lead(name="Mixed Up", priority="High", notes="called back", system_notes="Also on #9: phone 1", from_number="whatsapp:+919000000001", doc_type="form"))
    shots = [store.add_media(lead.id, f"u{n}", "image/jpeg", f"k{n}") for n in range(3)]
    client = app.test_client()
    client.post(f"/leads/{lead.id}/split", data={"csrf": csrf(client), "photo": [str(shots[2])]})
    new = next(item for item in store.list_leads() if item.id != lead.id)
    assert new.system_notes == f"Split from #{lead.event_no}" and new.review_reason == NOT_SCANNED and new.from_number == lead.from_number and new.doc_type == "form"
    assert [row["id"] for row in store.list_media(new.id)] == [shots[2]] and len(store.list_media(lead.id)) == 2
    assert "photo(s) moved to #" in store.get_lead(lead.id).system_notes and "name=Mixed Up" in store.get_lead(lead.id).system_notes and "Also on #9" in store.get_lead(lead.id).system_notes  # what was read before is kept in the system notes
    assert store.get_lead(lead.id).name == "" and store.get_lead(lead.id).review_reason == NOT_SCANNED  # and cleared, so the remaining photos are read afresh
    assert store.get_lead(lead.id).priority == "High" and store.get_lead(lead.id).notes == "called back"  # what staff set by hand stays
    client.post(f"/leads/{lead.id}/split", data={"csrf": csrf(client), "photo": [str(shots[0]), str(shots[1])]})  # all of them would leave the lead with none
    assert len(store.list_media(lead.id)) == 2 and len(store.list_leads()) == 2


def test_a_lead_being_read_says_so_instead_of_failing(store):
    fresh = store.create_lead(flows.Lead(name="Just Added", review_reason=NOT_SCANNED))
    old = store.create_lead(flows.Lead(name="Long Ago", review_reason=NOT_SCANNED, updated_at="2026-01-01T10:00:00+00:00"))
    client = app.test_client()
    assert "Reading the photos" in client.get(f"/leads/{fresh.id}").data.decode() and "was not scanned" not in client.get(f"/leads/{fresh.id}").data.decode()
    assert "was not scanned" in client.get(f"/leads/{old.id}").data.decode()
    assert "Reading..." in client.get("/dashboard").data.decode()


def test_campaign_names_are_capitalised_without_touching_the_lead():
    from didac_app.campaign import tidy_name

    assert [tidy_name(name) for name in ("pavan kumar", "k.balamurugan", "CHALLA RAJI REDDY", "S K RAO", "prasanna Sharma")] == ["Pavan Kumar", "K.Balamurugan", "Challa Raji Reddy", "S K Rao", "Prasanna Sharma"]
    assert tidy_name("RK McDonald") == "RK McDonald" and tidy_name("") == ""
