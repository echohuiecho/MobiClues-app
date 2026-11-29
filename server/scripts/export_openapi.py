
import yaml
from app.config import SERVER_ROOT
from app.main import app


def main() -> None:
    destination = SERVER_ROOT.parent / "contracts" / "openapi.yaml"
    spec = app.openapi()
    text = yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)
    destination.write_text(text, encoding="utf-8")
    print(f"wrote {destination}")


if __name__ == "__main__":
    main()
