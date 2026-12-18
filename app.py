"""Streamlit competition game: streamlit run app.py."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import time
import streamlit as st
from game.cards import label


def load_runtime():
    """Import numerical libraries after the page shell can display progress/errors."""
    global validate_settings, validate_deal, validate_state, load_policy
    global np, pd, deal, load_rules, rank, category, enumerate_layouts, valid
    global score_table, arrange, DEFAULT_MIXTURE, scenarios, optimize, choose, play_dealer, DealerObservation, checked_result
    import numpy as np
    import pandas as pd
    from game.inputs import validate_settings, validate_deal, validate_state
    from agents.policy_artifact import load_policy
    from game.deck import deal
    from game.hand_ranking import load_rules, rank, category
    from game.layout import enumerate_layouts, valid
    from game.scoring import score_table
    from agents.opponent_simulator import arrange, DEFAULT_MIXTURE, scenarios
    from agents.monte_carlo_optimizer import optimize
    from agents.rule_distiller import choose
    from agents.live_dealer import play_dealer, DealerObservation
    from game.objective import checked_result


ROOT=Path(__file__).resolve().parent
ROW_NAMES=('Front','Middle','Back')
SUIT_PATHS={
 'c':'M-3 1 C-12 5-12-6-5-5 C-10-15 10-15 5-5 C12-6 12 5 3 1 L5 9 H-5 Z',
 'd':'M0-11 8 0 0 11-8 0Z',
 'h':'M0 10 C-3 6-11 1-10-5 C-9-12-2-12 0-6 C2-12 9-12 10-5 C11 1 3 6 0 10Z',
 's':'M0-11 C-3-7-11-2-10 3 C-9 9-3 8-1 4 L-4 11 H4 L1 4 C3 8 9 9 10 3 C11-2 3-7 0-11Z'}


def card_svg(card):
    name=label(card);face,suit,_,copy=name
    face='10' if face=='T' else face
    color='#b72238' if suit in 'dh' else '#18232c'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 140" role="img" aria-label="{name}" style="width:100%;max-width:96px"><rect x="1" y="1" width="98" height="138" rx="6" fill="#fffdf6" stroke="#bcb9b0"/><g fill="{color}" font-family="Arial,sans-serif"><text x="8" y="23" font-size="19" font-weight="bold">{face}</text><path d="{SUIT_PATHS[suit]}" transform="translate(50 70) scale(2)"/><text x="8" y="128" font-size="11">Copy {copy}</text></g></svg>'


def start_round(difficulty,budget,seed):
    load_runtime()
    validate_settings(difficulty,budget,seed)
    rules=load_rules(ROOT/'config/rules.yaml');rng=np.random.default_rng(seed);hands=deal(rng)
    validate_deal(hands,4)
    observation=DealerObservation(hands[0],rules,difficulty,budget)
    # Reproducible practice decisions without exposing the shuffle seed or state.
    streams=[np.random.default_rng(sorted(hand)) for hand in hands]
    decision=play_dealer(observation,streams[0],ROOT)
    layouts=[decision.layout,None,arrange(hands[2],'balanced',rules,streams[2]),arrange(hands[3],'greedy',rules,streams[3])]
    initial=arrange(hands[1],'random',rules,streams[1])
    state={'seed':seed,'difficulty':difficulty,'rules':rules.metadata(),'hands':hands,
            'layouts':layouts,'initial':initial,'revealed':False,'comparison':None,'budget':budget}
    if decision.fallback_reason:
        state['fallback_reason']=decision.fallback_reason
    validate_state(state,rules,4)
    return state


def submit_round(game, proposed, rules):
    """Commit the reveal only after both the scorer and referee agree."""
    validate_state(game, rules, 4)
    if game['revealed']:
        raise ValueError('Round already revealed')
    layouts = list(game['layouts'])
    layouts[1] = deepcopy(proposed)
    checked = checked_result(score_table, game['hands'], layouts, rules)
    game.update(layouts=layouts, score=checked, revealed=True)


def flush_practice_logs(log, pending):
    """Publish a whole batch only after the staged JSONL file closes cleanly."""
    from filelock import FileLock

    log.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(log) + '.lock', timeout=1), TemporaryDirectory(dir=log.parent) as folder:
        staged = Path(folder) / log.name
        with staged.open('xb') as stream:
            try:
                previous = log.open('rb')
            except FileNotFoundError:
                pass
            else:
                with previous:
                    shutil.copyfileobj(previous, stream)
                    if previous.tell():
                        previous.seek(-1, 2)
                        if previous.read(1) != b'\n':
                            stream.write(b'\n')
            for record in pending:
                stream.write(record)
        staged.chmod(0o600)
        staged.replace(log)
        pending.clear()


def main():
    st.set_page_config(page_title='Two-deck Chinese Poker',layout='wide',initial_sidebar_state='expanded')
    st.title('Chinese Poker: human vs. AI dealer')
    st.write('Two physical decks. You face the dealer alongside two simulated opponents. The dealer wins ties; its objective is rows won out of nine.')
    try:
        with st.spinner('Loading game engine...'):
            load_runtime()
    except (ImportError, OSError) as exc:
        st.error('The game engine could not load a required package. See the details below.')
        st.code('python -m pip install -r requirements-play.txt')
        st.info('If the error mentions Application Control, use an administrator-approved environment. The game does not require scikit-learn; training new rules does.')
        with st.expander('Startup error details',expanded=True):
            st.code(f'{type(exc).__name__}: {exc}')
        return
    # Keep verified records separate from the current game so a new deal
    # cannot discard an earlier unsaved reveal. Retry on each session rerun.
    pending = st.session_state.setdefault('pending_game_logs', [])
    if pending:
        log = ROOT / 'outputs/human_games/games.jsonl'
        try:
            flush_practice_logs(log, pending)
        except OSError:
            st.warning('Practice log unavailable. Unsaved rounds will retry while this session stays open.')
            st.button('Retry saving practice log')
    with st.sidebar:
        st.header('New round')
        difficulty=st.selectbox('Dealer difficulty',['Easy','Medium','Hard','Expert'])
        budget=st.number_input('Expert scenario tables',min_value=2,max_value=512,value=16,step=2)
        seed=st.number_input('Round seed',min_value=0,max_value=2**53-1,value=10413,step=1)
        if st.button('Start game / new round'):
            try:
                with st.spinner('Dealing and arranging AI cards...'):
                    game=start_round(difficulty,budget,seed)
                for key in list(st.session_state):
                    if key.startswith(('row_','swap_')):del st.session_state[key]
                st.session_state.game=game
            except ValueError as exc:st.error(str(exc))
        st.caption('Change the seed for a different deal. Configurable conventions are in config/rules.yaml.')
    if 'game' not in st.session_state:
        st.info('Choose a difficulty, then start a game.');return
    game=st.session_state.game
    try:
        rules=load_rules(ROOT/'config/rules.yaml')
        validate_state(game,rules,4)
    except ValueError:
        st.error('Round is invalid or rules changed. Start a new round.');return
    if game.get('fallback_reason'):
        st.warning('The requested dealer was unavailable. This round uses the balanced fallback.')
    st.caption(f"Round seed {game['seed']} | {game['difficulty']} dealer. Copy A/B identifies each physical card.")
    human=game['hands'][1]
    for j,row in enumerate(game['initial']):
        for c in row:
            key=f'row_{c}'
            if key not in st.session_state:st.session_state[key]=ROW_NAMES[j]
    st.subheader('Your 13 cards')
    if not game['revealed']:
        with st.expander('Swap two cards between rows'):
            first=st.selectbox('First card',human,format_func=label,key='swap_first')
            second=st.selectbox('Second card',human,format_func=label,key='swap_second')
            if st.button('Swap rows'):
                st.session_state[f'row_{first}'],st.session_state[f'row_{second}']=st.session_state[f'row_{second}'],st.session_state[f'row_{first}']
    for start in (0,7):
        columns=st.columns(7)
        for col,c in zip(columns,human[start:start+7]):
            with col:
                st.markdown(card_svg(c),unsafe_allow_html=True)
                st.selectbox(label(c),ROW_NAMES,key=f'row_{c}',disabled=game['revealed'],label_visibility='collapsed')
    proposed=tuple(tuple(c for c in human if st.session_state[f'row_{c}']==name) for name in ROW_NAMES)
    st.write(' | '.join(f'{name}: {len(row)}/{size}' for name,row,size in zip(ROW_NAMES,proposed,(3,5,5))))
    legal=valid(human,proposed,rules)
    if not legal:st.warning('Fouled proposal: use 3/5/5 cards, front <= middle <= back, and the configured duplicate/five-of-a-kind conventions.')
    if not game['revealed'] and st.button('Submit arrangement',disabled=not legal):
        try:
            submit_round(game, proposed, rules)
        except ValueError:
            st.error('Could not verify this round. No result was recorded.')
            return
        record = {key: game[key] for key in ('seed', 'difficulty', 'rules', 'hands', 'layouts', 'score')}
        record.update(fallback_reason=game.get('fallback_reason'), qualitative_only=True)
        pending.append((json.dumps(record) + '\n').encode('utf-8'))
        st.rerun()
    if not game['revealed']:
        st.info('AI cards and arrangements remain hidden until you submit. Your initial layout is random and legal; edit it to test your own ideas.');return
    score=game['score'];st.metric('Total dealer row wins',f"{score['dealer_wins']} / 9")
    comparisons=[]
    for opponent in range(3):
        for j,name in enumerate(ROW_NAMES):
            tied=score['ties'][opponent][j]
            comparisons.append({'opponent':('You','Bot 2','Bot 3')[opponent],'row':name,
                                'dealer':category(score['strengths'][0][j]),
                                'opponent_hand':category(score['strengths'][opponent+1][j]),
                                'result':'Tie - dealer wins' if tied else 'Dealer wins' if score['comparisons'][opponent][j] else 'Opponent wins'})
    st.dataframe(pd.DataFrame(comparisons),hide_index=True)
    for i,name in enumerate(('AI dealer','You','Bot 2','Bot 3')):
        st.subheader(name)
        for j,row in enumerate(game['layouts'][i]):
            st.caption(f'{ROW_NAMES[j]} - {category(rank(row,rules))}')
            st.markdown('<div style="display:flex;gap:8px">'+''.join(card_svg(c) for c in row)+'</div>',unsafe_allow_html=True)
    st.download_button('Download completed round',json.dumps({k:v for k,v in game.items() if k!='comparison'},indent=2),file_name='human_game.json')
    st.subheader('Distilled policy vs. full optimizer')
    st.caption('Uses the same dealer hand and shared fresh opponent scenarios. These are Monte Carlo estimates, not outcomes against your submitted arrangement.')
    if st.button('Run paired policy comparison'):
        try:
            models={name:load_policy(ROOT,name,rules) for name in ('simple','balanced','advanced')}
        except ValueError as exc:
            st.error(str(exc));return
        with st.spinner('Comparing legal layouts on common scenarios...'):
            rng=np.random.default_rng(game['seed']+1000000);layouts=enumerate_layouts(game['hands'][0],rules)
            sample=scenarios(layouts.hand,rules,DEFAULT_MIXTURE,rng,game['budget'])
            from agents.reward import sampled_wins, verify_estimate
            full=optimize(layouts,DEFAULT_MIXTURE,rng,sampled=sample.copy())
            verify_estimate(game['hands'][0],rules,full,sample)
            result=[{'policy':'Full optimizer','estimated_rows_won':full.expected_wins,'decision_seconds':full.seconds,'layout':full.layout}]
            for name,model in models.items():
                started=time.perf_counter();rows=choose(layouts,model)
                wins=sampled_wins(game['hands'][0],rules,rows,sample)
                result.append({'policy':name,'estimated_rows_won':float(wins.sum()/len(sample)),
                               'decision_seconds':time.perf_counter()-started,'layout':rows})
            game['comparison']=result
    if game['comparison'] is not None:st.dataframe(pd.DataFrame(game['comparison']),hide_index=True)


if __name__=='__main__':main()
