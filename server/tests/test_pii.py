from app.api.errors import APIError
from app.safety.pii import find_pii, reject_pii
from PIL import Image


def test_identity_numbers_phones_and_emails_are_found() -> None:
    assert find_pii("holder A123456(7)") == "hkid"
    assert find_pii("call 9123 4567 today") == "hk_phone"
    assert find_pii("write me@example.com") == "email"
    assert find_pii("card 4242424242424242") == "payment_card"
    assert find_pii("plate AB1234 parked") == "hk_plate"
    assert find_pii("a woven basket on a table") is None


def test_a_reader_can_reject_text_from_a_photo() -> None:
    class Reader:
        def read(self, image: Image.Image) -> list[str]:
            del image
            return ["note 91234567"]

    image = Image.new("RGB", (8, 8), (1, 1, 1))
    try:
        reject_pii(Reader().read(image))
    except APIError as exc:
        assert exc.code == "PII_DETECTED"
    else:
        raise AssertionError("expected personal data to be rejected")
