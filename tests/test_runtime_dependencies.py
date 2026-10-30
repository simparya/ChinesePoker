"""Game inference must work even if sklearn is unavailable or policy-blocked."""
from pathlib import Path
import subprocess
import sys


def test_all_difficulties_without_sklearn():
    root=Path(__file__).resolve().parent.parent
    script=r'''
import importlib.abc
import sys
class BlockSklearn(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'sklearn' or fullname.startswith('sklearn.'):
            raise ImportError('DLL load failed: simulated Application Control block')
sys.meta_path.insert(0, BlockSklearn())
from app import start_round
from game.layout import valid
from game.hand_ranking import Rules
for mode in ('Easy','Medium','Hard','Expert'):
    game=start_round(mode,2,10413)
    for index in (0,2,3):
        assert valid(game['hands'][index],game['layouts'][index],Rules(**game['rules']))
assert not any(m=='sklearn' or m.startswith('sklearn.') for m in sys.modules)
from agents.rule_distiller import train_models
try:
    train_models(None,None,None)
except RuntimeError as error:
    assert 'Playing with saved models does not' in str(error)
else:
    raise AssertionError('Training must explain its unavailable dependency')
print('All four game modes passed without importing sklearn')
'''
    result=subprocess.run([sys.executable,'-c',script],cwd=root,capture_output=True,text=True,timeout=60)
    assert result.returncode==0,result.stdout+result.stderr
