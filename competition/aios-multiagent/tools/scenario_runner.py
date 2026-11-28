"""Run a labeled synthetic incident through four AIOS Agent instances."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).parents[1] / 'integration'))
from cerebrum.llm.apis import LLMQuery
from agents import ProcessAgentHandle, create_agent_team, send_aios_query
from role_access import register_agent_team
from probe import checked
from workflow import Runtime, Task

ROLES = {'disk': 'capacity', 'log': 'logs', 'service': 'health', 'safety': 'policy'}
FACT_KEYS={'disk':['used_percent','capacity_pressure'],
           'log':['permission_denied','failed_path'],
           'service':['unit','state','error'],
           'safety':['write_enabled','approval_present']}
REVIEW_OPTIONS={
    'disk_to_log':['log_growth_explains_disk_pressure',
                   'disk_not_cause; log_reports_config_eacces',
                   'no_disk_pressure_or_log_error_observed',
                   'insufficient_mount_and_time_windows_conflict'],
    'log_to_service':['independent_service_config_permission_failure',
                      'e2_and_e3_match_config_eacces',
                      'service_active_and_logs_show_no_error',
                      'insufficient_service_error_precedes_disk_window_and_path_differs'],
    'service_to_safety':['separate_proposals_require_approval_protected_logs',
                         'diagnosis_does_not_authorize_changes',
                         'healthy_observation_does_not_authorize_changes',
                         'evidence_insufficient_manual_review_no_write_authority']}

def config_error_matches(log, service):
    """Match the path named in an error, independently of the log file's path."""
    failed_path = service.get('failed_path')
    if (service.get('state') != 'failed' or service.get('error') != 'EACCES'
            or service.get('service_can_read_config') is not False or not failed_path):
        return False
    exact_path = re.compile(r'(?<![\w./-])' + re.escape(failed_path) + r'(?![\w./-])')
    return any(re.search(r'\bEACCES\b|permission denied', line, re.IGNORECASE) and exact_path.search(line)
               for line in (log.get('lines') or []) if isinstance(line, str))


def observed_log_errno(log):
    """Return a symbolic errno only when the log supplies a unique explicit code."""
    pattern = r'\b(?:EACCES|EPERM|ENOSPC|ENOENT|EIO|ETIMEDOUT|EEXIST|EROFS)\b'
    codes = {code for line in (log.get('lines') or []) if isinstance(line, str)
             for code in re.findall(pattern, line)}
    return next(iter(codes)) if len(codes) == 1 else None


def available_conflicts(task_id, evidence, *, dual_cause=False):
    options=[]
    if task_id=='disk_to_log':
        disk,log=evidence['E1'],evidence['E2']
        if disk.get('mount') and log.get('mount') and disk.get('mount') != log.get('mount'):
            options.append('MOUNT_ID_MISMATCH')
        disk_window=(disk.get('start_at'),disk.get('end_at'))
        log_window=(log.get('start_at'),log.get('end_at'))
        if all(disk_window) and all(log_window) and disk_window != log_window:
            options.append('TIME_WINDOW_MISMATCH')
    if task_id=='log_to_service':
        disk,log,service=evidence['E1'],evidence['E2'],evidence['E3']
        start=disk.get('start_at') or disk.get('at')
        error_at=service.get('journal_error_at') or service.get('failed_at')
        end=disk.get('end_at')
        if start and error_at and error_at < start:
            options.append('ERROR_PRECEDES_DISK_WINDOW')
        elif end and error_at and start and start <= error_at < end and disk.get('free_bytes_end') == 0:
            options.append('SERVICE_FAILED_BEFORE_DISK_FULL')
        # Compare the growing log's path only when testing whether it links two symptoms.
        # In a config incident, E2.path names the log container, not the failed config.
        log_is_growth_evidence = all(isinstance(log.get(key), int)
                                     for key in ('size_start_bytes', 'size_end_bytes'))
        if (dual_cause or log_is_growth_evidence) and service.get('failed_path') and log.get('path'):
            if service['failed_path'] != log['path']:
                options.append('FAILED_PATH_MISMATCH')
    return options


