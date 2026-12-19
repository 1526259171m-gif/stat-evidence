"""Figures and text use the exact analytic sample and the stored test records."""
import numpy as np
from scipy import stats
from collections import Counter

def plot(path,view,j,a):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    mode,xs,labels=view
    ink,blue,orange='#16354b','#147d80','#bc542d'
    fig,(ax,qq)=plt.subplots(1,2,figsize=(10.6,4.6),gridspec_kw={'width_ratios':[1.65,1]},layout='constrained')
    try:
        fig.patch.set_facecolor('#fbfaf7')
        fig.suptitle(j.get('title',j['id']),weight='bold',color=ink,size=14)
        rng=np.random.default_rng(43)
        if mode=='counts':
            levels,columns=labels
            counts=a['tests'][0]['counts']
            for panel,values,title in [(ax,counts,'Observed counts'),(qq,xs,'Proportions within row')]:
                panel.imshow(values,aspect='auto',cmap='Blues',vmin=0,vmax=max(values.max(),1e-12))
                panel.set_xticks(range(len(columns)),columns,rotation=30)
                panel.set_yticks(range(len(levels)),levels)
                panel.set_xlabel(j['y'])
                panel.set_ylabel(j['x'])
                panel.set_title(title)
                for (i,k),value in np.ndenumerate(values):
                    panel.text(k,i,str(value) if panel is ax else f'{value:.1%}',ha='center',va='center',
                               color='white' if value>.6*values.max() else ink)
            fig.savefig(path,dpi=160)
            return
        if mode in ('xy','ols'):
            ax.scatter(xs,labels,s=17,color=blue,alpha=.62,edgecolors='none')
            if mode=='ols': ax.axhline(0,ls='--',color=orange,lw=1)
            ax.set_xlabel('Fitted ('+a['unit']+')' if mode=='ols' else j['x']+' ('+a['predictor_units'][j['x']]+')')
            sample=labels
            ax.set_title(f'n = {len(labels)} complete observations',loc='left',size=10)
            qlabel='Residuals' if mode=='ols' else a['y']
        else:
            if mode=='paired':
                ax.plot([1,2],np.stack(xs),color='#acbbc1',lw=.9,alpha=.65)
            else:
                ax.boxplot(xs,showfliers=False,medianprops={'color':ink},boxprops={'color':ink})
            for i,(g,x) in enumerate(zip(labels,xs),1):
                jitter=rng.uniform(-.15,.15,len(x)) if mode!='paired' else np.zeros(len(x))
                ax.scatter(i+jitter,x,color=blue,s=12,alpha=.5,edgecolors='none')
                d=a['summary'][str(g)]
                if d.get('mean_t_ci'):
                    ax.errorbar(i+.21,d['mean'],yerr=d['mean']-d['mean_t_ci'][0],fmt='D',color=orange,capsize=4)
            ax.set_xticks(range(1,len(xs)+1),[str(n)+'\nn='+str(len(x)) for n,x in zip(labels,xs)],rotation=16 if len(xs)>3 else 0)
            ax.set_xlim(.6,len(xs)+.45)
            ax.set_title(f"Observed values    /    diamond = mean and {100*(1-a['alpha']):g}% t interval",size=9,loc='left')
            sample=xs[0]-xs[1] if mode=='paired' else None
            qlabel='Paired differences' if mode=='paired' else 'Within groups'
        ax.set_ylabel(('Residual' if mode=='ols' else a['y'])+' ('+a['unit']+')')
        for n,x in ([(qlabel,sample)] if sample is not None else list(zip(labels,xs))):
            if len(x)<3 or np.ptp(x)==0: continue
            (u,v),(s,b,_)=stats.probplot(x)
            line=qq.scatter(u,v,s=9,label=str(n),alpha=.6)
            qq.plot(u,s*u+b,color=line.get_facecolor()[0],lw=1)
        qq.set_title(qlabel+'  /  normal Q-Q',size=10,loc='left')
        qq.set_xlabel('Theoretical quantile')
        qq.set_ylabel('Observed quantile')
        if not qq.collections: qq.text(.5,.5,'Insufficient variation',ha='center',transform=qq.transAxes)
        if len(qq.collections)>1: qq.legend(frameon=False,fontsize=8)
        for panel in (ax,qq):
            panel.spines[['right','top']].set_visible(False)
            panel.grid(axis='y',alpha=.18)
            panel.set_axisbelow(True)
            panel.tick_params(labelsize=8)
        fig.savefig(path,dpi=160)
    finally: plt.close(fig)

def fmt(x):
    if x is None: return 'NA'
    if isinstance(x,(list,tuple,np.ndarray)): return '['+', '.join(fmt(v) for v in x)+']'
    if isinstance(x,str): return x
    return f'{x:.6g}'

