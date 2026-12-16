#!/usr/bin/env node
/**
 * 中保协健康险公开列表采集：仅限用户确认的本地研究授权范围。
 * 不请求验证码接口，不自动识别验证码，不公开再分发原始数据。
 */
import { createCipheriv, createDecipheriv } from 'node:crypto';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';

const ORIGIN = 'https://tiaokuan.iachina.cn';
const KEY = Buffer.from('0d36c68466e06b99', 'utf8');
const IV = Buffer.from('0840e274812143f5', 'utf8');
const HEALTH_CODE = 'PubNewProdTypeCode_02';
const OUT = process.argv.includes('--out')
  ? process.argv[process.argv.indexOf('--out') + 1]
  : 'download/iachina_health';
const MAX_PAGES = process.argv.includes('--max-pages')
  ? Number(process.argv[process.argv.indexOf('--max-pages') + 1])
  : Infinity;
const DELAY_MS = process.argv.includes('--delay-ms')
  ? Number(process.argv[process.argv.indexOf('--delay-ms') + 1])
  : 1200;

function padded(text) {
  const source = Buffer.from(text, 'utf8');
  const size = Math.max(16, Math.ceil(source.length / 16) * 16);
  return Buffer.concat([source, Buffer.alloc(size - source.length)]);
}

function encrypt(text) {
  const cipher = createCipheriv('aes-128-cbc', KEY, IV);
  cipher.setAutoPadding(false);
  return Buffer.concat([cipher.update(padded(text)), cipher.final()])
    .toString('base64').replaceAll('+', '_');
}

function decrypt(text) {
  const decipher = createDecipheriv('aes-128-cbc', KEY, IV);
  decipher.setAutoPadding(false);
  return Buffer.concat([
    decipher.update(Buffer.from(text.replaceAll('_', '+'), 'base64')),
    decipher.final(),
  ]).toString('utf8').replaceAll('\0', '');
}

function freshToken() {
  const suffix = Array.from({ length: 13 }, () => Math.floor(Math.random() * 10)).join('');
  return `${Date.now()}${suffix}`;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function loadIdentity() {
  const file = path.join(OUT, 'session.json');
  try {
    const session = JSON.parse(await readFile(file, 'utf8'));
    if (session.identity) return session.identity;
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
  }
  const identity = encrypt(freshToken());
  await writeFile(file, JSON.stringify({ identity, createdAt: new Date().toISOString() }, null, 2));
  return identity;
}

async function post(api, body, identity) {
  let lastError;
  for (let attempt = 1; attempt <= 4; attempt += 1) {
    try {
      const response = await fetch(`${ORIGIN}/sinopipi${api}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json;charset=utf-8',
          Authorization: encrypt(freshToken()),
          identity,
        },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(60000),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (String(payload.code) !== '200') throw new Error(`${payload.code}: ${payload.msg}`);
      return payload;
    } catch (error) {
      lastError = error;
      if (attempt < 4) await sleep(attempt * 2000);
    }
  }
  throw lastError;
}

const baseForm = {
  tagdata: '03', insperdtype: '', processnode: '', instype: '', prodpaytype: '',
  cplbone: HEALTH_CODE, cplbtow: '', cplbthree: '', salestatus: '', cplbfour: '',
  sjlxone: '', sjlxtow: '', sjlxthree: '', proddesicode: '', prodtypecode: HEALTH_CODE,
  prodname: '', inscomname: '', insitemcode: '', filltype: '', specialattri: '', insperd: '',
};

await mkdir(OUT, { recursive: true });
const identity = await loadIdentity();
const records = [];
const seen = new Set();
const startedAt = new Date().toISOString();
let total = null;
let pageNum = 1;
let pagesRead = 0;

while (pageNum <= MAX_PAGES) {
  const payload = await post('/prodtermsinfo/selectConsumerList', {
    ...baseForm, pageNum, pageSize: 40,
  }, identity);
  const page = JSON.parse(decrypt(payload.data));
  total = page.total;
  const batch = page.records ?? [];
  for (const record of batch) {
    const key = record.termsno ?? `${record.inscomname}:${record.prodname}:${record.insitemcode}`;
    if (!seen.has(key)) {
      seen.add(key);
      records.push({ ...record, source: `${ORIGIN}/#/index`, retrievedAt: new Date().toISOString() });
    }
  }
  pagesRead += 1;
  console.log(`page=${pageNum} batch=${batch.length} unique=${records.length} total=${total}`);
  await writeFile(path.join(OUT, 'products.jsonl'), records.map((r) => JSON.stringify(r)).join('\n') + '\n');
  await writeFile(path.join(OUT, 'progress.json'), JSON.stringify({ startedAt, total, pagesRead, nextPage: pageNum + 1, complete: batch.length === 0 }, null, 2));
  if (batch.length === 0 || records.length >= total) break;
  pageNum += 1;
  await sleep(DELAY_MS);
}

const complete = total !== null && records.length >= total;
await writeFile(path.join(OUT, 'progress.json'), JSON.stringify({
  startedAt, finishedAt: new Date().toISOString(), total, pagesRead,
  uniqueRecords: records.length, complete, scope: '健康保险；仅本地研究',
}, null, 2));
console.log(`done complete=${complete} unique=${records.length} reportedTotal=${total}`);
