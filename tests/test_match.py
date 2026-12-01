from mail_bridge.match import matches, sender_tag

from conftest import make_mail, make_sub

SHARED = {"freemail.example", "webmail.example"}


def test_keyword_in_subject_matches(mail, sub):
    assert matches(sub, make_mail(body_text=""))


def test_keyword_in_body_matches(sub):
    assert matches(sub, make_mail(subject="Hello", body_text="Your TRACKING NUMBER is 1"))


def test_no_keyword_no_match(sub):
    assert not matches(sub, make_mail(subject="Hello", body_text="nothing"))


def test_sender_list_filters_by_exact_address():
    s = make_sub(senders=["orders@shop.example"])
    assert matches(s, make_mail())
    assert not matches(s, make_mail(sender="other@shop.example"))


def test_sender_list_filters_by_domain_entry():
    s = make_sub(senders=["@shop.example"])
    assert matches(s, make_mail(sender="anyone@shop.example"))
    assert not matches(s, make_mail(sender="anyone@evilshop.example"))
    assert not matches(s, make_mail(sender="anyone@shop.example.evil.example"))


def test_domain_entry_covers_its_subdomains():
    # A company sends from its own subdomains (a utility's billing system, 1 Dec 2026).
    s = make_sub(senders=["@shop.example"])
    assert matches(s, make_mail(sender="billing@mail.shop.example"))
    assert matches(s, make_mail(sender="billing@a.b.shop.example"))
    assert not matches(s, make_mail(sender="billing@mailshop.example"))


def test_a_blocked_domain_blocks_its_subdomains():
    s = make_sub(blocked=["@shop.example"])
    assert not matches(s, make_mail(sender="promo@news.shop.example"))


def test_subdomain_of_a_listed_domain_is_a_known_domain():
    s = make_sub(senders=["@shop.example"])
    assert sender_tag(s, "billing@mail.shop.example", set(), SHARED) == "new at known domain"


def test_blocked_sender_never_matches():
    s = make_sub(blocked=["orders@shop.example"])
    assert not matches(s, make_mail())


def test_mailbox_filter():
    s = make_sub(mailboxes=["school"])
    assert not matches(s, make_mail(mailbox="personal-gmail"))
    assert matches(s, make_mail(mailbox="school"))


def test_mail_older_than_registration_never_matches():
    from datetime import timedelta

    m = make_mail()
    s = make_sub(added=m.received + timedelta(minutes=1))
    assert not matches(s, m)


def test_tag_known_from_list():
    s = make_sub(senders=["orders@shop.example"])
    assert sender_tag(s, "orders@shop.example", set(), SHARED) == "known"


def test_tag_known_from_confirmed():
    s = make_sub(known=["orders@shop.example"])
    assert sender_tag(s, "orders@shop.example", set(), SHARED) == "known"


def test_tag_new_at_listed_domain():
    s = make_sub(senders=["@shop.example"])
    assert sender_tag(s, "new@shop.example", set(), SHARED) == "new at known domain"


def test_tag_new_at_domain_seen_before():
    s = make_sub()
    assert sender_tag(s, "new@shop.example", {"shop.example"}, SHARED) == "new at known domain"


def test_tag_unknown():
    s = make_sub()
    assert sender_tag(s, "x@other.example", set(), SHARED) == "unknown"


def test_shared_domain_never_becomes_known_domain():
    s = make_sub(senders=["friend@freemail.example"])
    assert sender_tag(s, "friend@freemail.example", {"freemail.example"}, SHARED) == "known"
    assert sender_tag(s, "stranger@freemail.example", {"freemail.example"}, SHARED) == "unknown"
    s2 = make_sub(senders=["@freemail.example"])
    assert sender_tag(s2, "stranger@freemail.example", set(), SHARED) == "unknown"