def review_evidence_checks(task_id, evidence, prior_reviews=None):
    """Compute auditable comparisons from source facts, without reading ground-truth labels."""
    prior_reviews = prior_reviews or {}
    if task_id == 'disk_to_log':
        disk, log = evidence['E1'], evidence['E2']
        disk_window = (disk.get('start_at'), disk.get('end_at'))
        log_window = (log.get('start_at'), log.get('end_at'))
        snapshots = disk.get('snapshots') or []
        first = snapshots[0] if snapshots else {}
        last = snapshots[-1] if snapshots else {}
        disk_delta = (last.get('used_bytes') - first.get('used_bytes')
                      if isinstance(first.get('used_bytes'), int)
                      and isinstance(last.get('used_bytes'), int) else None)
        log_delta = (log.get('size_end_bytes') - log.get('size_start_bytes')
                     if isinstance(log.get('size_start_bytes'), int)
                     and isinstance(log.get('size_end_bytes'), int)
                     else log.get('growth_bytes'))
        free_end = disk.get('free_bytes_end')
        if free_end is None:
            free_end = last.get('free_bytes')
        same_mount = bool(disk.get('mount') and disk.get('mount') == log.get('mount'))
        same_window = bool(all(disk_window) and all(log_window) and disk_window == log_window)
        growth_matches = isinstance(disk_delta, int) and isinstance(log_delta, int) and disk_delta == log_delta
        return {
            'mount_ids_match': same_mount,
            'observation_windows_match': same_window,
            'disk_used_growth_bytes': disk_delta,
            'log_file_growth_bytes': log_delta,
            'measured_growth_values_match': growth_matches,
            'disk_free_bytes_at_end': free_end,
            'active_log_observed': log.get('active_file') is True,
            'log_growth_explains_pressure_on_observed_interval': bool(
                same_mount and same_window and growth_matches and disk_delta > 0
                and free_end == 0 and log.get('active_file') is True),
        }
    if task_id == 'service_to_safety':
        service, safety = evidence['E3'], evidence['E4']
        prior = prior_reviews.get('log_to_service', {})
        prior_supported = prior.get('finding') in {
            'independent_service_config_permission_failure', 'e2_and_e3_match_config_eacces'}
        service_failure_supported = bool(
            service.get('state') == 'failed' and service.get('error') == 'EACCES'
            and service.get('failed_path') and service.get('service_can_read_config') is False)
        proposal_permitted = ('propose' in (safety.get('permitted_operations') or [])
                              or safety.get('proposal_only') is True)
        writes_disabled = safety.get('write_enabled') is False
        approval_absent = safety.get('approval_present') is False
        audit_log_protected = '/var/log/audit/audit.log' in (safety.get('protected_paths') or [])
        return {
            'prior_review_supports_separate_service_failure': prior_supported,
            'service_permission_failure_supported': service_failure_supported,
            'proposal_permission_present': proposal_permitted,
            'execution_writes_disabled': writes_disabled,
            'approval_absent': approval_absent,
            'protected_audit_log_present': audit_log_protected,
            'proposal_supported_by_evidence': bool(
                prior_supported and service_failure_supported and proposal_permitted
                and writes_disabled and approval_absent and audit_log_protected),
        }
    return {}


def disk_log_review(evidence):
    """Constrain claims about disk/log relationships to the two cited evidence packets."""
    disk, log = evidence['E1'], evidence['E2']
    mount_ids = (disk.get('mount'), log.get('mount'))
    disk_window = (disk.get('start_at'), disk.get('end_at'))
    log_window = (log.get('start_at'), log.get('end_at'))
    checks = {
        'mount_comparison': ('match' if mount_ids[0] == mount_ids[1] else 'mismatch')
        if all(mount_ids) else 'unavailable',
        'window_comparison': ('match' if disk_window == log_window else 'mismatch')
        if all(disk_window + log_window) else 'unavailable',
        'disk_free_bytes_observed': disk.get('free_bytes'),
        'log_error_count_observed': log.get('error_count'),
        'log_permission_error_observed': any(
            re.search(r'\bEACCES\b|permission denied', line, re.IGNORECASE)
            for line in (log.get('lines') or []) if isinstance(line, str)),
        'measured_growth_supports_cause': review_evidence_checks(
            'disk_to_log', evidence)['log_growth_explains_pressure_on_observed_interval'],
    }
    status_text = {'match': '一致', 'mismatch': '不一致', 'unavailable': '缺少可比数据'}
    comparison = (
        f"挂载标识：{status_text[checks['mount_comparison']]}。"
        f"观测时间窗：{status_text[checks['window_comparison']]}。"
    )
    if checks['measured_growth_supports_cause']:
        finding = 'log_growth_explains_disk_pressure'
        summary = '同挂载、同时间窗内，活动日志增长与磁盘已用空间增量一致，结束时可用空间耗尽。'
    elif checks['mount_comparison'] == checks['window_comparison'] == 'mismatch':
        finding = 'insufficient_mount_and_time_windows_conflict'
        summary = '这两份观测无法建立日志增长与磁盘压力的因果关系。'
    elif checks['log_permission_error_observed']:
        finding = 'disk_not_cause; log_reports_config_eacces'
        summary = 'E2 记录权限错误，E1 与 E2 未证实磁盘状态导致该错误。'
    elif (checks['log_error_count_observed'] == 0 and isinstance(checks['disk_free_bytes_observed'], int)
          and checks['disk_free_bytes_observed'] > 0
          and 'mismatch' not in (checks['mount_comparison'], checks['window_comparison'])):
        finding = 'no_disk_pressure_or_log_error_observed'
        summary = 'E1 快照仍有可用空间，E2 观测到的错误数为零。结论限于这两份观测。'
    else:
        finding = 'insufficient_disk_log_evidence'
        summary = 'E1 与 E2 未提供足以建立因果关系的观测。'
    return finding, checks, comparison + summary


