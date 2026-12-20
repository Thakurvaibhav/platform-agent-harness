# Shared collector preamble, sourced after the meta/run dispatch so `meta` still answers without it.
# Not named *.sh: that glob is how the server discovers collectors.

dupin_config() {
  # env.sh first: it sets ACTIVE_ORG, which names the conf sourced after it.
  # set +x so a traced run cannot echo an API key read out of that conf.
  set +x
  if [ -f "${HARNESS_HOME:-$HOME/.agent-knowledge}/env.sh" ]; then
    . "${HARNESS_HOME:-$HOME/.agent-knowledge}/env.sh"
  fi
  if [ -n "${ACTIVE_ORG:-}" ] && [ -f "${HARNESS_HOME:-$HOME/.agent-knowledge}/orgs/$ACTIVE_ORG/dupin.conf" ]; then
    . "${HARNESS_HOME:-$HOME/.agent-knowledge}/orgs/$ACTIVE_ORG/dupin.conf"
  fi
  return 0
}

dupin_fail() {
  # Contract: an upstream that is down is ok:false and exit 0, not a failed script.
  # Built with python so a quote in the message cannot corrupt stdout.
  DUPIN_ERROR="$1" /usr/bin/python3 -I -c 'import json, os
print(json.dumps({"ok": False, "rows": [], "error": os.environ["DUPIN_ERROR"]}))'
  exit 0
}
