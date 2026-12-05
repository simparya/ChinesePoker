"""Prepare a held-out registration from pinned revisions without running an evaluation."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
# Handle errors from the shared Git helpers.
from subprocess import SubprocessError  # nosec B404
from tempfile import TemporaryDirectory

from automation.research_promotion import validate_promotion_limits, validate_research_week
from evaluation.research import (
    MAX_SECONDS,
    REGISTERED_REFEREE_FILES,
    ROOT,
    experiment_design,
    experiment_environment,
    export_revision,
    pinned_revisions,
    validate_experiment,
)
from game.hand_ranking import load_rules


DEFAULT_LIMITS = {
    'min_effect': 0.1,
    'max_population_loss': 0.25,
    'max_tail_loss': 0.0,
    'max_latency_ratio': 1.25,
    'max_p95_latency_seconds': 2.0,
}


def register(champion, challenger, *, research_week, seed, deals=40, budget=16,
             challenger_method='experimental', promotion=None, root=ROOT):
    """Write no policy code and generate no deals while describing the experiment."""
    validate_experiment(deals, budget, seed, 'heldout', challenger_method, MAX_SECONDS)
    validate_research_week(research_week)
    if type(seed) is not int or type(budget) is not int:
        raise ValueError('Held-out seed and scenario budget must be integers')
    if champion == challenger:
        raise ValueError('Champion and challenger must be different revisions')
    limits = {**DEFAULT_LIMITS, **(promotion or {}), 'min_deals': deals}
    validate_promotion_limits(deals, limits)
    revisions = pinned_revisions(root, champion, challenger,
                                 extra_referee_files=REGISTERED_REFEREE_FILES)
    with TemporaryDirectory(prefix='dealer-registration-') as temporary:
        snapshot_root = Path(temporary).resolve()
        champion_path = snapshot_root / 'champion'
        challenger_path = snapshot_root / 'challenger'
        export_revision(root, revisions['champion_sha'], champion_path)
        export_revision(root, revisions['challenger_sha'], challenger_path)
        rules = load_rules(champion_path / 'config/rules.yaml')
        if challenger_method == 'experimental' and not (challenger_path / 'agents/research_candidate.py').is_file():
            raise ValueError('The challenger revision has no experimental entry point')
    return {
        'version': 1, 'research_week': research_week, **revisions, **experiment_design(rules, deals, budget, seed),
        'methods': {'champion': 'full', 'challenger': challenger_method},
        'environment': experiment_environment(), 'promotion': limits,
    }


def read_seed(path):
    seed = path.read_text(encoding='ascii').strip()
    if not seed.isdecimal() or len(seed) > 10:
        raise ValueError('The seed file must contain one unsigned 32-bit decimal integer')
    return int(seed)


class RecordDurabilityError(OSError):
    """A complete record was linked before a publication error."""


@contextmanager
def open_private_record(directory, name):
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        mode = os.fstat(descriptor).st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise ValueError('Existing destination is not a private regular file')
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            yield stream
    finally:
        os.close(descriptor)


def verify_existing(directory, name, expected):
    with open_private_record(directory, name) as stream:
        if stream.read(len(expected) + 1) != expected:
            raise ValueError('Existing registration does not match the request')
        os.fsync(stream.fileno())


def recover_record(output, validate):
    """Verify and sync a private record in place."""
    directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with open_private_record(directory, output.name) as stream:
            validate(json.load(stream))
            os.fsync(stream.fileno())
        os.fsync(directory)
    finally:
        os.close(directory)


def check_report_destination(output):
    """Probe the publication operations in the report's parent directory."""
    directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with TemporaryDirectory(prefix='.dealer-report-probe-', dir=output.parent) as temporary:
            staging = Path(temporary)
            pending = staging / 'probe'
            with pending.open('xb') as stream:
                os.fsync(stream.fileno())
            probe_name = staging.name + '.link'
            os.link(pending, probe_name, dst_dir_fd=directory)
            os.unlink(probe_name, dir_fd=directory)
        os.fsync(directory)
    finally:
        os.close(directory)


def write_record(output, record, *, verify_retry=False):
    """Publish a complete private record without replacing an existing file."""
    # Stage beside the destination so linking is atomic and refuses replacement.
    directory = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    created = False
    try:
        with TemporaryDirectory(prefix='.dealer-registration-', dir=output.parent) as temporary:
            pending = Path(temporary) / 'registration.json'
            with open(pending, 'x', encoding='utf-8', opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
                json.dump(record, stream, indent=2, allow_nan=False)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(pending, output.name, dst_dir_fd=directory)
                created = True
            except FileExistsError:
                if not verify_retry:
                    raise
                verify_existing(directory, output.name, pending.read_bytes())
                created = False
        # The file sync makes its bytes durable. The directory sync persists its name.
        os.fsync(directory)
        return created
    except OSError as error:
        if created:
            raise RecordDurabilityError(f'Record linked, but durability was not confirmed: {error}') from error
        raise
    finally:
        os.close(directory)


def write_registration(output, registration):
    return write_record(output, registration, verify_retry=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--champion', required=True)
    parser.add_argument('--challenger', required=True)
    parser.add_argument('--research-week', required=True, metavar='YYYY-WW')
    parser.add_argument('--seed-file', type=Path, required=True, help='private file containing the held-out seed')
    parser.add_argument('--deals', type=int, default=40)
    parser.add_argument('--budget', type=int, default=16)
    parser.add_argument('--challenger-method', choices=('full', 'pruned', 'experimental'), default='experimental')
    parser.add_argument('--output', type=Path, required=True)
    for name, default in DEFAULT_LIMITS.items():
        parser.add_argument('--' + name.replace('_', '-'), type=float, default=default)
    options = vars(parser.parse_args())
    output = options.pop('output')
    limits = {name: options.pop(name) for name in DEFAULT_LIMITS}
    try:
        seed = read_seed(options.pop('seed_file'))
        registration = register(**options, seed=seed, promotion=limits)
        created = write_registration(output, registration)
    except (OSError, ValueError, RuntimeError, SubprocessError) as error:
        parser.exit(1, f'Registration blocked. {error}\n')
    print('Registration saved.' if created else 'Verified the existing registration. Confirm it predates scoring.')


if __name__ == '__main__':
    main()
