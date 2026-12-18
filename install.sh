#!/usr/bin/env bash
# 2brain-scaffold installer (Linux, macOS), idempotent; bash 3.2 compatible.
# Never overwrites an existing brain; --uninstall never removes it.
set -euo pipefail
shopt -u patsub_replacement 2>/dev/null || true

SCAFFOLD=$(cd "$(dirname "$0")" && pwd -P)
ENGINE="$SCAFFOLD/engine/brain.py"
POINTERS="$SCAFFOLD/engine/pointers.py"
BIN_DIR="$HOME/.local/bin"
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/2brain"
SYSTEMD_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
LAUNCHD_DIR="$HOME/Library/LaunchAgents"
ALL_AGENTS="claude codex gemini omp"
UNITS="brain-commit brain-dream brain-dream-send"
JOBS="commit dream dream-send"

say() { printf '%s\n' "$*"; }
warn() { printf 'attention : %s\n' "$*" >&2; }
die() { printf 'erreur : %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Installe 2brain : le cerveau (copié seulement s'il n'existe pas), la configuration, la commande
`brain`, un pointeur vers START.md dans chaque agent et les minuteries (systemd ou launchd).

  ./install.sh [options]      sans option : quelques questions (valeur par défaut entre crochets,
                              « - » pour vider)

  --brain-dir DIR       dossier du cerveau (défaut : ~/brain)
  --name NOM            ton prénom
  --agents LISTE        claude,codex,gemini,omp (défaut : ceux détectés)
  --sync MODE           git | external
  --history-host NOM    la machine qui rêve (et tient l'historique en external) ; défaut : celle-ci
  --remote URL          mode git : dépôt privé (origin)
  --llm-base-url URL    API compatible OpenAI pour le rêve (vide : étapes déterministes seulement)
  --llm-model NOM       modèle du rêve
  --notify TYPE         none | ntfy | telegram | command
  --no-timers           aucune minuterie (équivaut à BRAIN_NO_TIMERS=1)
  --timers              minuteries même si HOME n'est pas le dossier du compte (sinon : bac à sable, aucune)
  --yes                 aucune question : options, configuration existante ou défauts
  --uninstall           retire pointeurs, skill, minuteries et commande ; jamais le cerveau
  -h, --help            cette aide
EOF
}

# ------------------------------------------------------------------ options ---
unset BRAIN_DIR NAME AGENTS SYNC HISTORY_HOST REMOTE LLM_BASE_URL LLM_MODEL NOTIFY
NO_TIMERS=${BRAIN_NO_TIMERS:-0}
FORCE_TIMERS=0
YES=0
UNINSTALL=0
while [ $# -gt 0 ]; do
  opt=$1
  val=
  case $opt in
    --*=*) val=${opt#*=}; opt=${opt%%=*} ;;
    --brain-dir|--name|--agents|--sync|--history-host|--remote|--llm-base-url|--llm-model|--notify)
      [ $# -ge 2 ] || die "$opt attend une valeur"
      val=$2
      shift ;;
  esac
  case $opt in
    --brain-dir) BRAIN_DIR=$val ;;
    --name) NAME=$val ;;
    --agents) AGENTS=$val ;;
    --sync) SYNC=$val ;;
    --history-host) HISTORY_HOST=$val ;;
    --remote) REMOTE=$val ;;
    --llm-base-url) LLM_BASE_URL=$val ;;
    --llm-model) LLM_MODEL=$val ;;
    --notify) NOTIFY=$val ;;
    --no-timers) NO_TIMERS=1 ;;
    --timers) FORCE_TIMERS=1 ;;
    --yes|-y) YES=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) usage; exit 0 ;;
    *) die "option inconnue : $opt (voir --help)" ;;
  esac
  shift
done

case $(uname -s) in
  Darwin) OS=macos ;;
  Linux) OS=linux ;;
  *) die "système non pris en charge : $(uname -s) (Linux ou macOS)" ;;
esac

find_python() {
  local c p
  for c in python3 python3.14 python3.13 python3.12 python3.11 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
    p=$(command -v "$c" 2>/dev/null) || continue
    if "$p" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      printf '%s\n' "$p"
      return 0
    fi
  done
  return 1
}
PY=$(find_python) || die "Python 3.11 ou plus récent introuvable (paquet python3, ou brew install python)"

