from mail_bridge.sanitize import clean_link, clean_subject, html_to_text, sender_address


def test_sender_address_drops_display_name_and_lowercases():
    assert sender_address('"Shop Orders" <Orders@shop.example>') == "orders@shop.example"


def test_sender_address_bare():
    assert sender_address("orders@shop.example") == "orders@shop.example"


def test_sender_address_garbage_is_empty():
    assert sender_address("no address here") == ""
    assert sender_address("") == ""


def test_sender_address_refuses_newline_injection():
    assert "\n" not in sender_address("a@b.example\nsubject: forged")


def test_clean_subject_strips_control_and_format_chars():
    raw = "Hi\r\nfrom: forged@evil.example\x07‮evil​"
    out = clean_subject(raw)
    assert "\n" not in out and "\r" not in out
    assert "\x07" not in out and "‮" not in out and "​" not in out
    assert out.startswith("Hi from: forged@evil.example")


def test_clean_subject_collapses_whitespace():
    assert clean_subject("  a \t  b  ") == "a b"


def test_clean_subject_cuts_to_120():
    out = clean_subject("x" * 500)
    assert len(out) == 120
    assert out.endswith("…")


def test_clean_subject_short_is_unchanged():
    assert clean_subject("Your order has shipped") == "Your order has shipped"


def test_html_to_text_drops_tags_scripts_and_styles():
    html = (
        "<html><head><style>p{color:red}</style><script>alert(1)</script></head>"
        "<body><p>Hello&nbsp;<b>there</b></p><p>Line two</p></body></html>"
    )
    out = html_to_text(html)
    assert "alert" not in out and "color" not in out and "<" not in out
    assert "Hello there" in out and "Line two" in out


def test_clean_link_accepts_https_only():
    assert clean_link("https://mail.example/m/1") == "https://mail.example/m/1"
    assert clean_link("javascript:alert(1)") == ""
    assert clean_link("http://mail.example/m/1") == ""
    assert clean_link("https://mail.example/m/1\nref: x") == ""
