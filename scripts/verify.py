"""Check integrity, sample accounting and selected estimates independently."""
import sys,csv,math,statistics,json,tempfile
from pathlib import Path
from source import read,digest,clean
from collections import defaultdict

def family_check(tests,method):
    ranked=sorted((t for t in tests if t.get('p') is not None),key=lambda t:t['p'])
    n=len(tests)
    for i,t in enumerate(ranked):
        if method=='holm':
            value=max((n-k)*ranked[k]['p'] for k in range(i+1))
        elif method=='bh':
            value=min(n*ranked[k]['p']/(k+1) for k in range(i,len(ranked)))
        elif method=='bonferroni': value=t['p']*n
        else: value=t['p']
        require(t['family_size']==n and t['correction']==method,'Incorrect family')
        same(min(value,1),t['p_adjusted'])

def flow_check(a,j,index):
    eligible=[v for v in index.values() if all(v[k] in choices for k,choices in j.get('where',{}).items())]
    g=j.get('group')
    eligible=[v for v in eligible if not g or v[g] is None or v[g] in a['order']]
    need=[j['y']]+[j[k] for k in ('group','pair','x','strata') if j.get(k)]+j.get('predictors',[])
    need.extend(k for k in j.get('cluster',[]) if k not in need)
    used={i for group in a['records'] for i in group}
    require(used.union(a['excluded'])=={r['_record'] for r in eligible},'Wrong population')
    require(set(a['filtered_out'])==set(index)-{r['_record'] for r in eligible},'Filter imbalance')
    require(sum(d['eligible'] for d in a['flow'])==len(eligible),'Incorrect eligibility')
    for d in a['flow']:
        block=[r for r in eligible if not g or r[g]==d['level']]
        invalid=[r['_record'] for r in block if any(r[k] is None for k in need)]
        full={r['_record'] for r in block}-set(invalid)
        require(len(block)==d['eligible'] and invalid==d['incomplete'],'Incomplete record mismatch')
        require(set(d['unmatched'])==full-used and len(full & used)==d['used'],'Wrong unmatched records')
        require(d['missing']=={k:sum(r[k] is None for r in block) for k in need},'Wrong missing count')
        if block: same(d['missing_y_fraction'],d['missing'][j['y']]/len(block))
    for s in a['scenarios']:
        removed=set(s['removed'])
        require(removed<=used and len(used-removed)==s['n_remaining'],'Wrong sensitivity population')
        if 'pair_ids' in a:
            require(all((i in removed)==(k in removed) for i,k in zip(*a['records'])),'Broken sensitivity pair')
        for c in s.get('comparisons',[]):
            if 'error' in c: continue
            x,y=c['base'],c['alternative']
            same(y['estimate']-x['estimate'],c['delta'])
            require(x['family_size']==y['family_size'],'Hypothesis family changed')
            require(c['decision_flip']==((x['p_adjusted']<=a['alpha'])!=(y['p_adjusted']<=a['alpha'])),'Wrong threshold change')
            require(c['direction_flip']==(x['estimate']*y['estimate']<0),'Wrong sign change')

def numeric_check(t,j,a,index):
    from scipy import stats
    import numpy as np
    kind=t['test']
    groups={str(g):np.array([index[i][a['y']] for i in grp]) for g,grp in zip(a['order'],a['records'])}
    xs=[groups[str(g)] for g in t.get('comparison',a['order'])]
    if kind in ('welch','student','paired'):
        ref=stats.ttest_rel(*xs) if kind=='paired' else stats.ttest_ind(*xs,equal_var=kind=='student')
        same(ref.df,t['df'])
        if 'bonferroni_ci' in t:
            ci=ref.confidence_interval(confidence_level=1-a['alpha']/t['family_size'])
            for value,expected in zip(t['bonferroni_ci'],ci): same(value,expected)
    elif kind=='kruskal': ref=stats.kruskal(*xs)
    elif kind=='mannwhitney': ref=stats.mannwhitneyu(*xs,alternative='two-sided',method='auto')
    elif kind=='anova': ref=stats.f_oneway(*xs)
    elif kind=='welch_anova':
        try: ref=stats.f_oneway(*xs,equal_var=False)
        except TypeError:
            same(stats.f.sf(t['statistic'],*t['df']),t['p'])
            return
    elif kind in ('pearson','spearman'):
        x=[index[i][j['x']] for i in a['records'][0]]
        ref=(stats.pearsonr if kind=='pearson' else stats.spearmanr)(x,xs[0])
    elif kind=='OLS HC3':
        cols=j['predictors']
        X=np.array([[1]+[index[i][c] for c in cols] for i in a['records'][0]])
        q,tri=np.linalg.qr(X,mode='reduced')
        b=np.linalg.solve(tri,q.T@xs[0])
        h=(q*q).sum(1)
        e=xs[0]-X@b
        inv=np.linalg.solve(tri,np.eye(len(b)))
        bread=inv@inv.T
        meat=X.T@(((e/(1-h))**2)[:,None]*X)
        pos=1+cols.index(t['parameter'])
        same(b[pos],t['estimate'])
        same(np.sqrt((bread@meat@bread)[pos,pos]),t['se'])
        same(1-(e@e)/((xs[0]-xs[0].mean())**2).sum(),a['model']['r2'])
        same(h.sum(),len(b))
        same(t['estimate']/t['se'],t['statistic'])
        same(2*stats.t.sf(abs(t['statistic']),t['df']),t['p'])
        return
    else: return
    same(ref.statistic,t['statistic'])
    same(ref.pvalue,t.get('asymptotic_p',t['p']))

