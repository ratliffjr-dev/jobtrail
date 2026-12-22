"""Command line entry point: `jobtrail <command>`."""
from __future__ import annotations

import argparse
import sys

from jobtrail.profiles import ProfileError, list_profiles, load_profile


def cmd_profiles(args) -> int:
    names = [args.show] if args.show else list_profiles()
    if not names:
        print("No profiles found in profiles/.")
        return 1
    status = 0
    for name in names:
        try:
            p = load_profile(name)
        except ProfileError as exc:
            print(f"✗ {exc}")
            status = 1
            continue
        print(f"✓ {p.name}: {p.display_name}  ({len(p.keywords)} keywords, "
              f"{sum(len(v) for v in p.sources.values())} sources)")
        if args.show:
            print(f"  titles: {', '.join(p.titles)}")
            for cat in p.categories:
                terms = ", ".join(f"{k.term}({k.weight})" for k in p.keywords_in(cat))
                print(f"  {cat}: {terms}")
    return status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobtrail", description="Local-first job search assistant.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("profiles", help="list and validate role profiles")
    p.add_argument("--show", metavar="NAME", help="show one profile's titles and keywords")
    p.set_defaults(func=cmd_profiles)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
