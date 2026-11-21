"""Idempotent public bug issue publication; sensitive findings stay private."""
import hashlib
import json
from .validation import SECRET_PATTERN, fingerprint, text, validate_finding


class IssueManager:
    def __init__(self, client, state=None, max_issues=3):
        self.client, self.state, self.max_issues = client, state, max_issues
        self.created = 0

    def publish(self, findings):
        existing = self.client.list_issues(state='all')
        results, seen, created = [], set(), self.created
        ledger = self.state.state['findings'] if self.state else {}
        for finding in findings:
            validate_finding(finding)
            key = fingerprint(finding)
            marker = f'<!-- ai-finding:{key} -->'
            sensitive = (finding['sensitive'] or finding.get('source_agent') == 'security-auditor'
                         or finding.get('category') == 'security' or SECRET_PATTERN.search(json.dumps(finding)))
            if sensitive:
                results.append({'fingerprint': key, 'status': 'private-review-required'})
                continue
            if finding['classification'] != 'CONFIRMED':
                results.append({'fingerprint': key, 'status': 'not-confirmed'})
                continue
            validate_finding(finding, require_verified=True)
            match = next((issue for issue in existing if marker in (issue.get('body') or '')), None)
            # Also avoid obvious equivalent manually filed issues without our marker.
            title = '[Bug] ' + finding['title']
            match = match or next((issue for issue in existing if issue.get('title', '').casefold() == title.casefold()), None)
            if match:
                record = {'fingerprint': key, 'status': 'duplicate', 'number': match['number'], 'issue_number': match['number'], 'url': match.get('html_url')}
                ledger[key] = {**record, 'status': 'published'}
                if self.state:
                    self.state.save()
                results.append(record)
                continue
            if key in seen or ledger.get(key, {}).get('status') == 'published':
                results.append({'fingerprint': key, 'status': 'duplicate'})
                continue
            if self.client.dry_run and ledger.get(key, {}).get('status') == 'planned':
                results.append({'fingerprint': key, 'status': 'already-planned'})
                continue
            if created >= self.max_issues:
                results.append({'fingerprint': key, 'status': 'deferred-budget'})
                continue
            seen.add(key)
            evidence = '\n'.join(f'- Command: `{item["command"]}`; exit: {item["returncode"]}; output SHA256: `{hashlib.sha256(item["output"].encode()).hexdigest()}`' for item in finding['evidence'])
            body = '\n\n'.join((marker, '## Description\n' + finding['description'],
                '## Affected Components\n' + '\n'.join('- ' + path for path in finding['affected_files']),
                '## Reproduction\n' + '\n'.join(f'{i + 1}. {step}' for i, step in enumerate(finding['reproduction'])),
                '## Expected Behavior\n' + finding['expected'], '## Actual Behavior\n' + finding['actual'],
                '## Evidence\n' + evidence + '\nRaw logs are not copied to public issues; consult approved private diagnostic storage when available.',
                '## Severity\n' + finding['severity'], '## Suggested Fix\n' + finding['suggested_fix'],
                '## Acceptance Criteria\n' + '\n'.join('- [ ] ' + item for item in finding['acceptance_criteria'])))
            labels = ['ai-discovered', 'bug', 'needs-human-review']
            payload = {'title': title, 'body': body, 'labels': labels}
            result = self.client.request('POST', f'/repos/{self.client.repository}/issues', payload)
            created += 1
            self.created = created
            status = 'planned' if self.client.dry_run else 'published'
            record = {'fingerprint': key, 'status': status, 'payload': payload} if self.client.dry_run else {'fingerprint': key, 'status': status, 'number': result['number'], 'issue_number': result['number'], 'url': result.get('html_url')}
            ledger[key] = {key: value for key, value in record.items() if key != 'payload'}
            if self.state:
                self.state.save()
            results.append(record)
        return results


    def publish_feature(self, feature):
        """Publish one selected, nonsensitive feature with deterministic deduplication."""
        from .weekly_pipeline import score_feature
        if not isinstance(feature, dict):
            raise ValueError('Feature must be an object')
        for field in ('name', 'problem', 'approach'):
            text(feature.get(field), field, 240 if field == 'name' else 20000)
        score = score_feature(feature)
        criteria = feature['acceptance_criteria']
        if not isinstance(criteria, list) or not criteria or any(not isinstance(item, str) or not item.strip() for item in criteria):
            raise ValueError('Acceptance criteria must be a nonempty list of text')
        key = 'feature-' + hashlib.sha256(feature['name'].encode()).hexdigest()
        marker = f'<!-- ai-finding:{key} -->'
        if feature.get('sensitive') is True or SECRET_PATTERN.search(json.dumps(feature)):
            return {'fingerprint': key, 'status': 'private-review-required'}
        existing = self.client.list_issues(state='all')
        title = '[Feature] ' + feature['name']
        match = next((issue for issue in existing if marker in (issue.get('body') or '') or issue.get('title', '').casefold() == title.casefold()), None)
        ledger = self.state.state['findings'] if self.state else {}
        if match:
            record = {'fingerprint': key, 'status': 'duplicate', 'number': match['number'], 'issue_number': match['number'], 'url': match.get('html_url')}
            ledger[key] = {**record, 'status': 'published'}
            if self.state:
                self.state.save()
            return record
        previous = ledger.get(key, {})
        if previous.get('status') == 'published':
            return {**previous, 'status': 'duplicate'}
        if self.client.dry_run and previous.get('status') == 'planned':
            return {'fingerprint': key, 'status': 'already-planned'}
        if self.created >= self.max_issues:
            return {'fingerprint': key, 'status': 'deferred-budget'}
        body = '\n\n'.join((marker, '## Feature Requirements\n' + feature['problem'],
            '## Technical Design\n' + feature['approach'],
            '## Expected Benefits\n' + str(feature.get('benefit', feature.get('user_benefit', feature['problem']))),
            '## Implementation Tasks\n- Implement the scoped design.\n- Add appropriate regression coverage.\n- Update relevant documentation.\n- Complete independent QA before the draft PR is ready.',
            '## Acceptance Criteria\n' + '\n'.join('- [ ] ' + item for item in criteria),
            f'## Selection Score\n{score:.3f}/5; all criteria use higher-is-more-desirable scoring.'))
        payload = {'title': title, 'body': body, 'labels': ['ai-discovered', 'enhancement', 'needs-human-review']}
        result = self.client.request('POST', f'/repos/{self.client.repository}/issues', payload)
        self.created += 1
        status = 'planned' if self.client.dry_run else 'published'
        record = {'fingerprint': key, 'status': status, 'payload': payload} if self.client.dry_run else {'fingerprint': key, 'status': status, 'number': result['number'], 'issue_number': result['number'], 'url': result.get('html_url')}
        ledger[key] = {name: value for name, value in record.items() if name != 'payload'}
        if self.state:
            self.state.save()
        return record
