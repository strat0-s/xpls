from datetime import date

from didac_app.demo import mode_of, when_of

DAY = date(2026, 11, 26)


def test_demo_answers_become_a_mode_and_a_week():
    assert when_of("Online - 1st week of December", DAY) == ("2026-12 W1", "ok")
    assert when_of("At School Thursday Dec 2nd week", DAY) == ("2026-12 W2", "ok")
    assert when_of("16 Dec, office visit", DAY) == ("2026-12 W3", "ok")
    assert when_of("At School; Online - Dec13-18", DAY) == ("2026-12 W2", "ok")
    assert when_of("1st week January", DAY) == ("2027-01 W1", "ok")
    assert when_of("Yes, next week", DAY)[0] == "2026-12 W1"
    assert when_of("Online February", DAY)[1] == "month only, no week written"
    assert when_of("At School; Online; Dec/Feb end", DAY)[1].startswith("more than one month")
    assert when_of("2nd week", DAY) == ("", "a week with no month")
    assert when_of("may be #395 or #156", DAY) == ("", "")
    assert mode_of("At School; Online - Dec13-18") == "At school + Online" and mode_of("Online") == "Online" and mode_of("") == ""


def test_a_week_is_a_range_of_days_and_reads_back_readable():
    from didac_app.demo import readable, span

    assert span("2026-12 W1") == (date(2026, 12, 1), date(2026, 12, 7)) and span("2026-12 W4") == (date(2026, 12, 22), date(2026, 12, 31))
    assert span("2026-02") == (date(2026, 2, 1), date(2026, 2, 28)) and span("") is None
    assert readable("2026-12 W1") == "Dec 1st week" and readable("2027-01 W3") == "Jan 2027 3rd week" and readable("2026-12") == "Dec (week not given)"


def test_demo_of_reads_the_answer_then_the_remarks():
    from didac_app.demo import demo_of
    from didac_app.models import Lead

    assert demo_of(Lead(demo_interest="Online - 1st week Dec", created_at="2026-11-26T10:00:00")) == ("Online", "2026-12 W1", "")
    assert demo_of(Lead(demo_interest="Yes", document_remarks="SIA - December 1st week", created_at="2026-11-26T10:00:00")) == ("Yes, mode not given", "2026-12 W1", "the date is only in the remarks")
    assert demo_of(Lead(created_at="2026-11-26T10:00:00")) == ("", "", "")
