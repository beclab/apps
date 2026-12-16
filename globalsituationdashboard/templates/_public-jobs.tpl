{{- define "worldmonitor.publicJobs" -}}
// The mixed-case Latvian monthly table endpoint returns HTTP 400.
// Keep the monthly measure code PCC010m and the upstream parser unchanged.
adapt('lib/food-prices-adapters/csblv', [
  ['/PCC/PCC010m', '/PCC/PCC010M']
]);

// WTO World Tariff Profiles publishes the same simple MFN averages as
// TP_A_0010/0160/0430. Only use complete, same-year observations.
async function readProfiles(year) {
  const r = await fetch('https://www.wto.org/english/res_e/statis_e/daily_update_e/tariff_profiles/TariffProfilesSummary_E.zip', {signal: AbortSignal.timeout(25000)});
  if (!r.ok) throw Error('WTO profiles HTTP ' + r.status);
  const chunks = [];
  let size = 0;
  for await (const chunk of r.body) {
    size += chunk.length;
    if (size > 1048576) throw Error('Oversized WTO profiles');
    chunks.push(chunk);
  }
  const x = await import('@e965/xlsx');
  const zip = x.CFB.read(Buffer.concat(chunks), {type:'buffer'});
  function table(kind, label) {
    const index = zip.FullPaths.findIndex(path => path.includes('/Summ_' + kind + '_EN_WTP') && path.endsWith('.xlsx'));
    const book = x.read(zip.FileIndex[index].content, {type:'buffer', sheetRows:350});
    const rows = x.utils.sheet_to_json(book.Sheets[book.SheetNames[0]], {header:1});
    if (rows[1]?.[1] !== label || rows[2]?.[2] !== 'Year of MFN applied tariff' ||
        rows[2]?.[4] !== 'Simple average' || rows[3]?.[5] !== 'MFN applied')
      throw Error('Unexpected WTO columns');
    const rates = new Map();
    for (const [code, name, period, , , raw] of rows.slice(5)) {
      if (!/^\d{3}$/.test(code) || !WTO_CODE_TO_ISO2[code] || !name?.trim() ||
          !Number.isInteger(period) || period < year - 3 || period > year ||
          !/^\d+(\.\d+)?$/.test(String(raw).trim()) || +raw > 100) continue;
      if (rates.has(code)) throw Error('Duplicate WTO reporter');
      rates.set(code, {ReportingEconomyCode:code, ReportingEconomy:name.trim(), Year:period, Value:+raw});
    }
    return rates;
  }
  const all = table('all', 'All products');
  const ag = table('ag', 'Agricultural products');
  const nonag = table('nonag', 'Non-agricultural products');
  const codes = [...all.keys()].filter(c => ag.get(c)?.Year === all.get(c).Year && nonag.get(c)?.Year === all.get(c).Year);
  if (codes.length < 100) throw Error('Insufficient WTO coverage');
  return {
    all: codes.map(c => ({...all.get(c), IndicatorCode:'TP_A_0010'})),
    ag: codes.map(c => ag.get(c)), nonag: codes.map(c => nonag.get(c)),
    reporters: codes.map(c => WTO_CODE_TO_ISO2[c])
  };
}
adapt('supply-chain-trade', [
  ['async function fetchTradeBarriers() {', 'let profileRequest;\n' + readProfiles.toString() + '\nasync function fetchTradeBarriers() {'],
  ['const allNonAgri = [];', `const allNonAgri = [];
  if (!process.env.WTO_API_KEY) {
    const p = await (profileRequest ??= readProfiles(currentYear));
    allAgri.push(p.ag);
    allNonAgri.push(p.nonag);
  }`],
  ['const allResults = [];', `const allResults = [];
  if (!process.env.WTO_API_KEY) {
    const p = await (profileRequest ??= readProfiles(currentYear));
    allResults.push(p.all);
  }`],
  ['const re = restrictions.status', `if (profileRequest && (barriers.status === 'rejected' || restrictions.status === 'rejected'))
    console.warn('WTO public profiles unavailable');
  const re = restrictions.status`],
  ...[['barriers', 'dateDistributed'], ['restrictions', 'notifiedAt']].flatMap(([field, date]) => [
    [date + ": year, sourceUrl: 'https://stats.wto.org'", date + ": year, sourceUrl: process.env.WTO_API_KEY ? 'https://stats.wto.org' : 'https://data.wto.org/dataset/wtp'"],
    ['return { ' + field + ', _reporterCountries: getReporterIso2(),',
     'return { ' + field + ', _reporterCountries: profileRequest ? (await profileRequest).reporters : getReporterIso2(),']
  ])
]);

