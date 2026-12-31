#!/usr/bin/env python3
"""Prepare the Edge0-145B Q3_K pack for edge0-strata (Edge0's Strata fork), then exec serve/server.py.

The pack is a folder (model.json + *.bin + *.gguf + mtp/ + tokenizer/ + scales/) that llm-init downloaded
whole into the shared Hugging Face cache. This script links that snapshot into a pack directory under
/data, applies ENGINE_ARGS over the pack's own arguments, and starts the fork's server on it.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

PACK_REPO = 'Edge0/Edge0-145B-q3k'
PACK_REVISION = '7f199dec2c07b87cb0ebb0762d917e2e7f0d7bcd'
PACK_NAME = 'Edge0-145B-q3k'
PACK_MODEL_NAME = 'edge0-145b-q3k'

# Files and folders the engine needs from the snapshot (the rest: assets, README, docs).
REQUIRED_FILES = [
    'model.json', 'dense.bin', 'experts.bin', 'latent_dense_q8.bin', 'ple-fp8.gguf',
    'model-skeleton.gguf', 'profile.bin', 'labels.bin', 'index.txt', 'native_experts.txt',
]
REQUIRED_DIRS = ['mtp', 'tokenizer']
SKIP_NAMES = {'assets', '.gitattributes', 'README.md', 'LICENSE', 'NOTICE', 'release-scope.json',
              'start.sh', 'model-bench.json', 'third-party'}

# Flags the engine takes a value for; ENGINE_ARGS may override the pack model.json's values.
VALUE_FLAGS = {
    '--max-context', '--ctx', '--context', '--vram-reserve-mib', '--expert-cache', '--resident-budget-gib',
    '--prefill', '--spec', '--spec-min-p', '--kv', '--kv-resident', '--pool-workers', '--parallel',
    '--batch', '--slots', '--mtp-q4', '--conversation-cache-mib', '--ple-io', '--pcie-mode', '--pcie-frac',
    '--expert-profile', '--threads', '--batch-size', '--ubatch-size',
}
BOOL_FLAGS = {'--mmap-experts', '--resident-experts', '--resident-pin', '--selfcheck'}


def resolve_strata_root(env=None):
    env = os.environ if env is None else env
    explicit = env.get('STRATA_ROOT', '').strip()
    app_base = Path(env.get('STRATA_APP', '/opt/strata'))
    candidates = []
    if explicit:
        p = Path(explicit)
        candidates.extend([p, p / 'terminal'])
    candidates.extend([app_base, app_base / 'terminal'])
    seen = set()
    for cand in candidates:
        key = str(cand)
        if key in seen:
            continue
        seen.add(key)
        if (cand / 'setup.py').is_file() and (cand / 'serve' / 'server.py').is_file():
            return cand
    raise FileNotFoundError(f'Could not locate edge0-strata setup.py + serve/server.py under {[str(c) for c in candidates]}')


def find_engine(root, env=None):
    env = os.environ if env is None else env
    for cand in (env.get('STRATA_ENGINE_EXE', ''), str(Path(root) / 'engine' / 'strata'),
                 str(Path(root) / 'strata'), str(Path(env.get('STRATA_APP', '/opt/strata')) / 'engine' / 'strata')):
        if cand and Path(cand).is_file() and os.access(cand, os.X_OK):
            return Path(cand)
    raise FileNotFoundError('edge0-strata engine binary not found (expected /opt/strata/engine/strata)')


def hub_candidates(model_path, env=None):
    env = os.environ if env is None else env
    hubs = []
    if env.get('HF_HUB_CACHE'):
        hubs.append(Path(env['HF_HUB_CACHE']))
    try:
        for parent in Path(model_path).resolve().parents:
            if parent.name == 'models--' + PACK_REPO.replace('/', '--'):
                hubs.append(parent.parent)
                break
    except OSError:
        pass
    return hubs


def resolve_source(model_path, env=None):
    """The pinned Edge0-145B-q3k snapshot folder: MODEL_PATH when it is that snapshot, else the pinned snapshot in the shared cache."""
    source = Path(model_path)
    if source.is_file():
        source = source.parent
    rel = Path('models--' + PACK_REPO.replace('/', '--')) / 'snapshots' / PACK_REVISION
    if source.name == PACK_REVISION and source.parent.parent.name == 'models--' + PACK_REPO.replace('/', '--'):
        return source
    for hub in hub_candidates(model_path, env):
        cand = hub / rel
        if cand.is_dir():
            return cand
    return source


def verify_snapshot(source):
    source = Path(source)
    if not source.is_dir():
        raise ValueError(f'Edge0 pack snapshot directory does not exist: {source}')
    missing = [n for n in REQUIRED_FILES if not (source / n).is_file()]
    missing += [d + '/' for d in REQUIRED_DIRS if not (source / d).is_dir()]
    if missing:
        raise ValueError(f'Incomplete Edge0-145B-q3k snapshot in {source}; missing: {missing}')
    cfg = json.loads((source / 'model.json').read_text(encoding='utf-8'))
    if cfg.get('model_name') != PACK_MODEL_NAME:
        raise ValueError(f"model.json model_name is {cfg.get('model_name')!r}, expected {PACK_MODEL_NAME!r}")
    return source


def link_pack(source, pack_dir):
    """Symlink every pack entry of the snapshot into pack_dir; prune stale links of a previous revision."""
    pack_dir.mkdir(parents=True, exist_ok=True)
    keep = set()
    for entry in sorted(source.iterdir()):
        name = entry.name
        if name in SKIP_NAMES or name.endswith('.md'):
            continue
        link = pack_dir / name
        target = entry.resolve()
        if link.is_symlink() and link.resolve() == target:
            keep.add(name)
            continue
        if link.is_symlink() or link.is_file():
            link.unlink(missing_ok=True)
        elif link.is_dir():
            continue
        link.symlink_to(target, target_is_directory=entry.is_dir())
        keep.add(name)
    for existing in list(pack_dir.iterdir()):
        if existing.name not in keep and existing.is_symlink():
            existing.unlink(missing_ok=True)
    return pack_dir


def parse_engine_args(raw):
    """Split ENGINE_ARGS into flag/value pairs (shlex-like, no quotes)."""
    import shlex
    return shlex.split(raw or '')


def apply_overrides(args, tokens):
    """Replace the pack model.json's value for a flag ENGINE_ARGS names; append when the flag is new."""
    args = list(args)
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        flag, eq, inline = tok.partition('=')
        if flag in VALUE_FLAGS:
            if not eq:
                if i + 1 >= len(tokens):
                    raise ValueError(f'{flag} in ENGINE_ARGS requires a value')
                val = tokens[i + 1]
                i += 1
            else:
                val = inline
            if flag in ('--ctx', '--context'):
                flag = '--max-context'
            if flag in args:
                args[args.index(flag) + 1] = val
            else:
                args.extend([flag, val])
        elif flag in BOOL_FLAGS:
            if flag not in args:
                args.append(flag)
            if eq and inline.lower() in ('off', 'false', '0') and flag in args:
                args.remove(flag)
        else:
            args.append(tok)
        i += 1
    return args


