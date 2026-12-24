"""Arryadia HD estimates: the usual day of the channel and published Botola matches.

SNRT stopped updating the Arryadia grid in September 2026. The real dated grids
of the past (data/arryadia-grid-history.json, from snrt.ma and its public
archive copies) say which programmes come back, and when. New official rows are
added to that file, so the estimate follows the channel.
"""
from collections import Counter,defaultdict
from datetime import datetime,timedelta,time as clock,timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
import requests
try:
    from tools import morocco_epg as base
    from tools.programme_authenticity import SMART_SOURCE,BOTOLA_SOURCE
except ModuleNotFoundError:
    import morocco_epg as base
    from programme_authenticity import SMART_SOURCE,BOTOLA_SOURCE

CHANNEL='Arryadia_HD'
SMART_NOTE='توقع مبني على شبكات برامج SNRT السابقة، وليس جدولاً رسمياً.'
BOTOLA_NOTE='موعد المباراة منشور، أما القناة الناقلة ووقت النهاية فهما تقدير.'
LIVE='Live: '
KEEP_DAYS=400
MIN_DAYS=3

# One-off events: they take their place in the observed days, but they say
# nothing about a usual day.
EVENTS=re.compile(r'\bcan\b|mondial|coupe du monde|jeux m[eé]dit|taranto|تارانتو|tournoi|الدوري الدولي|بطولة العالم|'
                  r'championnats? du monde|world cup|كأس العالم|highlights|maa al hadat|afcon|fifa|direct',re.I)
# kind, words of the title, title in the guide. The first match wins.
FAMILIES=[(kind,re.compile(words,re.I),title) for kind,words,title in (
    ('prayer',r'pri[eé]re du vendredi|صلاة الجمعة','صلاة الجمعة'),
    ('news',r'^journal t[eé]l|^flash info|^موجز|^أخبار$|^حصيلة$','موجز الرياضية'),
    ('youth-women',r'(chabab|شباب).*(f[eé]minin|النسوية)','الرياضية شباب - كرة القدم النسوية'),
    ('youth-basketball',r'(chabab|شباب).*(basket|السلة)','الرياضية شباب - كرة السلة'),
    ('youth-reportage',r'(chabab|شباب).*(reportage|روبورتاج)','الرياضية شباب - روبورتاج'),
    ('youth-football',r'(chabab|شباب).*(football|كرة القدم)','الرياضية شباب - كرة القدم'),
    ('extra-time',r'extra.?time|إكسترا تايم','مجلة إكسترا تايم'),
    ('botola-studio',r'studio al botola|emission.*botola|برنامج.*البطولة','استوديو البطولة'),
    ('botola-2',r'botola.*d2','كرة القدم.. البطولة الاحترافية - القسم الثاني'),
    ('botola',r'botola|البطولة الإحترافية|البطولة الاحترافية','كرة القدم.. البطولة الاحترافية إنوي'),
    ('cup',r'football.*coupe du tr[oô]ne','كرة القدم.. كأس العرش'),
    ('women',r'football f[eé]minin|القدم النسوية','كرة القدم النسوية'),
    ('futsal',r'futsal|داخل القاعة','كرة القدم داخل القاعة'),
    ('soccer-five',r'soccer five','كرة القدم.. Olympique Soccer Five'),
    ('grand-format',r'grand format','Grand Format'),
    ('fight-spirit',r'fight spirit','Fight Spirit'),
    ('basketball',r'basket|كرة السلة','كرة السلة'),
    ('combat',r'judo|الجيدو|karat|كراطي|taekwondo|التايكوندو|boxe|الملاكمة','رياضات قتالية'),
    ('tennis',r'tennis|التنس|padel|بادل','التنس'),
    ('golf',r'golf|غولف','الغولف'),
    ('horses',r'polo|بولو|equestre|الفروسية','الفروسية'),
    ('documentary',r'documentaire|وثائقي','وثائقي رياضي'),
    ('special',r'^sp[eé]cial|^خاص','برنامج خاص'),
    ('magazine',r'magazine|^مجلة','مجلة رياضية'),
)]
TITLES={kind:title for kind,_,title in FAMILIES}
SHORT={'botola':'البطولة الاحترافية','botola-2':'البطولة - القسم الثاني','botola-studio':'استوديو البطولة',
       'cup':'كأس العرش','women':'كرة القدم النسوية','futsal':'كرة القدم داخل القاعة','soccer-five':'Soccer Five',
       'youth-football':'كرة القدم للشباب','youth-women':'كرة القدم للشابات','youth-basketball':'كرة السلة للشباب',
       'youth-reportage':'روبورتاج','basketball':'كرة السلة','combat':'رياضات قتالية','tennis':'التنس','golf':'الغولف',
       'horses':'الفروسية','documentary':'وثائقي','special':'برنامج خاص','magazine':'مجلة رياضية',
       'extra-time':'إكسترا تايم','grand-format':'Grand Format','fight-spirit':'Fight Spirit'}
BLOCK=100
STEP=10