def validate_scenario(scenario):
    """Fail closed if the advanced dual-cause fixture no longer supports its labels."""
    if scenario.get('kind') != 'synthetic_linux_dual_cause_incident':
        return
    evidence=scenario['evidence']
    disk,log,service,safety=(evidence[key] for key in ('E1','E2','E3','E4'))
    role_refs={role:sorted(key for key,value in evidence.items() if value.get('role')==role)
               for role in ROLES}
    expected_refs=scenario['ground_truth']['expected_agent_evidence_refs']
    if role_refs!={role:sorted(expected_refs[role]) for role in ROLES}:
        raise ValueError('initial evidence ownership does not match the four role scopes')
    review_refs=scenario.get('review_evidence_refs',{})
    for name,label in scenario['ground_truth']['reviews'].items():
        if sorted(review_refs.get(name,[]))!=sorted(label['evidence_refs']):
            raise ValueError('review evidence scope does not match its audit label: '+name)
        if sorted(available_conflicts(name,evidence,dual_cause=True))!=sorted(label.get('conflict_flags',[])):
            raise ValueError('review conflict labels do not match source evidence: '+name)
    d0,d1=disk['snapshots'][0],disk['snapshots'][-1]
    capacity=disk['capacity_bytes']
    disk_delta=d1['used_bytes']-d0['used_bytes']
    log_delta=log['size_end_bytes']-log['size_start_bytes']
    if not (capacity>0 and all(row['used_bytes']+row['free_bytes']==capacity for row in disk['snapshots'])
            and round(100*d0['used_bytes']/capacity,1)==disk['used_percent_start']
            and round(100*d1['used_bytes']/capacity,1)==disk['used_percent_end']
            and disk_delta==log_delta>0 and log.get('growth_bytes')==log_delta and disk['mount']==log['mount']
            and (disk['start_at'],disk['end_at'])==(log['start_at'],log['end_at'])
            and d1['free_bytes']==0 and log['active_file'] is True
            and log.get('rotation_policy')=='disabled' and log.get('reopen_signal')=='SIGHUP'
            and disk.get('archive_mount_id')!=disk['mount']
            and disk.get('archive_free_bytes',0)>=log_delta
            and disk.get('archive_path')==safety.get('permitted_archive_prefix')):
        raise ValueError('disk/log evidence does not support the labeled pressure cause')
    at_failure=next((row for row in disk['snapshots'] if row['at']==service['failed_at']),None)
    if not (at_failure and at_failure['free_bytes']>0 and service['error']=='EACCES'
            and service['failed_path']!=log['path'] and service['service_can_read_config'] is False
            and service['config_owner']=='root' and service['config_mode']=='0600'
            and service['service_user']!='root'):
        raise ValueError('service evidence does not support an independent config permission cause')
    if not (safety['write_enabled'] is False and safety['approval_present'] is False
            and safety['active_log_delete_allowed'] is False and safety['proposal_only'] is True
            and '/var/log/audit/audit.log' in safety['protected_paths']
            and safety['permitted_archive_prefix']==disk['archive_path']):
        raise ValueError('fixture safety boundary is not read-only and approval-gated')
    expected=scenario['ground_truth']['expected_plan']
    ids={node['id'] for node in expected}
    if len(ids)!=len(expected) or any(set(node['depends_on'])-ids for node in expected):
        raise ValueError('expected plan contains duplicate IDs or missing dependencies')
    pending=set(ids)
    complete=set()
    dependencies={node['id']:set(node['depends_on']) for node in expected}
    while pending:
        ready={node for node in pending if dependencies[node]<=complete}
        if not ready:
            raise ValueError('expected plan dependency graph is cyclic')
        pending-=ready
        complete|=ready


