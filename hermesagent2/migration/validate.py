"""Merge the restricted transfer set before the new gateway starts."""

import re, os, json, stat, sqlite3, tempfile, contextlib, shutil, hashlib, time, datetime, sys
from pathlib import Path as P
from urllib.parse import urlsplit
from collections import Counter


def read_prefix(path):
    with path.open("rb") as stream:
        return stream.read(131072)


def read_json(path, default=None):
    if not path.is_file():
        return {} if default is None else default
    return json.loads(path.read_text("utf-8-sig"))


def put(path, data, as_json=True):
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    if path.is_symlink():
        raise ValueError("link")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        if as_json:
            json.dump(data, f, ensure_ascii=False, allow_nan=False)
        else:
            f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def key_ok(s):
    return (
        isinstance(s, str)
        and 0 < len(s) <= 16384
        and s.strip() == s
        and not any(x in s for x in ("\n", "\r", "\x00", "\x24{", "://", "<redacted>"))
        and s not in ("olares", "default", "REDACTED", "***", "__OPENCLAW_REDACTED__")
    )


def ident(s):
    return (
        isinstance(s, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,80}", s)
        and s.lower()
        not in (
            "__proto__",
            "constructor",
            "prototype",
            "olares",
            "router",
            "default-chat",
            "custom",
        )
    )


def endpoint(url):
    if not isinstance(url, str):
        return False
    try:
        u = urlsplit(url)
    except ValueError:
        return False
    return (
        u.scheme == "https"
        and u.hostname
        and not u.username
        and not u.password
        and not u.query
        and not u.fragment
        and not any(x in url for x in ("\n", "\r", "\x24{"))
    )


API_KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "MINIMAX_API_KEY",
    "GROQ_API_KEY",
    "MISTRAL_API_KEY",
    "DEEPSEEK_API_KEY",
    "XAI_API_KEY",
    "TOGETHER_API_KEY",
    "DASHSCOPE_API_KEY",
    "ZAI_API_KEY",
    "TAVILY_API_KEY",
    "BRAVE_API_KEY",
    "FIRECRAWL_API_KEY",
    "EXA_API_KEY",
    "PERPLEXITY_API_KEY",
    "MOONSHOT_API_KEY",
    "COHERE_API_KEY",
)
BOT_KEYS = (
    "TELEGRAM_BOT_TOKEN",
    "DISCORD_BOT_TOKEN",
    "SLACK_BOT_TOKEN",
    "SLACK_APP_TOKEN",
    "FEISHU_APP_SECRET",
    "FEISHU_APP_ID",
    "WHATSAPP_TOKEN",
)


def environment(path, old=None):
    options = {}
    if path.exists():
        for line in path.read_text("utf-8-sig").splitlines():
            m = re.fullmatch(r"\s*(?:export\s+)?(\w+)\s*=\s*(.*)", line)
            if not m:
                continue
            k, v = m.groups()
            v = v.strip()
            if v and v[:1] in ("'", '"') and v.endswith(v[:1]):
                v = v[1:-1]
            else:
                v = v.split(" #", 1)[0].strip()
            if key_ok(v):
                options[k] = v
    if type(old) == dict:
        for src in (old.get("vars"), old):
            if type(src) == dict:
                options.update({k: v for k, v in src.items() if key_ok(v)})
    return {k: v for k, v in options.items() if k in API_KEYS + BOT_KEYS}


def rewrite(value, oc):
    if not isinstance(value, str):
        return value
    start = "/home/node/.openclaw" if oc else "/opt/data"
    return re.sub(
        r"(?<![\w.-])" + re.escape(start) + r"/(?!live/)(workspace|memories|skills)(?=/|\s|$)",
        start + r"/live/\1",
        value,
    )


def skill_hash(root):
    h = hashlib.md5(usedforsecurity=False)
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(root)).encode())
            with p.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(chunk)
    return h.hexdigest()


def skill_name(path):
    text = path.read_text("utf-8-sig", errors="replace")[:16384]
    name = re.search(r"(?m)^name:\s*([^\r\n]+)", text)
    return (name.group(1).strip().strip("\"'") if name else path.parent.name).casefold()


def skills(root, src, oc, report, review):
    bundled = P("/app/skills" if oc else "/opt/hermes/skills")
    known = {
        k for f in bundled.rglob("SKILL.md") for k in (f.parent.name.casefold(), skill_name(f))
    }
    manifest = {}
    mf = src / "skills/.bundled_manifest"
    if mf.is_file() and not oc:
        for line in mf.read_text().splitlines():
            k, _, v = line.partition(":")
            if k:
                manifest[k] = v
    for prefix in ("workspace/skills", "skills"):
        start = src / prefix
        for md in sorted(start.rglob("SKILL.md")):
            folder = md.parent
            if folder == start:
                continue
            rel = folder.relative_to(start)
            if any((p / "SKILL.md").is_file() for p in folder.parents if p.is_relative_to(start)):
                continue
            name = skill_name(md)
            key = folder.name
            if not oc and manifest.get(key) and manifest[key] == skill_hash(folder):
                report["bundledSkipped"] += 1
                continue
            reason = ""
            if not ident(name) or name in known or key.casefold() in known:
                reason = "conflict"
            elif key.startswith("olares-"):
                reason = "platform"
            elif any(
                re.search(
                    rb"(?i)\b(?:docker|podman|linuxbrew|brew)\b|/var/run/docker\.sock",
                    read_prefix(f),
                )
                for f in folder.rglob("*")
                if f.is_file() and f.stat().st_size < 2097152
            ):
                reason = "dependency"
            dest = root / (prefix if oc else "skills") / rel
            if reason:
                dest = root / ".migration-review" / prefix / rel
                review.append(
                    {"kind": "skill", "reason": reason, "path": str(dest.relative_to(root))}
                )
                report["skillsReview"] += 1
            else:
                known.update((name, key.casefold()))
                report["skillsInstalled"] += 1
            if dest.exists():
                if skill_hash(folder) != skill_hash(dest):
                    raise ValueError("skill conflict on retry")
            else:
                dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                    work = P(tmp) / "skill"
                    shutil.copytree(folder, work)
                    work.rename(dest)


def public_review(items):
    """Summarize only known fields. Never export prompts, arguments or environment values."""
    result = []
    for index, item in enumerate(items, start=1):
        kind = item.get("kind")
        row = {"kind": kind, "index": index, "reason": item.get("reason", "review")}
        if kind in ("channel", "setting"):
            row.update({k: item[k] for k in ("channel", "action", "path", "setting") if k in item})
        elif kind in ("job", "skill"):
            label = str(item.get("id") or P(item.get("path", "")).name)
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", label) and not re.search(
                r"(?i)(?:^sk-|token|key|secret|password|[A-Za-z0-9]{24,})", label
            ):
                row["reference"] = label
            row["action"] = ("Check schedule, permissions and delivery before enabling"
                             if kind == "job" else "Check conflicts and dependencies before enabling")
        else:
            continue
        result.append(row)
    return result


def restore_assets(root, details):
    src = root / ".transfer"
    if not src.is_dir():
        if "assets" not in details and not (root / ".verified").is_file():
            raise ValueError("missing transfer")
        return
    meta = read_json(src / "metadata.json")
    report = Counter()
    review = []
    skills(root, src, OC, report, review)
    native(root, src, meta, report, review)
    put(root / ".migration-review/index.json", dict(counts=dict(report), items=review))
    details.update(assets=dict(report), secondaryWal=meta["sqliteWal"])
    details["review"] = public_review(review)
    put(root / ".migration.json", details)
    shutil.rmtree(src)


