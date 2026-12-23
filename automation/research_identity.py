"""Deterministic experiment identifiers shared by the referee and artifact consumers."""
from hashlib import sha256
import json

REGISTRATION_FIELDS = ('version', 'champion_sha', 'challenger_sha', 'referee_sha',
                       'rules', 'seed', 'deals', 'budget', 'populations', 'opponent_mc_budget',
                       'opponent_policies', 'hypothetical_mixture', 'methods', 'environment')


def digest_json(value):
    """Stable identity for JSON data, independent of formatting and key order."""
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return sha256(encoded.encode()).hexdigest()


def experiment_identity(design):
    fields = (*REGISTRATION_FIELDS, 'purpose', 'max_seconds')
    if design['purpose'] == 'heldout':
        fields += ('research_week', 'promotion')
    return {'rules_sha256': digest_json(design['rules']),
            'experiment_id': digest_json({key: design[key] for key in fields})}


def verify_design(design):
    if design.get('purpose') not in ('smoke', 'heldout') or design.get('version') != 2:
        raise ValueError('Expected version 2 research evidence')
    if type(design.get('max_seconds')) is not int or not 1 <= design['max_seconds'] <= 900:
        raise ValueError('Invalid experiment time budget')
    if any(design.get(key) != value for key, value in experiment_identity(design).items()):
        raise ValueError('Experiment identity does not match the frozen design')


def verify_artifact(report):
    """Detect stale or accidentally changed files. This is not authentication."""
    verify_design(report)
    content = {key: value for key, value in report.items() if key != 'report_sha256'}
    if report.get('report_sha256') != digest_json(content):
        raise ValueError('Research report checksum mismatch')