def family(title):
    text=re.sub(r'\s+',' ',str(title or '')).strip()
    kind=next((kind for kind,words,_ in FAMILIES if words.search(text)),None)
    if kind in ('prayer','news'):return kind
    return None if EVENTS.search(text) else kind


def load_history(path):
    try:
        saved=json.loads(Path(path).read_text(encoding='utf-8'))
        rows=saved['rows'] if saved.get('schema')==1 and saved.get('channel')==CHANNEL else []
        return {datetime.fromisoformat(start):(int(minutes),str(title)) for start,minutes,title in rows
                if 0<int(minutes)<=360}
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return {}


def remember(observations,now,path=None):
    """The dated official rows known so far: saved ones and the new ones."""
    rows=load_history(path) if path else {}
    known=len(rows)
    for e in observations:
        if (e.channel==CHANNEL and e.source in ('arryadia-snrt','arryadia-history')
                and e.stop and e.stop>e.start and e.start<=now):
            local=e.start.astimezone(base.TZ).replace(tzinfo=None,second=0,microsecond=0)
            rows.setdefault(local,(min(360,int((e.stop-e.start).total_seconds()/60)),e.title))
    limit=now.astimezone(base.TZ).replace(tzinfo=None)-timedelta(days=KEEP_DAYS)
    rows={start:row for start,row in rows.items() if start>=limit}
    if path and len(rows)!=known and rows:
        text='{"schema":1,"channel":"%s","rows":[\n%s\n]}\n'%(CHANNEL,',\n'.join(
            json.dumps([start.isoformat(timespec='minutes'),*rows[start]],ensure_ascii=False) for start in sorted(rows)))
        target=Path(path);target.parent.mkdir(parents=True,exist_ok=True);target.write_text(text,encoding='utf-8')
    return rows