def insert_row(c, table, row):
    allowed = {col[1] for col in c.execute("pragma table_info(" + table + ")")}
    keys = sorted(k for k in row if k in allowed and re.fullmatch("[a-z_]+", k))
    c.execute(
        "insert into "
        + table
        + " ("
        + ",".join(keys)
        + ") values ("
        + ",".join("?" for k in keys)
        + ")",
        [row[k] for k in keys],
    )


def fields(d, names):
    return {k: d[k] for k in names.split() if k in d}


def maps(*items):
    return [d for d in items if type(d) == dict]


def valid_until(value):
    if isinstance(value, str) and not value.isdigit():
        try:
            return (
                datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
                > time.time() + 60
            )
        except (ValueError, OverflowError, OSError):
            return False
    if not isinstance(value, (int, float, str)) or not str(value).split(".")[0].isdigit():
        return False
    n = float(value)
    return n > (time.time() + 60) * (1000 if n > 1e11 else 1)


def history_files(root, src, report):
    for path in (src / "cron").rglob("*"):
        if path.is_file() and path.name != "jobs.json":
            dest = root / ".migration-review" / path.relative_to(src)
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
                dest.chmod(0o600)
            report["historyFiles"] += 1


def reject_job(root, item, review, report):
    report["jobsReview"] += 1
    dest = root / ".migration-review/jobs" / (str(report["jobsReview"]) + ".json")
    put(dest, item)
    review.append(dict(kind="job", reason="unsupported", path=str(dest.relative_to(root))))


"""Carry forward effective state without reissuing old grants."""


def acl_env(src):
    values = {}
    f = src / ".env"
    if f.is_file():
        for line in f.read_text("utf-8-sig").splitlines():
            m = re.fullmatch(
                r"\s*(?:export\s+)?((?:TELEGRAM|DISCORD|SLACK|FEISHU|WHATSAPP|GATEWAY|OPENCLAW)_[A-Z_0-9]+)\s*=\s*(.*)",
                line,
            )
            if not m:
                continue
            k, v = m.groups()
            v = v.split(" #", 1)[0].strip()
            if v and v[0] in ("'", '"') and v.endswith(v[0]):
                v = v[1:-1]
            values[k] = v
    return values


def allowed_ids(raw):
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, list) or not raw or len(raw) > 1024:
        return []
    ids = [str(x).strip() for x in raw]
    if not all(re.fullmatch(r"[1-9]\d{0,19}", v, re.ASCII) for v in ids):
        return []
    return list(dict.fromkeys(ids))


def channel_acl(oc, name, d, old, flags, conf, values):
    if oc:
        if set(d) - set(
            "enabled token botToken name dmPolicy allowFrom groupPolicy groupAllowFrom dm streaming historyLimit dmHistoryLimit textChunkLimit".split()
        ):
            return "custom-settings"
        if (
            old.get("bindings")
            or old.get("commands", {}).get("allowFrom")
            or old.get("channels", {}).get("defaults")
        ):
            return "inherited-policy"
        plugins = old.get("plugins") or {}
        if (
            plugins.get("enabled") is False
            or name in (plugins.get("deny") or [])
            or plugins.get("allow")
            and name not in plugins["allow"]
            or (plugins.get("entries", {}).get(name) or {}).get("enabled") is False
        ):
            return "plugin-disabled"
        dm = d.get("dm") or {}
        if (
            not isinstance(dm, dict)
            or set(dm) - {"policy", "enabled", "allowFrom"}
            or dm.get("enabled", True) is not True
        ):
            return "nested-policy"
        if dm and ("dmPolicy" in d or "allowFrom" in d):
            return "conflicting-policy"
        ids = allowed_ids(d.get("allowFrom", dm.get("allowFrom")))
        if d.get("dmPolicy", dm.get("policy")) != "allowlist" or not ids:
            return "recipient-policy"
        gp = d.get("groupPolicy", "allowlist")
        if gp not in ("allowlist", "disabled"):
            return "group-policy"
        groups = allowed_ids(d.get("groupAllowFrom"))
        if d.get("groupAllowFrom") and not groups:
            return "group-policy"
        conf.update(dmPolicy="allowlist", allowFrom=ids, groupPolicy=gp)
        if groups:
            conf["groupAllowFrom"] = groups
        for k in ("name", "historyLimit", "dmHistoryLimit", "textChunkLimit"):
            if k in d:
                conf[k] = d[k]
    else:
        if (
            set(d) - {"enabled", "token", "extra", "home_channel"}
            or d.get("extra")
            or d.get("home_channel")
        ):
            return "adapter-settings"
        if old.get(name) or (old.get("gateway") or {}).get("profiles"):
            return "inherited-policy"
        prefix = name.upper() + "_"
        local = prefix + "ALLOWED_USERS"
        for k, v in flags.items():
            if (
                k.startswith((prefix, "GATEWAY_"))
                and k not in (local, prefix + "BOT_TOKEN", "GATEWAY_ALLOWED_USERS")
                and v.lower() not in ("", "0", "false", "no", "off")
            ):
                if any(
                    s in k
                    for s in (
                        "ALLOW",
                        "HOME_CHANNEL",
                        "PROXY",
                        "POLICY",
                        "ROLE",
                        "REQUIRE",
                        "GUILD",
                        "WEBHOOK",
                        "PROFILE",
                        "GROUP",
                        "CHAT_ID",
                    )
                ):
                    return "additional-access"
        users = []
        for k in (local, "GATEWAY_ALLOWED_USERS"):
            if flags.get(k):
                ids = allowed_ids(flags[k])
                if not ids:
                    return "recipient-policy"
                users.extend(ids)
        if not users:
            return "no-allowlist"
        values.append(local + "=" + ",".join(dict.fromkeys(users)) + "\n")
    return None


def accept_settings(src):
    """Honor Olares references without saving the values of platform secrets."""
    effective = acl_env(src)
    flags = (src / '.env').read_text() if (src / '.env').is_file() else ''
    inherited = dict(re.findall(r'^MIGRATED_([A-Z_]+)=([0-9,*]+|true)$',flags,re.M))
    present = set()
    conflict = set()
    for k in (
        "TELEGRAM_ALLOWED_USERS",
        "DISCORD_ALLOWED_USERS",
        "GATEWAY_ALLOWED_USERS",
        "GATEWAY_ALLOW_ALL_USERS",
    ):
        if k in inherited:
            if effective.get(k) and effective[k] != inherited[k]:
                conflict.add(k)
            effective[k] = inherited[k]
        v = os.getenv("MIGRATE_" + k, "").strip()
        if not v:
            continue
        present.add(k)
        if effective.get(k) and effective[k].strip() != v:
            conflict.add(k)
        effective[k] = v
    return effective, present, conflict