// Use USDA's public PSD country files when the API key is absent. Each
// archive is downloaded once per run. Keep the upstream PSD parser and gates.
async function psdArchive(group, year) {
  const url = 'https://apps.fas.usda.gov/psdonline/downloads/psd_' + group + '_csv.zip';
  const r = await fetch(url, {signal: AbortSignal.timeout(45000)});
  if (!r.ok) throw Error('PSD archive HTTP ' + r.status);
  let size = 0;
  const chunks = [];
  for await (const chunk of r.body) {
    size += chunk.length;
    if (size > 8 * 1024 * 1024) throw Error('Oversized PSD archive');
    chunks.push(chunk);
  }
  const x = await import('@e965/xlsx');
  const zip = x.CFB.read(Buffer.concat(chunks), {type:'buffer'});
  const file = x.CFB.find(zip, 'psd_' + group + '.csv');
  const lines = file.content.toString('utf8').split(/\r?\n/);
  if (lines[0] !== 'Commodity_Code,Commodity_Description,Country_Code,Country_Name,Market_Year,Calendar_Year,Month,Attribute_ID,Attribute_Description,Unit_ID,Unit_Description,Value')
    throw Error('Unexpected PSD columns');
  // Discard historical rows before parsing, including quoted names with commas.
  // The first probe fills the group cache for all three upstream marketing years.
  const years = [year, year - 1, year - 2].map(y => ',' + y + ',');
  const recent = lines.filter(line => years.some(token => line.includes(token)));
  const result = Papa.parse(recent.join('\n'), {delimiter:','});
  if (result.errors.length) throw Error('Invalid PSD CSV');
  return result.data;
}
async function publicPsd(code, year) {
  const group = ['2222000','4243000'].includes(code) ? 'oilseeds' : 'grains_pulses';
  const table = await (archives[group] ??= psdArchive(group, year));
  const rows = [], sums = new Map(), seen = new Set(), reporters = new Set();
  for (const [id, , country, , market, calendar, month, attr, , unit, , value] of table) {
    if (id !== code || +market !== year || ![20,28,57,86,88,125,176,178].includes(+attr)) continue;
    const key = country + ':' + attr;
    if (!/^[A-Z][A-Z0-9]$/.test(country) || seen.has(key) || +unit !== 8 ||
        !/^\d+(\.\d+)?$/.test(value) || !/^\d{4}$/.test(calendar) || !(+month >= 1 && +month <= 12))
      throw Error('Invalid PSD observation');
    seen.add(key);
    reporters.add(country);
    rows.push({countryCode:country, commodityCode:code, marketYear:year, calendarYear:+calendar,
      month:+month, attributeId:+attr, unitId:8, value:+value});
    sums.set(+attr, (sums.get(+attr) || 0) + Number(value));
  }
  if (!rows.length) return {rows};
  if (reporters.size < 50 || rows.length !== reporters.size * 8 ||
      rows.some(r => r.calendarYear !== rows[0].calendarYear || r.month !== rows[0].month))
    throw Error('Incomplete or mixed PSD release');
  // Bulk files contain disjoint reporting areas (including the EU), no world row.
  for (const [attributeId, value] of sums) rows.push({...rows[0], countryCode:'00', attributeId, value});
  return {rows};
}
function labelPsdWorld(snapshot, apiKey) {
  const world = snapshot[FOOD_STOCKS_WORLD_KEY];
  if (world) world.aggregationMethod = apiKey ? 'usda-world' : 'sum-of-reporting-areas';
}
adapt('food-stocks', [
  ["if (!apiKey) throw new Error('USDA_FAS_PSD_API_KEY is required');", ''],
  ["if (!apiKey) throw new Error('USDA_FAS_PSD_API_KEY is required for PSD ingestion');",
    'if (!apiKey) return publicPsd(commodity.code, year);'],
  ['function resolvePsdApiKey(explicit) {', 'const archives = {};\n' + psdArchive + '\n' + publicPsd + '\n' + labelPsdWorld + '\nfunction resolvePsdApiKey(explicit) {'],
  ['const snapshot = assembleFoodStocksSnapshot(allRecords);',
   'const snapshot = assembleFoodStocksSnapshot(allRecords);\n  labelPsdWorld(snapshot, apiKey);'],
  ['sourceVersion: FOOD_STOCKS_SOURCE_VERSION,', "sourceVersion: resolvePsdApiKey() ? FOOD_STOCKS_SOURCE_VERSION : 'usda-psd-bulk-v2',"]
]);

