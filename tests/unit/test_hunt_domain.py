import pytest

from app.domain.hunt import read_post


@pytest.mark.parametrize(
    ("text", "role"),
    [
        (
            "We're hiring a Senior Backend Engineer to join our team in Pune. Apply now.",
            "Senior Backend Engineer",
        ),
        (
            "Now hiring! Looking for a Product Designer. Send your CV to jobs@example.com",
            "Product Designer",
        ),
        ("#hiring ML Engineer, Bengaluru. Share your resume.", None),
    ],
)
def test_a_vacancy_is_recognised(text, role):
    verdict = read_post(text)
    assert verdict.hiring
    if role:
        assert verdict.role == role


@pytest.mark.parametrize(
    "text",
    [
        "I am looking for a new role in backend. #OpenToWork",
        "Excited to share that I joined Acme as an engineer!",
        "Great article on hiring practices in 2026.",
        "",
    ],
)
def test_offering_yourself_or_chatter_is_not_a_vacancy(text):
    assert not read_post(text).hiring


def test_public_addresses_are_kept_and_deduplicated():
    verdict = read_post("We are hiring a QA Engineer. Mail Jobs@Example.com or jobs@example.com")
    assert verdict.emails == ("jobs@example.com",)