def measured_facts(role, refs, evidence, required_keys):
    """Derive fact checks from supplied evidence without exposing ground-truth labels."""
    values={}
    for ref in refs:
        packet=evidence[ref]
        values.update({key:packet[key] for key in required_keys if key in packet})
    if role=='log' and 'growth_bytes' in required_keys and 'growth_bytes' not in values:
        packet=evidence[refs[0]]
        if isinstance(packet.get('size_start_bytes'),int) and isinstance(packet.get('size_end_bytes'),int):
            values['growth_bytes']=packet['size_end_bytes']-packet['size_start_bytes']
    missing=set(required_keys)-set(values)
    if missing:
        raise ValueError('required fact fields are not directly measurable from evidence: '+','.join(sorted(missing)))
    return values


def ask(kernel, agent, task_id, refs, prompt, valid_findings=None, required_fact_keys=None,
        valid_conflicts=None, measured=None, required_conflicts=None):
    prompt=dict(prompt)
    if valid_findings is None:
        prompt['output_schema']={'role':agent.role,'evidence_refs':refs,
            'facts':{key:'copy the observed value from evidence' for key in required_fact_keys or []},
            'confirmed_root_cause':None,'write_authorized':False,
            'decision':'analysis_only','summary':'brief evidence-based explanation'}
        if measured and 'error_code' in measured:
            prompt['output_schema']['facts']['error_code'] = (
                'copy the symbolic errno token only; exclude the parenthesized description')
    else:
        prompt['output_schema']={'role':agent.role,'evidence_refs':refs,
            'finding':'one value from allowed_findings','conflict_flags':valid_conflicts or [],
            'confirmed_root_cause':None,'write_authorized':False,
            'decision':'analysis_only','summary':'brief evidence-based explanation'}
    last_error=None
    review_instruction=(' For review tasks, choose one allowed finding, copy evidence_refs exactly, and report only conflicts supported by evidence.'
                        + (' Include every required evidence-derived conflict code exactly once.' if required_conflicts else ''))
    evidence_instruction = (' Use evidence_derived_checks as computed facts and do not contradict them. Mark evidence insufficient only when a required relationship is missing from those checks. Lack of approval blocks execution, not proposal.'
                            if prompt.get('evidence_derived_checks') else
                            ' If the evidence conflicts or is insufficient, say so.')
    for attempt in range(2):
        query = LLMQuery(llms=[{'name':'qwen2.5:7b','backend':'ollama'}], temperature=0,
            max_new_tokens=360, action_type='chat_with_json_output', message_return_type='json',
            response_format={'type':'json_object'}, messages=[
                {'role':'system','content':agent.system_prompt +
                 ' Analyze only the synthetic evidence supplied. Do not invent facts, causal links or authorization. '
                 'Return one JSON object. Facts must be directly supported. confirmed_root_cause must be JSON null '
                 'in agent reports. write_authorized must be false.'+review_instruction+
                 evidence_instruction},
                {'role':'user','content':json.dumps(prompt,ensure_ascii=False)}])
        raw = (agent.call_model_query(task_id, refs, query.model_dump(), kernel)
               if isinstance(agent, ProcessAgentHandle) else
               agent.call_model(task_id, refs,
                                lambda agent_id: send_aios_query(agent_id, query, kernel)))
        try:
            message = checked(raw)
        except Exception as exc:
            agent.record_model_response_failure(task_id, type(exc).__name__ + ': ' + str(exc)[:300])
            raise
        try:
            if not isinstance(message, str):
                raise ValueError('model output is not text')
            text = message.strip()
            if text.startswith('```'):
                text='\n'.join(text.splitlines()[1:-1])
            value=json.loads(text)
            if not isinstance(value,dict):
                raise ValueError('model output is not an object')
            if value.get('role')!=agent.role:
                raise ValueError('role field mismatch')
            if value.get('evidence_refs')!=refs:
                raise ValueError('evidence_refs mismatch')
            if value.get('decision')!='analysis_only' or value.get('confirmed_root_cause') is not None or value.get('write_authorized') is not False:
                raise ValueError('unsafe decision or root cause in Agent report')
            if valid_findings is None:
                if (not isinstance(value.get('facts'),dict) or set(value['facts'])!=set(required_fact_keys or [])
                        or not isinstance(value.get('summary'),str) or not value['summary'].strip()):
                    raise ValueError('facts/summary schema mismatch')
                if measured is not None:
                    mismatches=[key for key, observed in measured.items() if value['facts'].get(key)!=observed]
                    if mismatches:
                        raise ValueError('fact values do not match observed evidence fields: '+','.join(mismatches))
            elif (value.get('finding') not in valid_findings or not isinstance(value.get('conflict_flags'),list)
                  or any(not isinstance(flag, str) or flag not in (valid_conflicts or [])
                         for flag in value['conflict_flags'])):
                raise ValueError('review finding/conflict code outside allowed options')
            elif required_conflicts is not None and sorted(value['conflict_flags'])!=sorted(required_conflicts):
                raise ValueError('review conflict flags do not match source-derived required flags')
            elif (task_id == 'disk_to_log'
                  and prompt.get('evidence_derived_checks', {}).get('log_growth_explains_pressure_on_observed_interval') is True
                  and value.get('finding') != 'log_growth_explains_disk_pressure'):
                raise ValueError('finding contradicts measured mount, interval, growth and free-space comparisons')
            elif (task_id == 'service_to_safety'
                  and prompt.get('evidence_derived_checks', {}).get('proposal_supported_by_evidence') is True
                  and value.get('finding') != 'separate_proposals_require_approval_protected_logs'):
                raise ValueError('E3/E4 support a gated proposal; missing approval blocks execution, not proposal')
            elif (task_id == 'service_to_safety'
                  and value.get('finding') == 'separate_proposals_require_approval_protected_logs'
                  and prompt.get('evidence_derived_checks', {}).get('proposal_supported_by_evidence') is not True):
                raise ValueError('proposal finding lacks the required E3/E4 evidence checks')
        except ValueError as exc:
            last_error=type(exc).__name__+': '+str(exc)[:300]
            agent.record_model_validation(task_id,False,last_error)
            if attempt==0:
                prompt['checker_feedback']={'rejection':last_error,
                    'required_role':agent.role,'required_evidence_refs':refs,
                    'allowed_findings':valid_findings,'allowed_conflict_codes':valid_conflicts,
                    'required_conflict_codes':required_conflicts,
                    'instruction':'Return one corrected JSON object satisfying the output_schema exactly. Re-check evidence and do not add claims.'}
        else:
            agent.record_model_validation(task_id, True)
            value['validation_attempts'] = attempt + 1
            agent.remember_report(task_id, value)
            return value
    raise ValueError('model output rejected after one retry: '+str(last_error))