def explain(t,a,j,alpha):
    if t.get('error'): return t['error']
    q=t['p_adjusted']
    ptext=lambda x: fmt(x) if x else '小于计算精度'
    label=' − '.join(str(x) for x in t.get('comparison',[])) or t.get('parameter',j['y'])
    estimate=t['estimate']
    unit=' '+a['unit'] if t['measure'] in ('mean difference','paired median difference') else ''
    if t['measure']=='slope': unit=' '+a['unit']+' / '+a['predictor_units'][label]
    interval=t['ci']
    precision=f"{100*(1-alpha):g}% 逐项区间 {fmt(interval)}{unit}" if interval is not None else '区间未估计'
    decision='达到预设阈值' if q<=alpha else '证据不足以拒绝原假设，不能认定等效'
    note=f"{label} · {t['test']} · {t['measure']} = {fmt(estimate)}{unit}，{precision}。统计量 {fmt(t['statistic'])}，df {fmt(t['df'])}，原始 p {ptext(t['p'])}，{t['correction']} 校正后 p {ptext(q)}，{decision}。"
    if 'ci_method' in t: note+=' 区间算法为 '+t['ci_method']+'。'
    if 'bonferroni_ci' in t:
        note+=f" 同族 {t['family_size']} 项的 Bonferroni 同时区间 {fmt(t['bonferroni_ci'])}{unit}，与逐项区间分别解读。"
    if 'standardized' in t:
        u=t['standardized']
        note+=f" {u['measure']} 为 {fmt(u['estimate'])}，重抽样区间 {fmt(u['ci'])}，有效重抽样 {u['valid']}/{u['replicates']} 次。"
    if 'permutation_p' in t:
        note+=f" 小组样本量有限，另在可交换假设下置换 {t['permutations']} 次，未校正 p {fmt(t['permutation_p'])}。"
    if t['measure']=='mean difference' and 'margin' in j and interval is not None:
        l,h=interval; m=j['margin']
        practical='区间完全高于实际意义界值' if l>m else '区间完全低于负向界值' if h< -m else '区间落在预定义的小效应范围内' if -m<l and h<m else '区间与实际意义界值交叠，实际价值仍不确定'
        note+=f' 对照 ±{m}{unit}，{practical}。'
    if t['test'] in ('anova','welch_anova','kruskal'): note+=' 总体检验无法单独确定哪些组不同。'
    if t['test'] in ('anova','welch_anova'): note+=f" 当前样本中，组间平方和占总平方和的 {estimate:.2%}。"
    if t['test'] in ('chi2','fisher'): note+=' V 表示关联强度，方向应从列联表及组内比例读取。'
    if t['measure']=='slope': note+=f" 其他入模变量固定时，{label} 每增加 1 {a['predictor_units'][label]}，预测均值变化 {fmt(estimate)} {a['unit']}。"
    if 'comparison' in t and t['measure']=='mean difference':
        l,h=t['comparison']
        if estimate: note+=f" {l} 组样本均值比 {h} 组{'高' if estimate>0 else '低'} {fmt(abs(estimate))}{unit}。"
    if t['test'] in ('mannwhitney','kruskal'): note+=' 组间形状不同会影响秩检验，不能直接解读为中位数差。'
    if t['test'] in ('pearson','spearman','OLS HC3'): note+=' 关联可能受混杂、非线性和影响点影响。'
    return note

