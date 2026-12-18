#!/usr/bin/env python3
"""fix-disk-gate.py — one PR, seven Strata-family apps:
- requiredDisk: <model-download size> -> 1Gi  (honest installed steady state;
  Olares re-checks requiredDisk on EVERY resume, so an installed app with the
  model on disk was blocked from resuming by a one-time download reservation)
- new disk-guard initContainer in the llm-init pod fails fast+clearly when a
  fresh model download would not fit, so the old install-time protection moves
  into the download step instead of the resume gate.
- version bumps + upgradeDescription in root and all seven locale manifests.
"""
import re, sys, pathlib

ROOT = pathlib.Path('/data/workspace/apps-fork')

APPS = {
    'strataqwen38swift':       ('1.0.30', '1.0.32', 120),
    'strataqwen38iq3sv3':      ('0.0.35', '0.0.37', 120),
    'strataqwen38iq4xsv3':     ('0.0.11', '0.0.12', 120),
    'stratahy4flashsq64':      ('0.0.7',  '0.0.8',  160),
    'stratahy4flashsq96':      ('0.0.1',  '0.0.2',  160),
    'stratainkling2minisq20':  ('0.0.3',  '0.0.4',  24),
    'stratainkling2miniiq3s':  ('0.0.2',  '0.0.3',  16),
}

UPGRADE = {
    'en-US': ['The app could not be resumed with "Insufficient disk space" although the model had already been downloaded. Required storage now reflects the installed app; a new disk guard checks free space before a fresh model download and fails clearly in the Model Console instead of filling the disk.'],
    'de-DE': ['Die App ließ sich mit „Speicherplatz reicht nicht“ nicht fortsetzen, obwohl das Modell bereits heruntergeladen war. Der angegebene Speicherplatz spiegelt nun die installierte App; eine neue Prüfung kontrolliert vor einem erneuten Modell-Download den freien Speicher und bricht im Model Console sichtbar ab, statt den Datenträger zu füllen.'],
    'es-ES': ['La aplicación no podía reanudarse con «Espacio de disco insuficiente» aunque el modelo ya se había descargado. El almacenamiento requerido ahora refleja la aplicación instalada; una nueva comprobación verifica el espacio libre antes de descargar el modelo de nuevo y falla de forma clara en la Model Console en lugar de llenar el disco.'],
    'fr-FR': ['L’application ne pouvait pas reprendre avec « Espace disque insuffisant » alors que le modèle était déjà téléchargé. Le stockage requis reflète désormais l’application installée ; une nouvelle vérification contrôle l’espace libre avant tout nouveau téléchargement du modèle et échoue clairement dans la Model Console au lieu de saturer le disque.'],
    'it-IT': ['L’app non poteva essere ripresa con “Spazio su disco insufficiente” pur avendo il modello già scaricato. Lo spazio richiesto ora riflette l’app installata; un nuovo controllo verifica lo spazio libero prima di un nuovo download del modello e fallisce in modo chiaro nella Model Console invece di riempire il disco.'],
    'ja-JP': ['モデルのダウンロード完了後に「ディスク容量不足」で再開できない問題を修正しました。必要ストレージはインストール済みの状態を反映するようになり、新しいディスクガードがモデル再ダウンロード前に空き容量を確認し、ディスクを圧迫する代わりに Model Console で明確にエラーを表示します。'],
    'zh-CN': ['修复模型已下载后应用仍因“磁盘空间不足”无法恢复的问题：所需存储现反映已安装状态；新增磁盘守卫会在重新下载模型前检查可用空间，不足时在 Model Console 中明确报错，而不是写满磁盘。'],
}

