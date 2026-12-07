"""spotipower: keeps a discovery playlist fresh and sorts liked songs into genre playlists. Standard library only.

  python spotipower.py login        (on your computer, once) prints a refresh token for the GitHub secret
  python spotipower.py daily        data/picks.txt -> replace the discovery playlist, append data/history.txt
  python spotipower.py taste        writes data/taste.txt (top artists/tracks, recent plays)
  python spotipower.py export       writes data/liked.json and data/targets.json for the monthly sort
  python spotipower.py distribute   data/distribution.json -> add to genre playlists, remove from the liked playlist

Playlist names are set in config.json.

Env: SPOTIFY_CLIENT_ID, and SPOTIFY_REFRESH_TOKEN for every command except login.
If Spotify rotates the refresh token, the new one is written to the file named by NEW_TOKEN_FILE.
"""
import base64
import datetime
import hashlib
import http.server
import json
import logging
import os
import secrets
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

API = 'https://api.spotify.com/v1'
TOKEN_URL = 'https://accounts.spotify.com/api/token'
REDIRECT = 'http://127.0.0.1:8888/callback'
SCOPES = ('playlist-read-private playlist-read-collaborative playlist-modify-private playlist-modify-public '
          'user-top-read user-read-recently-played')
ROOT = Path(__file__).parent
DATA = ROOT / 'data'
CONFIG = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
DAILY_NAME: str = CONFIG['discovery_playlist']
LIKED_NAME: str = CONFIG['liked_playlist']
TARGET_PREFIX: str = CONFIG['target_prefix']

log = logging.getLogger('spotipower')
TOKEN = ''


class SpotifyError(RuntimeError):
    pass


