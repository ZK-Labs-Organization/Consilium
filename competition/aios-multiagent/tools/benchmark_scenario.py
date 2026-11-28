"""Paired serial/four-worker benchmark for one labeled AIOS incident fixture."""
import argparse
import hashlib
import json
import math
import os
import platform
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time
import uuid

import requests
from scenario_runner import run as run_scenario
from score_scenarios import score


def percentile(values, fraction):
    ordered=sorted(values)
    return ordered[max(0, math.ceil(fraction*len(ordered))-1)] if ordered else None


def source_head(project_root):
    marker=project_root/'.git'
    if marker.is_dir():
        return subprocess.check_output(['git','-C',str(project_root),'rev-parse','HEAD'],
                                        text=True,stderr=subprocess.DEVNULL).strip()
    text=marker.read_text(encoding='utf-8').strip()
    if not text.startswith('gitdir:'):
        raise ValueError('malformed worktree gitdir pointer')
    gitdir_text=text.split(':',1)[1].strip()
    if os.name=='nt':
        gitdir=Path(gitdir_text)
    else:
        gitdir=Path(subprocess.check_output(['wslpath','-u',gitdir_text],text=True).strip())
    head=(gitdir/'HEAD').read_text(encoding='ascii').strip()
    if not head.startswith('ref: '):
        return head
    ref=head[5:]
    common_file=gitdir/'commondir'
    common=(gitdir/common_file.read_text(encoding='ascii').strip()).resolve() if common_file.exists() else gitdir
    for base in (gitdir,common):
        ref_file=base/ref
        if ref_file.is_file():
            return ref_file.read_text(encoding='ascii').strip()
    packed=common/'packed-refs'
    if packed.is_file():
        for line in packed.read_text(encoding='ascii',errors='replace').splitlines():
            fields=line.split()
            if len(fields)==2 and fields[1]==ref:
                return fields[0]
    raise ValueError('worktree HEAD reference could not be resolved')


