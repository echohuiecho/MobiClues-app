"""Rewrite the provider table to mock. `make check` restores the file afterwards."""

from pathlib import Path


def main() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "default.toml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    out: list[str] = []
    section = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped == "[providers]"
        if section and "=" in line and not stripped.startswith("#"):
            key = line.split("=", 1)[0]
            line = f'{key}= "mock"\n'
        out.append(line)
    path.write_text("".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
