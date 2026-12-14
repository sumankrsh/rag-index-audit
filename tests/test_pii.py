from rag_index_audit.config import Config
from rag_index_audit.pii import iban_ok, luhn, mask, scan_text


def kinds(text, cfg=None):
    return [(d.kind, v) for d, _, v in scan_text(text, cfg or Config())]


def test_checksums():
    assert luhn("4539148803436467") and not luhn("4539148803436468")
    assert iban_ok("GB82 WEST 1234 5698 7654 32") and not iban_ok("GB82 WEST 1234 5698 7654 33")


def test_identifiers_need_a_valid_checksum_or_format():
    text = "Card 4539 1488 0343 6467, not 4539 1488 0343 6468. IBAN GB82WEST12345698765432. NI JT 48 27 51 C."
    assert kinds(text) == [
        ("payment card", "4539 1488 0343 6467"),
        ("IBAN", "GB82WEST12345698765432"),
        ("UK National Insurance number", "JT 48 27 51 C"),
    ]
    assert kinds("Reference QQ 12 34 56 C and policy CL-2026-004417 and SSN 078-05-1120") == [
        ("US Social Security number", "078-05-1120")
    ]


def test_contact_details_skip_role_mailboxes_and_organisation_numbers():
    text = (
        "Email claims@insurer.example or jo.bloggs@mail.example. Call 0800 555 0199 or 07700 900461. "
        "Date of birth: 14/06/1982."
    )
    assert kinds(text) == [
        ("email address", "jo.bloggs@mail.example"),
        ("phone number", "07700 900461"),
        ("date of birth", "14/06/1982"),
    ]
    assert kinds("Call +44 20 7946 0958 today") == [("phone number", "+44 20 7946 0958")]


def test_allow_list_and_masking():
    cfg = Config(pii_allow=[r"@insurer\.example$"])
    assert kinds("Write to jo.bloggs@insurer.example", cfg) == []
    assert mask("4539 1488 0343 6467") == "45** **** **** **67"
    assert mask("jo.bloggs@mail.example") == "jo***@mail.example"