def report(r,p):
    a=r['audit']
    lines=[f"# {p['case_id']} · 统计分析记录",'',f"来源 {p['source_ref']}。独立单位按 {p['independent_unit']} 处理。",
           f"读取 {a['n_input']} 条，按键处理后保留 {a['n_retained']} 条。处置 {a['actions']}。",
           '详见 source.json、plan.json、cells.csv、rows.csv 和 audit.json。分析分母按问题分别计算。',
           '','## 字段核对','']
    for k,v in a['field_counts'].items(): lines.append(f"- {k} ({p['fields'][k].get('unit',p['fields'][k]['type'])}) · {v}")
    for item in r['analyses']:
        lines.extend(['',f"## {item['id']} · {item['status']}",'',item.get('rationale','')])
        if item.get('error'): lines.append(item['error'])
        if 'n_used' in item:
            lines.append(f"符合条件 {item['n_eligible']} 行，实际使用 {item['n_used']} 行。记录号见 analysis.json。")
        if item.get('conflict_records'): lines.append(f"同一对象在同一条件下记录不唯一，需核对原始记录 {item['conflict_records']}。")
        if item.get('flow'):
            lines.extend(['','| 组别 | 符合条件 | 结局缺失或无效 | 缺失率 | 任一必需字段不全 | 无配对 | 纳入 |',
                          '|---|---:|---:|---:|---:|---:|---:|'])
            for d in item['flow']:
                label=d['level'] if d['level'] is not None else '组别缺失'
                rate=f"{d['missing_y_fraction']:.1%}" if d['eligible'] else 'NA'
                lines.append(f"| {label} | {d['eligible']} | {d['missing'][item['y']]} | {rate} | {len(d['incomplete'])} | {len(d['unmatched'])} | {d['used']} |")
            lines.extend(['','结局缺失已包含在字段不全中。纳入数按记录计。',''])
        for d in item.get('frequencies',[]):
            lines.append(f"- {d['group']} · {d['level']} 占 {d['count']}/{d['denominator']}，比例 {fmt(d['proportion'])}。")
        for k,d in item.get('summary',{}).items():
            lines.append(f"- {k} · n={d['n']}，均值 {fmt(d.get('mean'))}，均值区间 {fmt(d.get('mean_t_ci'))}，SD {fmt(d.get('sd'))}，中位数 {fmt(d.get('median'))}，Q1 与 Q3 为 {fmt([d.get('q1'),d.get('q3')])}，IQR {fmt(d.get('iqr'))}，范围 {fmt([d.get('min'),d.get('max')])} {item['unit']}，标记 {len(d['flag_records'])} 行。")
        if 'difference' in item: lines.append(f"配对差值按组别顺序前减后，完整配对 {item['difference']['n']} 对。")
        diag={'paired difference':item['difference']} if 'difference' in item else item.get('summary',{})
        if 'model' in item: diag={'residuals':item['model']['residuals']}
        for k,v in diag.items():
            if v.get('shapiro'): lines.append(f"- {k} · Shapiro–Wilk W {fmt(v['shapiro']['W'])}，p {fmt(v['shapiro']['p'])}。")
        if 'levene_median' in item:
            d=item['levene_median']
            lines.append(f"- 基于中位数的 Levene F {fmt(d['statistic'])}，df {fmt(d['df'])}，p {fmt(d['p'])}。")
        if 'sensitivity_only' in item:
            d=item['sensitivity_only']
            lines.append(f"- 全样本均值差 {fmt(d['full_mean_difference'])}。仅作敏感性核查，移除标记后余 {d['remaining']}，均值差 {fmt(d['mean_difference_without_flags'])}。")
        if 'model' in item: lines.append(f"R² {fmt(item['model']['r2'])}，调整 R² {fmt(item['model']['adjusted_r2'])}。")
        for v in item.get('tests',[])+item.get('pairwise',[]): lines.extend(['',v['interpretation']])
        if item.get('scenarios'):
            lines.extend(['','### 敏感性复算','','以下变更仅用于核查，不改变主分析。原始记录号和两次区间见 analysis.json 的 scenarios。'])
        for s in item.get('scenarios',[]):
            rule={'exact':'完全相同行仅保留首行','iqr':'去除 1.5 IQR 围栏外的记录','cook':'去除 Cook 距离大于 4/n 的记录'}[s['rule']]
            lines.append(f"\n{rule}，本项 {s['n_full']} → {s['n_remaining']} 行。")
            if s.get('family_only'): lines.append('本项数据未变，变化来自同族其他检验的校正。')
            if 'error' in s: lines.append('无法复算。'+s['error'])
            for m in s.get('means',[]): lines.append(f"- {m['label']} 均值 {fmt(m['full'])} → {fmt(m['alternative'])}。")
            for c in s.get('comparisons',[]):
                label=fmt(c['label'])
                if 'error' in c:
                    lines.append(f"- {label} 无法复算。{c['error']}")
                    continue
                b,u=c['base'],c['alternative']
                change='方向反转。' if c['direction_flip'] else ''
                change+='阈值判断改变，请先核查原始记录。' if c['decision_flip'] else '阈值判断不变。'
                if c.get('outside_primary_ci'):
                    change+=' **效应大小需复核。** 复算点估计落在主分析逐项区间之外，请检查样本构成和变量范围变化。这项提示不检验两次估计之间的差异。'
                lines.append(f"- {label} · {c['measure']} {fmt(b['estimate'])} → {fmt(u['estimate'])}，复算区间 {fmt(u['ci'])}，校正 p {fmt(b['p_adjusted'])} → {fmt(u['p_adjusted'])}。{change}")
        for w in item.get('alerts',[]): lines.append('- '+w)
        if 'figure' in item: lines.extend(['',f"![{item['id']}]({item['figure']})"])
    if r.get('sensitivity')=='disabled by plan': lines.append('本次计划关闭了敏感性复算。')
    lines.extend(['','## 如何解释','',
        '区间描述估计精度，不能用作个体预测范围。检验按预定假设族校正，逐项区间没有同时覆盖保证。阈值判断和效应大小分别报告。没有实际意义界值时，不能仅据 p 值断言有应用价值。',
        '独立性来自采样设计。观测关联不支持因果推断。完整案例分析可能受选择偏倚影响。IQR 标记保留在主分析中，剔除标记后的变化仅用于核查敏感性。',
        '每项结果的样本记录、诊断和数值见 analysis.json。运行版本、随机种子和哈希见 manifest.json。'])
    return '\n'.join(lines)+'\n'