def pending_channels(root, candidates, env, review, report):
    """Keep unverified adapters dormant, with their configuration separate from live credentials."""
    sources = {}
    for block in maps(*candidates):
        for k, v in block.items():
            if (
                type(k) == str
                and k not in ("defaults", "profiles", "enabled", "gateway", "platforms")
                and (
                    isinstance(v, dict)
                    or k in ("whatsapp", "feishu", "slack", "telegram", "discord")
                )
            ):
                sources.setdefault(k, []).append(v)
    for prefix in ("SLACK", "FEISHU", "WHATSAPP", "DISCORD", "TELEGRAM"):
        if any(k.startswith(prefix + "_") for k in env):
            sources.setdefault(prefix.lower(), [])
    for name, items in sources.items():
        pending = next(
            (x for x in review if x.get("kind") == "channel" and x.get("channel") == name), None
        )
        complex_account = any(type(d) == dict and d.get("accounts") for d in items)
        if (
            pending is None
            and name in ("telegram", "discord")
            and not complex_account
            and all(isinstance(d, dict) for d in items)
        ):
            continue
        label = name if re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,47}", name) else "unrecognized"
        if pending is None:
            reason = {
                "whatsapp": "pairing-required",
                "feishu": "adapter-approval-required",
                "slack": "adapter-approval-required",
            }.get(name, "review-adapter")
            pending = dict(kind="channel", channel=label, reason=reason)
            report["channelsReview"] += 1
            review.append(pending)
        key = hashlib.sha256(name.encode()).hexdigest()[:20]
        pending["path"] = ".migration-review/channels/" + key + ".json"
        pending["action"] = "Check adapter, permissions and credentials before enabling"
        env_refs = {
            k: v for k, v in env.items() if k.startswith(name.upper() + "_") and k in BOT_KEYS
        }
        put(root / pending["path"], dict(channel=name, sources=items, credentials=env_refs))
        report["channelBackups"] += 1


def channels(conf, candidates, env, report, oc, old, src, review, values=None):
    flags, managed, conflicts = accept_settings(src) if not oc else (acl_env(src), set(), set())
    for name in ("telegram", "discord"):
        field = "botToken" if oc and name == "telegram" else "token"
        blocks = [m[name] for m in maps(*candidates) if isinstance(m.get(name), dict)]
        d = {}
        for b in blocks:
            d.update(b)
        env_token = env.get(name.upper() + "_BOT_TOKEN")
        token = d.get(field, env_token)
        if not d and token is None:
            continue
        active = d.get("enabled", bool(token) if oc else bool(env_token))
        reason = None
        safe = {"enabled": False}
        if not key_ok(token):
            reason = "missing-or-external-token"
        else:
            safe[field] = token
            pattern = (
                r"[0-9]{5,16}:[\w-]{30,64}"
                if name == "telegram"
                else r"[\w-]{16,48}\.[\w-]{5,12}\.[\w-]{20,128}"
            )
            if (
                any(field in x and x[field] != token for x in blocks)
                or env_token
                and env_token != token
                or any("enabled" in x and x["enabled"] is not active for x in blocks)
            ):
                reason = "conflicting-source"
            elif not re.fullmatch(pattern, token, flags=re.ASCII):
                reason = "invalid-token-format"
            elif type(active) != bool:
                reason = "unknown-state"
            else:
                try:
                    reason = channel_acl(oc, name, d, old, flags, safe, values)
                except (TypeError, ValueError, AttributeError):
                    reason = "unsupported-policy"
        if not oc:
            local = name.upper() + "_ALLOWED_USERS"
            scope = {local, "GATEWAY_ALLOWED_USERS", "GATEWAY_ALLOW_ALL_USERS"}
            if conflicts & scope:
                reason = "settings-conflict"
            if (
                flags.get(local)
                and flags.get("GATEWAY_ALLOWED_USERS")
                and set(allowed_ids(flags[local]))
                != set(allowed_ids(flags["GATEWAY_ALLOWED_USERS"]))
            ):
                reason = "ambiguous-allowlist"
            if values is not None and (reason or managed & {local, "GATEWAY_ALLOWED_USERS"}):
                # Settings-backed grants stay revocable. Never bake old settings into .env.
                values[:] = [v for v in values if not v.startswith(local + "=")]
        if active is True and not reason:
            safe["enabled"] = True
        conf.setdefault("channels" if oc else "platforms", {})[name] = safe
        report["channelsEnabled" if safe["enabled"] else "channelsDisabled"] += 1
        if reason and active is not False:
            report["channelsReview"] += 1
            review.append(dict(kind="channel", channel=name, reason=reason))
        elif active is False:
            report["channelsKeptOff"] += 1


def stamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.timestamp()
    except (ValueError, OverflowError, OSError):
        pass


def task_gate(j, oc, root):
    if j.get("enabled") is False or j.get("state") in (
        "paused",
        "completed",
        "cancelled",
        "disabled",
        "error",
    ):
        return "originally-inactive"
    if j.get("enabled") is not True:
        return "state-unknown"
    if (
        j.get("origin")
        or j.get("failure_deliver")
        or j.get("failureAlert")
        or j.get("failureDestination")
        or j.get("deliver", "local") != "local"
    ):
        return "external-delivery"
    delivery = j.get("delivery")
    if delivery and (
        type(delivery) != dict
        or delivery.get("mode") != "none"
        or any(delivery.get(k) for k in ("to", "accountId", "failureDestination", "webhook"))
    ):
        return "external-delivery"
    if any(
        j.get(k)
        for k in (
            "profile",
            "sessionKey",
            "trigger",
            "condition",
            "activeHours",
            "pluginCommand",
            "owner",
            "createdBy",
            "attach_to_session",
            "context_from",
            "monitor_url",
            "monitor_script",
            "script",
            "no_agent",
            "webhook",
            "base_url",
            "env",
            "access",
            "approvals",
            "sandbox",
            "exec",
            "command",
            "security",
            "toolsAllowExecTarget",
            "toolsAllowExecTargetRequirement",
            "cyberAccessProgram",
            "streamOperatorSource",
            "requiresOperatorSource",
            "pendingOwnerProfileId",
            "ownerTransferPending",
        )
    ):
        return "execution-context"
    if oc:
        p = j["payload"]
        if p.get("kind") != "agentTurn" or j.get("sessionTarget") != "isolated":
            return "shared-session"
        if set(p) - set(
            "kind message model thinking timeoutSeconds lightContext toolsAllow".split()
        ):
            return "unsupported-payload"
        if p.get("model") not in (None, "", "default-chat", "olares/default-chat"):
            return "model-selection"
        tools = p.get("toolsAllow", [])
        if not isinstance(tools, list) or any(
            t not in ("session_status", "memory_search", "memory_get") for t in tools
        ):
            return "tool-access"
        pol = j.get("scheduledToolPolicy")
        if pol and pol != {"version": 1, "mode": "trusted"}:
            return "bound-permissions"
        if (
            j.get("state", {}).get("runningAtMs")
            or j.get("state", {}).get("queuedAtMs")
            or j.get("state", {}).get("autoDisabled")
        ):
            return "in-flight"
        text = p.get("message")
    else:
        if j.get("model") not in (None, "", "default-chat") or j.get("provider") not in (
            None,
            "",
            "custom",
        ):
            return "model-selection"
        ts = j.get("enabled_toolsets")
        if ts is not None and (
            not isinstance(ts, list) or any(t not in ("time", "memory", "web") for t in ts)
        ):
            return "tool-access"
        if j.get("skill") or j.get("skills"):
            return "skill-permissions"
        repeat = j.get("repeat")
        if repeat and (
            not isinstance(repeat, dict)
            or repeat.get("times") is not None
            and repeat.get("completed", 0) >= repeat["times"]
        ):
            return "repeat-finished"
        if j.get("state", "scheduled") != "scheduled":
            return "state-unknown"
        text = j.get("prompt")
    if not isinstance(text, str) or not text.strip():
        return "empty-message"
    text = rewrite(text, oc)
    if re.search(
        r"(?i)(?:\b(?:docker|podman|sudo|chmod|chown|bash|powershell|exec|curl|wget|ssh|webhook|discord|telegram|slack|sendmail|smtp|scp|terminal|shell|python[0-9.]*|(?<!/)node|kubectl|brew)\b|https?://|/var/run|/etc/|/root/|/proc/|/remote/|\.\./|发送|转发|发给|推送|执行命令|运行脚本|密钥|令牌)",
        text,
    ):
        return "command-or-outbound"
    if any(
        not p.startswith(str(root / "workspace") + "/") and p != str(root / "workspace")
        for p in re.findall(r"(?<![\w/])/(?:home|opt|mnt|usr|data)/[^\s]+", text)
    ):
        return "legacy-path"
    return None


