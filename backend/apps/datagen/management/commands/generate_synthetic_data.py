"""Write the synthetic dataset of a profile to a directory (development tooling only, plan batch D).

The command never connects to a database and never deletes anything: it refuses an output
directory that already has files in it. The generator itself is stdlib-only
(``apps.datagen.generator``).
"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.datagen.generator.config import PROFILES, ConfigError
from apps.datagen.generator.csvio import DEFAULT_CHUNK_SIZE
from apps.datagen.generator.writers import generate, generate_dataset


class Command(BaseCommand):
    help = (
        "Generate the synthetic dataset of a profile (fixture or demo): the clean data, a copy "
        "with injected defects, the ground truth and the data-quality report. Writes files only."
    )
    requires_system_checks: list[str] = []  # no database is used, so no database check

    def add_arguments(self, parser):
        parser.add_argument("--profile", required=True, choices=sorted(PROFILES))
        parser.add_argument(
            "--out", required=True, help="output directory: it must be empty or not exist yet"
        )
        parser.add_argument("--seed", type=int, help="seed (default: the seed of the profile)")
        parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
        parser.add_argument(
            "--clean-only",
            action="store_true",
            help="write only the clean dataset, without defects, ground truth of defects or report",
        )

    def handle(self, *args, **options):
        out = Path(options["out"])
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise CommandError(
                f"{out} already has files in it; choose an empty or new directory "
                "(this command never deletes or overwrites anything)"
            )
        if options["chunk_size"] < 1:
            raise CommandError("--chunk-size must be at least 1")
        make = PROFILES[options["profile"]]
        try:
            config = make() if options["seed"] is None else make(options["seed"])
            write = generate if options["clean_only"] else generate_dataset
            manifest = write(config, out, options["chunk_size"])
        except ConfigError as error:
            raise CommandError(str(error)) from error

        files = manifest["files"]
        ledger = sum(f["rows"] for f in files if f["path"].startswith("transactions/"))
        self.stdout.write(f"profile {manifest['profile']}, seed {manifest['seed']}")
        self.stdout.write(f"{len(files)} files and manifest.json written to {out}")
        self.stdout.write(f"ledger rows (clean): {ledger}")
        for entry in files:
            if entry["path"] == "data_quality_issues.csv":
                self.stdout.write(f"data-quality issues: {entry['rows']}")
