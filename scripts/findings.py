"""Assemble a reader-facing answer and a machine-readable claim index from the same numbers."""
from source import dump,table
from render import fmt
import json

def interpret(a,j,t):
    name=j.get('outcome_label',j['y'])
    unit=a['unit']
    b=t['estimate']
    m=t['measure']
    test=t['test']
    if m=='mean difference':
        l,h=t['comparison']
        lead=f"{name} 的样本均值差（{l} 减 {h}）为 {fmt(b)} {unit}。"
    elif test in ('anova','welch_anova','kruskal'):
        groups=sorted(a['summary'].items(),key=lambda v:v[1]['mean' if test!='kruskal' else 'median'])
        stat='均值' if test!='kruskal' else '中位数'
        lead=f"{name} 的样本{stat}从低到高为 "+'、'.join(f"{g} 组 {fmt(d['median' if test=='kruskal' else 'mean'])}" for g,d in groups)+f" {unit}。总体检验不能说明每两组都不同。"
    elif m=='slope':
        k=t['parameter']
        lead=f"固定其他入模变量，{k} 每增加 1 {a['predictor_units'][k]}，{name} 的条件均值估计变化 {fmt(b)} {unit}。"
    elif test in ('pearson','spearman'):
        lead=f"{j['x']} 与 {name} 的样本{'线性' if test=='pearson' else '秩'}相关为 {fmt(b)}。"
    elif test=='mannwhitney':
        l,h=t['comparison']
        lead=f"{name} 中 {l} 高于 {h} 的样本配对比例减去低于的比例为 {fmt(b)}，并列贡献为零。"
    else: lead=f"{name} 的 {m} 为 {fmt(b)}。"
    if t['p_adjusted']>a['alpha']: lead+='按预定阈值，证据不足以拒绝原假设，不能认定无差异或等效。'
    elif m=='mean difference' and 'margin' in j:
        lo,hi=t['ci']
        margin=j['margin']
        lead+=f"达到预设统计阈值。逐项区间{'越过' if lo>margin or hi< -margin else '未能完全超出'}预设应用界值 ±{margin} {unit}。"
    else: lead+='达到预设统计阈值，实际意义仍需领域依据。'
    if test in ('pearson','spearman','OLS HC3'):lead+='这项关联不能确定因果方向。'
    return lead

def pair_summary(a):
    pairs=a.get('pairwise',[])
    if not pairs: return ''
    valid=[t for t in pairs if 'error' not in t]
    if not valid: return '两两比较未能估计。'
    hits=[t for t in valid if t['p_adjusted']<=a['alpha']]
    method=valid[0]['correction']
    rule=method+' 校正后' if method!='none' else '未校正时'
    summary=f"预设两两比较中，{rule}有 {len(hits)}/{len(pairs)} 项达到阈值。"
    if len(pairs)>10: return summary+'各项方向与区间详见比较表。'
    for t in valid:
        l,h=t['comparison']
        if t['p_adjusted']>a['alpha']:
            summary+=f"{l} 与 {h} 的差异证据不足，不能据此认定等效。"
        elif t['measure']=='mean difference':
            high,low=(l,h) if t['estimate']>0 else (h,l)
            summary+=f"{high} 组样本均值比 {low} 组高 {fmt(abs(t['estimate']))} {a['unit']}。"
        elif t['measure']=='Cliff delta':
            summary+=f"{l} 与 {h} 的分布存在差异证据，按前者相对后者的 Cliff δ 为 {fmt(t['estimate'])}。"
    if len(valid)<len(pairs): summary+=f"有 {len(pairs)-len(valid)} 项未能估计。"
    return summary

