from datetime import datetime,timedelta,timezone
import gzip,json
from pathlib import Path
import subprocess,sys,tempfile,types,unittest
from unittest.mock import Mock,patch
from tools import morocco_epg as m
from tools.arryadia_smart_epg import generate,remember,load_history,family,SMART_NOTE,BOTOLA_NOTE,REPLAY
from tools.programme_authenticity import SMART_SOURCE,BOTOLA_SOURCE,smart_estimated_schedule
from tools.test_mena_readiness_audit import fixture,check
from tools.test_mena_source_snapshot import rebuild

NOW=datetime(2026,11,3,11,tzinfo=timezone.utc)
ROOT=Path(__file__).resolve().parents[1]

def observations():
    return [m.Event('Arryadia_HD',(NOW-timedelta(days=i)).replace(hour=7,minute=5),
             'Arryadia Chabab - Football','Old Home vs Old Away',
             (NOW-timedelta(days=i)).replace(hour=8,minute=5),'fr','ar','arryadia-snrt') for i in (1,2,3)]

def match(start=None,ident='one',home='FAR Rabat',away='Raja'):
    start=start or NOW+timedelta(days=1,hours=9)
    return {'id':ident,'start':start,'stop':start+timedelta(hours=2),'home':home,'away':away,
            'title':home+' vs '+away+' - Botola Pro','desc':'Published match schedule'}

def saved_week():
    return generate([],[],NOW,hours=168,history_path=None,fixture_rows=[],observed=load_history(ROOT/'data/arryadia-grid-history.json'))[0]

