from didac_app.remarks import products_from, split


def test_address_lines_leave_the_notes():
    out = split("Remarks: for Playlab Partnership\n#247, 1st floor Hari Om House\n\nBought all playlab kits. Send it to their office.", "#247, 1st floor Hari Om House")
    assert out["document_remarks"] == "for Playlab Partnership" and out["notes"] == "Bought all playlab kits. Send it to their office." and out["address"] == "#247, 1st floor Hari Om House"
    assert split("Address : 111, Jinnah Road, Khaderpet", "")["address"] == "111, Jinnah Road, Khaderpet"  # a blank address is filled from the notes
    assert split("Address : 111, Jinnah Road", "5 Mall Road") == {"notes": "", "document_remarks": "Other address: 111, Jinnah Road", "system_notes": "", "address": "5 Mall Road"}  # a different address is kept, not overwritten


def test_each_kind_of_text_goes_to_its_own_box():
    out = split("Remarks: TiQER; Form shows handwritten organisation, phone unclear; Also on #376: priority Medium; call on Friday")
    assert out == {"notes": "call on Friday", "document_remarks": "TiQER", "system_notes": "Form shows handwritten organisation, phone unclear; Also on #376: priority Medium", "address": ""}
    assert split("Visitor category: CATALYST; Email not provided on form.", typed=False)["document_remarks"] == "Visitor category: CATALYST"  # the reader's text is never a person's note
    assert split("Remarks: TiQER", typed=False)["notes"] == ""


def test_products_named_in_the_remarks_are_found():
    labels = ["SIA", "TiQer", "PlayLab", "Math Max", "Xperimentor"]
    assert products_from(["Remarks: Science in Action and Play Lab; Bought all playlab kits"], labels) == ["SIA", "PlayLab"]
    assert products_from(["Xperimentor contact form, handwritten"], labels) == []  # the company on the form, not a product
    assert products_from(["Remarks: Xperimentor kit"], labels) == ["Xperimentor"]