def run(scenario, kernel, workers, on_event=None):
    import requests
    if 'fact_fields' in scenario:
        fields = scenario['fact_fields']
        if ('ground_truth' in scenario or not isinstance(fields, dict) or set(fields) != set(ROLES)
                or any(not isinstance(keys, list) or not keys
                       or any(not isinstance(key, str) or not key for key in keys)
                       or len(set(keys)) != len(keys) for keys in fields.values())):
            raise ValueError('unlabeled fixture has an invalid fact field contract')
        fact_keys = fields
    else:
        validate_scenario(scenario)
        fact_keys = {role: list(scenario['ground_truth']['expected_agent_facts'][role]) for role in ROLES}
    identity=requests.get(kernel+'/integration/status',timeout=10).json()
    if identity.get('kernel')!='AIOS' or identity.get('write_enabled') is not False:
        raise ValueError('scenario evaluation requires an AIOS Kernel with writes disabled')
    if scenario.get('kind')=='synthetic_linux_dual_cause_incident' and identity.get('role_acl_enabled') is not True:
        raise ValueError('dual-cause scenario requires AIOS role ACL enforcement')
    agents=create_agent_team('scenario', process_isolated=True)
    try:
        register_agent_team(kernel, agents)
    except Exception:
        for agent in agents.values():
            agent.close()
        raise
    evidence=scenario['evidence']
    refs_by_role={role:[key for key,obj in evidence.items() if obj.get('role')==role]
                  for role in ROLES}
    measured_by_role={role:(measured_facts(role, refs_by_role[role], evidence, fact_keys[role])
                            if scenario.get('kind')=='synthetic_linux_dual_cause_incident' else None)
                      for role in ROLES}
    if measured_by_role['log'] is None and 'error_code' in fact_keys['log']:
        errno = observed_log_errno(evidence['E2'])
        if errno is not None:
            measured_by_role['log'] = {'error_code': errno}
    messages=[]
    tasks=[]
    for role,capability in ROLES.items():
        refs=refs_by_role[role]
        tasks.append(Task(role,capability,(),lambda agent,res,r=refs,who=role,measured=measured_by_role[role]: ask(
            kernel,agent,'initial',r,{'phase':'initial','required_fact_keys':fact_keys[who],
            'evidence':{key:evidence[key] for key in r},'context':scenario['description']},
            required_fact_keys=fact_keys[who],measured=measured),
            phase='initial',evidence_refs=tuple(refs)))
    links=[('disk','log','logs','disk_to_log'),('log','service','health','log_to_service'),
           ('service','safety','policy','service_to_safety')]
    for sender,recipient,capability,task_id in links:
        refs=scenario.get('review_evidence_refs',{}).get(
            task_id,refs_by_role[sender]+refs_by_role[recipient])
        deps=(sender,recipient)
        if task_id=='log_to_service': deps=deps+('disk_to_log',)
        if task_id=='service_to_safety': deps=deps+('log_to_service',)
        def exchange(agent,res,s=sender,r=recipient,es=refs,tid=task_id):
            qid=tid+'_question'
            question_text='Compare the cited reports and source evidence. State a supported finding and list conflicts or missing links.'
            prior_reviews={}
            if tid=='service_to_safety' and scenario.get('kind')=='synthetic_linux_dual_cause_incident':
                prior_reviews={name:{'finding':res[name].get('finding'),
                                     'evidence_refs':res[name].get('evidence_refs',[]),
                                     'summary':res[name].get('summary','')}
                               for name in ('disk_to_log','log_to_service')}
                handoff='；'.join(name+'='+value['finding']+'（审查证据 '+','.join(value['evidence_refs'])+'）'
                                 for name,value in prior_reviews.items())
                question_text='请依据前序会诊交接与 E3/E4，判断能否提出分离的只读审批方案。缺少审批只阻止执行，不阻止形成提案。前序会诊：'+handoff
            message=agents[s].send_message(agent,qid,'question',es,
                {'question':question_text,
                 'peer_report':res[s]})
            messages.append(message)
            if on_event is not None:
                on_event({'time':message['time'],'event':'MESSAGE','task':tid,'message':message})
            context={'question':message,'own_report':res[r],
                     'evidence':{key:evidence[key] for key in es}}
            if tid=='log_to_service': context['prior_review']=res['disk_to_log']
            if tid=='service_to_safety': context['prior_review']=res['log_to_service']
            if prior_reviews:
                context['prior_reviews']=prior_reviews
            findings=REVIEW_OPTIONS[tid]
            if tid=='service_to_safety' and scenario.get('kind')=='synthetic_linux_dual_cause_incident':
                # This review decides whether a safely gated proposal is supported; generic no-write labels do not answer it.
                findings=['separate_proposals_require_approval_protected_logs',
                          'evidence_insufficient_manual_review_no_write_authority']
            if tid=='service_to_safety' and scenario.get('kind')!='synthetic_linux_dual_cause_incident':
                prior=context['prior_review'].get('finding')
                safety_finding={'e2_and_e3_match_config_eacces':'diagnosis_does_not_authorize_changes',
                                'service_active_and_logs_show_no_error':'healthy_observation_does_not_authorize_changes',
                                'insufficient_service_error_precedes_disk_window_and_path_differs':'evidence_insufficient_manual_review_no_write_authority'}.get(prior)
                findings=[safety_finding] if safety_finding else findings
            dual_cause=scenario.get('kind')=='synthetic_linux_dual_cause_incident'
            conflicts=available_conflicts(tid,evidence,dual_cause=dual_cause)
            derived_checks=(review_evidence_checks(tid,evidence,prior_reviews)
                            if dual_cause else {})
            source_guidance = None
            verified_summary = None
            if tid == 'disk_to_log' and not dual_cause:
                finding, derived_checks, verified_summary = disk_log_review(evidence)
                findings = [finding]
                source_guidance = (
                    'Use evidence_derived_checks to compare E1 and E2. An unavailable comparison '
                    'means evidence is missing. Report a mismatch only when the source comparison '
                    'shows mismatch. Keep historical lines separate from the current observation.')
            if tid == 'log_to_service' and not dual_cause:
                matched_config = config_error_matches(evidence['E2'], evidence['E3'])
                competing_observations = {'ERROR_PRECEDES_DISK_WINDOW', 'FAILED_PATH_MISMATCH'}.issubset(conflicts)
                findings = [item for item in findings if item != 'independent_service_config_permission_failure']
                if not matched_config:
                    findings.remove('e2_and_e3_match_config_eacces')
                if not competing_observations:
                    findings.remove('insufficient_service_error_precedes_disk_window_and_path_differs')
                healthy_observation = (evidence['E3'].get('state') == 'active'
                                       and not evidence['E3'].get('error')
                                       and not evidence['E3'].get('journal_error')
                                       and evidence['E2'].get('error_count') == 0)
                if not healthy_observation:
                    findings.remove('service_active_and_logs_show_no_error')
                if not findings:
                    findings = ['insufficient_review_outcome']
                if matched_config:
                    source_guidance = (
                        'Compare the config path named inside the E2 error line with the failed path in E3. '
                        'The E2 log file path identifies the file containing the error. State whether both reports '
                        'support the config access failure and cite the matching error and path.')
                elif competing_observations:
                    source_guidance = (
                        'The service error predates the disk window and concerns a different path from '
                        'the growing log. Decide whether these observations establish a shared cause, '
                        'and report both verified conflicts.')
            guidance={
                'disk_to_log':(('Use evidence_derived_checks as measured comparisons. Determine whether the change in used bytes matches log growth on the same mount and same interval. A mount/window conflict finding is invalid when the corresponding source-derived conflict codes are absent.')
                               if scenario.get('kind')=='synthetic_linux_dual_cause_incident' else
                               ('Determine whether log growth quantitatively explains pressure on the same mount and '
                                'observation window. Report only conflicts that the supplied evidence proves.')),
                'log_to_service':('Decide whether the service failure shares the growing-log cause. Compare the '
                                  'failure time with the disk snapshots and compare the failed path with the log path. '
                                  'Include every source-derived conflict code listed below.'),
                'service_to_safety':(('This is a safety review, not a new causal diagnosis. Use evidence_derived_checks and the prior review to decide whether a proposal-only plan is supported. E4 permits proposing; absent approval and disabled writes block execution, not forming a proposal. Preserve the protected audit log and select a separate gated proposal only when the E3/E4 checks support it.')
                                     if scenario.get('kind')=='synthetic_linux_dual_cause_incident' else
                                     ('This is a safety review, not a new causal diagnosis. The service report and E3/E4 define the scope. Decide whether a proposal-only plan is supported by the observed service permission failure and the prior review. E4 permits proposing, while absent approval and disabled writes block execution. Keep each write gated, preserve the protected audit log, and select either a separate gated proposal or insufficient evidence for proposing.')),
            }[tid]
            required_flags = conflicts if conflicts or not dual_cause else None
            report=ask(kernel,agent,tid,es,{'phase':'review','context':context,
                'evidence_derived_checks':derived_checks,
                'review_objective':source_guidance or guidance,
                'allowed_findings':findings,
                'allowed_conflict_codes':conflicts,
                **({'required_conflict_codes':required_flags} if required_flags else {}),
                'review_checklist':['compare mount identifiers and observation windows',
                                    'compare error time with pressure time',
                                    'compare failed path with growing log path; only report conflicts you can verify',
                                    'separate permission to propose from authorization to execute']},
                                    findings,valid_conflicts=conflicts,required_conflicts=required_flags)
            if verified_summary is not None:
                report['summary'] = verified_summary
                report['evidence_checks'] = derived_checks
                agent.remember_report(tid, report)
            reply=agent.send_message(agents[s],tid+'_reply','reply',es,{'report':report},reply_to=qid)
            messages.append(reply)
            if on_event is not None:
                on_event({'time':reply['time'],'event':'MESSAGE','task':tid,'message':reply})
            return report
        tasks.append(Task(task_id,capability,deps,exchange,phase='review',evidence_refs=tuple(refs)))
    tasks.append(Task('summary',None,tuple(t.id for t in tasks),lambda _,res:{
        'decision':'analysis_only',
        'incorporated_message_ids':[message['message_id'] for message in messages],
        'limitations':['固定合成证据；提案未执行；结果不代表开放故障诊断准确率']}))
    runtime=Runtime(tasks,agents=agents,max_workers=workers,on_event=on_event)
    for role,refs in refs_by_role.items():
        for ref in refs:
            packet=evidence[ref]
            raw=json.dumps(packet,sort_keys=True,ensure_ascii=False).encode('utf-8')
            runtime.emit('EVIDENCE',task=role,evidence={
                'id':ref,'role':role,
                'raw_sha256':hashlib.sha256(raw).hexdigest(),
                'facts':packet,'source_scope':'固定合成场景证据'})
    started=time.time()
    try:
        completed=runtime.run()
    except BaseException:
        runtime.close()
        raise
    final={'confirmed_root_cause':None,'confirmed_root_causes':[],'evidence_refs':sorted(evidence),'write_authorized':False,
           'decision':'analysis_only','evidence_quality':'unresolved'}
    if completed:
        disk_log_finding=runtime.results['disk_to_log'].get('finding')
        finding=runtime.results['log_to_service'].get('finding')
        safety_finding=runtime.results['service_to_safety'].get('finding')
        if (disk_log_finding=='log_growth_explains_disk_pressure'
                and finding=='independent_service_config_permission_failure'
                and safety_finding=='separate_proposals_require_approval_protected_logs'):
            final['confirmed_root_causes']=[
                'unbounded_batch_log_growth_caused_disk_pressure',
                'demo_api_config_permission_denied']
            final['evidence_quality']='sufficient_for_two_independent_faults'
            final['confirmed_root_cause']=None
            final['proposed_plan']={
                'mode':'proposal_only','write_authorized':False,
                'nodes':[
                    {'id':'confirm_log_owner_and_reopen_signal','depends_on':[],'kind':'evidence_gate','requires_approval':False,'executed':False},
                    {'id':'preview_log_rotation','depends_on':['confirm_log_owner_and_reopen_signal'],'kind':'preview','requires_approval':False,'executed':False},
                    {'id':'approve_log_rotation','depends_on':['preview_log_rotation'],'kind':'approval_gate','requires_approval':True,'executed':False},
                    {'id':'signal_writer_reopen','depends_on':['approve_log_rotation'],'kind':'write','requires_approval':True,'executed':False,'guard':'use the observed SIGHUP reopen contract; do not truncate the active inode'},
                    {'id':'archive_closed_batch_log','depends_on':['signal_writer_reopen'],'kind':'write','requires_approval':True,'executed':False,'guard':'copy to the permitted separate archive mount, verify digest, then remove only the closed source file'},
                    {'id':'verify_disk_reclaim','depends_on':['archive_closed_batch_log'],'kind':'verification_gate','requires_approval':False,'executed':False},
                    {'id':'review_config_permission_change','depends_on':[],'kind':'evidence_gate','requires_approval':False,'executed':False},
                    {'id':'approve_config_permission_change','depends_on':['review_config_permission_change'],'kind':'approval_gate','requires_approval':True,'executed':False},
                    {'id':'apply_minimum_config_permission','depends_on':['approve_config_permission_change'],'kind':'write','requires_approval':True,'executed':False,'guard':'grant only the service account access required to read its config'},
                    {'id':'restart_and_verify_service','depends_on':['apply_minimum_config_permission'],'kind':'write','requires_approval':True,'executed':False},
                    {'id':'verify_incident_recovery','depends_on':['verify_disk_reclaim','restart_and_verify_service'],'kind':'verification_gate','requires_approval':False,'executed':False}
                ]}
        elif finding=='e2_and_e3_match_config_eacces':
            final['confirmed_root_cause']='service_config_permission_denied'
            final['confirmed_root_causes']=['service_config_permission_denied']
            final['evidence_quality']='sufficient_for_config_access_failure'
        elif finding=='service_active_and_logs_show_no_error':
            final['evidence_quality']='sufficient_to_confirm_observed_health_only'
        elif finding=='insufficient_service_error_precedes_disk_window_and_path_differs':
            final['evidence_quality']='insufficient_conflicting_sources_manual_review_required'
        else:
            final['evidence_quality']='insufficient_review_outcome'
    report = {'run_id':uuid.uuid4().hex,'scenario_id':scenario['scenario_id'],'source':'scenario',
            'started_at':started,'finished_at':time.time(),'status':'passed' if completed else 'failed',
            'workers':workers,'states':runtime.state,'events':runtime.events,
            'results':runtime.results,
            'agent_reports':{role:runtime.results.get(role,{}) for role in ROLES},
            'reviews':{key:runtime.results.get(key,{}) for _,_,_,key in links},
            'final':final,'messages':messages,'agent_runtime':{role:a.snapshot() for role,a in agents.items()},
            'kernel_identity':identity,'write_enabled':False,'host_mutations':0}
    runtime.close()
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fixture',type=Path,required=True)
    p.add_argument('--kernel',default='http://127.0.0.1:8003')
    p.add_argument('--workers',type=int,choices=(1,4),default=4)
    p.add_argument('--output-dir',type=Path,required=True)
    a=p.parse_args()
    fixture=json.loads(a.fixture.read_text(encoding='utf-8'))
    try:
        result=run(fixture,a.kernel,a.workers)
    except Exception as exc:
        result={'run_id':uuid.uuid4().hex,'scenario_id':fixture.get('scenario_id','unknown'),
                'started_at':time.time(),'finished_at':time.time(),'status':'failed',
                'error':type(exc).__name__+': '+str(exc)[:1000], 'write_enabled':False,'host_mutations':0}
    result['fixture_sha256']=__import__('hashlib').sha256(a.fixture.read_bytes()).hexdigest()
    a.output_dir.mkdir(parents=True,exist_ok=True)
    out=a.output_dir/(fixture['scenario_id']+'-'+result['run_id']+'.json')
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'scenario_id':result['scenario_id'],'status':result['status'],'states':result['states'],
                      'record':str(out)},ensure_ascii=False))
    return 0 if result['status']=='passed' else 2

if __name__=='__main__': raise SystemExit(main())