def execute(scenario, fixture_path, kernel, workers, output_dir, phase, pair=None):
    started=time.time()
    try:
        result=run_scenario(scenario, kernel, workers)
    except Exception as exc:
        result={'scenario_id':scenario.get('scenario_id','unknown'),'status':'failed',
                'started_at':started,'finished_at':time.time(),
                'error':type(exc).__name__+': '+str(exc)[:1000],
                'write_enabled':False,'host_mutations':0}
    result['benchmark']={'phase':phase,'pair':pair,'workers':workers,
                         'fixture_sha256':hashlib.sha256(fixture_path.read_bytes()).hexdigest()}
    result['score']=score(scenario,result)
    filename=f"{phase}-{pair if pair is not None else 'na'}-w{workers}-{uuid.uuid4().hex[:8]}.json"
    path=output_dir/filename
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'phase':phase,'pair':pair,'workers':workers,'status':result.get('status'),
            'scenario_pass':result['score']['scenario_pass'],
            'duration_seconds':result.get('finished_at',time.time())-result.get('started_at',started),
            'record':str(path)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture',type=Path,required=True)
    parser.add_argument('--kernel',default='http://127.0.0.1:8003')
    parser.add_argument('--pairs',type=int,default=10)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--candidate-commit',required=True,
                        help='full source commit under test; must match the checked-out HEAD')
    args=parser.parse_args()
    if not 1<=args.pairs<=20:
        parser.error('pairs must be in [1, 20]')
    out=args.output_dir.resolve()
    fixture_path=args.fixture.resolve()
    fixture_root=fixture_path.parent.parent
    if out.exists() or out==fixture_path.parent or out==fixture_root or fixture_root in out.parents:
        parser.error('output directory must be new and separate from the fixture')
    scenario=json.loads(fixture_path.read_text(encoding='utf-8'))
    project_root=Path(__file__).resolve().parents[3]
    try:
        checked_out_commit=source_head(project_root)
    except (OSError,subprocess.CalledProcessError,ValueError) as exc:
        parser.error('could not read the checked-out source commit: '+type(exc).__name__)
    if checked_out_commit != args.candidate_commit:
        parser.error('candidate commit does not match the checked-out HEAD')
    source_files=(
        'competition/aios-multiagent/tools/scenario_runner.py',
        'competition/aios-multiagent/tools/benchmark_scenario.py',
        'competition/aios-multiagent/tools/score_scenarios.py',
        'competition/aios-multiagent/integration/workflow.py',
        'competition/aios-multiagent/integration/agents.py',
        'competition/aios-multiagent/integration/native_factory.py',
        'competition/aios-multiagent/integration/native_agents.py',
        'competition/aios-multiagent/integration/kernel.py',
        'competition/aios-multiagent/integration/role_access.py',
        'competition/aios-multiagent/integration/probe.py',
    )
    source_hashes={name:hashlib.sha256((project_root/name).read_bytes()).hexdigest()
                   for name in source_files}
    identity=requests.get(args.kernel+'/integration/status',timeout=10).json()
    if (identity.get('kernel')!='AIOS' or identity.get('write_enabled') is not False
            or identity.get('role_acl_enabled') is not True):
        parser.error('benchmark requires an AIOS Kernel with role ACL enabled and writes disabled')
    factory=identity.get('agent_factory')
    if (not isinstance(factory,dict) or factory.get('enabled') is not True
            or factory.get('executor')!='ProcessPoolExecutor'
            or factory.get('max_workers',0)<4):
        parser.error('benchmark requires the process-isolated AIOS Agent Factory with at least four workers')
    model_endpoint=identity.get('model_endpoint')
    if not isinstance(model_endpoint,str) or not model_endpoint.startswith('http://'):
        parser.error('Kernel did not report an HTTP model endpoint')
    try:
        tags=requests.get(model_endpoint.rstrip('/')+'/api/tags',timeout=10)
        tags.raise_for_status()
        models={item.get('name') for item in tags.json().get('models',[])}
    except Exception as exc:
        parser.error('configured local model endpoint is unavailable: '+type(exc).__name__)
    if 'qwen2.5:7b' not in models:
        parser.error('configured model endpoint does not expose qwen2.5:7b')
    model_info=next(item for item in tags.json().get('models',[]) if item.get('name')=='qwen2.5:7b')
    out.mkdir(parents=True,exist_ok=False)

    records=[]
    for workers in (1,4):
        records.append(execute(scenario,fixture_path,args.kernel,workers,out,'warmup'))
    pairs=[]
    for index in range(1,args.pairs+1):
        order=(1,4) if index%2 else (4,1)
        pair_records={}
        for workers in order:
            row=execute(scenario,fixture_path,args.kernel,workers,out,'measurement',index)
            records.append(row)
            pair_records[workers]=row
        serial=pair_records[1]
        parallel=pair_records[4]
        pairs.append({'pair':index,'serial_seconds':serial['duration_seconds'],
                      'parallel_seconds':parallel['duration_seconds'],
                      'speedup_fraction':1-parallel['duration_seconds']/serial['duration_seconds'],
                      'serial_pass':serial['scenario_pass'],'parallel_pass':parallel['scenario_pass']})
    serial_times=[row['serial_seconds'] for row in pairs]
    parallel_times=[row['parallel_seconds'] for row in pairs]
    savings=[row['speedup_fraction'] for row in pairs]
    all_pairs_passed=all(row['serial_pass'] and row['parallel_pass'] for row in pairs)
    rng=random.Random(20261125)
    bootstrap=[statistics.median(rng.choices(savings,k=len(savings))) for _ in range(10000)]
    savings_ci=[percentile(bootstrap,0.025),percentile(bootstrap,0.975)]
    summary={'schema':2,'scenario_id':scenario['scenario_id'],
             'source_commit':checked_out_commit,
             'source_sha256':source_hashes,
             'evaluator':{'name':'score_scenarios.score','sha256':source_hashes[
                 'competition/aios-multiagent/tools/score_scenarios.py']},
             'environment':{'platform':platform.platform(),'machine':platform.machine(),
                            'python':sys.version.split()[0]},
             'model':{'name':'qwen2.5:7b','digest':model_info.get('digest'),
                      'endpoint':model_endpoint},
             'fixture_path':str(fixture_path),
             'fixture_sha256':hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
             'kernel_identity':{key:identity.get(key) for key in
                                ('kernel','code_sha256','model','model_endpoint','write_enabled','role_acl_enabled','actions','agent_factory')},
             'pairs_requested':args.pairs,'warmups':2,
             'serial':{'median_seconds':statistics.median(serial_times),'p90_seconds':percentile(serial_times,0.90),
                       'scenario_passes':sum(row['serial_pass'] for row in pairs),'runs':len(serial_times)},
             'parallel':{'median_seconds':statistics.median(parallel_times),'p90_seconds':percentile(parallel_times,0.90),
                         'scenario_passes':sum(row['parallel_pass'] for row in pairs),'runs':len(parallel_times)},
             'paired_savings':{'median_fraction':statistics.median(savings),
                               'median_percent':statistics.median(savings)*100,
                               'bootstrap_95_ci_fraction':savings_ci,
                               'per_pair':savings},
             'all_pairs_passed':all_pairs_passed,
             'meets_20_percent_threshold':all_pairs_passed and statistics.median(savings)>=0.20,
             'pairs':pairs,'records':records,
             'agent_execution':'four process-isolated role Agents; each model syscall submitted through the AIOS Agent Factory',
             'boundary':'this run measures the exact committed source, model, environment, evaluator and fixture only'}
    summary_path=out/'benchmark-summary.json'
    summary_path.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'scenario_id':summary['scenario_id'],'serial_median_seconds':summary['serial']['median_seconds'],
                      'parallel_median_seconds':summary['parallel']['median_seconds'],
                      'paired_savings_median_percent':summary['paired_savings']['median_percent'],
                      'serial_passes':summary['serial']['scenario_passes'],
                      'parallel_passes':summary['parallel']['scenario_passes'],'summary':str(summary_path)},ensure_ascii=False))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