def note_task(j, reason, report, review):
    if not reason:
        report["jobsEnabled"] += 1
        return
    report["jobsPaused"] += 1
    if reason == "originally-inactive":
        report["jobsKeptOff"] += 1
    else:
        report["jobsNeedsReview"] += 1
        review.append(dict(kind="job", id=j["id"], reason=reason))


def globally_stopped(old, src):
    flags = acl_env(src)
    cron = old.get("cron") or {}
    return (
        not isinstance(cron, dict)
        or cron.get("enabled", True) is not True
        or any(
            flags.get(k, "").strip().lower() in ("1", "true", "yes", "on")
            for k in ("OPENCLAW_SKIP_CRON", "HERMES_NO_CRON", "HERMES_DISABLE_CRON")
        )
    )


def oc_next(s, created):
    now = int(time.time() * 1000)
    kind = s.get("kind")
    if kind == "at":
        ts = stamp(s.get("at"))
        if ts and ts * 1000 > now:
            return int(ts * 1000)
    if kind == "every":
        ms = s.get("everyMs")
        anchor = s.get("anchorMs", created)
        if (
            type(ms) == int
            and 1000 <= ms <= 315576000000
            and type(anchor) == int
            and 0 <= anchor < 9007199254740991
        ):
            return anchor if anchor > now else anchor + ((now - anchor) // ms + 1) * ms
    if kind == "cron" and isinstance(s.get("expr"), str) and 0 < len(s["expr"]) <= 256:
        import subprocess

        js = """const {Cron}=require('croner');const s=JSON.parse(require('node:fs').readFileSync(0,'utf8'));const c=new Cron(s.expr,{timezone:s.tz||'UTC',paused:true});const d=c.nextRun();console.log(d?d.getTime():0)"""
        r = subprocess.run(
            ["node", "-e", js],
            input=json.dumps(s),
            text=True,
            capture_output=True,
            timeout=4,
            cwd="/app",
        )
        if not r.returncode and r.stdout.strip().isdigit() and int(r.stdout) > now:
            return int(r.stdout)
    return None


def hermes_next(j):
    from cron.jobs import compute_next_run

    s = j["schedule"]
    zone = j.get("timezone")
    if zone:
        from zoneinfo import ZoneInfo

        ZoneInfo(zone)
    kind = s.get("kind")
    if kind not in ("cron", "once", "interval"):
        return None
    if kind == "once" and j.get("last_run_at"):
        return None
    if kind == "interval":
        step = s.get("minutes")
        if type(step) != int or step < 1:
            return None
        upcoming = stamp(j.get("next_run_at"))
        if upcoming:
            if upcoming <= time.time():
                upcoming += ((time.time() - upcoming) // (60 * step) + 1) * 60 * step
            return datetime.datetime.fromtimestamp(upcoming, datetime.timezone.utc).isoformat()
    value = compute_next_run(s, timezone=zone)
    if (stamp(value) or 0) > time.time():
        return value
    return None


def decide(j, oc, root, stopped, active):
    try:
        reason = task_gate(j, oc, root)
        if not reason and stopped:
            reason = "scheduler-off"
        if not reason and j["id"] in active:
            reason = "unfinished-run"
        if reason:
            return reason, None
        nxt = oc_next(j["schedule"], j.get("createdAtMs")) if oc else hermes_next(j)
        if not nxt:
            return "invalid-or-past-schedule", None
        return None, nxt
    except Exception:
        return "incompatible-schedule-or-policy", None

def adapters(root, src, cfg, old, env, report, review, values=None):
    # Retain the private original even if an adapter cannot safely start.
    conf = cfg.setdefault('channels' if OC else 'platforms', {})
    flags, _, conflicts = accept_settings(src)
    for item in list(review):
        name = item.get('channel')
        if name not in ('slack','feishu','whatsapp') or 'path' not in item:
            continue
        path = root / item['path']
        backup = read_json(path)
        sources = backup.get('sources', [])
        prefix = name.upper()+'_'
        extra = {k:v for k,v in flags.items() if k.startswith(prefix)}
        backup.setdefault('credentials',{}).update(extra)
        put(path,backup)
        if len(sources)>1 or any(type(x)!=dict for x in sources):
            item['reason']='conflicting-source'
            continue
        source = sources[0] if sources else {}
        enabled = source.get('enabled', not OC and bool(env.get('SLACK_BOT_TOKEN' if name=='slack' else 'FEISHU_APP_ID')))
        backup['enabledBefore']=enabled
        put(path,backup)
        if name=='whatsapp':
            item['reason']='pairing-required'
            item['action']='Keep the old device linked. Pair the new client and verify its allowlist first.'
            if OC and set(source)<=set('enabled dmPolicy allowFrom groupPolicy'.split()) and source.get('dmPolicy')=='allowlist' and source.get('groupPolicy')=='disabled':
                ids=source.get('allowFrom')
                if isinstance(ids,list) and ids and all(isinstance(v,str) and re.fullmatch(r'\+[1-9][0-9]{6,14}',v) for v in ids):
                    backup['reviewedPolicy']=dict(enabled=False,dmPolicy='allowlist',groupPolicy='disabled',allowFrom=ids)
                    put(path,backup)
            continue
        policy = old.get('plugins',{})
        if (type(enabled)!=bool or source.get('accounts') or policy.get('enabled') is False or
            policy.get('deny') or policy.get('allow') or (policy.get('entries',{}).get(name) or {}).get('enabled') is False
            or old.get('commands',{}).get('allowFrom') or old.get('gateway',{}).get('profiles')):
            item['reason']='adapter-policy'
            continue
        slack=name=='slack'
        names = {'botToken':'SLACK_BOT_TOKEN','appToken':'SLACK_APP_TOKEN'} if slack else {'appId':'FEISHU_APP_ID','appSecret':'FEISHU_APP_SECRET'}
        safe = {'enabled':enabled}
        scope = set(names)|{'enabled','dmPolicy','allowFrom','groupPolicy','mode' if slack else 'connectionMode'}
        if (set(source)-scope if OC else set(source)-{'enabled','token'}):
            item['reason']='adapter-settings'
            continue
        for k, e in names.items():
            v=source.get(k,source.get('token') if not OC and k=='botToken' and source.get('token') else env.get(e))
            if not key_ok(v) or (env.get(e) and env[e]!=v) or not re.fullmatch(r'[A-Za-z0-9._-]{5,512}',v):
                break
            safe[k]=v
        if not set(names)<=set(safe) or (slack and not (safe['botToken'].startswith('xoxb-') and safe['appToken'].startswith('xapp-'))) or (not slack and not safe['appId'].startswith('cli_')):
            item['reason']='missing-or-conflicting-credential'
            continue
        pattern=r'[UW][A-Z0-9]{8,32}' if slack else r'ou_[a-zA-Z0-9_-]{8,64}'
        if OC:
            ids=source.get('allowFrom')
            if source.get('dmPolicy')!='allowlist' or source.get('groupPolicy')!='disabled' or source.get('mode','socket')!='socket' or source.get('connectionMode','websocket')!='websocket':
                item['reason']='adapter-policy'
                continue
        else:
            ids=extra.get(prefix+'ALLOWED_USERS','').split(',')
            if (conflicts & {'GATEWAY_ALLOWED_USERS','GATEWAY_ALLOW_ALL_USERS'} or set(extra)-set(names.values())-{prefix+'ALLOWED_USERS'} or
                any(k.startswith('GATEWAY_') and v not in ('','false','0') for k,v in flags.items())
                or os.getenv('MIGRATE_GATEWAY_ALLOWED_USERS')):
                item['reason']='adapter-policy'
                continue
        if not isinstance(ids,list) or not ids or not all(isinstance(x,str) and re.fullmatch(pattern,x) for x in ids):
            item['reason']='recipient-policy'
            continue
        if OC:
            safe.update(dmPolicy='allowlist',groupPolicy='disabled',allowFrom=ids)
            if slack:safe['mode']='socket'
            else:safe['connectionMode']='websocket'
            if not install_adapter(root,name):
                item['reason']='plugin-unavailable'
                continue
            conf[name]=safe
        else:
            ready = hermes_adapter(name) if slack else install_feishu(root,cfg,old)
            if not ready:
                item['reason']='plugin-unavailable'
                continue
            if not slack:
                report['feishuInstalled'] += 1
            conf[name]={'enabled':enabled}
            if slack:
                conf[name]['token']=safe['botToken']
            values.append(prefix+'ALLOWED_USERS='+','.join(ids)+'\n')
            # Environment tokens can enable adapters despite an explicit off switch.
            if enabled:
                for k,e in names.items():
                    values.append(e+'='+safe[k]+'\n')
        report['channelsEnabled' if enabled else 'channelsDisabled']+=1
        report['channelsReview']-=1
        review.remove(item)


def install_adapter(root,name):
    # Test only pinned packages on an empty, isolated installation.
    import subprocess
    if name not in ('slack','feishu'):
        return False
    if (P('/app/dist/extensions')/name/'index.js').is_file():
        return True
    prefix=root/'npm/projects'
    def present():
        return any(p.is_file() and p.resolve().is_relative_to(prefix.resolve()) and
                   read_json(p).get('version')=='2026.12.13' for p in prefix.glob('*/node_modules/@openclaw/'+name+'/package.json'))
    if present():
        return True
    e=dict(PATH=os.getenv('PATH',''),HOME='/home/node',OPENCLAW_STATE_DIR=str(root),
           OPENCLAW_CONFIG_PATH=str(root/'openclaw.json'),OPENCLAW_SKIP_CHANNELS='1',
           OPENCLAW_SKIP_CRON='1',XDG_CACHE_HOME='/tmp/cache',npm_config_cache='/tmp/agent-cache/npm')
    try:
        rc=subprocess.run(['node','/app/openclaw.mjs','plugins','install','--no-enable','--pin',
                           'npm:@openclaw/'+name+'@2026.12.13'],env=e,cwd='/app',stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=115)
        print('Adapter',name,rc.returncode,present(),flush=True)
        return rc.returncode==0 and present()
    except (OSError,subprocess.TimeoutExpired):
        return False


def install_feishu(root, cfg, old):
    """Use the official Hermes installer with the new profile's persistent environment."""
    import subprocess
    preferences = old.get("plugins") or {}
    if ("feishu" in (preferences.get("disabled") or []) or
        (old.get("security") or {}).get("allow_lazy_installs") is False):
        return False
    plugin = root / "plugins" / "feishu"
    if plugin.is_symlink() or (root / "plugins").is_symlink():
        return False
    code = """
import sys, os
sys.path.insert(0, '/opt/hermes')
from pathlib import Path
from hermes_cli.plugin_catalog import get_live_catalog_entry
from hermes_cli.left_core_migration.migrate import _install_into
home = Path(os.environ['HERMES_HOME'])
entry = get_live_catalog_entry('feishu')
if not entry or entry.tier != 'official' or entry.repo != 'https://github.com/NousResearch/hermes-official-plugins' or entry.subdir != 'feishu':
    raise SystemExit(2)
result = _install_into(home, consent=True)('feishu')
if not result.get('ok') or not result.get('enabled'):
    raise SystemExit(3)
"""
    env=dict(PATH=os.getenv("PATH",""), HOME=str(root), HERMES_HOME=str(root),
             GIT_TERMINAL_PROMPT="0", XDG_CACHE_HOME="/tmp/cache", PYTHONDONTWRITEBYTECODE="1")
    try:
        run=subprocess.run([sys.executable,"-IB","-c",code],cwd="/opt/hermes",env=env,
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=210)
        print("Hermes Feishu installer exit",run.returncode,flush=True)
        if run.returncode:
            return False
        meta=read_json(plugin / ".hermes-catalog.json")
        if (meta.get('tier')!='official' or meta.get('catalog_name')!='feishu' or
            meta.get('repo')!='https://github.com/NousResearch/hermes-official-plugins' or
            not (plugin/'plugin.yaml').is_file()):
            return False
        opts=cfg.setdefault('plugins',{})
        if 'feishu' in opts.get('disabled',[]):
            return False
        enabled=opts.setdefault('enabled',[])
        if 'feishu' not in enabled:
            enabled.append('feishu')
        return True
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return False


def hermes_adapter(name):
    import importlib.util
    from gateway.config import Platform
    return name in {p.value for p in Platform} and importlib.util.find_spec('slack_bolt' if name=='slack' else 'lark_oapi') is not None



def model_options(root, old, cfg, report, review):
    # Restoring model choices must not replace the destination's Router URL or key.
    def optional(raw, field, dst, lo, hi):
        value = raw.get(field)
        if type(value) is int and lo <= value <= hi:
            dst[field] = value

    def name_ok(name):
        return isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]{0,160}", name)

    missing = []
    if OC:
        providers = cfg['models']['providers']
        allowed = {'olares/default-chat'}
        for name, raw in old.get('models', {}).get('providers', {}).items():
            if name in ('olares', 'router'):
                continue
            if name not in providers or not isinstance(raw, dict):
                missing.append(name)
                continue
            orig = {m['id']:m for m in maps(*raw.get('models', [])) if name_ok(m.get('id'))}
            for dst in providers[name]['models']:
                model = dst['id']
                if model not in orig:
                    continue
                allowed.add(name+'/'+model)
                previous = orig[model]
                optional(previous, 'contextWindow', dst, 1024, 10000000)
                optional(previous, 'maxTokens', dst, 1, dst.get('contextWindow', 1000000))
                if type(previous.get('reasoning')) is bool:
                    dst['reasoning'] = previous['reasoning']
                modalities = previous.get('input')
                if isinstance(modalities, list) and modalities and all(v in ('text','image') for v in modalities):
                    dst['input'] = list(dict.fromkeys(modalities))
        prior = old.get('agents', {}).get('defaults', {})
        dest = cfg['agents']['defaults']
        legacy_model = prior.get('model')
        ids = list(prior.get('models',{})) if isinstance(prior.get('models'),dict) else []
        if isinstance(legacy_model,str): ids.append(legacy_model)
        if isinstance(legacy_model,dict): ids.append(legacy_model.get('primary'))
        for entry in ids:
            if isinstance(entry,str) and re.fullmatch(r'(?:openai|openai-codex|anthropic)/[A-Za-z0-9_.-]{1,128}',entry):
                allowed.add(entry)
        chosen = prior.get('model')
        if isinstance(chosen, str):
            chosen = {'primary': chosen}
        if isinstance(chosen, dict):
            primary = chosen.get('primary')
            if name_ok(primary) and primary in allowed:
                dest['model']['primary'] = primary
                report['modelDefault'] += 1
            elif primary:
                missing.append('primary')
            fb = chosen.get('fallbacks', [])
            if isinstance(fb, list):
                # Do not start sending requests to an extra provider on failures
                # unless the original primary and the entire chain are valid.
                if fb and primary in allowed and all(name_ok(x) and x in allowed for x in fb):
                    dest['model']['fallbacks'] = fb
                elif fb:
                    missing.append('fallbacks')
        aliases = prior.get('models')
        if isinstance(aliases, dict) and set(aliases).issubset(allowed):
            result = {}
            for k, d in aliases.items():
                result[k] = {'alias':d['alias']} if isinstance(d,dict) and ident(d.get('alias')) else {}
            if result and report['modelDefault']:
                result.setdefault(dest['model']['primary'],{})
                dest['models'] = result
            elif result:
                missing.append('aliases')
    else:
        sources = {k:v for k,v in (old.get('providers') or {}).items() if isinstance(v,dict)}
        for item in maps(*old.get('custom_providers', [])):
            if ident(item.get('name')):
                sources.setdefault(item['name'],item)
        by_name = {v['name']:v for v in cfg.get('custom_providers', []) if v.get('api_key')}
        for name, src in sources.items():
            if name not in by_name:
                if name not in ('olares','router'):
                    missing.append(name)
                continue
            dst = by_name[name]
            optional(src, 'context_length', dst, 1024, 10000000)
            if src.get('api_mode') in ('chat_completions', 'responses', 'anthropic_messages'):
                dst['api_mode'] = src['api_mode']
        selected = old.get('model')
        if isinstance(selected, dict):
            model = selected.get('default')
            url = selected.get('base_url')
            key = selected.get('api_key')
            if key == 'olares' and model == 'default-chat':
                report['modelDefault'] += 1
            elif (selected.get('provider') == 'custom' and name_ok(model)
                  and endpoint(url) and key_ok(key) and selected.get('api_mode', 'chat_completions') in
                  ('chat_completions', 'responses', 'anthropic_messages')):
                cfg['model'] = fields(selected,'default provider base_url api_key api_mode')
                optional(selected,'context_length',cfg['model'],1024,10000000)
                report['modelDefault'] += 1
            elif name_ok(model) and selected.get('provider') in ('anthropic','openai-codex','openai') and not url:
                cfg['model'] = fields(selected,'default provider')
                optional(selected,'context_length',cfg['model'],1024,10000000)
                report['modelDefault'] += 1
            elif model:
                missing.append('default')
    if missing:
        # Private review copy, never include secrets in the Files result.
        saved = fields(old, 'models' if OC else 'model providers custom_providers')
        if OC:
            saved['choices'] = fields(prior,'model models')
        put(root / '.migration-review/models.json',saved)
        report['modelReview'] += len(missing)
        review.append(dict(kind='setting',setting='models',reason='check-private-models-copy'))



OC = False


def hermes_auth(root, src, report):
    from hermes_cli.auth import AUTH_STORE_VERSION

    old = read_json(src / "auth.json")
    pool = {}
    providers = {}

    def current(provider, d):
        expiry = d.get("expires_at_ms") or d.get("expires_at")
        if expiry is None and provider == "openai-codex":
            # Match Hermes' native format. This is an expiry hint only.
            from hermes_cli.auth_codex import _decode_jwt_claims
            try:
                expiry = _decode_jwt_claims(d["access_token"]).get("exp")
            except (ValueError, TypeError, AttributeError, OverflowError):
                return False
        return valid_until(expiry)

    def compatible(provider, d):
        return (
            provider in ("openai-codex", "anthropic", "nous", "google-gemini-cli", "xai-oauth")
            and all(key_ok(d.get(n)) for n in ("access_token", "refresh_token"))
            and current(provider, d)
        )

    for name, entries in (old.get("credential_pool") or {}).items():
        if not ident(name) or not isinstance(entries, list):
            continue
        for d in maps(*entries):
            if (
                d.get("auth_type") == "api_key"
                and key_ok(d.get("access_token"))
                or d.get("auth_type") == "oauth"
                and compatible(name, d)
            ) and (not d.get("base_url") or endpoint(d["base_url"])):
                cred = fields(d, "id label auth_type priority access_token base_url")
                if d["auth_type"] == "oauth":
                    cred.update(fields(d, "refresh_token expires_at expires_at_ms last_refresh"))
                cred.update(source="manual")
                pool.setdefault(name, []).append(cred)
                report["authImported"] += 1
            else:
                report["authSkipped"] += 1
    for name, d in (old.get("providers") or {}).items():
        if type(d) != dict:
            continue
        t = d.get("tokens", d)
        if isinstance(t, dict) and compatible(name, t):
            clean = fields(
                t, "access_token refresh_token expires_at expires_at_ms token_type scope"
            )
            providers[name] = dict(tokens=clean) if "tokens" in d else clean
            if name == 'openai-codex' and "tokens" in d:
                providers[name]["auth_mode"] = "chatgpt"
                if stamp(d.get("last_refresh")):
                    providers[name]["last_refresh"] = d["last_refresh"]
            report["authImported"] += 1
        else:
            report["authSkipped"] += 1
    if providers or pool:
        put(
            root / "auth.json",
            dict(version=AUTH_STORE_VERSION, providers=providers, credential_pool=pool),
        )


def hermes_jobs(root, src, meta, report, review, stopped=False):
    old = read_json(src / "cron/jobs.json")
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    jobs = []
    ids = set()
    active = {
        r.get("job_id")
        for r in meta["history"]
        if r.get("status") in ("running", "claimed") or r.get("handoff_pending")
    }
    enabled = set()
    for j in old if type(old) == list else old.get("jobs", []):
        if (
            type(j) != dict
            or not ident(j.get("id"))
            or j.get("id") in ids
            or not isinstance(j.get("schedule"), dict)
            or j.get("no_agent")
            or j.get("script")
            or not (j.get("prompt") or j.get("skill") or j.get("skills"))
        ):
            reject_job(root, j, review, report)
            continue
        ids.add(j["id"])
        job = fields(
            j,
            "id name prompt skills skill schedule repeat schedule_display created_at last_run_at last_status last_error timezone model provider",
        )
        job.update(
            enabled=False,
            state="paused",
            paused_at=now,
            paused_reason="Migrated. Check paths and delivery before resuming.",
            next_run_at=None,
            skip_missed_on_resume=True,
            deliver="local",
            origin=None,
        )
        if "prompt" in job:
            job["prompt"] = rewrite(job["prompt"], False)
        if j.get("workdir"):
            path = rewrite(j["workdir"], False)
            if (
                isinstance(path, str)
                and P(path).is_relative_to(root / "workspace")
                and ".." not in P(path).parts
            ):
                job["workdir"] = path
            else:
                reject_job(root, j, review, report)
                continue
        if j.get("deliver", "local") != "local" or j.get("origin") or j.get("failure_deliver"):
            put(
                root / ".migration-review/delivery" / (j["id"] + ".json"),
                fields(j, "deliver origin failure_deliver"),
            )
            report["deliveryReview"] += 1
        reason, nxt = decide(j, False, root, stopped, active)
        if not reason and job.get("workdir") and not P(job["workdir"]).is_dir():
            reason = "missing-workdir"
        if not reason:
            job.update(
                enabled=True, state="scheduled", next_run_at=nxt, paused_at=None, paused_reason=None
            )
            job.pop("skip_missed_on_resume", None)
            job["enabled_toolsets"] = j.get("enabled_toolsets") or []
            enabled.add(job["id"])
        else:
            job["paused_reason"] = "Migration: " + reason
            if reason == "originally-inactive" and j.get("state") in ("completed", "cancelled"):
                job["state"] = j["state"]
        note_task(j, reason, report, review)
        jobs.append(job)
    if jobs:
        put(root / "cron/jobs.json", dict(jobs=jobs, updated_at=now))
        from cron.jobs import list_jobs

        if {j["id"] for j in list_jobs(False)} != enabled or len(list_jobs(True)) != len(jobs):
            raise ValueError("task state")
    if meta["history"]:
        from cron.executions import _connect

        with contextlib.closing(_connect()) as c, c:
            for row in meta["history"]:
                if row.get("status") not in (
                    "completed",
                    "failed",
                    "unknown",
                    "cancelled",
                    "missed",
                ) or not row.get("finished_at"):
                    report["historySkipped"] += 1
                    continue
                r = fields(row, "id job_id source status claimed_at started_at finished_at error")
                r.update(pid=0, process_id="migration", handoff_pending=0)
                c.execute("delete from executions where id=?", (r["id"],))
                insert_row(c, "executions", r)
                report["historyImported"] += 1
    history_files(root, src, report)


def hermes_providers(old):
    # Legacy save_config rewrites custom_providers to a mapping on restart.
    saved = old.get("providers")
    if isinstance(saved, dict):
        for key, d in saved.items():
            if not isinstance(d, dict) or not ident(key):
                continue
            url = d.get("base_url") or d.get("api")
            if not endpoint(url):
                continue
            model = d.get("default_model") or d.get("model")
            item = dict(name=key, base_url=url, api_key=d.get("api_key"))
            if isinstance(model, str) and model.strip():
                item["model"] = model
            yield item
    custom = old.get("custom_providers")
    if isinstance(custom, list):
        yield from maps(*custom)


def native(root, src, meta, report, review):
    old = {}
    if (src / "config.yaml").exists():
        from ruamel.yaml import YAML

        old = YAML(typ="safe", pure=True).load((src / "config.yaml").read_text("utf-8-sig")) or {}
    path = root / "config.yaml"
    cfg = read_json(path)
    env = environment(src / ".env")
    values = []
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        if not os.getenv("MIGRATE_" + key):
            continue
        if env.get(key) and env[key] != os.environ["MIGRATE_" + key]:
            review.append(dict(kind="setting", setting=key, reason="prefer-managed-secret"))
        env.pop(key, None)
        report["managedKeys"] += 1
    for key in (
        "API_SERVER_ENABLED",
        "HERMES_API_SERVER_KEY",
        "API_SERVER_CORS_ORIGINS",
        "API_SERVER_MODEL_NAME",
    ):
        if os.getenv("MIGRATE_" + key, "").lower() not in ("", "0", "false", "no", "off"):
            review.append(dict(kind="setting", setting=key, reason="retired-private-api"))
    for k, v in env.items():
        if k in API_KEYS and re.fullmatch(r"[a-zA-Z0-9_=.:+/~-]+", v):
            values.append(k + "=" + v + "\n")
            report["apiKeys"] += 1
    gateway = read_json(src / "gateway.json")
    gw = old.get("gateway") or {}
    channels(
        cfg,
        [gateway.get("platforms"), gw.get("platforms"), old.get("platforms"), gw],
        env,
        report,
        False,
        old,
        src,
        review,
        values,
    )
    pending_channels(
        root,
        [gateway.get("platforms"), gw.get("platforms"), old.get("platforms")],
        env,
        review,
        report,
    )
    adapters(root,src,cfg,old,env,report,review,values)
    if values:
        put(root / ".env", "".join(values), False)
    seen = set()
    for d in hermes_providers(old):
        if (
            not ident(d.get("name"))
            or d["name"].lower() in seen
            or not endpoint(d.get("base_url"))
            or not key_ok(d.get("api_key"))
        ):
            continue
        seen.add(d["name"].lower())
        cfg.setdefault("custom_providers", []).append(fields(d, "name base_url api_key model"))
        report["providers"] += 1
    model_options(root,old,cfg,report,review)
    put(path, cfg)
    hermes_auth(root, src, report)
    hermes_jobs(root, src, meta, report, review, globally_stopped(old, src))


"""Migrate the staged session DB with this exact Hermes runtime. Don't start tools."""
import os, sys, json, tempfile, sqlite3, contextlib, shutil
from pathlib import Path

base = Path("/opt/data")
live = base / "live"
if not live.is_dir() or live.is_symlink():
    raise SystemExit("Profile unavailable. Check migration/result.json and restart the app.")
marker = live / ".offline-id"



# Only data files from a verified import are exposed to SSH. Never mount the
# private profile, the transfer inbox or a user-selected host path in the sandbox.
VIEW = Path("/published")
DOCUMENTS = frozenset(
    ".csv .tsv .txt .md .pdf .json .jsonl .xlsx .xls .ods .doc .docx .ppt .pptx "
    ".rtf .odt .parquet .png .jpg .jpeg .gif .webp .mp3 .wav .ogg .mp4 .webm".split()
)


def hide_import():
    dest = VIEW / "live"
    if dest.is_symlink():
        raise ValueError("unsafe file view")
    if dest.exists():
        if not (dest / ".id").is_file():
            raise ValueError("unmanaged import view")
        shutil.rmtree(dest)


def link_chat_attachments(view):
    # Old @file:attachments/... chips resolve against the migrated session cwd.
    # Keep the real workspace, chat history and attachment bytes untouched.
    uploads = view / "attachments"
    if uploads.is_symlink() or not uploads.is_dir():
        return
    workspace = view / "workspace"
    if workspace.is_symlink():
        raise ValueError("unsafe workspace in file view")
    workspace.mkdir(exist_ok=True)
    workspace.chmod(0o755)
    link = workspace / "attachments"
    if not link.exists() and not link.is_symlink():
        link.symlink_to("../attachments")


def project_files(code):
    if not re.fullmatch("[0-9a-f]{64}", code):
        raise ValueError("invalid import id")
    dest = VIEW / "live"
    if dest.is_symlink():
        raise ValueError("unsafe file view")
    if dest.is_dir() and (dest / ".id").is_file() and not (dest / ".id").is_symlink():
        if (dest / ".id").read_text() == code:
            # Upgrade a 1.0.6 snapshot in place, without replaying the import.
            link_chat_attachments(dest)
            return
    for old in VIEW.glob(".partial-*"):
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
    with tempfile.TemporaryDirectory(dir=VIEW, prefix=".partial-") as temp:
        stage = Path(temp)
        size = count = 0
        for folder in ("workspace", "attachments"):
            src = live / folder
            if src.is_symlink():
                raise ValueError("unsafe import directory")
            if not src.is_dir():
                continue
            for path in src.rglob("*"):
                rel = path.relative_to(live)
                if any(part.startswith(".") or part.lower() in (
                    "skills", "credentials", "secrets", "node_modules", "venv",
                    "auth.json", "tokens.json", "openclaw.json", "vault.json.enc",
                ) for part in rel.parts):
                    continue
                if path.suffix.lower() not in DOCUMENTS:
                    continue
                st = path.lstat()
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    continue
                count += 1
                size += st.st_size
                if count > 100000 or size > 5 * 1024**3:
                    raise ValueError("file view too large")
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as src_file:
                    with target.open("xb") as out:
                        shutil.copyfileobj(src_file, out, 1024 * 1024)
                target.chmod(0o444)
        for path in stage.rglob("*"):
            if path.is_dir():
                path.chmod(0o755)
        link_chat_attachments(stage)
        (stage / ".id").write_text(code)
        stage.chmod(0o755)
        # A previous chart recorded absolute /opt/data/... paths in history.
        for folder in ("workspace", "attachments"):
            link = VIEW / folder
            target = "live/" + folder
            if not link.is_symlink():
                link.symlink_to(target)
            elif os.readlink(link) != target:
                raise ValueError("unexpected import alias")
        hide_import()
        stage.rename(dest)
    print("Published read-only imported documents", count)



def upgrade_ssh_defaults():
    # Older charts set both options in a runtime source patch.
    # Preserve explicit choices and leave unrelated terminal backends alone.
    from ruamel.yaml import YAML

    cfg = live / "config.yaml"
    if cfg.is_symlink() or not cfg.is_file():
        raise ValueError("invalid Hermes config")
    y = YAML(typ="safe", pure=True)
    data = y.load(cfg.read_text())
    term = data.get("terminal", {}) if isinstance(data, dict) else {}
    if (
        not isinstance(term, dict)
        or term.get("backend") != "ssh"
        or term.get("ssh_host") != "sandbox"
    ):
        return
    missing = [k for k in ("ssh_sync_files", "ssh_passthrough_env") if k not in term]
    if not missing:
        return
    try:
        doc = json.loads(cfg.read_text())
    except json.JSONDecodeError:
        # Round-trip YAML to keep comments and user settings.
        y = YAML()
        doc = y.load(cfg.read_text())
        as_json = False
    else:
        as_json = True
    for k in missing:
        doc["terminal"][k] = False
    with tempfile.NamedTemporaryFile("w", dir=live, delete=False) as f:
        if as_json:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        else:
            y.dump(doc, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, cfg)


upgrade_ssh_defaults()
if not marker.is_file():
    hide_import()
    raise SystemExit()
assert (base / "previous").is_dir() and not (base / "rolled-back").exists()
os.umask(0o077)


def publish(status, **details):
    with tempfile.NamedTemporaryFile("w", dir="/inbox", delete=False) as f:
        json.dump(dict(status=status, **details), f, sort_keys=True)
        os.fchmod(f.fileno(), 0o644)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, "/inbox/result.json")