// Inject these functions into the pinned seeders. The original validators,
// content-age checks, activation markers and Redis writers remain in charge.
async function publicJapan() {
  const res = await fetch('https://www.stat.go.jp/data/cpi/2020/csv/zmi2020aa.csv', {signal: AbortSignal.timeout(45000)});
  if (!res.ok) throw Error('Japan CPI HTTP ' + res.status);
  const lines = (await res.text()).split(/\r?\n/);
  if (!lines[1]?.startsWith('Group/Item,All items,') || lines[2]?.split(',')[1] !== '0001')
    throw Error('Unexpected Japan CPI columns');
  const JP = [];
  for (const line of lines.slice(6)) {
    if (!line.trim()) continue;
    const [month, raw] = line.split(',', 2);
    if (!/^20\d\d(0[1-9]|1[012])$/.test(month) || !Number.isFinite(+raw) || +raw <= 0)
      throw Error('Invalid Japan CPI observation');
    JP.push({date: month.slice(0, 4) + '-' + month.slice(4), value: +raw});
  }
  return buildNational({JP}, {JP: '2020=100'});
}

// BLS v1 accepts ten calendar years per request. Bound use of the shared
// unregistered quota, even across pod replacements and failed upstream runs.
async function publicBls(ids, first, last) {
  const {getOptionalUpstashCreds, upstashCommand} = await import('./_upstash-rest.mjs');
  const creds = getOptionalUpstashCreds();
  const key = 'olares:bls:requests:v1';
  await upstashCommand(creds, ['SET', key, '0', 'NX', 'EX', 86400]);
  const count = Number((await upstashCommand(creds, ['INCR', key])).result);
  if (!(count > 0 && count <= 22)) throw Error('BLS daily request budget reached');
  const res = await fetch('https://api.bls.gov/publicAPI/v1/timeseries/data/', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({seriesid: ids, startyear: String(first), endyear: String(last)}),
    signal: AbortSignal.timeout(15000)
  });
  if (!res.ok) throw Error('BLS HTTP ' + res.status);
  const payload = await res.json();
  if (payload.status !== 'REQUEST_SUCCEEDED') throw Error('BLS request failed');
  return ids.map(id => {
    const series = payload.Results.series.find(row => row.seriesID === id);
    if (!series || !Array.isArray(series.data)) throw Error('Missing BLS series ' + id);
    return series.data.filter(r => r.period !== 'M13' && r.period !== 'Q05' && r.value !== '-').map(r => {
      const {year, period, value} = r;
      if (!(year >= first && year <= last) || !/^(M(0[1-9]|1[012])|Q0[1-4])$/.test(period) || !(Number(value) > 0))
        throw Error('Invalid BLS observation');
      // FRED timestamps quarterly releases at the start of the quarter.
      const mm = period[0] === 'Q' ? String(+period.slice(1)*3-2).padStart(2,'0') : period.slice(1);
      return {date: year + '-' + mm + '-01', value};
    }).sort((a,b) => a.date.localeCompare(b.date));
  });
}

async function publicLabor() {
  const end = new Date().getUTCFullYear();
  const data = await publicBls(['CES0500000001', 'CIS1010000000000I'], end-5, end);
  return {series: FRED_SERIES.map(({id,title,units},i) => ({
    seriesId:id, title, units,
    observations:data[i].map(r => ({...fredDateToBls(r.date), value:r.value}))
  })), fetchedAt:new Date().toISOString()};
}

