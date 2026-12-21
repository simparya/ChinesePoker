"""Reproducible CLI: python main.py all --help."""
import argparse
import json
from pathlib import Path
import importlib.metadata
import numpy as np
import pandas as pd
from game.hand_ranking import load_rules
from training.dataset_generator import generate
from agents.orchestrator import Orchestrator
from agents.policy_artifact import load_saved_policy
from evaluation.tournament import tournament
from evaluation.experiments import optimization_benchmark, adaptation_benchmark
from evaluation.reports import reports
from evaluation.experiment_reports import summarize_experiments
from evaluation.audit import audit


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['all','train','evaluate','experiments'])
    parser.add_argument('--rules',default='config/rules.yaml')
    parser.add_argument('--output',default='outputs')
    parser.add_argument('--train-deals',type=int,default=96)
    parser.add_argument('--test-deals',type=int,default=24)
    parser.add_argument('--budget',type=int,default=16)
    parser.add_argument('--opponent-budget',type=int,default=4)
    parser.add_argument('--seed',type=int,default=10413)
    parser.add_argument('--benchmark-deals',type=int,default=4)
    parser.add_argument('--adaptation-rounds',type=int,default=16)
    args=parser.parse_args()
    if min(args.train_deals,args.test_deals,args.budget,args.benchmark_deals,args.opponent_budget)<2 or args.adaptation_rounds<4:
        parser.error('counts and budgets must be >=2; adaptation rounds >=4')
    rules=load_rules(args.rules);root=Path(args.output)
    for folder in ('datasets','models','rules','results'):(root/folder).mkdir(parents=True,exist_ok=True)
    if args.command in ('all','train'):
        frame,metadata=generate(args.train_deals,args.budget,args.seed,rules,args.output)
        models,counts=Orchestrator(rules).distill(frame,metadata,args.output)
    else:
        frame=pd.read_csv(root/'datasets/training.csv')
        metadata=json.loads((root/'datasets/training_metadata.json').read_text())
        if not rules.matches(metadata['rules']):raise ValueError('Training rules differ from current rules')
        models={name:load_saved_policy(root,name,rules)
                for name in ('simple','balanced','advanced','decision_list','threshold')}
        counts={name:len([v for v in model.get('left',[]) if v==-1]) for name,model in models.items()}
    if args.command in ('all','evaluate'):
        training_hands={tuple(json.loads(h)) for h in frame.hand.unique()}
        result=tournament(args.test_deals,args.budget,args.seed+100000,rules,models,args.output,training_hands=training_hands,opponent_budget=args.opponent_budget)
        meta={'training':metadata,'evaluation_seed':args.seed+100000,'test_deals':args.test_deals,
              'budget':args.budget,'opponent_mc_budget':args.opponent_budget,'rules':rules.metadata(),
              'versions':{name:importlib.metadata.version(name) for name in ('numpy','pandas','scipy','scikit-learn')}}
        audit(args.output)
        summary=reports(result,meta,counts,args.output)
        (root/'results/experiment.json').write_text(json.dumps(meta,indent=2)+'\n')
        print(summary[summary.population=='all'][['policy','mean_rows_won','ci95_low','ci95_high','paired_gap_vs_mc']].to_string(index=False),flush=True)
    if args.command in ('all','experiments'):
        optimization_benchmark(rules,args.benchmark_deals,(4,16,64),args.seed+200000,args.output)
        adaptation_benchmark(rules,args.adaptation_rounds,min(args.budget,8),args.seed+300000,args.output)
    summarize_experiments(args.output)
    print('Completed',args.command,flush=True)


if __name__=='__main__':main()
