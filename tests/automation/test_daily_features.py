"""Daily feature opt-in, spend reservations and meaningful small-patch gates."""
from datetime import datetime, timezone
import pytest
from automation import budget, orchestrator
from automation.config import Config
from automation.state_manager import StateManager


def healthy():
    return {'tests':{'passed':True,'actionable_failure':False,'failed_ids':[]},
            'scanners':{'static':{'status':'completed','findings':0},'dependencies':{'status':'completed','findings':0}},
            'source_digest':'source'}


def choose(state=None,now=None,config=None,**kwargs):
    return budget.choose_run(healthy(),state if state is not None else {},config or Config(enabled=True,stage='features'),
                             'daily',key_available=True,daily_features=True,
                             now=now or datetime(2026,11,21,13,tzinfo=timezone.utc),**kwargs)


def test_daily_features_are_explicit_opt_in_and_use_feature_research_role():
    assert not budget.choose_run(healthy(),{},Config(enabled=True,stage='features'),'daily',key_available=True)['run_ai']
    result=choose()
    assert result['run_ai'] and result['allow_implementation']
    assert result['role']=='feature-researcher' and result['work_kind']=='feature'


@pytest.mark.parametrize('config',[Config(enabled=False,stage='features'),Config(enabled=True,stage='readonly'),
    Config(enabled=True,stage='features',max_agent_calls=0),Config(enabled=True,stage='features',max_agent_calls=1),
    Config(enabled=True,stage='features',max_agent_calls=2)])
def test_daily_feature_flag_does_not_override_disable_stage_or_qa_budget(config):
    assert not choose(config=config)['run_ai']


def test_daily_feature_reservations_follow_indianapolis_date_and_block_repeated_attempts():
    state={}
    assert choose(state,datetime(2026,11,22,2,tzinfo=timezone.utc))['run_ai']
    assert not choose(state,datetime(2026,11,22,4,tzinfo=timezone.utc))['run_ai']
    assert choose(state,datetime(2026,11,22,6,tzinfo=timezone.utc))['run_ai']
    assert set(state['budget']['days'])=={'2026-11-21','2026-11-22'}


def test_daily_features_do_not_bypass_manual_paid_consent_or_failed_baselines():
    assert not choose(manual=True)['run_ai']
    data=healthy();data['tests'].update(passed=False,actionable_failure=False)
    assert not budget.choose_run(data,{},Config(enabled=True,stage='features'),'daily',key_available=True,daily_features=True)['run_ai']
    data=healthy();data['tests'].update(passed=False,actionable_failure=True,failed_ids=['tests.test_rules::test_rank'])
    result=budget.choose_run(data,{},Config(enabled=True,stage='features'),'daily',key_available=True,daily_features=True)
    assert result['run_ai'] and result['role']=='bug-hunter'


def test_weekly_feature_spending_is_skipped_when_daily_features_enabled():
    result=budget.choose_run(healthy(),{},Config(enabled=True,stage='features'),'weekly',key_available=True,daily_features=True)
    assert not result['run_ai'] and 'redundant' in result['reason']


def feature(name):
    return {'name':name,'problem':'A useful missing behavior','user_benefit':'Clearer poker analysis',
            'approach':'Small change with regression coverage','complexity':'small','risks':[],
            'acceptance_criteria':['New behavior is verified'],
            'scores':{'user_value':4,'feasibility':4,'reliability':4,'maintenance':4,'risk':4}}


def test_daily_aggregate_creates_small_feature_task_and_avoids_completed_top_proposal(tmp_path,monkeypatch):
    monkeypatch.setenv('AI_AUTOMATION_STAGE','features')
    proposals=[feature('Already completed'),feature('New useful feature'),feature('Another candidate')]
    # Choose a deterministic ordering without depending on tied name sorting.
    proposals[0]['scores']['user_value']=5
    key='feature-'+__import__('hashlib').sha256(proposals[0]['name'].encode()).hexdigest()
    state=StateManager(tmp_path/'state.json');state.complete(key)
    orchestrator.dump(tmp_path/'context.json',{'base_sha':'a'*40,'issues':[],'pulls':[]})
    orchestrator.dump(tmp_path/'budget.json',{'role':'feature-researcher','work_kind':'feature','allow_implementation':True})
    orchestrator.dump(tmp_path/'outputs/feature-researcher.json',{'agent':'feature-researcher','status':'ok',
        'summary':'Three scoped useful proposals','findings':[],'features':proposals,'task':None})
    result=budget.aggregate(tmp_path,'daily')
    task=orchestrator.read(tmp_path/'task.json')
    assert result['complete']
    assert task['role']=='feature-developer' and task['title']!='Already completed'
    assert task['small_feature_limits']=={'max_files':3,'max_changed_lines':150}
    assert 'Daily feature limits' in (tmp_path/'prompts/feature-developer.md').read_text()


def test_small_feature_limits_require_application_change_and_tests(tmp_path,monkeypatch):
    orchestrator.dump(tmp_path/'task.json',{'small_feature_limits':{'max_files':3,'max_changed_lines':150}})
    orchestrator.dump(tmp_path/'context.json',{'base_sha':'a'*40})
    monkeypatch.setattr(orchestrator,'git',lambda *args:'')
    valid=[{'path':'game/example.py','content':'value = 1\n'},
           {'path':'tests/test_example.py','content':'def test_value():\n    assert True\n'}]
    budget.enforce_small_feature(tmp_path,valid)
    with pytest.raises(ValueError,match='regression test'):budget.enforce_small_feature(tmp_path,valid[:1])
    with pytest.raises(ValueError,match='application code'):
        budget.enforce_small_feature(tmp_path,[{'path':'README.md','content':'update'},valid[1]])
    with pytest.raises(ValueError,match='file budget'):
        budget.enforce_small_feature(tmp_path,valid+[{'path':'game/a.py','content':'x'},{'path':'game/b.py','content':'y'}])
    with pytest.raises(ValueError,match='changed-line'):
        budget.enforce_small_feature(tmp_path,[dict(valid[0],content='value=1\n'*151),valid[1]])
