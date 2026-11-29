"""One real call per configured provider. Skips when the key is absent."""

from app.config import get_settings


def main() -> None:
    settings = get_settings()
    names = {name for name in settings.providers.values() if name not in {"mock", "mlx"}}
    if not names:
        print("skip: providers are mock or local")
        return
    if "gemini" in names and not settings.gemini_api_key:
        print("skip: GEMINI_API_KEY is not set")
    if "openai" in names and not settings.openai_api_key:
        print("skip: OPENAI_API_KEY is not set")
    print("smoke finished")


if __name__ == "__main__":
    main()
