#!/bin/bash
# dupin collector: cloud auth expiry from cached files only; no network, no refresh, no secret printed.

# Overrides: AWS_CONFIG_FILE, CLOUDSDK_CONFIG, DUPIN_AWS_SSO_CACHE, DUPIN_AWS_PROFILES.

case "${1:-}" in
  meta) echo '{"name":"auth","title":"Cloud auth","tier":1,"order":40}'; exit 0 ;;
  run) ;;
  *) echo "usage: $0 meta|run" >&2; exit 2 ;;
esac

. "$(dirname "$0")/_lib.bash" || exit 1
dupin_config

# A conf may set this without exporting it.
export DUPIN_AWS_PROFILES
exec /usr/bin/python3 -I - <<'PY'
import configparser, datetime, glob, hashlib, json, os, re, sqlite3, sys

H = os.path.expanduser("~")
rows = []

def row(status, label, value, urgent=False):
    r = {"status": status, "label": label, "value": value}
    if urgent:
        r["urgent"] = True
    rows.append(r)

def dur(sec):
    sec = int(abs(sec))
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return "%dd%dh" % (d, h)
    if h:
        return "%dh%02dm" % (h, m)
    return "%dm" % m

def parse_ts(s):
    s = s.strip().replace("Z", "+00:00")
    s = re.sub(r"(\.\d+)(?=[+-]\d\d:\d\d$)", "", s)
    try:
        d = datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        d = datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    return d

# ---------------- gcloud ----------------
def gcloud():
    gdir = os.environ.get("CLOUDSDK_CONFIG") or os.path.join(H, ".config", "gcloud")
    if not os.path.isdir(gdir):
        row("crit", "GCP", "not set up - run: gcloud auth login", True)
        return
    name = os.environ.get("CLOUDSDK_ACTIVE_CONFIG_NAME")
    if not name:
        try:
            with open(os.path.join(gdir, "active_config")) as f:
                name = f.read().strip()
        except OSError:
            name = ""
    cp = configparser.RawConfigParser()
    try:
        cp.read(os.path.join(gdir, "configurations", "config_" + (name or "default")))
        account = cp.get("core", "account", fallback="").strip()
    except Exception as e:
        print("gcloud config unreadable: %s" % type(e).__name__, file=sys.stderr)
        account = ""
    if not account:
        row("crit", "GCP", "no active account - run: gcloud auth login", True)
        return
    # Account column only, never the blob. A MISSING store is a hard failure; only an
    # unreadable one is "unknown", or a machine that never logged in reads green.
    cpath = os.path.join(gdir, "credentials.db")
    if not os.path.exists(cpath):
        row("crit", "GCP", "%s - no credential store; run: gcloud auth login" % account, True)
        return
    have = None
    try:
        db = sqlite3.connect("file:%s?mode=ro" % cpath, uri=True, timeout=0.2)
        try:
            have = db.execute("SELECT 1 FROM credentials WHERE account_id=? LIMIT 1", (account,)).fetchone() is not None
        finally:
            db.close()
    except Exception as e:
        print("credentials.db unreadable: %s" % type(e).__name__, file=sys.stderr)
    if have is False:
        row("crit", "GCP", "%s has no stored credentials - run: gcloud auth login" % account, True)
        return

    # A stored refresh token has no expiry, so presence is not liveness. Report the
    # access token's age instead: a stale one means idle or a failing refresh.
    exp = None
    try:
        db = sqlite3.connect("file:%s?mode=ro" % os.path.join(gdir, "access_tokens.db"), uri=True, timeout=0.2)
        try:
            r = db.execute("SELECT token_expiry FROM access_tokens WHERE account_id=? LIMIT 1",
                           (account,)).fetchone()
        finally:
            db.close()
        if r and r[0]:
            # gcloud writes "YYYY-MM-DD HH:MM:SS.ffffff" in UTC with no offset,
            # which parse_ts rejects. Normalise before parsing.
            exp = parse_ts(str(r[0]).strip().replace(" ", "T").split(".")[0] + "+00:00")
    except Exception as e:
        print("access_tokens.db unreadable: %s" % type(e).__name__, file=sys.stderr)

    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        stale_h = float(os.environ.get("DUPIN_GCP_TOKEN_STALE_H") or 24)
    except ValueError:
        stale_h = 24.0

    if exp is None:
        row("warn", "GCP", "%s - no access token cached; validity unknown" % account)
    elif exp > now:
        row("ok", "GCP", "%s - signed in (access token %s)" % (account, dur((exp - now).total_seconds())))
    else:
        age = (now - exp).total_seconds()
        if age > stale_h * 3600:
            row("warn", "GCP",
                "%s - not refreshed in %s; may need: gcloud auth login" % (account, dur(age)))
        else:
            row("ok", "GCP", "%s - token aged %s, refreshes on next use" % (account, dur(age)))

