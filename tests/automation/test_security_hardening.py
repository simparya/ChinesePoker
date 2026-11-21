"""Security boundary regressions; no live network or paid AI calls."""
from pathlib import Path
from urllib.request import Request
import pytest
from automation import safe_http


@pytest.mark.parametrize('url', ['file:///etc/passwd','http://api.github.com/repos/o/r',
    'https://evil.example/repos/o/r','https://api.github.com@evil.example/',
    'https://user@api.github.com/','https://api.github.com:444/', 'https://api.github.com/#fragment'])
def test_transport_rejects_nonapproved_endpoints_before_network(url, monkeypatch):
    monkeypatch.setattr(safe_http,'build_opener',lambda *args: pytest.fail('Rejected URL reached network'))
    with pytest.raises(ValueError): safe_http.open_api(Request(url))
    with pytest.raises(ValueError): safe_http.open_artifact(Request(url))


def test_rest_requests_never_follow_redirects_into_another_repository():
    req=Request('https://api.github.com/repos/owner/repo/issues',headers={'Authorization':'Bearer synthetic-token'})
    with pytest.raises(ValueError):
        safe_http.ArtifactRedirectHandler().redirect_request(req,None,302,'Found',{},'https://api.github.com/repos/other/repo/issues')


def test_signed_artifact_redirect_strips_credentials_and_preserves_signature():
    req=Request('https://api.github.com/repos/owner/repo/actions/artifacts/1/zip',
                headers={'Authorization':'Bearer synthetic-token','Cookie':'synthetic-cookie',
                         'Proxy-Authorization':'Basic synthetic-proxy'})
    destination='https://productionresultssa1.blob.core.windows.net/artifacts/zip?sig=synthetic-signature'
    redirected=safe_http.ArtifactRedirectHandler(True).redirect_request(req,None,302,'Found',{},destination)
    assert redirected.full_url==destination
    assert redirected.get_header('Authorization') is None
    assert redirected.get_header('Cookie') is None
    assert not any(key.lower()=='proxy-authorization' for key in redirected.headers)
    for unsafe in ('file:///tmp/private','http://productionresultssa1.blob.core.windows.net/x',
                   'https://productionresultssa1.blob.core.windows.net.evil.example/x'):
        with pytest.raises(ValueError):
            safe_http.ArtifactRedirectHandler(True).redirect_request(req,None,302,'Found',{},unsafe)


def test_secure_junit_parser_rejects_entity_expansion(tmp_path,monkeypatch):
    from automation import budget,orchestrator,security_scan
    class Process:
        returncode=0
        def communicate(self,timeout): return '', ''
    def launch(command,**kwargs):
        junit=Path(next(arg.split('=',1)[1] for arg in command if arg.startswith('--junitxml=')))
        junit.write_text('<!DOCTYPE testsuites [<!ENTITY label "sensitive-expanded-fixture">]>'
                         '<testsuites><testsuite><testcase name="&label;"/></testsuite></testsuites>')
        return Process()
    monkeypatch.setattr(orchestrator,'ROOT',tmp_path)
    monkeypatch.setattr(budget.subprocess,'Popen',launch)
    monkeypatch.setattr(budget,'source_digest',lambda root:'fixture-hash')
    monkeypatch.setattr(security_scan,'scan',lambda root:{'static':{'status':'completed','findings':0}})
    result=budget.run_checks(tmp_path/'run')
    assert result['tests']['count']==0
    assert result['tests']['passed'] is False
    assert not (tmp_path/'run/preflight-tests.xml').exists()
    assert 'sensitive-expanded-fixture' not in (tmp_path/'run/checks.json').read_text()


def test_declared_cryptography_floor_allows_fixed_release_and_excludes_old_release():
    import tomllib
    from packaging.requirements import Requirement
    root=Path(__file__).resolve().parents[2]
    project=tomllib.loads((root/'pyproject.toml').read_text())
    entries=[next(s for s in project['project']['dependencies'] if s.startswith('cryptography')),
             next(s for s in (root/'public_web/requirements.txt').read_text().splitlines() if s.startswith('cryptography'))]
    for entry in entries:
        requirement=Requirement(entry)
        assert '50.0.2' in requirement.specifier
        assert '46.0.7' not in requirement.specifier
