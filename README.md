# b-side

*Named after the flip side of a record, where the hidden gems were.*

Keeps a Spotify discovery playlist full of new songs each week, and sorts songs you liked into your genre playlists each month. It runs on GitHub Actions, so your computer can stay off.

Not affiliated with or endorsed by Spotify.

---

## Contents

1. [What it does](#what-it-does)
2. [How it works](#how-it-works)
3. [What you need](#what-you-need)
4. [Setup, step by step](#setup-step-by-step)
5. [Set up the picker](#set-up-the-picker)
6. [Check that it works](#check-that-it-works)
7. [Daily use](#daily-use)
8. [Customize](#customize)
9. [Troubleshooting](#troubleshooting)
10. [Privacy and security](#privacy-and-security)
11. [Commands](#commands)
12. [Limits](#limits)

---

## What it does

- **Discovery playlist** (default name: `Rabbit Hole`): once a week, all of its songs are replaced with new ones, chosen from your taste and skipping artists you already know. No song is ever suggested twice.
- **Liked playlist:** while listening, move songs you like into a private playlist (default name: `Songs to Keep`).
- **Monthly sort:** on the 1st of each month, each liked song goes into the genre playlist it fits best (for example `Split - House`, `Split - Jazz`) and is removed from the liked playlist.

## How it works

The work is split between two parts:

| Part | What it does | Where it runs |
|---|---|---|
| **This repo** (`bside.py` + GitHub Action) | Talks to Spotify: searches songs, replaces/adds/removes playlist songs, exports your taste and liked songs | GitHub Actions |
| **A picker** | Chooses songs: writes `data/picks.txt` (weekly) and `data/distribution.json` (monthly), then pushes | Whatever you choose. This README uses Claude scheduled tasks. |

```
WEEKLY
picker ──writes──> data/picks.txt ──push──> Action ──> discovery playlist replaced
                                                    └─> data/history.txt + data/taste.txt updated

MONTHLY (1st, 03:00 UTC)
Action ──writes──> data/liked.json + data/targets.json
picker ──writes──> data/distribution.json ──push──> Action ──> songs added to genre playlists
                                                           └─> removed from the liked playlist
```

The repo does not choose songs by itself. Spotify blocks its recommendation feature for new developer apps, so something else has to pick them. The picker only needs to write text files and push.

### Files in `data/`

| File | Written by | Contents |
|---|---|---|
| `picks.txt` | picker | This week's songs, one `Artist - Title` per line |
| `history.txt` | Action | Every song ever suggested, with the date |
| `taste.txt` | Action | Your top artists, top tracks and recent plays |
| `known_artists.txt` | you | Artists the picker should skip, separated by ` \| ` |
| `liked.json` | Action | Songs currently in your liked playlist |
| `targets.json` | Action | Your genre playlists, with example songs from each |
| `distribution.json` | picker | Which liked song goes to which genre playlist |

---

## What you need

- **A Spotify account** that owns the playlists you use. Spotify's rules for developer apps change from time to time, so check the dashboard in step 2 for any plan requirement.
- **A GitHub account.** The Actions minutes this uses are well within the free tier.
- **Python 3.10 or newer** on your computer, once, for the login step. No packages need installing.
- **A picker.** For the Claude version below: a paid Claude plan with scheduled tasks and GitHub connected.
- **Genre playlists** you own, whose names all start with the same prefix (for example `Split - `), if you want the monthly sort.

---

## Setup, step by step

### 1. Create your own copy of this repo

1. At the top of this page, click **Use this template → Create a new repository**.
2. Choose a name, and set visibility to **Private**. Your listening history will be stored in `data/`, and a public repo would expose it.
3. Click **Create repository**.

Use the template rather than a fork: a fork of a public repo can't be made private.

### 2. Create a Spotify developer app

1. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and log in with the Spotify account that owns your playlists.
2. Click **Create app** and fill in:
   - **App name / description:** anything, for example `b-side`
   - **Redirect URI:** `http://127.0.0.1:8888/callback`. It has to match exactly: `127.0.0.1`, not `localhost`, and no trailing slash.
   - **Which API/SDKs:** tick **Web API**
3. Accept the terms and click **Save**.
4. Open the app, go to **Settings**, and copy the **Client ID**. You don't need the client secret, because this uses the PKCE login flow.

The app runs in "development mode". That's fine: the account that created the app can always use it.

### 3. Get a Spotify refresh token (on your computer, once)

Clone or download your repo, open a terminal in its folder and run:

```bash
# macOS / Linux
SPOTIFY_CLIENT_ID=your_client_id python3 bside.py login
```

```powershell
# Windows PowerShell
$env:SPOTIFY_CLIENT_ID = 'your_client_id'
python bside.py login
```

A browser opens on Spotify's consent page. Click **Agree**, go back to the terminal, and copy the long token it printed. This token lets the Action act on your Spotify account, so keep it private: don't paste it into chats, issues or commits.

### 4. Create a GitHub token

Spotify replaces the refresh token every time it's used. The Action saves the new one back into your repo secrets, and it needs a token with that permission.

1. On GitHub, go to **your avatar → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. **Name:** anything, for example `b-side-secrets`.
3. **Expiration:** "No expiration" is reasonable here: the token can only overwrite secrets of one repo, and secret values can never be read back through the API. If you set an expiry date, put a reminder in your calendar.
4. **Repository access:** *Only select repositories* → your copy.
5. **Permissions → Repository permissions → Secrets:** *Read and write*.
6. Click **Generate token** and copy it.

### 5. Add the repository secrets

In your repo, go to **Settings → Secrets and variables → Actions → New repository secret** and add:

| Name | Value |
|---|---|
| `SPOTIFY_CLIENT_ID` | Client ID from step 2 |
| `SPOTIFY_REFRESH_TOKEN` | Token from step 3 |
| `GH_PAT` | GitHub token from step 4 |

### 6. Edit `config.json`

```json
{
  "discovery_playlist": "Rabbit Hole",
  "liked_playlist": "Songs to Keep",
  "target_prefix": "Split - "
}
```

| Key | Meaning |
|---|---|
| `discovery_playlist` | Exact name of the playlist whose songs get replaced each week. Created as private if missing. |
| `liked_playlist` | Exact name of the playlist you move liked songs into. Created as private if missing. |
| `target_prefix` | Every playlist you own whose name starts with this text is a target for the monthly sort. |

Names are case-sensitive. If you rename a playlist in Spotify later, update `config.json` too, or a new empty playlist will be created under the old name.

### 7. (Optional) List artists you already know

Put them in `data/known_artists.txt` on one line, separated by ` | `:

```
Daft Punk | Bonobo | Khruangbin
```

The picker skips them. It also skips your top artists and recent plays from `data/taste.txt`.

### 8. Run the Action once

1. In your repo, open the **Actions** tab. If GitHub asks, click **I understand my workflows, go ahead and enable them**.
2. Click **spotify → Run workflow**, keep the commands as `taste export`, and click **Run workflow**.
3. After about a minute it should be green. It has:
   - created any missing playlists
   - committed `data/taste.txt`, `data/liked.json` and `data/targets.json`

If it failed, see [Troubleshooting](#troubleshooting).

---

## Set up the picker

### Claude scheduled tasks

In Claude, connect GitHub, then create two **scheduled tasks** with the prompts below. Replace `OWNER/REPO` with your repo (for example `alice/my-b-side`).

**Weekly picks** (for example every Monday at 06:00). Change `40` to however many songs you want; 40 songs is about 2.5 hours:

```
Pick this week's 40 songs for my Spotify discovery playlist and push them to GitHub.
1. Clone the repo OWNER/REPO with push access.
2. Read data/taste.txt (my top artists, top tracks and recent plays), data/known_artists.txt and data/history.txt.
3. Choose 40 real, existing songs that fit my taste, for discovery:
   - no artist from known_artists.txt or from my top artists/recent plays in taste.txt
   - no song already in history.txt, and no artist used in history.txt in the last 8 weeks
   - at most one song per artist; mix the styles my taste shows and order them so styles alternate
   - only songs you are confident exist on Spotify with exactly that artist name and title
4. Overwrite data/picks.txt: first line `# Artist - Title, one per line.`, then one `Artist - Title` per line.
5. Commit only that file with the message `Weekly picks YYYY-MM-DD` and push to main. Do not touch any other file.
```

**Monthly sort** (1st of each month, any time after 04:00 UTC, so the export has run):

```
Sort the songs in my liked playlist into my genre playlists.
1. Clone the repo OWNER/REPO with push access.
2. Read data/liked.json (songs: uri, artist, song) and data/targets.json (playlist name -> example songs).
   If liked.json is missing or empty, stop.
3. For each liked song, pick the one target playlist it fits best. Leave out songs that fit none; they stay in the liked playlist.
4. Write data/distribution.json as {"<exact name from targets.json>": ["spotify:track:...", ...]}.
   Use only names from targets.json and only uris from liked.json.
5. Commit only that file with the message `Monthly sort YYYY-MM` and push to main. Do not touch any other file.
```

To get songs right away, run the weekly task once by hand.

### Other pickers

Anything that can push to the repo works: another AI tool, a script, or you editing `data/picks.txt` on github.com. The Action reacts to the push, whoever made it.

`data/picks.txt` format:

```
# Artist - Title, one per line.
Jungle - Busy Earnin'
Roosevelt - Fever
```

`data/distribution.json` format:

```json
{
  "Split - House": ["spotify:track:4uLU6hMCjMI75M1A2tKUQC"],
  "Split - Jazz": ["spotify:track:7ouMYWpwJ422jRcDASZB7P"]
}
```

---

## Check that it works

After the picker has pushed:

1. **Actions tab:** the newest **spotify** run is green.
2. **Its log** has a line like `Rabbit Hole now has 40 songs`. A `Not found on Spotify: …` line means that song was skipped. A few of those are normal.
3. **Commits:** a commit `Update Spotify data` by `spotify-bot` has added the songs to `data/history.txt`.
4. **Spotify:** the discovery playlist shows the new songs. Pull to refresh in the app.

---

## Daily use

- **Listen** to the discovery playlist during the week.
- **Like a song?** Add it to your liked playlist (`Songs to Keep`). Moving it there is enough.
- **On the 1st**, liked songs are moved to your genre playlists. Songs that fit none stay put.
- **Don't edit** `data/history.txt` by hand unless you want a song to be suggestable again. Deleting its line does that.

---

## Customize

| Want to… | Do this |
|---|---|
| Get more or fewer songs | Change the number in the weekly picker prompt |
| Refresh daily, not weekly | Change the picker task's schedule; nothing in the repo changes |
| Change playlist names | Edit `config.json` and rename the playlist in Spotify at the same time |
| Change the export day/time | Edit the `cron` line in `.github/workflows/spotify.yml` (UTC) |
| Make the picker skip more artists | Add them to `data/known_artists.txt` |
| Steer the style | Add a line to the weekly prompt, for example `- mostly downtempo and soul` |

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `invalid_grant` or `Refresh token revoked` | The Spotify refresh token is no longer valid. Usually `GH_PAT` is missing, expired or lacks **Secrets: Read and write**, so the new token wasn't saved. Fix the token, run `login` again, and update `SPOTIFY_REFRESH_TOKEN`. |
| `INVALID_CLIENT: Invalid redirect URI` during `login` | The redirect URI in your Spotify app isn't exactly `http://127.0.0.1:8888/callback`. |
| `login` says the address is already in use | Something else uses port 8888. Close it and run `login` again. |
| `403` on playlist calls | The playlist isn't owned by the account that ran `login`, or that account isn't the app's owner. |
| Action runs but the playlist didn't change | Check the log: if every song shows `Not found on Spotify`, the picks were wrong or misspelled. Nothing is replaced when no song is found. |
| `Permission denied` when the Action commits | Go to repo **Settings → Actions → General → Workflow permissions** and choose **Read and write permissions**. |
| The picker pushed but no Action ran | The Action only runs on pushes to `main` that change `data/picks.txt` or `data/distribution.json`. Check the branch and the file path. |
| A new empty playlist appeared | A name in `config.json` doesn't match your playlist exactly (case, spaces, emoji). |
| Scheduled export stopped | GitHub turns off scheduled workflows after 60 days without commits. Re-enable it in the Actions tab. Weekly picks normally keep the repo active. |

---

## Privacy and security

- **Keep your copy private.** `data/` holds your listening history and top artists.
- **Secrets** are encrypted by GitHub, hidden in logs, and never passed to forks.
- **The Spotify token** can read your top artists and recent plays and edit your playlists. It cannot see payment details or change your account. To revoke it, go to [spotify.com/account/apps](https://www.spotify.com/account/apps) and remove your app.
- **The GitHub token** can only write secrets in one repo.

---

## Commands

Run as `python bside.py <command>`. Every command except `login` needs the `SPOTIFY_CLIENT_ID` and `SPOTIFY_REFRESH_TOKEN` environment variables.

| Command | What it does |
|---|---|
| `login` | Local only. Spotify login in your browser, then prints a refresh token |
| `daily` | `data/picks.txt` → replaces the discovery playlist's songs, appends to `data/history.txt` |
| `taste` | Writes your top artists, tracks and recent plays to `data/taste.txt` |
| `export` | Writes `data/liked.json` and `data/targets.json` |
| `distribute` | Applies `data/distribution.json`, removes those songs from the liked playlist, then empties the file |

The Action runs:

- `daily taste` when `data/picks.txt` changes on `main`
- `distribute` when `data/distribution.json` changes on `main`
- `export` on the 1st of each month at 03:00 UTC
- any commands you type when you click **Run workflow**

---

## Limits

- Spotify apps in development mode only work for accounts added to the app. Since each user creates their own app, this doesn't matter here.
- The picker can suggest songs that don't exist or are spelled differently on Spotify. Those are skipped, so a week can have slightly fewer songs than asked.
- If the GitHub token expires, the Action can't save Spotify's new refresh token and stops working. Then run `login` again and update both secrets.

## License

MIT. See [LICENSE](LICENSE).