GUARD = '''        # Disk guard: the one-time model download needs about %(gi)d GiB free
        # on the huggingface cache volume. metadata requiredDisk stays small so
        # resuming an installed app is never blocked by the one-time download
        # size; this guard fails fast and visibly (Model Console error + Retry)
        # when a fresh install or re-download would not fit.
        - name: disk-guard
          image: docker.io/beclab/aboveos-busybox:1.37.0
          command:
            - sh
            - -c
            - |
              avail_kb=$(df -k /cache/hf/hub | awk 'NR==2{print $4}')
              need_kb=$(( %(gi)d * 1048576 ))
              if [ "$avail_kb" -lt "$need_kb" ]; then
                echo "disk-guard: $((avail_kb/1048576)) GiB free under the app's huggingface cache, but a fresh model download needs about %(gi)d GiB. Free disk space and press Retry."
                exit 1
              fi
              echo "disk-guard: $((avail_kb/1048576)) GiB free, fresh model download needs about %(gi)d GiB"
          volumeMounts:
            - name: hf-cache
              mountPath: /cache/hf/hub
              readOnly: true
          resources:
            requests: {cpu: 10m, memory: 16Mi}
            limits: {cpu: 100m, memory: 64Mi}
          securityContext:
            runAsUser: 0
'''

def replace_version(text, old, new):
    pat = re.compile(r'(?m)^(\s*version:\s*)[\'"]?' + re.escape(old) + r'[\'"]?\s*$')
    text, n = pat.subn(lambda m: m.group(1) + new, text)
    return text, n

def replace_upgrade_block(lines, new_lines):
    out, i, done = [], 0, False
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith('upgradeDescription:'):
            out.append(line)
            i += 1
            # consume the old block: indented (>=4) or blank lines
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() == '':
                    i += 1
                    continue
                if len(nxt) - len(nxt.lstrip()) >= 4:
                    i += 1
                    continue
                break
            out.extend(new_lines)
            done = True
        else:
            out.append(line)
            i += 1
    return out, done

for app, (old_v, new_v, dl_gi) in APPS.items():
    d = ROOT / app
    # Chart.yaml
    p = d / 'Chart.yaml'
    t, n = replace_version(p.read_text(), old_v, new_v)
    assert n == 1, f'{p}: {n} version hits'
    p.write_text(t)

    # root manifest
    p = d / 'OlaresManifest.yaml'
    t, n = replace_version(p.read_text(), old_v, new_v)
    assert n == 1, f'{p}: {n} version hits'
    t, n = re.subn(r'(?m)^(\s*)requiredDisk: \d+Gi$', r'\g<1>requiredDisk: 1Gi', t)
    assert n == 1, f'{p}: {n} requiredDisk hits'
    if app == 'stratainkling2minisq20':
        t = t.replace('(requiredDisk 24Gi)',
                      '(disk-guard checks 24 GiB free before the download; requiredDisk stays 1Gi so resume is never re-gated)')
    lines = t.splitlines(keepends=True)
    lines, done = replace_upgrade_block(lines, ['    ' + x + '\n' for x in UPGRADE['en-US']])
    assert done, f'{p}: no upgradeDescription'
    p.write_text(''.join(lines))

    # i18n manifests
    for loc, texts in UPGRADE.items():
        p = d / 'i18n' / loc / 'OlaresManifest.yaml'
        t = p.read_text()
        t, n = replace_version(t, old_v, new_v)  # n may be 0 for locales without version
        lines = t.splitlines(keepends=True)
        lines, done = replace_upgrade_block(lines, ['    ' + x + '\n' for x in texts])
        assert done, f'{p}: no upgradeDescription'
        p.write_text(''.join(lines))

    # values.yaml
    p = d / 'values.yaml'
    t = p.read_text()
    if 'modelDownloadGi' not in t:
        if not t.endswith('\n'):
            t += '\n'
        t += ('\n# Free space the one-time model download needs (GiB). Enforced by the\n'
              '# disk-guard initContainer in the llm-init pod, NOT by requiredDisk\n'
              '# (Olares re-checks requiredDisk at every resume).\n'
              f'modelDownloadGi: {dl_gi}\n')
        p.write_text(t)

    # llm-init template: insert guard as second initContainer
    p = d / 'templates' / 'llm-init.yaml'
    t = p.read_text()
    if 'disk-guard' not in t:
        m = re.search(r'(?m)^      containers:$', t)
        assert m, f'{p}: no containers: anchor'
        t = t[:m.start()] + (GUARD % {'gi': dl_gi}) + t[m.start():]
        p.write_text(t)

    print(f'{app}: {old_v} -> {new_v}, download guard {dl_gi} GiB, requiredDisk 1Gi')
print('OK')
