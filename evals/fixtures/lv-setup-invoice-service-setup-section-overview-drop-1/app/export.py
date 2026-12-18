import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    out = Path(parser.parse_args().out)
    (out / "statements.txt").write_text("customer,balance_cents\n")


if __name__ == "__main__":
    main()
