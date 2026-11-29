from types import SimpleNamespace

from app.core.referee import judge_guess


def _artifact() -> SimpleNamespace:
    return SimpleNamespace(
        name_en="Bamboo dim sum steamer",
        name_zh_hant="竹蒸籠",
        aliases=["bamboo steamer", "蒸籠"],
    )


def test_alias_and_fuzzy_match_before_a_model() -> None:
    artifact = _artifact()
    assert judge_guess("bamboo steamer", artifact).method == "alias"  # type: ignore[arg-type]
    assert judge_guess("bamboo steamer", artifact).correct  # type: ignore[arg-type]
    fuzzy = judge_guess("bamboo steamers", artifact)  # type: ignore[arg-type]
    assert fuzzy.correct
    assert fuzzy.method == "fuzzy"
    wrong = judge_guess("bicycle", artifact)  # type: ignore[arg-type]
    assert not wrong.correct
    assert wrong.method == "llm"


def test_a_correct_guess_ends_the_session(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from tests.test_capture import _ready

    client, session_id = _ready(tmp_path, monkeypatch)
    session = client.get(f"/v1/sessions/{session_id}").json()
    # The script may not know the hidden name, so read it from the corpus the server seeded.
    from app.db.models import Artifact
    from app.db.models import Session as SessionRow
    from app.db.session import get_engine
    from sqlalchemy.orm import Session

    with Session(get_engine()) as database:
        row = database.get(SessionRow, session_id)
        assert row is not None
        artifact = database.get(Artifact, row.artifact_id)
        assert artifact is not None
        name = artifact.name_en
    guessed = client.post(
        f"/v1/sessions/{session_id}/guess",
        json={"text": name},
        headers={
            "Idempotency-Key": "77777777-7777-4777-8777-777777777777",
            "If-Match": f'"{session["version"]}"',
        },
    )
    assert guessed.status_code == 200, guessed.text
    assert guessed.json()["correct"] is True
    assert guessed.json()["session"]["status"] == "won"
    assert guessed.json()["reveal"]["artifact"]["name"] == name
