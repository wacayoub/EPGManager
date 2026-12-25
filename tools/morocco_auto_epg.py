"""User-requested fallback blocks, distinct from broadcaster programmes."""
from datetime import datetime, time, timedelta, timezone

try:
    from tools.programme_authenticity import AUTO_SOURCE, BOTOLA_SOURCE
except ModuleNotFoundError:
    from programme_authenticity import AUTO_SOURCE, BOTOLA_SOURCE

# Main HD keeps Smart/Botola first; the automatic blocks only fill the hours
# those estimates leave empty (SNRT's grid stopped in September, so the main
# channel otherwise had an 8-9 h hole every day). HD2/HD3 keep the reported
# Grand Format loop.
SERVICES = {
    'Arryadia_HD': ('برامج الرياضية', 2),
    'AFLAM.ma': ('أفلام وبرامج قناة السابعة', 3),
    'Arryadia_HD1': ('برامج الرياضية HD1', 2),
    'Arryadia_TNT': ('برامج الرياضية TNT المحلية', 2),
}
DESCRIPTION = (
    'جدول احتياطي تلقائي بطلب المستخدم، وليس برنامج بث رسمياً. '
    'لا يؤكد عنوان فيلم أو مباراة أو أن القناة تبث حالياً. '
    'تستبدله البرامج الرسمية المؤرخة للقناة نفسها عند توفرها.'
)
# Nobody publishes the listings of HD1, HD2, HD3 and TNT. What is known are the
# league matches expected on the main channel, so their guide points to them.
SISTERS = ('Arryadia_HD1', 'Arryadia_TNT')
MAYBE = 'ربما: '
SHARED_NOTE = ('مباراتان أو أكثر في نفس الوقت: قد تُنقل إحداها على Arryadia HD1، '
               'والقناة الناقلة غير مؤكدة. ')


def expected_matches(rows):
    """(start, stop, title) of the published league matches placed on the main channel."""
    return sorted((e.start, e.stop, e.title.replace('Live: ', '').replace(' - Botola Pro', '').replace('Botola Pro - ', ''))
                  for e in rows if e.channel == 'Arryadia_HD' and e.source == BOTOLA_SOURCE and e.stop)


def match_note(matches, start, tz):
    """The matches still to come that day, or the next one; '' when none is known."""
    coming = [m for m in matches if m[1] > start]
    day = start.astimezone(tz).date()
    today = [m for m in coming if m[0].astimezone(tz).date() == day]
    if today:
        return 'مباريات البطولة اليوم، متوقعة على Arryadia HD: %s. ' % '، '.join(
            '%s %s' % (m[0].astimezone(tz).strftime('%H:%M'), m[2]) for m in today)
    if coming:
        return 'المباراة القادمة، متوقعة على Arryadia HD: %s %s. ' % (
            coming[0][0].astimezone(tz).strftime('%d/%m %H:%M'), coming[0][2])
    return ''


def is_auto_fallback(event):
    spec = SERVICES.get(event.channel)
    return bool(spec and event.source == AUTO_SOURCE
                and (event.title == spec[0]
                     or event.channel == 'Arryadia_HD1' and event.title.startswith(MAYBE)
                     and event.desc.startswith(SHARED_NOTE))
                and (event.desc == DESCRIPTION
                     or event.channel in SISTERS and event.desc.endswith(DESCRIPTION)) and event.tl == event.dl == 'ar'
                and event.start and event.stop and event.start.tzinfo and event.stop.tzinfo
                and timedelta(0) < event.stop-event.start <= timedelta(hours=spec[1]))


def generate(verified, now, hours=168):
    """Fill only uncovered intervals; never copy another service's guide."""
    try:
        from tools import morocco_epg as base
    except ModuleNotFoundError:
        import morocco_epg as base
    if not now.tzinfo or not 0 < hours <= 168:
        raise ValueError('An aware clock and a window of at most seven days are required')
    end = now + timedelta(hours=hours)
    output = []
    matches = expected_matches(verified)
    # Several matches at the same time cannot all be on the main channel.
    maybe = [base.Event('Arryadia_HD1', max(start, now), MAYBE + title, SHARED_NOTE + DESCRIPTION,
                        min(stop, end), 'ar', 'ar', AUTO_SOURCE)
             for start, stop, title in matches if ' / ' in title and start < end and stop > now
             and not any(e.channel == 'Arryadia_HD1' and e.start < stop and e.stop and e.stop > start for e in verified)]
    output += maybe
    for cid, (title, block_hours) in SERVICES.items():
        occupied = sorted((e.start, e.stop) for e in verified
                          if e.channel == cid and e.source != AUTO_SOURCE
                          and e.start and e.stop and e.stop > e.start
                          and e.start < end and e.stop > now)
        occupied = sorted(occupied + [(e.start, e.stop) for e in maybe if e.channel == cid])
        day = now.astimezone(base.TZ).date()
        while day <= end.astimezone(base.TZ).date():
            for hour in range(0, 24, block_hours):
                start = datetime.combine(day, time(hour), base.TZ)
                stop = start + timedelta(hours=block_hours)
                left, right = max(start, now), min(stop, end)
                if left >= right:
                    continue
                cursor = left
                desc = (match_note(matches, left, base.TZ) if cid in SISTERS else '') + DESCRIPTION
                for busy_start, busy_stop in occupied:
                    if busy_stop <= cursor or busy_start >= right:
                        continue
                    if cursor < busy_start:
                        output.append(base.Event(cid, cursor, title, desc,
                                                 busy_start, 'ar', 'ar', AUTO_SOURCE))
                    cursor = max(cursor, busy_stop)
                    if cursor >= right:
                        break
                if cursor < right:
                    output.append(base.Event(cid, cursor, title, desc,
                                             right, 'ar', 'ar', AUTO_SOURCE))
            day += timedelta(days=1)
    output.sort(key=lambda e: (e.channel, e.start))
    return output, {
        'checked_utc': now.astimezone(timezone.utc).isoformat(),
        'scope': 'user-requested automatic fallback; not official programme listings',
        'requested_hours': hours,
        'official_programmes_take_priority': True,
        'receiver_action': False,
        'channels': {cid: {'automatic_fallback_programmes': sum(e.channel == cid for e in output),
                          'block_hours': block_hours, 'official_broadcast_claim': False}
                     for cid, (_, block_hours) in SERVICES.items()},
    }
