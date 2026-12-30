"""Local, read-only adapters. Python 3.11+, standard library only."""
import datetime as dt
import json, os, re, sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

TOPICS = ('Indian sibling comedy', 'street cricket India', 'quiet acts of kindness',
          'office POV India', 'food texture ASMR', 'visual storytelling silent comedy',
          'Indian family humour', 'Indian commute stories', 'unexpected endings short film')
YT = 'https://youtube.googleapis.com/youtube/v3/'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def secret(name):
    value = os.getenv(name, '').strip()
    if not value and Path('.env').is_file():
        for line in Path('.env').read_text().splitlines():
            k, _, v = line.partition('=')
            if k.strip() == name:
                value = v.strip().strip('"').strip("'")
    if not value or re.search(r'\s', value):
        raise RuntimeError('Set '+name+' locally before connecting.')
    return value

def get(url, params, headers):
    try:
        req = Request(url+'?'+urlencode(params), headers=headers)
        with build_opener(NoRedirect()).open(req, timeout=15) as r:
            return json.loads(r.read(5000000))
    except HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}. Check API access, key restrictions and quota.') from None
    except (OSError, ValueError):
        raise RuntimeError('Connection or response error. Check service access.') from None

def seconds(duration):
    m = re.fullmatch(r'PT(?:(\d+)M)?(?:(\d+)S)?', duration or '')
    return int(m[1] or 0)*60+int(m[2] or 0) if m else 0

def discover(queries=None, rotation=0, days=7, *, fetch=get, key=None):
    """Returns source rows in provider order interleaved across search queries."""
    auth = {'X-Goog-Api-Key':key or secret('YOUTUBE_API_KEY')}
    if days not in (7,30):
        raise ValueError('Choose 7 or 30 days')
    queries = queries or [TOPICS[(rotation+i)%len(TOPICS)] for i in range(3)]
    now = dt.datetime.now(dt.timezone.utc)
    after = (now-dt.timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')
    lanes, errors = [], []
    for i, q in enumerate(queries[:3]):
        try:
            data = fetch(YT+'search', dict(q=q,part='snippet',type='video',regionCode='IN',
                publishedAfter=after,videoDuration='short',maxResults=15,
                order='date' if i==2 else 'viewCount'),auth)
            lanes.append([(v['id']['videoId'],q,'Recent' if i==2 else 'Popular')
                          for v in data.get('items',[]) if v.get('id',{}).get('videoId')])
        except RuntimeError as exc:
            errors.append(str(exc))
            break
    ordered = {}
    for idx in range(15):
        for lane in lanes:
            if idx<len(lane):
                vid, q, mode = lane[idx]
                if re.fullmatch(r'[a-zA-Z0-9_-]{11}',vid):
                    ordered.setdefault(vid,(q,mode))
    rows = []
    if ordered:
        try:
            result = fetch(YT+'videos',dict(part='snippet,contentDetails,statistics,status',
                           id=','.join(ordered)),auth)
            by_id = {x['id']:x for x in result.get('items',[])}
            for vid,(q,mode) in ordered.items():
                x = by_id.get(vid,{})
                n = seconds(x.get('contentDetails',{}).get('duration'))
                if not 0<n<=180 or x.get('status',{}).get('privacyStatus')!='public':
                    continue
                sn = x.get('snippet',{})
                rows.append(dict(platform='YouTube',kind='short video candidate',query=q,
                    lane=mode,url='https://www.youtube.com/watch?v='+vid,title=sn.get('title'),
                    creator=sn.get('channelTitle'),published=sn.get('publishedAt'),duration=n,
                    metrics={k:x.get('statistics',{}).get(k) for k in ('viewCount','likeCount','commentCount')}))
        except RuntimeError as exc:
            errors.append(str(exc))
    return dict(rows=rows, errors=errors, fetched_utc=now.isoformat())

def instagram_dataset(*,fetch=get):
    dataset=secret('APIFY_DATASET_ID')
    if not re.fullmatch('[a-zA-Z0-9_-]+',dataset):
        raise RuntimeError('Invalid dataset identifier')
    records=fetch('https://api.apify.com/v2/datasets/'+dataset+'/items',
                  dict(limit=30,clean='true',format='json'),
                  {'Authorization':'Bearer '+secret('APIFY_TOKEN')})
    if not isinstance(records,list):
        raise RuntimeError('Unexpected dataset format')
    rows={}
    for x in records:
        if not isinstance(x,dict):
            continue
        m=re.fullmatch(r'https://(?:www\.)?instagram\.com/reel/([\w-]+)/?(?:\?.*)?',str(x.get('url','')))
        if m:
            rows[m[1]]=dict(platform='Instagram',kind='Imported Reel link, unverified',
               url='https://www.instagram.com/reel/'+m[1]+'/',published=x.get('timestamp'))
    return list(rows.values())

if __name__=='__main__':
    try:
        if sys.argv[1:]==['--live']:
            result=discover()
            print(result['fetched_utc'],len(result['rows']),'YouTube candidates',result['errors'])
            for row in result['rows'][:3]:
                print(row['url'])
            if result['errors'] or not result['rows']:
                sys.exit(1)
        elif sys.argv[1:]==['--import-instagram']:
            rows=instagram_dataset()
            print(len(rows),'imported links, not live search')
            for row in rows[:3]:
                print(row['url'])
        else:
            print('No network call. Specify --live or --import-instagram.')
    except RuntimeError as exc:
        sys.exit(str(exc))