class SmartEPG(unittest.TestCase):
    def test_a_usual_programme_needs_three_official_days(self):
        rows,report=generate(observations(),[],NOW,fixture_rows=[])
        self.assertTrue(rows);self.assertEqual({e.channel for e in rows},{'Arryadia_HD'})
        self.assertTrue(all(e.source==SMART_SOURCE and e.desc.endswith(SMART_NOTE) for e in rows))
        self.assertTrue(all('Old Home' not in e.title+e.desc for e in rows))
        youth=[e for e in rows if e.title=='الرياضية شباب - كرة القدم']
        self.assertTrue(youth);self.assertEqual({(e.start.hour,e.start.minute) for e in youth},{(7,5)})
        self.assertEqual({e.title for e in generate(observations()[:2],[],NOW,fixture_rows=[])[0]},set())
        fake=observations()
        for event in fake:event.source=SMART_SOURCE
        self.assertEqual(remember(fake,NOW),{})

    def test_no_generator_word_is_shown_to_the_viewer(self):
        rows,_=generate([],[],NOW,hours=168,history_path=None,fixture_rows=[match()])
        rows+=saved_week()
        for e in rows:
            for word in ('[Auto]','[Estim','estimée'):self.assertNotIn(word,e.title)

    def test_the_saved_grids_fill_every_day_of_the_week(self):
        rows=saved_week()
        for a,b in zip(rows,rows[1:]):self.assertLessEqual(a.stop,b.start)
        covered=sum((e.stop-e.start).total_seconds() for e in rows)/3600
        self.assertGreater(covered,164)
        news=[e for e in rows if e.title=='موجز الرياضية']
        self.assertEqual({e.start.hour for e in news},{4,13,22})
        self.assertEqual({e.start.weekday() for e in rows if e.title=='صلاة الجمعة'},{4})

    def test_the_night_after_a_match_repeats_it(self):
        seen=load_history(ROOT/'data/arryadia-grid-history.json')
        kick=(NOW+timedelta(days=1)).replace(hour=20)
        rows,_=generate([],[],NOW,hours=96,fixture_rows=[match(start=kick)],observed=seen)
        again=[e for e in rows if e.title==REPLAY]
        self.assertTrue(again)
        for e in again:
            self.assertIn('FAR Rabat vs Raja',e.desc);self.assertEqual(e.source,SMART_SOURCE)
            self.assertTrue(kick<e.start<kick+timedelta(hours=9))
        # The match is over and a new guide is made during the night.
        rows,_=generate([],[],kick+timedelta(hours=5),fixture_rows=[match(start=kick)],observed=seen)
        self.assertTrue(any(e.title==REPLAY for e in rows))
        self.assertFalse(any(e.title.startswith('Live') for e in rows))
        rows,_=generate([],[],NOW,hours=96,fixture_rows=[],observed=seen)
        self.assertFalse(any(e.title==REPLAY for e in rows))

    def test_an_afternoon_match_is_also_repeated_at_night(self):
        kick=(NOW+timedelta(days=1)).replace(hour=16)
        rows,_=generate([],[],NOW,hours=96,fixture_rows=[match(start=kick)],observed=load_history(ROOT/'data/arryadia-grid-history.json'))
        self.assertTrue(any(e.title==REPLAY and e.start.hour in (22,0) for e in rows))

    def test_titles_stay_short_and_no_match_is_promised_in_the_evening(self):
        for e in saved_week():
            self.assertLessEqual(e.title.count(' أو '),1);self.assertNotIn('،',e.title)
            self.assertGreaterEqual(e.stop-e.start,timedelta(minutes=20))
            if 18*60<=e.start.hour*60+e.start.minute<22*60:self.assertNotIn('البطولة الاحترافية',e.title)

    def test_one_off_events_are_not_a_habit(self):
        for title in ('Emission.. Studio Mondial','Emission..CAN Ce soir','كرة القدم.. ألعاب البحر الأبيض المتوسط "تارانتو 2026"'):
            self.assertIsNone(family(title))
        self.assertEqual(family('Football.. Botola Pro - Inwi'),'botola')
        self.assertEqual(family('Football.. Botola Pro - Inwi "D2"'),'botola-2')

    def test_new_official_rows_are_remembered_and_old_ones_expire(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'grid.json'
            self.assertEqual(len(remember(observations(),NOW,path)),3)
            self.assertEqual(load_history(path),remember([],NOW,path))
            self.assertEqual(remember([],NOW+timedelta(days=500),path),{})
            path.write_text('broken');self.assertEqual(load_history(path),{})

    def test_published_match_is_live_on_hd_only(self):
        event=match();rows,report=generate([],[],NOW,fixture_rows=[event])
        self.assertEqual(len(rows),1);self.assertEqual(rows[0].start,event['start'])
        self.assertEqual(rows[0].channel,'Arryadia_HD');self.assertEqual(rows[0].source,BOTOLA_SOURCE)
        self.assertEqual(rows[0].title,'Live: FAR Rabat vs Raja - Botola Pro')
        self.assertTrue(rows[0].desc.endswith(BOTOLA_NOTE))
        self.assertFalse(report['botola_matches_added'][0]['broadcast_channel_confirmed'])

    def test_matches_at_the_same_time_share_one_row(self):
        late=match(start=match()['start']+timedelta(hours=1),ident='late',home='Late Home')
        rows,report=generate([],[],NOW,fixture_rows=[match(),match(ident='two',home='Other Home',away='Other Away'),late])
        self.assertEqual([e.title for e in rows],['Live: Botola Pro - FAR Rabat vs Raja / Other Home vs Other Away'])
        self.assertEqual(report['overlapping_matches_not_assigned'],['late'])

    def test_a_match_cuts_the_usual_programme(self):
        start=(NOW+timedelta(days=1)).replace(hour=7,minute=30)
        rows,_=generate(observations(),[],NOW,fixture_rows=[match(start=start)])
        before=next(e for e in rows if e.stop==start)
        self.assertEqual((before.start.hour,before.start.minute),(7,5))

    def test_announced_event_has_priority_over_fixture_and_smart(self):
        fx=match();official=m.Event('Arryadia_HD',fx['start'],'Official show','Confirmed',fx['stop'],source='arryadia-snrt')
        rows,_=generate([], [official],NOW,fixture_rows=[fx])
        self.assertEqual(rows,[])
        real=m.Event('Arryadia_HD',NOW.replace(hour=7)+timedelta(days=1),'Official','Confirmed',NOW.replace(hour=9)+timedelta(days=1),source='arryadia-snrt')
        rows,_=generate(observations(),[real],NOW,fixture_rows=[])
        self.assertFalse(any(e.start<real.stop and e.stop>real.start for e in rows))

    def test_removed_match_is_not_replayed_from_previous_generated_guide(self):
        f=match();old=m.Event('Arryadia_HD',f['start'],'Live: '+f['title'],BOTOLA_NOTE,f['stop'],'fr','ar',BOTOLA_SOURCE)
        _,status=m.select_groups({},[old],now=NOW)
        self.assertEqual(status['arryadia']['events'],0)

    def test_livescore_rejects_postponed_finished_and_second_division(self):
        stages=[]
        for league,phase in [('Botola Pro','NS'),('Botola Pro 2','NS'),('Botola Pro','Postponed'),('Botola Pro','FT')]:
            stages.append({'Cnm':'Morocco','Snm':league,'Events':[{'Esd':'20261104200000','Eid':league+phase,'Eps':phase,'T1':[{'Nm':'FAR Rabat'}],'T2':[{'Nm':'Raja'}]}]})
        client=Mock();client.get.return_value.json.return_value={'Stages':stages}
        with patch.object(m,'datetime',wraps=datetime) as time:
            time.now.return_value=NOW
            rows=m._livescore_botola_fixtures(client,48)
            for stage in stages:stage['Events'][0]['Esd']='20261102200000'
            self.assertEqual(m._livescore_botola_fixtures(client,48),[])
            self.assertEqual(len(m._livescore_botola_fixtures(client,48,36)),2)     # NS and FT, never the postponed one
        self.assertEqual(len(rows),1)

    def test_sofascore_rejects_other_leagues_and_non_active_fixtures(self):
        events=[]
        for league,status in [(937,'notstarted'),(938,'notstarted'),(937,'postponed'),(937,'finished')]:
            events.append({'id':str(league)+status,'startTimestamp':int(match()['start'].timestamp()),'tournament':{'uniqueTournament':{'id':league}},'status':{'type':status},'homeTeam':{'name':'FAR Rabat'},'awayTeam':{'name':'Raja'}})
        client=Mock();client.get.return_value.json.return_value={'events':events}
        with patch.object(m,'datetime',wraps=datetime) as time:
            time.now.return_value=NOW
            rows=m._sofascore_botola_fixtures(client,48)
        self.assertEqual(len(rows),1)

    def test_smart_marker_survives_writer_lkg_pack_and_derived_feed(self):
        now=datetime.now(timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);fixture(root)
            rows,_=generate([],[],now,fixture_rows=[match(start=now+timedelta(hours=2))])
            raw=root/'smart.xml';m.to_xml(rows,raw)
            self.assertEqual(m.previous(raw)[0].source,BOTOLA_SOURCE)
            args=[sys.executable,str(ROOT/'tools/source_feed_pack.py'),'--input',str(raw),'--output-gz',str(root/'feeds/morocco.xml.gz'),'--output-txt',str(root/'feeds/morocco.txt'),'--stats',str(root/'feeds/morocco.json'),'--label','morocco']
            result=subprocess.run(args,capture_output=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)
            _,xml=rebuild(root)
            events=[e for e in xml.findall('programme') if e.get('channel')=='Arryadia_HD']
            self.assertTrue(events);self.assertTrue(all(smart_estimated_schedule(e) for e in events))
            row=next(r for r in check(root,now)['ids'] if r['xmltv_id']=='Arryadia_HD')
            self.assertFalse(row['best_match_green_allowed'])

    def test_collector_default_includes_smart_without_changing_hd2_hd3(self):
        fixture_row=match(start=datetime.now(timezone.utc)+timedelta(hours=2))
        http=Mock();http.get.side_effect=RuntimeError('Official outage')
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'Http',return_value=http),patch('tools.arryadia_smart_epg.fixtures',return_value=([fixture_row],{'provider':'fixture test'})):
            rows=m.scrape_arryadia(3,grid_history_path=Path(tmp)/'grid.json')
        self.assertTrue(any(e.source==BOTOLA_SOURCE and e.channel=='Arryadia_HD' for e in rows))
        self.assertTrue(any(e.source==m.VIEWER_SOURCE and e.channel=='Arryadia_HD2' for e in rows))
        self.assertFalse(any(e.channel in ('Arryadia_HD1','Arryadia_TNT') for e in rows))