def main():
    env = dict(os.environ)
    model_path = env.get('MODEL_PATH', '').strip()
    if not model_path:
        raise SystemExit('[edge0] MODEL_PATH is empty: llm-init did not finish the download')
    root = resolve_strata_root(env)
    engine = find_engine(root, env)
    source = verify_snapshot(resolve_source(model_path, env))
    data_base = Path(env.get('STRATA_DATA', '/data'))
    data_base.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(PACK_REVISION.encode('utf-8')).hexdigest()[:12]
    data = data_base / key
    pack_dir = link_pack(source, data / 'packs' / PACK_NAME)

    pack_cfg = json.loads((pack_dir / 'model.json').read_text(encoding='utf-8'))
    args = list(pack_cfg.get('args') or [])
    # the pack ships --pool-workers 24, which the engine itself flags as too many for a 24-thread
    # cgroup ("Recommended: --pool-workers 15 (or leave it out: the engine picks that by itself)").
    # Drop it; ENGINE_ARGS can still pin one.
    if '--pool-workers' in args and '--pool-workers' not in (env.get('ENGINE_ARGS') or ''):
        i = args.index('--pool-workers')
        del args[i:i + 2]
    args = apply_overrides(args, parse_engine_args(env.get('ENGINE_ARGS', '')))

    # Keep the pack model.json's relative env values as written (./labels.bin, ./experts.bin, ...):
    # the engine is started with cwd=pack_dir, and the snapshot's symlinks live there. Resolving
    # them would turn a pack path into a blobs/ path the engine then misplaces.
    pack_env = {str(k): str(v) for k, v in (pack_cfg.get('env') or {}).items()}

    port = env.get('STRATA_PORT', '8080').strip() or '8080'
    public = env.get('MODEL_NAME', '').strip() or PACK_MODEL_NAME
    cfg = {
        'exe': str(engine),
        'args': args,
        'cwd': str(pack_dir),
        'tokenizer': str(pack_dir / 'tokenizer'),
        'model_name': PACK_MODEL_NAME,
        'aliases': [public] if public != PACK_MODEL_NAME else [],
        'arch': str(pack_cfg.get('architecture') or 'qwen4exp'),
        'port': int(port),
        'parallel': 1,
        'lib_dirs': [str(engine.parent)],
        'log': str(data / 'engine.log'),
        'open_browser': False,
        'allowed_hosts': ['*'],
        'env': pack_env,
    }
    target = data / 'server.json'
    tmp = target.with_suffix('.tmp')
    tmp.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
    tmp.replace(target)
    print(f'[edge0] pack: {pack_dir} -> {source}', flush=True)
    print(f'[edge0] engine: {engine} (Edge0-145B Q3_K, context from args)', flush=True)
    print(f'[edge0] args: {" ".join(args)}', flush=True)
    os.chdir(root)
    os.execv(sys.executable, [
        sys.executable, str(root / 'serve' / 'server.py'),
        '--engine', 'strata', '--config', str(target),
        '--host', '0.0.0.0', '--port', port,
    ])


if __name__ == '__main__':
    main()