# A HOME that is not the account's home is a sandbox: never touch the real systemd or launchd then.
REAL_HOME=$("$PY" -c 'import os, pwd; print(os.path.realpath(pwd.getpwuid(os.getuid()).pw_dir))')
SANDBOX=0
if [ "$("$PY" -c 'import os; print(os.path.realpath(os.environ["HOME"]))')" != "$REAL_HOME" ]; then
  SANDBOX=1
  if [ "$FORCE_TIMERS" != 1 ]; then NO_TIMERS=1; fi
fi

# ------------------------------------------------------------------ helpers ---
in_list() {
  local x=$1 y
  shift
  for y in "$@"; do
    if [ "$x" = "$y" ]; then return 0; fi
  done
  return 1
}

is_set() { eval "[ -n \"\${$1+x}\" ]"; }

# fill FILE PLACEHOLDER VALUE [PLACEHOLDER VALUE…] : prints FILE with placeholders replaced.
fill() {
  local text
  text=$(cat "$1")
  shift
  while [ $# -ge 2 ]; do
    text=${text//"$1"/"$2"}
    shift 2
  done
  printf '%s\n' "$text"
}

xml_escape() {
  local s=${1//&/&amp;}
  s=${s//</&lt;}
  printf '%s' "${s//>/&gt;}"
}

expand_path() {
  case $1 in
    "~") printf '%s\n' "$HOME" ;;
    "~/"*) printf '%s\n' "$HOME/${1#\~/}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

contract_home() {
  case $1 in
    "$HOME") printf '~\n' ;;
    "$HOME"/*) printf '~/%s\n' "${1#"$HOME"/}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

agent_file() {
  case $1 in
    claude) printf '%s\n' "$HOME/.claude/CLAUDE.md" ;;
    codex) printf '%s\n' "$HOME/.codex/AGENTS.md" ;;
    gemini) printf '%s\n' "$HOME/.gemini/GEMINI.md" ;;
    omp) printf '%s\n' "$HOME/.omp/agent/AGENTS.md" ;;
  esac
}

detect_agents() {
  local found='' a
  for a in $ALL_AGENTS; do
    if [ -d "$HOME/.$a" ]; then found="$found,$a"; fi
  done
  found=${found#,}
  printf '%s\n' "${found:-claude}"
}

remove_timers() {
  local u j
  if [ "$OS" = linux ]; then
    for u in $UNITS; do
      if [ "$NO_TIMERS" != 1 ] && command -v systemctl >/dev/null 2>&1; then
        systemctl --user disable --now "$u.timer" >/dev/null 2>&1 || true
      fi
      rm -f "$SYSTEMD_DIR/$u.service" "$SYSTEMD_DIR/$u.timer"
    done
    if [ "$NO_TIMERS" != 1 ] && command -v systemctl >/dev/null 2>&1; then
      systemctl --user daemon-reload >/dev/null 2>&1 || true
    fi
  else
    for j in $JOBS; do
      if [ "$NO_TIMERS" != 1 ]; then launchctl bootout "gui/$(id -u)/local.2brain.$j" >/dev/null 2>&1 || true; fi
      rm -f "$LAUNCHD_DIR/local.2brain.$j.plist"
    done
  fi
}

# ---------------------------------------------------------------- uninstall ---
if [ "$UNINSTALL" = 1 ]; then
  left=0
  for a in $ALL_AGENTS; do "$PY" "$POINTERS" remove "$(agent_file "$a")" || left=1; done
  rm -f "$HOME/.claude/skills/2brain/SKILL.md"
  rmdir "$HOME/.claude/skills/2brain" 2>/dev/null || true
  remove_timers
  if [ -L "$BIN_DIR/brain" ] && [ "$(readlink "$BIN_DIR/brain")" = "$ENGINE" ]; then rm -f "$BIN_DIR/brain"; fi
  say "2brain désinstallé : pointeurs, skill, minuteries et commande brain retirés."
  say "Conservés : le cerveau, son historique et $CONFIG_DIR (à supprimer à la main si besoin)."
  if [ "$left" = 1 ]; then die "un pointeur reste à retirer à la main (voir l'erreur ci-dessus)"; fi
  exit 0
fi

command -v git >/dev/null 2>&1 || die "git introuvable"
brain() { "$PY" "$ENGINE" "$@"; }
cfg() { brain config get "$1" 2>/dev/null || true; }

# --------------------------------------------------------------- questions ---
INTERACTIVE=0
if [ "$YES" = 0 ] && [ -t 0 ]; then INTERACTIVE=1; fi

# ask VAR QUESTION DEFAULT : keeps an option given on the command line, else asks (or takes DEFAULT).
ask() {
  local reply=
  if is_set "$1"; then return 0; fi
  if [ "$INTERACTIVE" = 1 ]; then
    printf '%s [%s] : ' "$2" "$3" > /dev/tty
    IFS= read -r reply < /dev/tty || reply=
  fi
  if [ -z "$reply" ]; then reply=$3; fi
  if [ "$reply" = "-" ]; then reply=; fi
  printf -v "$1" '%s' "$reply"
}

recorded_dream_host() {
  local last
  last=$(ls "$1"/_meta/state/dream/*.json 2>/dev/null | tail -n 1) || true
  if [ -n "$last" ]; then sed -n 's/^  "host": "\(.*\)",$/\1/p' "$last" | head -n 1; fi
}

THIS_HOST=$("$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); import config; print(config.hostname())' "$SCAFFOLD/engine")

ask BRAIN_DIR "Dossier du cerveau" "$(contract_home "$(cfg brain_dir)")"
case $BRAIN_DIR in /*|"~"|"~/"*) ;; *) BRAIN_DIR="$PWD/$BRAIN_DIR" ;; esac
BRAIN_PATH=$(expand_path "$BRAIN_DIR")
if [ "$SANDBOX" = 1 ]; then
  case $BRAIN_PATH in
    "$HOME"/*) ;;
    "$REAL_HOME"|"$REAL_HOME"/*)
      die "HOME est redirigé ($HOME) mais le cerveau irait dans ton vrai dossier ($BRAIN_PATH) : passe --brain-dir \"\$HOME/brain\" ou un chemin hors de $REAL_HOME" ;;
  esac
fi
ask NAME "Ton prénom" "$(cfg owner)"
ask AGENTS "Agents à brancher (claude,codex,gemini,omp)" "$(detect_agents)"
ask SYNC "Synchronisation : git (dépôt privé) ou external (Syncthing, Dropbox, iCloud…)" "$(cfg sync.mode)"
default_host=$(cfg sync.history_host)
if [ -z "$default_host" ]; then default_host=$(recorded_dream_host "$BRAIN_PATH"); fi
ask HISTORY_HOST "Machine qui rêve (une seule pour toutes tes machines)" "${default_host:-$THIS_HOST}"
if [ "${SYNC:-}" = git ]; then
  ask REMOTE "Dépôt git privé pour synchroniser (vide : local seulement)" "$(cfg sync.remote)"
fi
ask LLM_BASE_URL "API LLM compatible OpenAI pour le rêve (vide : sans LLM)" "$(cfg llm.base_url)"
if [ -n "$LLM_BASE_URL" ]; then ask LLM_MODEL "Modèle du rêve" "$(cfg llm.model)"; fi
ask NOTIFY "Digest du matin : none, ntfy, telegram ou command" "$(cfg notify.kind)"

case $SYNC in git|external) ;; *) die "--sync : git ou external (reçu : $SYNC)" ;; esac
case $NOTIFY in none|ntfy|telegram|command) ;; *) die "--notify : none, ntfy, telegram ou command (reçu : $NOTIFY)" ;; esac
AGENT_LIST=$(printf '%s' "$AGENTS" | tr ',' ' ')
for a in $AGENT_LIST; do
  in_list "$a" $ALL_AGENTS || die "agent inconnu : $a (claude, codex, gemini, omp)"
done

# ------------------------------------------------------------------ install ---
settings=("brain_dir=$BRAIN_DIR" "owner=$NAME" "sync.mode=$SYNC" "sync.history_host=$HISTORY_HOST"
          "llm.base_url=$LLM_BASE_URL" "notify.kind=$NOTIFY")
if is_set REMOTE; then settings+=("sync.remote=$REMOTE"); fi
if is_set LLM_MODEL; then settings+=("llm.model=$LLM_MODEL"); fi
brain config set "${settings[@]}" >/dev/null
mkdir -p "$CONFIG_DIR"
chmod 700 "$CONFIG_DIR"
if [ ! -f "$CONFIG_DIR/secrets.env" ]; then
  (umask 077 && printf '%s\n' \
    '# Secrets de 2brain (NOM=valeur), lus par brain et ses minuteries. Ne jamais les versionner.' \
    '# BRAIN_LLM_API_KEY=' '# BRAIN_TELEGRAM_TOKEN=' > "$CONFIG_DIR/secrets.env")
fi

mkdir -p "$BIN_DIR"
chmod +x "$ENGINE"
if [ -e "$BIN_DIR/brain" ] || [ -L "$BIN_DIR/brain" ]; then
  case $(readlink "$BIN_DIR/brain" 2>/dev/null || true) in
    */engine/brain.py) ;;
    *) die "$BIN_DIR/brain existe déjà et n'est pas un lien vers 2brain : renomme-le puis relance" ;;
  esac
fi
ln -sfn "$ENGINE" "$BIN_DIR/brain"

brain init

BRAIN_DISPLAY=$(contract_home "$(brain config get brain_dir)")
for a in $AGENT_LIST; do
  fill "$SCAFFOLD/agents/$a.md" '{{brain_dir}}' "$BRAIN_DISPLAY" | "$PY" "$POINTERS" install "$(agent_file "$a")"
done
if in_list claude $AGENT_LIST; then
  mkdir -p "$HOME/.claude/skills/2brain"
  fill "$SCAFFOLD/agents/skill/SKILL.md" '{{brain_dir}}' "$BRAIN_DISPLAY" > "$HOME/.claude/skills/2brain/SKILL.md"
fi

# The dream timers are always installed: without an LLM the night still promotes, reviews and weaves.
LLM_ON=0
if [ -n "$(cfg llm.base_url)" ] && [ -n "$(cfg llm.model)" ]; then LLM_ON=1; fi
HOUR=$(cfg dream.hour)
TIMERS="aucune (--no-timers)"
if [ "$SANDBOX" = 1 ] && [ "$FORCE_TIMERS" != 1 ]; then TIMERS="aucune (HOME n'est pas $REAL_HOME : bac à sable)"; fi
if [ "$NO_TIMERS" != 1 ]; then
  if [ "$OS" = linux ]; then
    if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
      mkdir -p "$SYSTEMD_DIR"
      remove_timers
      for u in $UNITS; do
        for kind in service timer; do
          fill "$SCAFFOLD/systemd/$u.$kind" '@PYTHON@' "${PY//"%"/%%}" '@ENGINE@' "${ENGINE//"%"/%%}" \
            '@HOUR@' "$(printf '%02d' "$HOUR")" > "$SYSTEMD_DIR/$u.$kind"
        done
      done
      systemctl --user daemon-reload
      for u in $UNITS; do systemctl --user enable --now "$u.timer" >/dev/null; done
      TIMERS="systemd : $UNITS"
    else
      TIMERS="aucune (systemd --user indisponible : lance brain commit et brain dream run via cron)"
    fi
  else
    mkdir -p "$LAUNCHD_DIR" "$HOME/Library/Logs/2brain"
    remove_timers
    for j in $JOBS; do
      fill "$SCAFFOLD/launchd/local.2brain.$j.plist" '@PYTHON@' "$(xml_escape "$PY")" \
        '@ENGINE@' "$(xml_escape "$ENGINE")" '@HOUR@' "$HOUR" \
        '@LOGDIR@' "$(xml_escape "$HOME/Library/Logs/2brain")" > "$LAUNCHD_DIR/local.2brain.$j.plist"
      launchctl bootstrap "gui/$(id -u)" "$LAUNCHD_DIR/local.2brain.$j.plist"
    done
    TIMERS="launchd : $JOBS"
  fi
fi

# ------------------------------------------------------------------ summary ---
say ""
say "2brain est installé."
say "  cerveau     : $BRAIN_DISPLAY"
say "  config      : $(contract_home "$CONFIG_DIR")/config.toml (secrets : secrets.env)"
say "  commande    : $(contract_home "$BIN_DIR")/brain"
say "  agents      : ${AGENT_LIST:-aucun}"
say "  synchro     : $SYNC ; le rêve tourne sur : $HISTORY_HOST"
say "  rêve        : $([ "$LLM_ON" = 1 ] && printf 'avec LLM' || printf 'sans LLM (promotions, relecture, tissage, contrôles)')"
say "  minuteries  : $TIMERS"
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) warn "ajoute $BIN_DIR à ton PATH pour taper brain" ;; esac
if [ "$(command -v python3 || true)" != "$PY" ] && ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  warn "python3 du PATH est trop ancien pour la commande brain : mets $PY en premier dans ton PATH"
fi
if [ "$LLM_ON" = 1 ] && [ "$NOTIFY" = none ]; then
  warn "le rêve appliquera des actions sans t'envoyer de digest (notify = none) : choisis ntfy, telegram ou command"
fi
if [ "$HISTORY_HOST" != "$THIS_HOST" ]; then
  say "  (cette machine ne rêve pas : seule $HISTORY_HOST le fait)"
fi
say "Ouvre ton agent : il lit START.md au démarrage."