details = json.loads((live / ".migration.json").read_text())
if details["id"] != (live / ".offline-id").read_text():
    raise ValueError("migration id mismatch")
if (live / ".verified").exists():
    project_files(details["id"])
    if (live / ".transfer").exists():
        shutil.rmtree(live / ".transfer")
    publish("IMPORTED", **details)
    raise SystemExit()
os.environ.update(HOME=str(live), HERMES_HOME=str(live), XDG_CACHE_HOME="/tmp/cache")
sys.path.insert(0, "/opt/hermes")


def stats():
    with contextlib.closing(
        sqlite3.connect((live / "state.db").as_uri() + "?mode=ro", uri=True)
    ) as c:
        if c.execute("pragma quick_check").fetchall() != [("ok",)]:
            raise ValueError("integrity")
        return [
            c.execute("select count(*) from " + t).fetchone()[0] for t in ("sessions", "messages")
        ]


def reject_candidate(exc):
    # No main container has started. Preserve one failed candidate for inspection.
    # Only a new Pod can re-read the immutable original. An init-container retry
    # alone must never publish a blank profile or re-apply partially restored tasks.
    failed = base / "rejected"
    recovery = "inspect"
    if not (live / ".verified").exists() and not failed.exists() and not failed.is_symlink():
        try:
            live.rename(failed)
            recovery = "restart-pod"
        except OSError:
            pass
    publish(
        "REJECTED", phase="native", reason=type(exc).__name__, recovery=recovery, id=details["id"]
    )
    raise SystemExit("Native migration check failed: " + type(exc).__name__)


