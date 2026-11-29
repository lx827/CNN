"""冻结或重放跨测点齿轮OR规则；evaluate只消费已冻结规则，不重新选参。"""
import argparse
import json
from collections import defaultdict
from pathlib import Path
import numpy as np
from experiment_config import ROOT, load_experiment, resolution, limited, require_cqu


def run(CONFIG, phase, output):
    P = output
    P.mkdir(parents=True, exist_ok=True)
    rows=json.loads((ROOT/CONFIG["input_directory"]/"cqu_rows.json").read_text(encoding="utf8"))
    trainval=[r for r in rows if r['split'] in ('train','validation')]
    labels=sorted({r['label'] for r in trainval})
    faults=[s for s in labels if s.startswith('Gear_')]
    records={split:sorted({r['record_id'] for r in trainval if r['split']==split}) for split in ('train','validation')}
    truth={split: {r['record_id']:r['label'] for r in trainval if r['split']==split} for split in records}
    lookup={(r['record_id'],r['channel'],r['method']):r for r in trainval}
    def mask(rule,split):
        a=[]
        for rid in records[split]:
            item=lookup[(rid,rule['channel'],rule['method'])]['metrics'][rule['metric']]
            value=item.get('value')
            a.append(bool(value>rule['threshold'] if rule['direction']=='above' else value<rule['threshold']) if item.get('evaluable') else False)
        return np.array(a)
    def stats(pred,split):
        ls=np.array([truth[split][rid] for rid in records[split]])
        recalls={f:float(np.mean(pred[ls==f])) for f in faults if np.any(ls==f)}
        fpr=float(np.mean(pred[~np.isin(ls,faults)])) if np.any(~np.isin(ls,faults)) else None
        healthy=float(np.mean(pred[ls=='Health'])) if np.any(ls=='Health') else None
        return {'by_fault':recalls,'minimum_recall':min(recalls.values()) if recalls else None,'mean_recall':float(np.mean(list(recalls.values()))) if recalls else None,'nongear_fpr':fpr,'healthy_fpr':healthy}
    if phase == "freeze":
        candidates=[]
        for channel in CONFIG['channels']:
            for method in CONFIG['methods']:
                selected=[r for r in trainval if r['split']=='train' and r['channel']==channel and r['method']==method]
                for metric in selected[0]['metrics']:
                    if metric in CONFIG['excluded_metrics'] or any(not r['metrics'][metric].get('evaluable') for r in selected): continue
                    thresholds=np.unique(np.quantile([r['metrics'][metric]['value'] for r in selected],np.linspace(0,1,CONFIG['threshold_quantile_count'])))
                    for direction in CONFIG['directions']:
                        for threshold in thresholds:
                            rule={'channel':channel,'method':method,'metric':metric,'field':'value','direction':direction,'threshold':float(threshold)}
                            tr=mask(rule,'train'); st=stats(tr,'train')
                            if st['nongear_fpr']<=CONFIG['nongear_fpr_maximum'] and st['healthy_fpr']<=CONFIG['healthy_fpr_maximum']:
                                candidates.append((rule,tr,mask(rule,'validation')))
        current={s:np.zeros(len(records[s]),dtype=bool) for s in records}
        chosen=[]
        for step in range(CONFIG['maximum_rules']):
            best=None
            for rule,tr,va in candidates:
                nt=current['train']|tr; nv=current['validation']|va
                ts,vs=stats(nt,'train'),stats(nv,'validation')
                if any(s['nongear_fpr']>CONFIG['nongear_fpr_maximum'] or s['healthy_fpr']>CONFIG['healthy_fpr_maximum'] for s in (ts,vs)): continue
                objective=(vs['minimum_recall'],vs['mean_recall']-CONFIG['false_positive_penalty']*vs['nongear_fpr'],ts['minimum_recall'],ts['mean_recall']-CONFIG['false_positive_penalty']*ts['nongear_fpr'])
                if best is None or objective>best[0]: best=(objective,rule,nt,nv,ts,vs)
            if best is None: break
            if chosen and best[0][:2]<=chosen[-1]['selection_objective'][:2]: break
            _,rule,current['train'],current['validation'],ts,vs=best
            chosen.append({'rule':rule,'train':ts,'validation':vs,'selection_objective':best[0]})
        frozen={'rules':[c['rule'] for c in chosen],'selection':chosen,'constraints':{'maximum_rules':CONFIG['maximum_rules'],'healthy_fpr_maximum':CONFIG['healthy_fpr_maximum'],'all_nongear_fpr_maximum':CONFIG['nongear_fpr_maximum']},'selection_splits':['train','validation'],'test_blind':False,'prediction':'OR of fixed method/channel metrics; generic gear anomaly only; no true label used at inference'}
        (P/'cqu_fusion_rules.json').write_text(json.dumps(frozen,ensure_ascii=False,indent=2),encoding='utf8')
    else:
        frozen=json.loads((ROOT/CONFIG["frozen_rules"]).read_text(encoding="utf8"))
    # 以下才读取测试侧向量，规则已经冻结并写出。
    test=[r for r in rows if r['split']=='test']
    if CONFIG['limit_records'] is not None:
        selected_ids={r['record_id'] for r in limited({r['record_id']:r for r in test}.values(),CONFIG)}
        test=[r for r in test if r['record_id'] in selected_ids]
    lookup={(r['record_id'],r['channel'],r['method']):r for r in test}
    records['test']=sorted({r['record_id'] for r in test}); truth['test']={r['record_id']:r['label'] for r in test}
    pred=np.zeros(len(records['test']),dtype=bool)
    for rule in frozen['rules']:pred |=mask(rule,'test')
    result={'frozen_rules':frozen,'test':stats(pred,'test'),'records':[{'record_id':rid,'label':truth['test'][rid],'prediction':bool(v)} for rid,v in zip(records['test'],pred)]}
    (P/'cqu_fusion_estimate.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'rules':frozen['rules'],'test':result['test']},ensure_ascii=False,indent=2))

    from cqu_gear_methods import grouped_scores

    rows=json.loads((ROOT/CONFIG["input_directory"]/"cqu_rows.json").read_text(encoding="utf8"))
    rules=frozen['rules']
    all_scores={}
    for split in ('train','validation','test'):
        record_rows=defaultdict(list)
        for row in rows:
            if row['split']==split:record_rows[row['record_id']].append(row)
        predictions=[]
        for rid,items in record_rows.items():
            lookup={(r['channel'],r['method']):r for r in items}
            decisions=[]
            for rule in rules:
                metric=lookup[(rule['channel'],rule['method'])]['metrics'][rule['metric']]
                value=metric['value']
                decisions.append(bool(value>rule['threshold'] if rule['direction']=='above' else value<rule['threshold']) if metric.get('evaluable') else None)
            predictions.append({'label':items[0]['label'],'positive':items[0]['label'].startswith('Gear_'),'prediction': True if True in decisions else False if all(d is False for d in decisions) else None})
        all_scores[split]=grouped_scores(predictions)
    profile={'rules':rules,'channel_methods':CONFIG['channel_methods'],
        'selection':frozen['selection'],'constraints':frozen['constraints'],'scores':all_scores,
        'scope':'CQU original signed24 counts, fixed first5s at10kHz; fixed method/channel OR anonymous gear anomaly; repeat3 previously read, development estimate only',
        'test_used_for_selection':False,'test_is_new_blind_test':False}
    frozen.update({'scores':all_scores,'record_profiles':{CONFIG['_resolved_profile']['calibration']['record_profile']:profile}})
    if phase == 'freeze':
        (P/'cqu_fusion_rules.json').write_text(json.dumps(frozen,ensure_ascii=False,indent=2),encoding='utf8')
        (P/'cqu_record_profile.json').write_text(json.dumps({'record_profiles':{CONFIG['_resolved_profile']['calibration']['record_profile']:profile}},ensure_ascii=False,indent=2),encoding='utf8')
    (P/'resolved_configuration.json').write_text(json.dumps(resolution(CONFIG),ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(all_scores,ensure_ascii=False,indent=2))



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT/"configs/experiments/gear_fusion.yaml")
    parser.add_argument("--dataset-profile")
    parser.add_argument("--phase", choices=("freeze", "evaluate"), default="evaluate")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    config = load_experiment(args.config, args.dataset_profile)
    require_cqu(config)
    if args.limit is not None:
        if args.phase == "freeze":
            parser.error("--limit不允许用不完整样本重新冻结阈值")
        config["limit_records"] = args.limit
    run(config, args.phase, args.output or ROOT/config["output_directory"])


if __name__ == "__main__":
    main()
