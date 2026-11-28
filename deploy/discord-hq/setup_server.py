#!/usr/bin/env python3
"""Lay out a personal Discord server for Hermes from layout.json.

Creates the categories and text channels that do not exist yet (matched by name, so a
second run changes nothing), creates one webhook per notification channel, and writes:

  <out>/discord-hq.config.yaml   the ``discord:`` block to paste into ~/.hermes/config.yaml
  <out>/discord-hq.env           DISCORD_HOME_CHANNEL for ~/.hermes/.env
  <out>/discord-webhooks.env     webhook URLs for n8n / GitHub / scripts (mode 600)

The bot token is read from $DISCORD_BOT_TOKEN or from ~/.hermes/.env. Webhook URLs are
secrets: they are written only to the 600 file, never printed.

  python3 setup_server.py --guild <SERVER_ID> --dry-run   # show the plan, no token needed
  python3 setup_server.py --guild <SERVER_ID>

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://github.com/cccd2371-wq/hermes-agent, 1.0)"
TEXT, CATEGORY = 0, 4
HERE = Path(__file__).resolve().parent


class DiscordError(RuntimeError):
    pass


class Discord:
    def __init__(self, token: str):
        self.token = token

    def request(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        for _ in range(5):
            req = urllib.request.Request(API + path, data=data, method=method)
            req.add_header("Authorization", f"Bot {self.token}")
            req.add_header("User-Agent", USER_AGENT)
            if data is not None:
                req.add_header("Content-Type", "application/json")
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as exc:
                text = exc.read().decode(errors="replace")
                if exc.code == 429:
                    try:
                        wait = float(json.loads(text).get("retry_after", 1))
                    except (ValueError, AttributeError):
                        wait = 1.0
                    time.sleep(min(wait, 30) + 0.1)
                    continue
                hint = {
                    401: "token jest zły albo wygasł (Developer Portal → Bot → Reset Token)",
                    403: "bot nie ma uprawnień: Manage Channels i Manage Webhooks, albo nie jest na serwerze",
                    404: "nie ma takiego serwera albo bot nie jest na nim",
                }.get(exc.code, "")
                raise DiscordError(
                    f"{method} {path}: HTTP {exc.code} {hint}\n{text[:300]}"
                ) from None
        raise DiscordError(f"{method} {path}: za dużo limitów (429), spróbuj za chwilę")


def read_token() -> str:
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if token:
        return token
    env_file = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")) / ".env"
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == "DISCORD_BOT_TOKEN":
                return value.strip().strip("'\"")
    return ""


def load_layout(path: Path) -> list[dict]:
    layout = json.loads(path.read_text())
    categories = layout.get("categories")
    if not isinstance(categories, list) or not categories:
        raise SystemExit(f"{path}: brak listy 'categories'")
    for cat in categories:
        for ch in cat.get("channels", []):
            name = ch.get("name", "")
            if not name or name != name.lower() or " " in name:
                raise SystemExit(
                    f"{path}: nazwa kanału {name!r} musi być małymi literami, bez spacji"
                )
    return categories


def apply_layout(
    api: Discord | None, guild: str, categories: list[dict]
) -> dict[str, str]:
    """Create what is missing. Returns channel name -> id (fake ids in dry-run)."""
    existing = api.request("GET", f"/guilds/{guild}/channels") if api else []
    by_key = {(c["type"], c.get("parent_id"), c["name"]): c["id"] for c in existing}
    cat_by_name = {c["name"]: c["id"] for c in existing if c["type"] == CATEGORY}
    ids: dict[str, str] = {}

    for ci, cat in enumerate(categories):
        cat_id = cat_by_name.get(cat["name"])
        if cat_id:
            print(f"= kategoria {cat['name']}")
        elif api:
            cat_id = api.request(
                "POST",
                f"/guilds/{guild}/channels",
                {"name": cat["name"], "type": CATEGORY},
            )["id"]
            print(f"+ kategoria {cat['name']}")
        else:
            cat_id = f"<kategoria-{ci}>"
            print(f"+ kategoria {cat['name']} (dry-run)")

        for ch in cat.get("channels", []):
            name = ch["name"]
            ch_id = by_key.get((TEXT, cat_id, name))
            if ch_id:
                print(f"  = #{name}")
            elif api:
                body = {
                    "name": name,
                    "type": TEXT,
                    "parent_id": cat_id,
                    "topic": ch.get("topic", ""),
                }
                ch_id = api.request("POST", f"/guilds/{guild}/channels", body)["id"]
                print(f"  + #{name}")
            else:
                ch_id = f"<{name}>"
                print(f"  + #{name} (dry-run)")
            ids[name] = ch_id
    return ids


def ensure_webhooks(
    api: Discord | None, categories: list[dict], ids: dict[str, str]
) -> dict[str, str]:
    urls: dict[str, str] = {}
    for cat in categories:
        for ch in cat.get("channels", []):
            hook = ch.get("webhook")
            if not hook:
                continue
            name = f"hq-{hook}"
            if not api:
                print(f"  + webhook {name} na #{ch['name']} (dry-run)")
                continue
            channel_id = ids[ch["name"]]
            found = [
                w
                for w in api.request("GET", f"/channels/{channel_id}/webhooks")
                if w.get("name") == name
            ]
            w = (
                found[0]
                if found
                else api.request(
                    "POST", f"/channels/{channel_id}/webhooks", {"name": name}
                )
            )
            print(f"  {'=' if found else '+'} webhook {name} na #{ch['name']}")
            urls[hook] = f"https://discord.com/api/webhooks/{w['id']}/{w['token']}"
    return urls


def yaml_str(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)  # a JSON string is a valid YAML scalar


def render_config(categories: list[dict], ids: dict[str, str]) -> str:
    channels = [ch for cat in categories for ch in cat.get("channels", [])]
    free = [ids[c["name"]] for c in channels if c.get("free_response")]
    ignored = [ids[c["name"]] for c in channels if c.get("ignored")]
    prompts = [
        (ids[c["name"]], c["name"], c["prompt"]) for c in channels if c.get("prompt")
    ]
    skills = [
        (ids[c["name"]], c["name"], c["skills"]) for c in channels if c.get("skills")
    ]

    out = [
        "# Wygenerowane przez deploy/discord-hq/setup_server.py — wklej do ~/.hermes/config.yaml",
        "discord:",
    ]
    out += ["  require_mention: true", "  auto_thread: true", "  reactions: true"]
    # No allowed_channels on purpose: on its own it opens the bot to everyone in those
    # channels. Who may talk to Hermes is decided by DISCORD_ALLOWED_USERS in .env.
    out.append("  free_response_channels:")
    out += [f'    - "{i}"' for i in free]
    out.append("  ignored_channels:" + ("" if ignored else " []"))
    out += [f'    - "{i}"' for i in ignored]
    out.append("  channel_prompts:" + ("" if prompts else " {}"))
    out += [f'    "{i}": {yaml_str(p)}  # #{n}' for i, n, p in prompts]
    if skills:
        out.append("  channel_skill_bindings:")
        for i, n, s in skills:
            out.append(f'    - id: "{i}"  # #{n}')
            out.append("      skills: [" + ", ".join(yaml_str(x) for x in s) + "]")
    return "\n".join(out) + "\n"


def write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.chmod(path, 0o600)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--guild",
        required=True,
        help="ID serwera (PPM na ikonę serwera → Kopiuj ID serwera)",
    )
    ap.add_argument("--layout", type=Path, default=HERE / "layout.json")
    ap.add_argument(
        "--out",
        type=Path,
        default=Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")),
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="pokaż plan, nic nie zmieniaj"
    )
    args = ap.parse_args(argv)

    if not args.guild.isdigit():
        raise SystemExit("--guild to liczba (ID serwera), nie link zaproszenia")
    categories = load_layout(args.layout)

    api = None
    if not args.dry_run:
        token = read_token()
        if not token:
            raise SystemExit(
                "Brak DISCORD_BOT_TOKEN (w środowisku ani w ~/.hermes/.env)"
            )
        api = Discord(token)

    try:
        ids = apply_layout(api, args.guild, categories)
        urls = ensure_webhooks(api, categories, ids)
    except DiscordError as exc:
        print(f"Błąd: {exc}", file=sys.stderr)
        return 1

    config = render_config(categories, ids)
    home = next(
        (
            ids[c["name"]]
            for cat in categories
            for c in cat.get("channels", [])
            if c.get("home")
        ),
        None,
    )
    if args.dry_run:
        print("\n" + config)
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "discord-hq.config.yaml").write_text(config)
    env_lines = (
        [f"DISCORD_HOME_CHANNEL={home}", "DISCORD_HOME_CHANNEL_NAME=cron"]
        if home
        else []
    )
    (args.out / "discord-hq.env").write_text("\n".join(env_lines) + "\n")
    hooks = [f"DISCORD_WEBHOOK_{k.upper()}={v}" for k, v in sorted(urls.items())]
    write_private(args.out / "discord-webhooks.env", "\n".join(hooks) + "\n")
    print(
        f"\nZapisano: {args.out}/discord-hq.config.yaml, discord-hq.env, discord-webhooks.env (600)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
