"""Command-line interface."""
import argparse
import sys
from importlib.metadata import version
from pathlib import Path

import yaml
from pydantic import ValidationError
from mexc_scanner.config.settings import load_settings
from mexc_scanner.main import initialize


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mexc-scanner")
    parser.add_argument("--version", action="version", version=version("mexc-scanner"))
    parser.add_argument("--config", type=Path, default=Path("config/default.yaml"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-config", help="Validate YAML configuration")
    commands.add_parser("health", help="Check local configuration readiness only")
    commands.add_parser("start", help="Initialize application only")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.config)
    except (OSError, ValueError, yaml.YAMLError, ValidationError):
        print("Configuration invalid or unreadable", file=sys.stderr)
        return 1
    if args.command == "check-config":
        print("Configuration: PASS")
    elif args.command == "health":
        print("Local configuration: PASS; scanner runtime not implemented")
    else:
        initialize(settings)
    return 0