async function publicCpi() {
  const ids = ['SA0','SA0L1E','SAF1','SA0E','SAH1','SAS'].map(id => 'CUSR0000'+id);
  const end = new Date().getUTCFullYear();
  const components = Object.fromEntries(CPI_COMPONENTS.map(c => [c.key, []]));
  for (let first=1947; first<=end; first+=10) {
    const rows = await publicBls(ids,first,Math.min(first+9,end));
    if (rows[0].length === 0) throw Error('Missing US CPI history');
    CPI_COMPONENTS.forEach(({key},i) => components[key].push(...fredObservations({observations:rows[i]})));
  }
  return {components};
}

async function freshPublicData(key, meta) {
  if (process.env.FRED_API_KEY) return false;
  const {readCanonicalValue} = await import('./_seed-utils.mjs');
  const status = await readCanonicalValue('seed-meta:economic:' + meta);
  const age = Date.now() - Number(status?.fetchedAt);
  return age >= 0 && age < 24*3600000 && !!(await readCanonicalValue(key));
}

adapt('us-cpi', [
  ['async function fetchUsCpi() {', [publicBls, publicCpi, freshPublicData].join('\n') + '\nasync function fetchUsCpi() {\n  if (!process.env.FRED_API_KEY) return publicCpi();'],
  ["sourceVersion: 'fred-cpi-v1'", "sourceVersion: process.env.FRED_API_KEY ? 'fred-cpi-v1' : 'bls-cpi-v1'"],
  ['  const extraKeys = [', "  if (await freshPublicData(CPI_CANONICAL_KEY, 'us-cpi')) process.exit(0);\n  const extraKeys = ["]
]);
adapt('bls-series', [
  ['async function fetchAllSeries() {', [publicBls, publicLabor, freshPublicData].join('\n') + '\nasync function fetchAllSeries() {\n  if (!process.env.FRED_API_KEY) return publicLabor();'],
  ["sourceVersion: 'fred-v1'", "sourceVersion: process.env.FRED_API_KEY ? 'fred-v1' : 'bls-public-v1'"],
  ["  runSeed('economic', 'bls-series'", "  if (await freshPublicData(CANONICAL_KEY, 'bls-series')) process.exit(0);\n  runSeed('economic', 'bls-series'"]
]);
adapt('world-cpi-estat', [
  ['async function fetchEstatCpi() {', publicJapan.toString() + '\nasync function fetchEstatCpi() {\n  if (!process.env.ESTAT_APPID) return publicJapan();'],
  ["sourceVersion: 'estat-cpi-v1'", "sourceVersion: process.env.ESTAT_APPID ? 'estat-cpi-v1' : 'stat-jp-2020-csv'"]
]);
adapt('bundle-macro', [["requiredEnv: ['ESTAT_APPID'], ", '']]);