def require(test,info):
    if not test: raise ValueError(info)

def same(a,b):
    require(math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10),f'{a} != {b}')

def verify(root):
    man=read(root/'manifest.json')
    for f,h in man['sha256'].items():
        path=(root/f).resolve()
        require(path.is_relative_to(root.resolve()) and digest(path)==h,'Digest mismatch: '+f)
    r=read(root/'analysis.json')
    p=read(root/'plan.json')
    raw=read(root/'snapshot.json')
    require(man['input_sha256']==r['source']['sha256'] and r['case_id']==p['case_id'],'Source or case mismatch')
    with tempfile.TemporaryDirectory(dir=root.resolve().parent) as folder:
        rows,audit=clean(raw,p,Path(folder))
        for f in ('rows.csv','clean.csv','cells.csv'):
            require(digest(Path(folder)/f)==digest(root/f),'Snapshot mismatch: '+f)
    audit['exact_extra_rows']=len(raw)-len(set(tuple(row.values()) for row in raw))
    require(audit==r['audit']==read(root/'audit.json'),'Audit mismatch')
    match=read(root/'reconciliation.json')
    require(match==r['reconciliation'],'Mirror record changed')
    if 'comparison' in match:
        from ledger import reconcile
        require(reconcile(raw,read(root/'mirror_snapshot.json'),p['fields'],p['key'])==match['comparison'],'Cross-source mismatch')
    if match['status'] in ('failed','mismatch'): require(r['status']=='partial','Unresolved secondary input')
    brief=read(root/'brief.json')
    answers=read(root/'answers.json')
    human=(root/'conclusions.md').read_text(encoding='utf8')
    require(answers['case_id']==r['case_id'] and answers['status']==r['status'],'Answer status or case mismatch')
    claim_index=[]
    for i,a in enumerate(r['analyses']):
        d=answers['questions'][a['id']]
        require(d['answer'] in human,'Answer and summary text differ')
        require(d['status']==a['status'] and d['n_rows']==a.get('n_used'),'Answer sample mismatch')
        if 'figure' in a:
            file=root/a['figure']
            require(d['figure']=='run/'+a['figure'] and file.read_bytes()[:8]==b'\x89PNG\r\n\x1a\n','Missing or invalid PNG')
        for key in ('tests','pairwise'):
            for pos,t in enumerate(a.get(key,[])):
                if t.get('error'): continue
                claim=answers['claims'][len(claim_index)]
                require(claim['source']==f'run/analysis.json#/analyses/{i}/{key}/{pos}','Wrong evidence location')
                require(all(t[k]==claim[k] for k in ('test','measure','estimate','ci','statistic','df','p','p_adjusted','family_size')),'Claim numbers differ')
                require(claim['group_sizes']==[len(grp) for label,grp in zip(a['order'],a['records']) if label in t.get('comparison',a['order'])],'Claim group sizes differ')
                claim_index.append(claim)
    require(claim_index==answers['claims']==[c for d in answers['questions'].values() for c in d['analyses']],'Missing or duplicate claim')
    require(brief['status']==r['status'] and brief['retained']==len(rows),'Summary mismatch')
    for item in read(root/'profile.json')['descriptives']:
        group=[x for x in rows if not item['group_by'] or x[item['group_by']]==item['level']]
        vals=[x[item['field']] for x in group if x[item['field']] is not None]
        require(item['n']==len(vals) and item['unavailable']==len(group)-len(vals),'Profile denominator')
        if vals and item['type']=='number':
            same(item['mean'],statistics.mean(vals))
            same(item['median'],statistics.median(vals))
            if len(vals)>1:
                same(item['sd'],statistics.stdev(vals))
                q=statistics.quantiles(vals,n=4,method='inclusive')
                same(item['q1'],q[0]); same(item['q3'],q[2])
    require(audit['n_input']==sum(audit['actions'].values())==len(raw),'Row balance')
    index={d['_record']:d for d in rows}
    from safeguards import crosscheck
    crosscheck(r,p,index)
    require([a['id'] for a in r['analyses']]==[j['id'] for j in p['analyses']],'Wrong analysis plan')
    report=(root/'report.md').read_text(encoding='utf8')
    families=defaultdict(list)
    for a,j in zip(r['analyses'],p['analyses']):
        require(brief['checks'][a['id']]['tests']==a['tests'],'Summary estimate mismatch')
        if j['method'] not in ('describe','frequency'):
            families[a['family']].extend(a['tests'] or [{}]*max(1,len(j.get('predictors',[]))))
        family_check(a.get('pairwise',[]),j.get('post_adjust','holm'))
    for members in families.values(): family_check(members,p.get('adjust','holm'))
    with (root/'effects.csv').open(encoding='utf-8-sig',newline='') as f:
        effects=list(csv.DictReader(f))
    valid=[t for a in r['analyses'] for t in a['tests']+a.get('pairwise',[]) if not t.get('error')]
    require(len(effects)==len(valid),'Wrong effect count')
    for row,test in zip(effects,valid):
        for k in ('estimate','p','p_adjusted'): same(float(row[k]),test[k])
        require(json.loads(row['ci'])==test['ci'],'Effect interval mismatch')
    for a,j in zip(r['analyses'],p['analyses']):
        if 'error' in a:
            require(a['status']=='partial' and r['status']=='partial','Concealed failure')
            continue
        recs=a['records']
        flow_check(a,j,index)
        used=[i for grp in recs for i in grp]
        require(len(set(used))==len(used)==a['n_used'] and len(used)+len(a['excluded'])==a['n_eligible'],'Sample balance')
        require(not set(used).intersection(a['excluded']),'Excluded row included')
        if 'pair' in j:
            require([[index[i][j['pair']] for i in grp] for grp in recs]==[a['pair_ids']]*2,'Pair alignment')
        m={}
        for label,grp in zip(a['order'],recs):
            if j.get('group'): require(all(index[i][j['group']]==label for i in grp),'Group mismatch')
            if j['method'] in ('categorical','frequency'):
                for d in a['frequencies']:
                    if d['group']==label:
                        require(d['denominator']==len(grp) and d['count']==sum(index[i][j['y']]==d['level'] for i in grp),'Frequency mismatch')
                        if grp: same(d['count']/len(grp),d['proportion'])
                continue
            vals=[index[i][j['y']] for i in grp]
            d=a['summary'][str(label)]
            require(d['n']==len(vals),'Count mismatch')
            if vals:
                m[label]=statistics.mean(vals)
                same(m[label],d['mean']); same(statistics.median(vals),d['median'])
            if len(vals)>1: same(statistics.stdev(vals),d['sd'])
        for t in a['tests']+a.get('pairwise',[]):
            require(t['interpretation'] in report,'Text mismatch')
            if t.get('error'): continue
            numeric_check(t,j,a,index)
            if 'partition' in a:
                import numpy as np
                z=a['partition']
                values=np.array([[index[i][j['x']],index[i][j['y']]] for i in used])
                matrix=np.array([[float(index[i][z['field']]==s['level']) for s in z['groups']] for i in used])
                e=values-matrix@np.linalg.lstsq(matrix,values,rcond=None)[0]
                same(z['pooled']['r'],t['estimate'])
                if z['within']['r'] is not None: same(np.corrcoef(e.T)[0,1],z['within']['r'])
                if z['within_minus_pooled'] is not None:
                    same(z['within_minus_pooled']['estimate'],z['within']['r']-t['estimate'])
                require(sum(s['n'] for s in z['groups'])==len(used),'Unbalanced strata')
            require(0<=t['p']<=t['p_adjusted']+1e-15 and t['p_adjusted']<=1,'Invalid p')
            if t['measure']=='mean difference':
                first,second=t['comparison']
                same(m[first]-m[second],t['estimate'])
                same(t['estimate']/t['se'],t['statistic'])
                lo,hi=t['ci']
                same((lo+hi)/2,t['estimate'])
                if abs(t['p']-r['alpha'])>1e-8:
                    require((lo>0 or hi<0)==(t['p']<r['alpha']),'Test and pointwise CI disagree')
    return r

if __name__=='__main__':
    runs=[verify(Path(s)) for s in sys.argv[1:]]
    require(len(runs) in (1,2),'Expected RUN [REPLAY]')
    if len(runs)==2: require(runs[0]==runs[1],'Replay differs')
    print('Integrity and numeric checks passed, runs:',len(runs),'analysis status:',runs[0]['status'])