# ---------------- AWS SSO ----------------
def sso_tokens(cache):
    """basename -> (expiresAt, startUrl) for every cached LOGIN session.

    Only files with an accessToken are logins. Client registrations
    (clientId/clientSecret, ~90d) are not, and must never stand in for one.
    """
    if not os.path.isdir(cache):
        print("no sso cache dir", file=sys.stderr)
        return {}
    tokens = {}
    for p in sorted(glob.glob(os.path.join(cache, "*.json"))):
        try:
            with open(p) as f:
                d = json.load(f)
            if not isinstance(d, dict) or not isinstance(d.get("accessToken"), str) or not d["accessToken"]:
                continue
            tokens[os.path.basename(p)] = (parse_ts(d["expiresAt"]), str(d.get("startUrl", "")).rstrip("/#"))
        except Exception as e:
            print("skipping %s: %s" % (os.path.basename(p), type(e).__name__), file=sys.stderr)
    return tokens

def sso_profiles(cfg_path):
    """profile name -> (sso_session name or None, start url or "")."""
    cp = configparser.RawConfigParser(strict=False)
    try:
        cp.read(cfg_path)
    except Exception as e:
        print("aws config unreadable: %s" % type(e).__name__, file=sys.stderr)
        return {}
    sessions = {sec[len("sso-session "):].strip(): cp.get(sec, "sso_start_url", fallback="").strip()
                for sec in cp.sections() if sec.startswith("sso-session ")}
    profiles = {}
    for sec in cp.sections():
        if sec != "default" and not sec.startswith("profile "):
            continue
        pname = "default" if sec == "default" else sec[len("profile "):].strip()
        sname = cp.get(sec, "sso_session", fallback="").strip() or None
        surl = cp.get(sec, "sso_start_url", fallback="").strip()
        if sname or surl:
            profiles[pname] = (sname, surl or sessions.get(sname, ""))
    return profiles

def aws():
    cache = os.environ.get("DUPIN_AWS_SSO_CACHE") or os.path.join(H, ".aws", "sso", "cache")
    tokens = sso_tokens(cache)
    profiles = sso_profiles(os.environ.get("AWS_CONFIG_FILE") or os.path.join(H, ".aws", "config"))

    def sha(s):
        return hashlib.sha1(s.encode()).hexdigest() + ".json"

    def find(sname, surl):
        # A named sso_session is keyed by sha1(session name) only. The startUrl fallback is
        # for legacy profiles; on a named session a sibling's token would read green.
        if sname:
            key = sha(sname)
            return key if key in tokens else None
        key = sha(surl) if surl else ""
        if key in tokens:
            return key
        url = surl.rstrip("/#")
        c = [(v[0], k) for k, v in tokens.items() if url and v[1] == url]
        return max(c)[1] if c else None

    # One row answering "can I use AWS right now?". Profiles sharing a cached token
    # are grouped first, because the token is what expires.
    shared, order = {}, []
    for pname in sorted(profiles, key=lambda n: (n != "default", n)):
        sname, surl = profiles[pname]
        fname = find(sname, surl)
        # Profiles sharing a session are one unit even when that session has no
        # token yet, or a single missing login would be counted once per profile.
        key = fname or ("session:" + sname if sname else "profile:" + pname)
        if key not in shared:
            shared[key] = (fname, [])
            order.append(key)
        shared[key][1].append(pname)

    units = []
    for key in order:
        fname, names = shared[key]
        # Name the session in the fix hint whenever the profile has one -- that is
        # the command that works, token present or not.
        snames = [profiles[n][0] for n in names if profiles[n][0]]
        if snames:
            units.append((snames[0], fname, "aws sso login --sso-session " + snames[0]))
        else:
            units.append((names[0], fname, "aws sso login --profile " + names[0]))

    for pname in [x for x in re.split(r"[\s,]+", os.environ.get("DUPIN_AWS_PROFILES", "")) if x]:
        if pname not in profiles:
            units.append((pname, None, "aws sso login --profile " + pname))

    # Tokens nobody references only matter when there is nothing else to report.
    if not units:
        units = [("session", fname, "aws sso login") for fname in sorted(tokens)]

    if not units:
        row("warn", "AWS", "no profiles or sessions found - run: aws sso login")
        return

    now = datetime.datetime.now(datetime.timezone.utc)
    bad, lefts = [], []
    for name, fname, cmd in units:
        left = (tokens[fname][0] - now).total_seconds() if fname else 0
        if left <= 0:
            bad.append((name, cmd))
        else:
            lefts.append(left)

    if bad:
        fix = bad[0][1] + (" (+%d more)" % (len(bad) - 1) if len(bad) > 1 else "")
        scope = "all %d" % len(units) if len(bad) == len(units) else "%d of %d" % (len(bad), len(units))
        row("crit", "AWS", "%s expired - run: %s" % (scope, fix), True)
    else:
        soonest = min(lefts)
        row("ok" if soonest >= 3600 else "warn", "AWS", "expires in %s" % dur(soonest))


for fn in (gcloud, aws):
    try:
        fn()
    except Exception as e:
        print("%s failed: %s" % (fn.__name__, type(e).__name__), file=sys.stderr)
        row("warn", fn.__name__, "could not read credential state")

print(json.dumps({"ok": True, "rows": rows}))
PY