def publish(r,p,out):
    audit=r['audit']
    match=r['reconciliation']
    findings={}; log=[]; claims=[]
    def event(stage,state,file,detail):
        log.append(dict(stage=stage,status=state,evidence=file,detail=detail))
    event('input','read','source.json',r['source']['sha256'])
    event('reconcile',match['status'],'reconciliation.json',match.get('error',match['note']))
    event('key review','recorded','rows.csv',str(audit['actions']))
    lines=[f"# {p['case_id']} · 结果摘要",'',p['source_ref'],'',
           f"原始 {audit['n_input']} 条，键审核后 {audit['n_retained']} 条。独立单位按 {p['independent_unit']} 处理。双源核对状态为 {match['status']}。"]
    if audit['unresolved_units']: lines.append('以下字段需先核实单位，相关结果暂缓解释。'+', '.join(audit['unresolved_units']))
    if match['status'] in ('failed','mismatch'): lines.append('副本核对未通过。下列数字仅适用于主文件。')
    for i,(a,j) in enumerate(zip(r['analyses'],p['analyses'])):
        name=a['id']
        ref=f"run/analysis.json#/analyses/{i}"
        q=j.get('question',j.get('title',name))
        event(name,a['status'],ref,a.get('error',j.get('why','')))
        d=dict(question=q,status=a['status'],source=p['source_ref'],input_sha256=r['source']['sha256'],
               evidence=ref,records=ref+'/records' if 'records' in a else None,method_reason=j.get('why',''),
               sample_unit=p['independent_unit'],n_rows=a.get('n_used'),n_pairs=len(a['pair_ids']) if 'pair_ids' in a else None,
               analyses=[],limitations=[],actions=[])
        findings[name]=d
        lines+=['',f"## {q}",'']
        if 'error' in a:
            d['answer']='本项未能完成。'+a['error']
            d['actions'].append('核对字段定义、单位、配对键、样本量及组内变异，修正后重新计算。')
            lines.extend([d['answer'],d['actions'][0]])
            continue
        used=a['n_used']
        d['sample_by_group']=[dict(level=g,n=len(ids)) for g,ids in zip(a['order'],a['records'])]
        d['method']=a.get('selected',a['method'])
        d['excluded_in_scope']=len(a['excluded'])
        d['diagnostics']=dict(shapiro={k:v.get('shapiro') for k,v in a.get('summary',{}).items()},
            levene=a.get('levene_median'),paired_shapiro=a.get('difference',{}).get('shapiro'),
            residual_shapiro=a.get('model',{}).get('residuals',{}).get('shapiro'))
        if 'figure' in a:
            d['figure']='run/'+a['figure']
            d['figure_reason']=('用残差对拟合值及 Q-Q 图检查均值结构与误差分布。' if 'model' in a else
                '用散点图检查形态、分层及极端点。' if j['method'] in ('pearson','spearman') else
                '用频数及行内比例区分组规模与构成。' if j['method']=='categorical' else
                '用连线展示配对变化，用差值 Q-Q 图检查分布。' if 'pair_ids' in a else
                '用原始点和箱线图展示位置、离散和异常，并检查组内 Q-Q 图。')
        if a['excluded']:d['limitations'].append(f"当前范围 {a['n_eligible']} 行中 {len(a['excluded'])} 行缺少所需值或无法配对，需排查选择偏倚。")
        if a.get('levene_median',{}).get('p',1)<r['alpha']:
            d['limitations'].append('方差齐性存疑。均值比较优先核对不等方差推断，秩检验要考虑分布形态差异。')
        if 'model' in a:
            d['limitations'].append('检查残差形态、共同取值范围和影响点。HC3 不能修正簇内依赖。')
        if not p['key']:d['limitations'].append('无可靠唯一键，数值相同不足以判定同一对象。')
        if match['status'] in ('failed','mismatch'): d['limitations'].append('副本未通过核验，结果仅基于主来源。')
        if 'missing_bounds' in a:
            z=a['missing_bounds']
            d['limitations'].append(f"按来源 {z['source']} 限制未观测值时，可能均值差为 {fmt(z['difference'])} {a['unit']}，不含抽样误差。")
        if 'cluster' in a:
            c=a['cluster']
            if c['status']=='ok':
                d['limitations'].append(f"按 {c['fields']} 形成 {c['groups']} 簇，CR1 与 HC3 标准误之比为 "+'、'.join(t['parameter']+' '+fmt(t['ratio']) for t in c['slopes'])+'。簇的含义和独立性须由研究设计确认。')
            else: d['limitations'].append(c['reason'])
        for key in ('cluster','missing_bounds','trimmed_20pct'):
            if key in a:d[key]=a[key]
        if 'trimmed_20pct' in a:
            valid=[t for t in a['trimmed_20pct'] if t['p'] is not None]
            if valid:
                changes='、'.join(f"{fmt(t['comparison'])} {fmt(t['primary'])} → {fmt(t['estimate'])}" for t in valid)
                d['limitations'].append(f"两端各截尾 20% 后，差值依次为 {changes} {a['unit']}。方向反转 {sum(t['opposite'] for t in valid)}/{len(valid)} 项。截尾改变了估计目标，区间和 Holm 结果见分析明细。")
        if 'partition' in a:d['limitations'].append(a['partition']['interpretation'])
        for s in a['scenarios']:
            if 'error' in s:d['limitations'].append(s['rule']+' 无法复算，不能断言稳健。')
            for c in s.get('comparisons',[]):
                if any(c.get(key) for key in ('direction_flip','decision_flip','outside_primary_ci')):
                    change='方向反转' if c['direction_flip'] else '阈值判断改变' if c['decision_flip'] else '超出主区间'
                    d['limitations'].append(f"{s['rule']} 核查中 {fmt(c['label'])} 从 {fmt(c['base']['estimate'])} 变为 {fmt(c['alternative']['estimate'])}（{change}）。样本由 {s['n_full']} 变为 {s['n_remaining']} 行。")
            for field,m in s.get('range_changes',{}).items():d['limitations'].append(f"{field} 覆盖范围由 {fmt(m['primary'])} 变为 {fmt(m['alternative'])}。")
        for key in ('tests','pairwise'):
            for position,t in enumerate(a.get(key,[])):
                if t.get('error'):
                    d['limitations'].append(t['error'])
                    continue
                labels=t.get('comparison',a['order'])
                counts=[len(group) for g,group in zip(a['order'],a['records']) if g in labels]
                unit=a['unit'] if t['measure'] in ('mean difference','paired median difference','slope') else '1'
                if 'parameter' in t: unit+=' / '+a['predictor_units'][t['parameter']]
                claim=dict(analysis=name,role=key,source=ref+'/'+key+'/'+str(position),outcome=a['y'],unit=unit,
                           conclusion=interpret(a,j,t),group_sizes=counts,n_pairs=d['n_pairs'],confidence=1-r['alpha'],
                           family=a['family'] if key=='tests' else name+' posthoc',
                           **{k:t[k] for k in ('parameter','comparison','test','measure','estimate','ci','ci_method','statistic','df','p','p_adjusted','correction','family_size','bonferroni_ci') if k in t})
                d['analyses'].append(claim)
                claims.append(claim)
        if d['analyses']:
            d['answer']=' '.join(t['conclusion'] for t in d['analyses'] if t['role']=='tests')+pair_summary(a)
        elif 'frequencies' in a:
            d['frequencies']=a['frequencies']
            d['answer']='、'.join(f"{v['group']} 组 {v['level']} 占 {v['count']}/{v['denominator']}" for v in a['frequencies'] if v['denominator'])
        else:
            d['answer']='、'.join(f"{g} 组 {a['y']} 均值 {fmt(v.get('mean'))} {a['unit']}（n={v['n']}）" for g,v in a.get('summary',{}).items())
        if 'trimmed_20pct' in a and not any(t['p'] is None for t in a['trimmed_20pct']):
            d['answer']+='截尾核查的估计方向'+('存在变化，需检查尾部观测。' if any(t['opposite'] for t in a['trimmed_20pct']) else '未发生严格反转。')
        ntext=f"{d['n_pairs']} 个完整配对" if d['n_pairs'] is not None else f"{used} 行"
        lines.extend([d['answer'],'',f"分析包含 {ntext}。{d['method_reason']} 详情见 [分析明细](report.md) 和 {ref}。",''])
        if d['analyses']:
            lines+=['| 目标 | 效应与单位 | 估计 | 逐项区间 | 统计量 | df | 原始 p | 校正 p |','|---|---|---:|---|---:|---|---:|---:|']
            for c in d['analyses']:
                label=fmt(c.get('comparison',c.get('parameter',c['outcome'])))
                def pv(v):return fmt(v) if v else '低于计算精度'
                lines.append(f"| {label} | {c['measure']} ({c['unit']}) | {fmt(c['estimate'])} | {fmt(c['ci'])} | {c['test']} {fmt(c['statistic'])} | {fmt(c['df'])} | {pv(c['p'])} | {pv(c['p_adjusted'])} |")
        lines.extend(['']+['- '+v for v in d['limitations']])
        if d.get('figure'): lines.extend(['',f"[查看图形]({a['figure']})。{d['figure_reason']}"])
    lines+=['','区间置信水平为 '+fmt(100*(1-r['alpha']))+'%。逐项区间与校正后 p 不能相互替代。估计精度不代表个体预测范围。']
    (out/'conclusions.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    dump(out/'answers.json',dict(case_id=r['case_id'],status=r['status'],questions=findings,claims=claims,
        uncertainty=[v for d in findings.values() for v in d['limitations']],source_ref=p['source_ref'],
        changes=log,unresolved_units=audit['unresolved_units']))
    table(out/'execution.csv',log)
