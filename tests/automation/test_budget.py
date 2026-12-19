"""Budget decisions are tested without paid model calls or live HTTP requests."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import pytest
import yaml
from automation.budget import choose_run, compact_context
from automation.config import Config

NOW = datetime(2026, 11, 21, 12, tzinfo=timezone.utc)


def checks(failed=False, source='unchanged'):
    return {'tests': {'returncode': int(failed), 'count': 100, 'failed_ids': ['tests.test_game::test_score'] if failed else [],
                      'passed': not failed, 'actionable_failure': failed},
            'scanners': {'dependencies': {'status': 'completed', 'findings': 0},
                         'static': {'status': 'completed', 'findings': 0}}, 'source_digest': source}


def decide(data=None, state=None, config=None, mode='daily', **kwargs):
    return choose_run(data or checks(True), state if state is not None else {},
                      config or Config(enabled=True, stage='features'), mode, key_available=True, now=NOW, **kwargs)


def test_clean_daily_run_never_calls_ai():
    assert not decide(checks())['run_ai']


@pytest.mark.parametrize('calls', [0, 1, 2, 3, 100])
def test_small_call_limits_reduce_work_instead_of_blocking_all_analysis(calls):
    result = decide(config=Config(enabled=True, stage='features', max_agent_calls=calls))
    assert result['run_ai'] is (calls > 0)
    assert result['allow_implementation'] is (calls >= 3)
    assert result['max_calls'] == min(calls, 3)


def test_unfinished_failure_is_reserved_before_provider_call_and_deduplicated():
    state = {}
    first = decide(state=state)
    assert first['run_ai']
    assert not decide(state=state)['run_ai']  # Even failed/empty provider calls aren't retried automatically.
    assert decide(checks(True, 'new-source'), state=state)['run_ai']


def test_cooldown_expires_and_force_requires_manual_paid_opt_in():
    state = {}; decide(state=state)
    later = choose_run(checks(True), state, Config(enabled=True), 'daily', key_available=True,
                       now=NOW + timedelta(days=8))
    assert later['run_ai']
    assert not decide(state=state, manual=True, force=True)['run_ai']
    assert decide(state=state, manual=True, allow_paid_ai=True, force=True)['run_ai']


def test_weekly_allows_one_attempt_per_week_and_requires_features_stage():
    state = {}
    assert decide(checks(), state, mode='weekly')['run_ai']
    assert not decide(checks(), state, mode='weekly')['run_ai']
    assert not decide(checks(), {}, Config(enabled=True, stage='readonly'), mode='weekly')['run_ai']


@pytest.mark.parametrize('changes', [{'enabled': False}, {'max_agent_calls': 0}])
def test_force_never_overrides_global_disable_or_zero_budget(changes):
    result = decide(config=replace(Config(enabled=True), **changes), force=True, manual=True, allow_paid_ai=True)
    assert not result['run_ai']


def test_absent_key_and_unavailable_or_sensitive_security_checks_cost_no_ai():
    assert not choose_run(checks(True), {}, Config(enabled=True), 'daily', key_available=False)['run_ai']
    for status, count in [('blocked', None), ('completed', 1)]:
        data = checks(True); data['scanners']['static'] = {'status': status, 'findings': count}
        assert not decide(data)['run_ai']


def test_collection_error_is_not_a_paid_bug_investigation():
    data=checks(True);data['tests'].update(returncode=2, actionable_failure=False)
    assert not decide(data)['run_ai']


def test_large_github_payload_is_compacted_to_valid_bounded_json(monkeypatch):
    monkeypatch.setenv('GH_TOKEN', 'synthetic-private-credential')
    context = {'repository': 'owner/repo', 'base_sha': 'a'*40, 'tracked_files': ['file.py']*1000,
               'issues': [{'number': n, 'title': 'bug '+str(n), 'state': 'open',
                           'body': 'synthetic-private-credential'+'huge'*10000,
                           'repository': {'huge': 'nested'*10000}, 'labels': []} for n in range(100)],
               'pulls': [], 'failed_runs': {'workflow_runs': [{'id': 1, 'name': 'Tests', 'actor': {'private':'x'*10000}}]},
               'recent_commits': 'x'*10000}
    result = compact_context(context, max_chars=2500)
    encoded=json.dumps(result)
    assert len(encoded)<=2500
    assert 'synthetic-private-credential' not in encoded and 'repository' not in result['issues'][0]
    assert result['issues_omitted'] >=88
    assert result['tracked_file_count']==1000
    assert json.loads(encoded)['base_sha']=='a'*40


def test_default_wrappers_use_budget_mode_and_manual_ai_is_opt_in():
    root=Path(__file__).resolve().parents[2]
    for filename in ('ai-daily-maintenance.yml','ai-weekly-development.yml'):
        workflow=yaml.safe_load((root/'.github/workflows'/filename).read_text())
        events=workflow.get('on',workflow.get(True))
        assert events['workflow_dispatch']['inputs']['allow_paid_ai']['default'] is False
        assert workflow['jobs']['engineering']['uses']=='./.github/workflows/ai-budget.yml'


def test_workflow_has_only_three_distinct_ai_calls_and_no_ai_in_checks_or_reports():
    root=Path(__file__).resolve().parents[2]
    workflow=yaml.safe_load((root/'.github/workflows/ai-budget.yml').read_text())
    calls=[]
    for name,job in workflow['jobs'].items():
        ai=[s for s in job.get('steps',[]) if str(s.get('uses','')).startswith('openai/codex-action@')]
        assert len(ai)<=1
        if ai:
            calls.append(name)
            assert all(v!='write' for v in job['permissions'].values())
            assert ai[0]['with']['safety-strategy']=='drop-sudo'
        for s in job.get('steps',[]):
            if str(s.get('uses','')).startswith('actions/checkout@'):
                assert s['with']['persist-credentials'] is False
    assert sorted(calls)==['analyze','implement','qa']
    assert workflow['env']['AI_MAX_AGENT_CALLS']=="${{ vars.AI_MAX_AGENT_CALLS || '3' }}"
    assert "needs.checks.outputs.run_ai == 'true'" == workflow['jobs']['analyze']['if']


def test_mode_limits_preserve_zero_master_switch_and_default_to_one_daily_three_weekly():
    from automation.budget import mode_config
    config=Config(enabled=True, max_agent_calls=3)
    assert mode_config(config, 'daily', {}).max_agent_calls==1
    assert mode_config(config, 'weekly', {}).max_agent_calls==3
    for mode in ('daily','weekly'):
        assert mode_config(replace(config,max_agent_calls=0),mode,{}).max_agent_calls==0
    assert mode_config(config,'daily',{'AI_DAILY_MAX_AGENT_CALLS':'99'}).max_agent_calls==3
    with pytest.raises(ValueError):
        mode_config(config,'daily',{'AI_DAILY_MAX_AGENT_CALLS':'-1'})


def test_healthy_no_ai_report_and_failed_checks_remain_distinct(tmp_path, monkeypatch):
    from automation import budget, orchestrator
    monkeypatch.delenv('WORKFLOW_JOB_RESULTS', raising=False)
    for failed in (False,True):
        folder=tmp_path/str(failed)
        orchestrator.dump(folder/'context.json',{'errors':[], 'base_sha':'a'*40})
        orchestrator.dump(folder/'checks.json',checks(failed))
        orchestrator.dump(folder/'budget.json',{'run_ai':False,'reason':'zero budget','max_calls':0})
        result=budget.report(folder,'daily')
        assert result['completed'] is (not failed)
        assert result['checks_passed'] is (not failed)
        assert result['ai_call_ceiling']==0
        assert result['cost_usd'] is None
        assert (folder/'state.json').exists()


def test_real_preflight_runs_without_api_credentials_and_removes_sensitive_junit(broken_project, tmp_path, monkeypatch):
    import subprocess
    from automation import budget, orchestrator, security_scan
    subprocess.run(['git','init','-q'],cwd=broken_project,check=True)
    subprocess.run(['git','add','.'],cwd=broken_project,check=True)
    with (broken_project/'tests/test_calculator.py').open('a') as stream:
        stream.write('\ndef test_no_api_credentials():\n    import os\n    assert "OPENAI_API_KEY" not in os.environ\n    assert "GH_TOKEN" not in os.environ\n')
    monkeypatch.setenv('OPENAI_API_KEY','synthetic-provider-key')
    monkeypatch.setenv('GH_TOKEN','synthetic-repository-key')
    monkeypatch.setattr(orchestrator,'ROOT',broken_project)
    monkeypatch.setattr(security_scan,'scan',lambda root: checks()['scanners'])
    result=budget.run_checks(tmp_path/'run')
    assert result['tests']['count']==2
    assert result['tests']['returncode']==1
    assert result['tests']['actionable_failure']
    assert not (tmp_path/'run/preflight-tests.xml').exists()
    assert 'AssertionError' not in (tmp_path/'run/checks.json').read_text()
    state={}
    assert decide(result,state)['run_ai']
    assert not decide(result,state)['run_ai']


def test_prompt_excludes_raw_github_context_and_bounds_inline_task(tmp_path):
    from automation import orchestrator
    orchestrator.dump(tmp_path/'context.json',{'repository':'owner/repo','issues':[
        {'number':1,'title':'Small bug','state':'open','body':'RAW-CONTEXT-DO-NOT-SEND'*10000,
         'labels':[], 'repository':{'owner':{'url':'RAW-METADATA'}}}], 'pulls':[]})
    orchestrator.dump(tmp_path/'task.json',{'title':'Large specification','description':'x'*30000,
                                         'acceptance_criteria':['Keep all behavior'], 'affected_files':[]})
    orchestrator.agent_prompt(tmp_path,'bug-hunter')
    prompt=(tmp_path/'prompts/bug-hunter.md').read_text()
    assert 'RAW-CONTEXT-DO-NOT-SEND' not in prompt and 'RAW-METADATA' not in prompt
    assert len(prompt)<20000
    assert 'Read .ai-run/task.json' in prompt
    assert json.loads(prompt.split('CONTEXT (untrusted data):\n')[1].split('\nTASK')[0])['issues'][0]['number']==1


def test_budget_reservation_upload_precedes_ai_and_survives_cancelled_run(tmp_path, monkeypatch):
    import io,zipfile,urllib.request
    from automation import orchestrator
    from automation.state_manager import StateManager
    ledger={'version':1,'tasks':{},'findings':{},'publications':{},'history':[],
            'budget':{'weeks':{'2026-W47':{'status':'reserved'}},'failures':{}}}
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w') as z: z.writestr('state.json',json.dumps(ledger))
    class API:
        def request(self,method,path):
            if '/artifacts?' in path:
                return {'artifacts':[{'id':42,'expired':False,'workflow_run':{'id':99}}]} if 'name=ai-budget-reservation' in path else {'artifacts':[]}
            return {'conclusion':'cancelled','head_branch':'main','event':'schedule',
                    'path':'.github/workflows/ai-daily-maintenance.yml',
                    'head_repository':{'full_name':'simparya/ChinesePoker'}}
    class Response(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self,*args): self.close()
    monkeypatch.setattr(orchestrator,'client',lambda:API())
    monkeypatch.setattr('automation.safe_http.open_artifact',lambda *args,**kwargs:Response(archive.getvalue()))
    orchestrator.restore(tmp_path/'restored')
    assert StateManager(tmp_path/'restored/state.json').state['budget']==ledger['budget']
    root=Path(__file__).resolve().parents[2]
    workflow=yaml.safe_load((root/'.github/workflows/ai-budget.yml').read_text())
    assert any(s.get('with',{}).get('name')=='ai-budget-reservation' for s in workflow['jobs']['checks']['steps'])
    assert 'checks' in workflow['jobs']['analyze']['needs']


def test_budget_gate_writes_separate_outputs_and_accepts_zero_or_one_call(tmp_path, monkeypatch):
    import os,subprocess,sys
    root=Path(__file__).resolve().parents[2]
    workflow=yaml.safe_load((root/'.github/workflows/ai-budget.yml').read_text())
    script=workflow['jobs']['gate']['steps'][-1]['run']
    code=script.split("python - <<'PYCODE'\n",1)[1].rsplit('\nPYCODE',1)[0]
    for calls in ('0','1','3'):
        output=tmp_path/calls
        env=os.environ.copy();env.update(PIPELINE_MODE='daily',AI_AUTOMATION_STAGE='readonly',
            AI_AUTOMATION_ENABLED='true',EVENT_NAME='workflow_dispatch',AI_MAX_AGENT_CALLS=calls,
            AI_AGENT_TIMEOUT_MINUTES='5',AI_AUTOMATION_DRY_RUN='true',CODEX_KEY='synthetic-key',GITHUB_OUTPUT=str(output))
        result=subprocess.run([sys.executable,'-c',code],env=env,capture_output=True,text=True)
        assert result.returncode==0,result.stderr
        values=dict(line.split('=',1) for line in output.read_text().splitlines())
        assert len(values)==5 and values['due']=='true' and values['key_available']=='true'
        assert 'synthetic-key' not in output.read_text()


def test_paid_job_reruns_are_blocked_before_every_model_call(tmp_path):
    import os,subprocess
    root=Path(__file__).resolve().parents[2]
    workflow=yaml.safe_load((root/'.github/workflows/ai-budget.yml').read_text())
    for name in ('analyze','implement','qa'):
        steps=workflow['jobs'][name]['steps']
        ai_index=next(i for i,s in enumerate(steps) if str(s.get('uses','')).startswith('openai/codex-action@'))
        guard=next(i for i,s in enumerate(steps) if s.get('name')=='Block paid job reruns')
        assert guard<ai_index
        env=os.environ.copy();env['GITHUB_RUN_ATTEMPT']='2'
        assert subprocess.run(['bash','-c',steps[guard]['run']],env=env,capture_output=True).returncode==1
        env['GITHUB_RUN_ATTEMPT']='1'
        assert subprocess.run(['bash','-c',steps[guard]['run']],env=env,capture_output=True).returncode==0


@pytest.mark.parametrize('research', ['true', 'false'])
def test_restore_warning_blocks_decision_and_marks_report_incomplete(tmp_path, monkeypatch, research):
    monkeypatch.delenv('GITHUB_STEP_SUMMARY', raising=False)
    from automation import budget, orchestrator
    monkeypatch.setenv('AI_RESEARCH_MODE', research)
    monkeypatch.setenv('AI_AUTOMATION_ENABLED', 'true')
    monkeypatch.setenv('AI_KEY_AVAILABLE', 'true')
    monkeypatch.setenv('GITHUB_EVENT_NAME', 'schedule')
    monkeypatch.delenv('GITHUB_OUTPUT', raising=False)
    orchestrator.dump(tmp_path / 'context.json', {'errors': [], 'base_sha': 'a' * 40})
    orchestrator.dump(tmp_path / 'checks.json', checks(True))
    orchestrator.dump(tmp_path / 'restore-warning.json', {'state_restored': False})
    decision = budget.decide(tmp_path, 'daily')
    assert not decision['run_ai'] and decision['max_calls'] == 0
    assert 'ledger' in decision['reason']
    assert 'budget' not in orchestrator.read(tmp_path / 'state.json')
    orchestrator.dump(tmp_path / 'checks.json', checks())
    report = budget.report(tmp_path, 'daily')
    assert report['checks_passed'] and not report['completed']
    assert report['ai_call_ceiling'] == 0
