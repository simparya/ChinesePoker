from pathlib import Path
from streamlit.testing.v1 import AppTest


def test_complete_streamlit_round():
    app=AppTest.from_file(str(Path(__file__).resolve().parent.parent/'app.py'),default_timeout=30).run()
    assert not app.exception
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert sum('<svg' in m.value for m in app.markdown)==13
    assert not app.metric
    submit=next(b for b in app.button if b.label=='Submit arrangement')
    assert not submit.disabled
    submit.click().run()
    assert not app.exception
    assert app.metric[0].label=='Total dealer row wins'
    assert len(app.dataframe[0].value)==9
    assert all(not row for row in app.exception)
    # Full rendered layouts are only present after commit.
    assert sum('<svg' in m.value for m in app.markdown)==25


def test_hard_and_expert_available():
    app=AppTest.from_file(str(Path(__file__).resolve().parent.parent/'app.py'),default_timeout=30).run()
    for level in ('Hard','Expert'):
        app.sidebar.selectbox[0].select(level)
        app.sidebar.number_input[0].set_value(2)
        app.sidebar.button[0].click().run()
        assert not app.exception
        assert sum('<svg' in m.value for m in app.markdown)==13
