"""Offline checks using only synthetic examples. No official tasks or network."""
import csv, tempfile, copy
from pathlib import Path
from source import read, dump
from run import run
from verify import verify
from deliver import validate

def checks(d):
    passed=[]
    def check(name,value):
        if not value: raise AssertionError(name)
        passed.append(name)
    def reject(name,fun):
        try: fun()
        except ValueError: passed.append(name)
        else: raise AssertionError(name)
    example=Path(__file__).resolve().parents[1]/'examples'
    plan=read(example/'plan.json')
    plan['plot']=False
    def compute(src,p,label,code=0):
        file=d/(label+'.json')
        dump(file,p)
        if run(src,file,d/label)!=code: raise AssertionError('Unexpected exit status for '+label)
        return verify(d/label)['analyses']
    original=compute(example/'synthetic.csv',plan,'demo')
    a,b=original
    t=a['tests'][0]
    check('Welch t and df',abs(t['statistic']-3)<1e-10 and t['df']==8)
    check('pointwise CI',abs(t['ci'][0]-.693995864795834)<1e-8)
    check('loss rates',all(s['missing_y_fraction']==1/6 and s['used']==5 for s in a['flow']))
    check('standardized interval',t['standardized']['ci'] is not None)
    check('rank permutation',0<b['tests'][0]['permutation_p']<=1)
    check('rank outlier preserved',b['n_used']==15 and b['scenarios'][0]['removed']==[18])
    check('matched estimand',b['scenarios'][0]['comparisons'][0]['measure']==b['tests'][0]['measure'])
    check('rank posthoc family',len(b['scenarios'][0]['comparisons'])==4)
    source=d/'adversarial.csv'
    def write(rows):
        with source.open('w',newline='',encoding='utf8') as f:
            w=csv.writer(f)
            w.writerow(['id','arm','reading','class'])
            w.writerows(rows)
    rows=[[i,g,y,'u' if (i<5)==(g=='A') else 'v'] for g,s in [('A',[6,7,8,9,10,100]),('B',[11,12,13,14,15,16])] for i,y in enumerate(s)]
    write(rows)
    p=copy.deepcopy(plan)
    p.update(key=[],duplicates='keep')
    p['fields']={k:p['fields'][k] for k in ('id','arm','reading')}
    p['fields']['class']=dict(type='category',levels=['u','v','w'])
    p['analyses']=[p['analyses'][0],dict(id='freq',method='frequency',group='arm',y='class',why='synthetic'),
        dict(id='table',method='categorical',x='arm',y='class',why='synthetic',plot=True)]
    a,c,t=compute(source,p,'flip')
    change=a['scenarios'][0]['comparisons'][0]
    check('sign reversal',change['direction_flip'] and change['alternative']['estimate']==-5.5)
    check('threshold reversal',change['decision_flip'])
    check('family retained',change['alternative']['family_size']==2)
    check('simultaneous bounds',a['tests'][0]['bonferroni_ci'][0]<a['tests'][0]['ci'][0])
    check('zero level and denominator',c['frequencies'][2]['count']==0 and c['frequencies'][2]['denominator']==6)
    check('row proportions',t['tests'][0]['row_prop'][0][0]==5/6)
    check('Cramer V',abs(t['tests'][0]['estimate']-2/3)<1e-10 and t['tests'][0]['ci'] is not None)
    check('category figure',(d/'flip/table.png').stat().st_size>0)
    p['analyses']=[dict(id='match',method='paired',y='reading',group='arm',pair='id',order=['A','B'],why='synthetic')]
    write(rows+[[0,'A','NA','u']])
    m=compute(source,p,'ambiguous',2)[0]
    check('duplicate before NA filter',m['conflict_records']==[1,13] and not m['tests'])
    rows[2][2]=8.25
    rows[6][2]='NA'
    write(rows)
    m=compute(source,p,'paired')[0]
    check('pair flow',m['flow'][0]['unmatched']==[1] and m['flow'][1]['incomplete']==[7])
    check('drop both arms',m['scenarios'][0]['removed']==[6,12] and m['scenarios'][0]['n_remaining']==8)
    write(rows+[rows[-1]])
    p['analyses'][0].update(method='welch')
    del p['analyses'][0]['pair']
    m=compute(source,p,'exact')[0]
    check('parallel duplicate check',m['n_used']==12 and m['scenarios'][0]['removed']==[13])
    p['sensitivity']=False
    base=compute(source,p,'off')[0]
    check('unchanged primary',m['tests']==base['tests'] and not base['scenarios'])
    reject('p bounds',lambda:validate(1.2,dict(type='number',maximum=1)))
    reject('interval length',lambda:validate([1,2,3],dict(type='array',maxItems=2)))
    reject('contract type',lambda:validate(True,dict(type=['null','number'])))
    reject('unique labels',lambda:validate(['a','a'],dict(type='array',uniqueItems=True)))
    print(len(passed),'checks passed',passed)
    return passed

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as td: checks(Path(td))