# ---------- auth ----------
def _post_token(data: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(data).encode(),
                                 headers={'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def refresh_access_token(client_id: str, refresh_token: str) -> str:
    tok = _post_token({'grant_type': 'refresh_token', 'refresh_token': refresh_token, 'client_id': client_id})
    new_refresh = tok.get('refresh_token')
    out_file = os.environ.get('NEW_TOKEN_FILE')
    if new_refresh and new_refresh != refresh_token and out_file:
        Path(out_file).write_text(new_refresh, encoding='utf-8')
        log.info('Spotify rotated the refresh token; saved for the secret update')
    return tok['access_token']


def login(client_id: str) -> None:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    state = secrets.token_urlsafe(16)
    url = 'https://accounts.spotify.com/authorize?' + urllib.parse.urlencode({
        'client_id': client_id, 'response_type': 'code', 'redirect_uri': REDIRECT, 'scope': SCOPES,
        'code_challenge_method': 'S256', 'code_challenge': challenge, 'state': state})
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if 'code' in query or 'error' in query:
                result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'Done - go back to the terminal.')

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.HTTPServer(('127.0.0.1', 8888), Handler)
    log.info('Opening Spotify login. If the browser does not open, visit:\n%s', url)
    webbrowser.open(url)
    while not result:
        server.handle_request()
    server.server_close()
    if 'error' in result or result.get('state') != state:
        raise SpotifyError(f'Login failed: {result.get("error", "state mismatch")}')
    tok = _post_token({'grant_type': 'authorization_code', 'code': result['code'], 'redirect_uri': REDIRECT,
                       'client_id': client_id, 'code_verifier': verifier})
    print('\nPaste this as the GitHub secret SPOTIFY_REFRESH_TOKEN:\n')
    print(tok['refresh_token'])


# ---------- API ----------
def api(method: str, path: str, body: Any = None, ok404: bool = False) -> Any:
    url = path if path.startswith('http') else API + path
    for attempt in range(6):
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 5:
                time.sleep(int(e.headers.get('Retry-After') or 2) + 1)
                continue
            if e.code >= 500 and attempt < 5 and method != 'POST':
                time.sleep(2)
                continue
            if ok404 and e.code in (403, 404, 410):
                return None
            raise SpotifyError(f'{e.code} on {method} {path}: {e.read().decode()[:300]}') from e
    raise SpotifyError(f'Gave up on {method} {path}')


def items_call(method: str, pid: str, body: Any) -> None:
    """Newer API uses /items, older /tracks."""
    if api(method, f'/playlists/{pid}/items', body, ok404=True) is None:
        api(method, f'/playlists/{pid}/tracks', body)


def paged(url: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page = api('GET', url)
    while page:
        out.extend(page['items'])
        page = api('GET', page['next']) if page.get('next') else None
    return out


def my_playlists() -> dict[str, str]:
    me = api('GET', '/me')['id']
    return {p['name']: p['id'] for p in paged('/me/playlists?limit=50')
            if p and p['owner']['id'] == me}


def ensure_playlist(name: str, playlists: dict[str, str]) -> str:
    if name in playlists:
        return playlists[name]
    body = {'name': name, 'public': False}
    pl = api('POST', '/me/playlists', body, ok404=True)
    if pl is None:
        pl = api('POST', f'/users/{api("GET", "/me")["id"]}/playlists', body)
    log.info('Created private playlist %r', name)
    playlists[name] = pl['id']
    return pl['id']


def playlist_tracks(pid: str) -> list[dict[str, Any]]:
    items = api('GET', f'/playlists/{pid}/items?limit=50', ok404=True)
    raw = paged(f'/playlists/{pid}/items?limit=50') if items is not None else paged(f'/playlists/{pid}/tracks?limit=100')
    tracks = []
    for it in raw:
        t = it.get('item') or it.get('track')
        if t and str(t.get('uri', '')).startswith('spotify:track:'):
            tracks.append({'uri': t['uri'], 'artist': t['artists'][0]['name'], 'song': t['name']})
    return tracks


def replace_items(pid: str, uris: list[str]) -> None:
    items_call('PUT', pid, {'uris': uris[:100]})
    for i in range(100, len(uris), 100):
        items_call('POST', pid, {'uris': uris[i:i + 100]})


def add_items(pid: str, uris: list[str]) -> None:
    for i in range(0, len(uris), 100):
        items_call('POST', pid, {'uris': uris[i:i + 100]})


def remove_items(pid: str, uris: list[str]) -> None:
    for i in range(0, len(uris), 100):
        items_call('DELETE', pid, {'tracks': [{'uri': u} for u in uris[i:i + 100]]})


def _norm(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', s.lower()) if c.isalnum())


def find_track(artist: str, title: str) -> dict[str, Any] | None:
    for query in (f'track:"{title}" artist:"{artist}"', f'{artist} {title}'):
        res = api('GET', '/search?' + urllib.parse.urlencode({'q': query, 'type': 'track', 'limit': 5}))
        for t in res['tracks']['items']:
            if any(_norm(artist) in _norm(a['name']) or _norm(a['name']) in _norm(artist) for a in t['artists']):
                return t
        time.sleep(0.2)
    return None


# ---------- commands ----------
def daily() -> None:
    picks = [line.split(' - ', 1) for line in (DATA / 'picks.txt').read_text(encoding='utf-8').splitlines()
             if ' - ' in line and not line.startswith('#')]
    found: list[tuple[str, dict[str, Any]]] = []
    for artist, title in picks:
        track = find_track(artist.strip(), title.strip())
        if track:
            found.append((f'{track["artists"][0]["name"]} - {track["name"]}', track))
        else:
            log.warning('Not found on Spotify: %s - %s', artist, title)
    if not found:
        raise SpotifyError(f'None of the picks were found; {DAILY_NAME} left unchanged')
    playlists = my_playlists()
    replace_items(ensure_playlist(DAILY_NAME, playlists), list(dict.fromkeys(t['uri'] for _, t in found)))
    ensure_playlist(LIKED_NAME, playlists)
    today = datetime.date.today().isoformat()
    with (DATA / 'history.txt').open('a', encoding='utf-8') as f:
        f.writelines(f'{today} | {name}\n' for name, _ in found)
    log.info('%s now has %d songs', DAILY_NAME, len(found))


def taste() -> None:
    lines = []
    for rng in ('short_term', 'medium_term'):
        artists = api('GET', f'/me/top/artists?limit=30&time_range={rng}', ok404=True) or {'items': []}
        lines.append(f'TOP ARTISTS {rng}: ' + ' | '.join(a['name'] for a in artists['items']))
        tracks = api('GET', f'/me/top/tracks?limit=30&time_range={rng}', ok404=True) or {'items': []}
        lines.append(f'TOP TRACKS {rng}: ' + ' | '.join(f'{t["artists"][0]["name"]} - {t["name"]}'
                                                          for t in tracks['items']))
    recent = api('GET', '/me/player/recently-played?limit=50', ok404=True) or {'items': []}
    lines.append('RECENT: ' + ' | '.join(f'{x["track"]["artists"][0]["name"]} - {x["track"]["name"]}'
                                         for x in recent['items']))
    (DATA / 'taste.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def export() -> None:
    playlists = my_playlists()
    liked = playlist_tracks(ensure_playlist(LIKED_NAME, playlists))
    targets = {name: [f'{t["artist"]} - {t["song"]}' for t in playlist_tracks(pid)[:15]]
               for name, pid in playlists.items() if name.startswith(TARGET_PREFIX)}
    (DATA / 'liked.json').write_text(json.dumps(liked, indent=1, ensure_ascii=False), encoding='utf-8')
    (DATA / 'targets.json').write_text(json.dumps(targets, indent=1, ensure_ascii=False), encoding='utf-8')
    log.info('Exported %d liked songs and %d target playlists', len(liked), len(targets))


def distribute() -> None:
    plan: dict[str, list[str]] = json.loads((DATA / 'distribution.json').read_text(encoding='utf-8'))
    if not plan:
        log.info('Nothing to distribute')
        return
    playlists = my_playlists()
    moved: list[str] = []
    for name, uris in plan.items():
        if name not in playlists or not name.startswith(TARGET_PREFIX):
            log.warning('Skipping unknown target playlist %r', name)
            continue
        existing = {t['uri'] for t in playlist_tracks(playlists[name])}
        new = [u for u in dict.fromkeys(uris) if u not in existing]
        add_items(playlists[name], new)
        moved.extend(uris)
        log.info('%s: +%d songs', name, len(new))
    remove_items(ensure_playlist(LIKED_NAME, playlists), list(dict.fromkeys(moved)))
    (DATA / 'distribution.json').write_text('{}\n', encoding='utf-8')
    log.info('Removed %d songs from %r', len(set(moved)), LIKED_NAME)


COMMANDS = {'daily': daily, 'taste': taste, 'export': export, 'distribute': distribute}


def main() -> None:
    global TOKEN
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    client_id = os.environ.get('SPOTIFY_CLIENT_ID', '')
    if not client_id or (cmd != 'login' and cmd not in COMMANDS):
        sys.exit(__doc__)
    if cmd == 'login':
        login(client_id)
        return
    TOKEN = refresh_access_token(client_id, os.environ['SPOTIFY_REFRESH_TOKEN'])
    COMMANDS[cmd]()


if __name__ == '__main__':
    main()