// ONS sometimes omits a measurement. Drop only incomplete national hours;
// never interpret missing production as zero or discard a whole annual file.
function completeHours(csv) {
  const [header,...lines] = csv.split(/\r?\n/);
  const names = header.split(';');
  const required = ['val_gerhidraulica','val_gertermica','val_gereolica','val_gersolar','val_carga','val_intercambio'].map(k => names.indexOf(k));
  if (required.includes(-1)) throw Error('Unexpected ONS columns');
  return [header,...lines.filter(line => {
    const fields = line.split(';');
    return fields[0] === 'SIN' && required.every(i => fields[i]?.trim());
  })].join('\n');
}
adapt('_regional-energy-source', [
  ['points = parseOns(await read(resources[0].url));', completeHours.toString() + '\n    points = parseOns(completeHours(await read(resources[0].url)));']
]);
// Weekly EIA workbooks use the same source keys as the API. Check both
// the identifier and unit before reusing upstream conversions and validators.
async function publicWeekly(series) {
  const expected = {
    RWTC: ['Dollars per Barrel', '$/BBL'], RBRTE: ['Dollars per Barrel', '$/BBL'],
    WCRFPUS2: ['Thousand Barrels per Day', 'MBBL/D'], WCRRIUS2: ['Thousand Barrels per Day', 'MBBL/D'],
    WCESTUS1: ['Thousand Barrels', 'MBBL'], WCSSTUS1: ['Thousand Barrels', 'MBBL'],
    NW2_EPG0_SWO_R48_BCF: ['Billion Cubic Feet', 'BCF'],
    EMM_EPMR_PTE_NUS_DPG: ['Dollars per Gallon', '$/GAL'],
    EMD_EPD2DXL0_PTE_NUS_DPG: ['Dollars per Gallon', '$/GAL']
  }[series];
  if (!expected) throw Error('Unsupported EIA series');
  const group = series.startsWith('NW2_') ? 'ng' : 'pet';
  const url = 'https://www.eia.gov/dnav/' + group + '/hist_xls/' + series + 'w.xls';
  const res = await fetch(url, {signal: AbortSignal.timeout(20000)});
  if (!res.ok) throw Error('EIA weekly HTTP ' + res.status);
  const chunks = [];
  let size = 0;
  for await (const chunk of res.body) {
    size += chunk.length;
    if (size > 4 * 1024 * 1024) throw Error('Oversized EIA response');
    chunks.push(chunk);
  }
  const bytes = Buffer.concat(chunks);
  if (bytes.subarray(0,8).toString('hex') !== 'd0cf11e0a1b11ae1') throw Error('Expected EIA workbook');
  const x = await import('@e965/xlsx');
  const sheet = x.read(bytes, {type: 'buffer', cellDates: true, sheets: ['Data 1']}).Sheets['Data 1'];
  const rows = x.utils.sheet_to_json(sheet, {header: 1});
  if (rows[1]?.[1] !== series || !rows[2]?.[1]?.endsWith('(' + expected[0] + ')'))
    throw Error('Unexpected EIA series or unit');
  const data = rows.slice(3).filter(([date,value]) => date instanceof Date && Number.isFinite(value))
    .slice(-9).reverse().map(([date,value]) => ({series,period:date.toISOString().slice(0,10),value,units:expected[1]}));
  const age = Date.now() - Date.parse(data[0]?.period);
  if (data.length < 2 || !(age >= 0 && age < 21 * 86400000) ||
      data.some((r,i) => i && r.period >= data[i-1].period)) throw Error('Stale or incomplete EIA data');
  return data;
}
const weekly = publicWeekly.toString() + '\n';
adapt('eia-petroleum', [
  ['async function fetchOne(key, seriesId, apiKey) {', weekly +
    'async function fetchOne(key, seriesId, apiKey) {\n  if (!apiKey) return parseSeries({response:{data:await publicWeekly(seriesId.split(".")[1])}});'],
  ["if (!apiKey) throw new Error('EIA_API_KEY not set');", '']
]);
adapt('economy', [
  ['async function eiaFetchJson(url, label, { timeoutMs = 20_000, attempts = 3 } = {}) {',
    weekly + `async function eiaFetchJson(url, label, { timeoutMs = 20_000, attempts = 3 } = {}) {
      if (!process.env.EIA_API_KEY) {
        const params = new URL(url).searchParams;
        return {response:{data:await publicWeekly(params.get('facets[series][]'))}};
      }`],
  ...['EnergyPrices','CrudeInventories','NatGasStorage','SprLevels','RefineryInputs'].map(name => {
    const start = 'async function fetch' + name + '() {\n  const apiKey = process.env.EIA_API_KEY;';
    return [start + "\n  if (!apiKey) throw new Error('Missing EIA_API_KEY');", start];
  })
]);
adapt('fuel-prices', [
  ['export async function fetchUS_EIA({ baseDelayMs } = {}) {', weekly + 'export async function fetchUS_EIA({ baseDelayMs } = {}) {'],
  [`if (!apiKey) {
      console.warn('  [US] EIA_API_KEY not set, skipping');
      return [];
    }`, `let rows;
    if (!apiKey) {
      const gasoline = await publicWeekly('EMM_EPMR_PTE_NUS_DPG');
      const diesel = await publicWeekly('EMD_EPD2DXL0_PTE_NUS_DPG');
      if (gasoline[0].period !== diesel[0].period) throw Error('EIA fuel reporting weeks differ');
      rows = [gasoline[0], diesel[0]];
    } else {`],
  ['const rows = data?.response?.data;', 'rows = data?.response?.data;\n    }']
]);
{{- end -}}