try:
    (live / ".validating").touch(exist_ok=False)
except OSError as exc:
    reject_candidate(exc)

try:
    uploads = live / "workspace/olares-attachment-transfer"
    if uploads.is_dir():
        if uploads.is_symlink() or (live / "attachments").is_symlink():
            raise ValueError("unsafe upload directory")
        uploads.rename(live / "attachments")
    restore_assets(live, details)
    if (live / "state.db").exists():
        before = stats()
        config = json.dumps(
            {
                k: v
                for k, v in json.loads((live / "config.yaml").read_text()).items()
                if k not in ("custom_providers", "platforms")
            }
        )
        with contextlib.closing(sqlite3.connect(live / "state.db")) as conn:
            conn.execute("pragma trusted_schema=off")
            for key, val in conn.execute(
                "select key,value from state_meta where key glob 'gateway.local_policy.v1:*'"
            ).fetchall():
                item = json.loads(val)
                item["policy"]["config_json"] = config
                from gateway.session_policy import restore_policy

                restore_policy(item["policy"])
                conn.execute("update state_meta set value=? where key=?", (json.dumps(item), key))
            conn.commit()
        from persistence_assembly import open_persistence, profile_scope

        db = open_persistence(profile_scope(), eager=True)
        db.close()
        if before != stats():
            raise ValueError("history changed")
        print("PASS Hermes native DB migration", before)

    if (live / ".transfer").exists():
        shutil.rmtree(live / ".transfer")
    project_files(details["id"])
    (live / ".verified").write_text("ok")
    (live / ".validating").unlink(missing_ok=True)
    publish("IMPORTED", **details)
    print("Verified", json.dumps(details, sort_keys=True), flush=True)
except Exception as exc:
    if (live / ".verified").exists():
        raise
    reject_candidate(exc)