class Habits:
    """What the channel usually shows, from the observed days."""
    def __init__(self,rows):
        self.days=sorted({start.date() for start in rows})
        self.on_air=defaultdict(set)            # (kind, slot) -> days
        self.starts=defaultdict(lambda:defaultdict(list))   # kind -> day -> minutes
        lengths=defaultdict(list)
        for start,(minutes,title) in rows.items():
            kind=family(title)
            if not kind:continue
            first=start.hour*60+start.minute
            self.starts[kind][start.date()].append(first);lengths[kind].append(minutes)
            for minute in range(first,first+minutes,STEP):
                day=start.date()+timedelta(days=minute//1440)
                self.on_air[(kind,minute%1440//STEP)].add(day)
        self.length={k:min(120,max(20,sorted(v)[len(v)//2])) for k,v in lengths.items()}

    def fixed(self,weekday):
        """Programmes with a regular start time: (minute, kind, days seen)."""
        found=[]
        for kind,by_day in self.starts.items():
            if kind=='prayer' and weekday!=4:continue
            days=[d for d in self.days if kind!='prayer' or d.weekday()==4]
            minutes=sorted((m,d) for d,values in by_day.items() for m in values)
            while minutes:
                best=max((([x for x in minutes if m<=x[0]<=m+20]) for m,_ in minutes),key=lambda g:len({d for _,d in g}))
                seen={d for _,d in best}
                if len(seen)<MIN_DAYS or len(seen)*3<len(days):break
                minute=Counter(m for m,_ in best).most_common(1)[0][0]
                found.append((minute,kind,len(seen)))
                minutes=[x for x in minutes if abs(x[0]-minute)>60]
        return sorted(found)

    def often(self,start,stop,weekday,limit=3):
        """The kinds seen most often between two minutes; the same weekday counts more."""
        scores=[]
        for kind in SHORT:
            days=set().union(*(self.on_air.get((kind,m%1440//STEP),()) for m in range(start,stop,STEP)))
            if len(days)>=MIN_DAYS:
                scores.append((len(days)+sum(d.weekday()==weekday for d in days),len(days),kind))
        return [(kind,seen) for _,seen,kind in sorted(scores,reverse=True)[:limit]]

    def day(self,weekday):
        """(start, stop, title, description) for one usual day, in minutes.

        Regular programmes have their own title. The other hours change from day
        to day (one precise title was right one time in ten on the past grids),
        so they name the three programmes seen most often at that time.
        """
        rows=[]
        for minute,kind,seen in self.fixed(weekday):
            if rows and minute<rows[-1][1]:rows[-1]=(rows[-1][0],minute,*rows[-1][2:])
            rows.append((minute,min(1440,minute+self.length[kind]),kind,seen))
        out=[];cursor=0
        for start,stop,kind,seen in rows+[(1440,1440,None,0)]:
            while start-cursor>=STEP:
                parts=max(1,round((start-cursor)/BLOCK))
                end=start if parts==1 else cursor+(start-cursor)//parts//5*5
                often=self.often(cursor,end,weekday)
                title='، '.join(SHORT[k] for k,_ in often)
                counts='، '.join('%s (%d)'%(SHORT[k],n) for k,n in often)
                if often:out.append((cursor,end,title,'أكثر ما تعرضه القناة في هذا الوقت، مع عدد الأيام من أصل %d: %s.'%(len(self.days),counts)))
                cursor=end
            if kind and stop>start:
                out.append((start,stop,TITLES[kind],'برنامج معتاد على قناة الرياضية. شوهد في هذا الموعد خلال %d يوماً من أصل %d.'%(
                    seen,sum(d.weekday()==4 for d in self.days) if kind=='prayer' else len(self.days))))
            cursor=max(cursor,stop)
        return out


class FixtureHTTP:
    """Bounded normal public requests; no repeated requests to a denied host."""
    def __init__(self):self.deadline=time.monotonic()+35;self.denied=set();self.attempts=[]
    def get(self,url,**kwargs):
        host=urlsplit(url).hostname
        if host in self.denied or time.monotonic()>=self.deadline:
            raise TimeoutError('Fixture provider unavailable within request budget')
        response=requests.get(url,timeout=min(10,max(1,self.deadline-time.monotonic())),**kwargs)
        self.attempts.append({'url':url,'http_status':response.status_code})
        if response.status_code in (403,429):self.denied.add(host)
        response.raise_for_status()
        return response


def fixtures(hours):
    client=FixtureHTTP()
    rows=base._sofascore_botola_fixtures(client,hours)
    provider='SofaScore'
    if not rows:
        rows=base._livescore_botola_fixtures(client,hours);provider='LiveScore'
    return rows,{'provider':provider,'requests':client.attempts,'fixture_count':len(rows)}


def match_rows(fixture_rows,now,end):
    """Published matches in time order; matches with the same kick-off share a row."""
    groups={}
    for f in fixture_rows:
        start,stop=f.get('start'),f.get('stop')
        if (not start or not stop or not start.tzinfo or not stop.tzinfo or start>=end
                or stop<=now or stop<=start or stop-start>timedelta(hours=3)
                or not f.get('home') or not f.get('away') or f['home']==f['away']):continue
        groups.setdefault(start,{})[(base.norm(f['home']),base.norm(f['away']))]=f
    rows=[];skipped=[]
    for start in sorted(groups):
        group=sorted(groups[start].values(),key=lambda f:f['title'])
        if rows and start<rows[-1][1]:skipped+=[f.get('id') for f in group];continue
        rows.append((start,max(f['stop'] for f in group),group))
    return rows,skipped


def match_title(group):
    if len(group)==1:return LIVE+group[0]['title']
    return LIVE+'Botola Pro - '+' / '.join(f['title'].replace(' - Botola Pro','') for f in group)


def generate(observations,verified,now,hours=48,history_path=None,fixture_rows=None,observed=None):
    end=now+timedelta(hours=hours)
    habits=Habits(remember(observations,now,history_path) if observed is None else observed)
    if fixture_rows is None:fixture_rows,provider=fixtures(hours)
    else:provider={'provider':'test-supplied fixtures','fixture_count':len(fixture_rows)}
    output=[];occupied=[(e.start,e.stop) for e in verified if e.channel==CHANNEL and e.stop and e.stop>e.start]
    matches,skipped=match_rows(fixture_rows,now,end);accepted=[]
    for start,stop,group in matches:
        if any(a<stop and b>start for a,b in occupied):continue
        desc='مباشر من البطولة الاحترافية إنوي: '+'، '.join(f['title'].replace(' - Botola Pro','') for f in group)+'. '+BOTOLA_NOTE
        output.append(base.Event(CHANNEL,start,match_title(group),desc,stop,'fr','ar',BOTOLA_SOURCE))
        occupied.append((start,stop))
        accepted+=[{'fixture_id':f.get('id'),'title':f['title'],'kickoff_utc':start.astimezone(timezone.utc).isoformat(),
                    'broadcast_channel_confirmed':False,'duration_minutes_estimated':round((stop-start).total_seconds()/60)}
                   for f in group]
    occupied.sort()
    day=now.astimezone(base.TZ).date();usual={}
    while day<=end.astimezone(base.TZ).date():
        rows=usual.setdefault(day.weekday(),habits.day(day.weekday()))
        for first,last,title,desc in rows:
            start=base.morocco_wall_clock(day,clock(first//60,first%60))
            stop=start+timedelta(minutes=last-first)
            if stop<=now or start>=end:continue
            # A match or an official programme cuts the usual one short.
            parts=[(start,stop)]
            for a,b in occupied:
                parts=[p for s,e in parts for p in ((s,min(e,a)),(max(s,b),e)) if p[1]>p[0]] if a<stop and b>start else parts
            for s,e in parts:
                if e-s<timedelta(minutes=10):continue
                output.append(base.Event(CHANNEL,s,title,desc+' '+SMART_NOTE,e,base.lang(title),'ar',SMART_SOURCE))
        day+=timedelta(days=1)
    return sorted(output,key=lambda e:e.start),{'channel':CHANNEL,'mode':'usual_day_from_official_dated_grids',
        'observed_days':len(habits.days),'observed_from':str(habits.days[0]) if habits.days else None,
        'observed_to':str(habits.days[-1]) if habits.days else None,
        'fixture_provider':provider,'botola_matches_added':accepted,'overlapping_matches_not_assigned':skipped,
        'smart_recurring_programmes':sum(e.source==SMART_SOURCE for e in output),'official_broadcast_claim':False}
