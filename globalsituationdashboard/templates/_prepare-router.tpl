{{- define "worldmonitor.prepareRouter" -}}
const fs = require('node:fs');
const input = process.argv[1];
let source = fs.readFileSync(input, 'utf8');
function replaceOnce(before, after) {
  if (source.split(before).length !== 2) throw Error('Unexpected upstream source in ' + input + ': ' + before);
  source = source.replace(before, () => after);
}
if (input.endsWith('[rpc].js')) {
  // Avoid marking the local Router offline during short startup delays.
  replaceOnce('AbortSignal.timeout(PROBE_TIMEOUT_MS)',
    'AbortSignal.timeout(origin === process.env.OLLAMA_API_URL ? 5000 : PROBE_TIMEOUT_MS)');
  // Keep upstream translation, non-Router and truncation rules unchanged.
  replaceOnce('var SUMMARY_MAX_TOKENS = 100;', `
    function summaryBudget(provider, mode) {
      return provider === 'ollama' && mode !== 'translate' ? 512 : 100;
    }`);
  replaceOnce('maxTokens: SUMMARY_MAX_TOKENS,\n      fallbackIndex:', 'maxTokens: summaryBudget(p.provider, p.mode),\n      fallbackIndex:');
  if (source.split('SUMMARY_MAX_TOKENS').length !== 4) throw Error('Unexpected summary budget references');
  source = source.replaceAll('SUMMARY_MAX_TOKENS', 'summaryBudget(provider, mode)');
} else {
  // An unavailable model should not hold a title past the next 15-minute run.
  replaceOnce('const CLASSIFY_SKIP_TTL = 1800;', 'const CLASSIFY_SKIP_TTL = 600;');
  // One headline previously had only 40 tokens. Constrain the first
  // single-item call and allow a plain retry for engines without schemas.
  replaceOnce('max_tokens: titles.length * (options.maxTokensPerItem || 40),', `
    max_tokens: options.newsBatch ? Math.max(128, titles.length * 40) : titles.length * (options.maxTokensPerItem || 40),
    ...(options.structured && titles.length === 1 ? {
      response_format: {
        type: 'json_schema',
        json_schema: {
          name: 'headline_labels', strict: true,
          schema: {
            type: 'array',
            items: {
              type: 'object', additionalProperties: false, required: ['i', 'l', 'c'],
              properties: {
                i: {type: 'integer'},
                l: {type: 'string', enum: CLASSIFY_VALID_LEVELS},
                c: {type: 'string', enum: CLASSIFY_VALID_CATEGORIES}
              }
            }
          }
        }
      }
    } : {}),`);
  // The relay counts only new labels. Report cached rows separately and
  // retry missing story IDs once without changing alert or deduplication rules.
  const loop = 'for (let b = 0; b < askTitles.length; b += CLASSIFY_BATCH_SIZE) {';
  replaceOnce(loop, `
    let retryFailures = 0;
    let retried = 0;
    let recovered = 0;
    const batchSize = 24;
    for (let b = 0; b < askTitles.length; b += batchSize) {`);
  replaceOnce('const chunk = askTitles.slice(b, b + CLASSIFY_BATCH_SIZE);', 'const chunk = askTitles.slice(b, b + batchSize);');
  replaceOnce('const llmResult = await classifyFetchLlm(chunk);', `
    const labels = new Map();
    async function requestLabels(indices, structured) {
      const rows = await classifyFetchLlm(indices.map(i => chunk[i]), 200, { newsBatch: true, structured });
      if (!Array.isArray(rows)) return;
      for (const row of rows) {
        if (!Number.isInteger(row?.i) || row.i < 0 || row.i >= indices.length ||
            !CLASSIFY_VALID_LEVELS.includes(row.l) || !CLASSIFY_VALID_CATEGORIES.includes(row.c)) continue;
        const i = indices[row.i];
        if (!labels.has(i)) labels.set(i, { ...row, i });
      }
    }
    const ids = chunk.map((_, i) => i);
    await requestLabels(ids, true);
    if (labels.size < ids.length && retryFailures < 2) {
      const missing = ids.filter(i => !labels.has(i));
      const before = labels.size;
      retried += missing.length;
      if (!before) await new Promise(resolve => setTimeout(resolve, 2000 * (retryFailures + 1)));
      await requestLabels(missing, false);
      recovered += labels.size - before;
      if (labels.size === before) retryFailures++;
    }
    const llmResult = [...labels.values()];`);
  const cached = 'if (misses.length === 0) return { total: titleArr.length, classified: 0, skipped: 0, byCountry, staleReplay, unlabelled, digestBuildAt };';
  replaceOnce(cached, `
    const cachedLabels = parsedRows.filter(row => CLASSIFY_VALID_LEVELS.includes(row?.level)).length;
    const held = parsedRows.filter(row => row?.level === '_skip').length;
    console.log('[Coverage]', variant, 'titles', titleArr.length, 'cached', cachedLabels, 'held', held,
      'invalid', titleArr.length - cachedLabels - held - misses.length, 'misses', misses.length);
    ` + cached);
  const done = 'return { total: titleArr.length, classified, skipped, byCountry, staleReplay, unlabelled, digestBuildAt };';
  replaceOnce(done, `
    console.log('[Coverage]', variant, 'unique', askTitles.length, 'new', classified,
      'skipped', skipped, 'retried', retried, 'recovered', recovered);
    ` + done);
  replaceOnce('classified/titles:', 'new labels/total titles:');
}
fs.writeFileSync('/adapted/entry', source);
{{- end -}}
