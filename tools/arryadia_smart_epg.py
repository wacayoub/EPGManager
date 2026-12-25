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
REPLAY='إعادة: البطولة الاحترافية إنوي'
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
FOOTBALL=('botola','botola-2','cup')
EVENING=(18*60,20*60+30)                # kick-off of an evening match
MATCHES=(15*60+30,EVENING[1])           # the kick-offs that are repeated during the night
NIGHT_FROM,NIGHT_TO=22*60+20,4*60+40    # the hours when the channel repeats the matches of the evening
PLAYED_HOURS=36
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
        # After an evening match the channel repeats football during the night:
        # the nights with a match and the others are two different habits.
        self.match_evenings={day for kind in FOOTBALL for day,minutes in self.starts[kind].items()
                             if any(MATCHES[0]<=m<=MATCHES[1] for m in minutes)}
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

    def alike(self,start,played):
        """The observed days to compare with: in the evening and at night, those with
        or without a match like this one."""
        if start>=EVENING[0]:return {d for d in self.days if (d in self.match_evenings)==played}
        if start<NIGHT_TO:
            return {d for d in self.days if d-timedelta(days=1) in self.days
                    and (d-timedelta(days=1) in self.match_evenings)==played}
        return set(self.days)

    def often(self,start,stop,weekday,limit=3,among=None):
        """The kinds seen most often between two minutes; the same weekday counts more."""
        scores=[]
        for kind in SHORT:
            # Live football of the evening comes from the published fixtures only.
            if kind in FOOTBALL and EVENING[0]<=start<NIGHT_FROM:continue
            days=set().union(*(self.on_air.get((kind,m%1440//STEP),()) for m in range(start,stop,STEP)))
            if among is not None:days&=among
            if len(days)>=MIN_DAYS:
                scores.append((len(days)+sum(d.weekday()==weekday for d in days),len(days),kind))
        return [(kind,seen) for _,seen,kind in sorted(scores,reverse=True)[:limit]]

    def replay(self,start,stop,among):
        """In how many of these nights was a football match on air?"""
        return len(among&set().union(*(self.on_air.get((kind,m%1440//STEP),()) for kind in FOOTBALL for m in range(start,stop,STEP))))

    def day(self,weekday,before=(),evening=()):
        """(start, stop, title, description) for one usual day, in minutes.
        ``before`` and ``evening``: the matches of the evening before and of this evening.

        Regular programmes have their own title. The other hours change from day
        to day (one precise title was right one time in ten on the past grids),
        so they name the two programmes seen most often at that time.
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
                matches=evening if cursor>=EVENING[0] else before if cursor<NIGHT_TO else ()
                among=self.alike(cursor,bool(matches))
                again=self.replay(cursor,end,among) if matches and not EVENING[0]<=cursor<NIGHT_FROM else 0
                if again>=MIN_DAYS and again*2>=len(among):
                    out.append((cursor,end,REPLAY,'غالباً إعادة مباراة من مباريات اليوم: %s. بعد أيام المباريات عرضت القناة كرة القدم في هذا الوقت %d مرة من أصل %d.'%(
                        '، '.join(matches),again,len(among))))
                    cursor=end;continue
                often=self.often(cursor,end,weekday,among=among) or self.often(cursor,end,weekday)
                if out and end-cursor<30 and out[-1][1]==cursor:
                    out[-1]=(out[-1][0],end,*out[-1][2:]);cursor=end;continue
                title=' أو '.join(SHORT[k] for k,_ in often[:2])
                counts='، '.join('%s (%d)'%(SHORT[k],n) for k,n in often)
                if often:out.append((cursor,end,title,'أكثر ما تعرضه القناة في هذا الوقت، مع عدد الأيام من أصل %d: %s.'%(max(len(among),max(n for _,n in often)),counts)))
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
        rows=base._livescore_botola_fixtures(client,hours,PLAYED_HOURS);provider='LiveScore'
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
    played=defaultdict(list)                # the matches of each evening, also those already finished
    for f in sorted(fixture_rows,key=lambda f:f['start']):
        local=f['start'].astimezone(base.TZ)
        if MATCHES[0]<=local.hour*60+local.minute<=MATCHES[1]:played[local.date()].append(f['title'].replace(' - Botola Pro',''))
    day=now.astimezone(base.TZ).date()
    while day<=end.astimezone(base.TZ).date():
        rows=habits.day(day.weekday(),played[day-timedelta(days=1)],played[day])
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
