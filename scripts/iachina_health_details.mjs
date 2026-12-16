#!/usr/bin/env node
/** 中保协健康险公开静态详情与附件采集；断点续传，仅本地研究。 */
import { createHash } from 'node:crypto';
import { appendFile, mkdir, readFile, writeFile, access } from 'node:fs/promises';
import path from 'node:path';

const OUT = process.argv.includes('--out')
  ? process.argv[process.argv.indexOf('--out') + 1]
  : 'download/iachina_health';
const LIMIT = process.argv.includes('--limit')
  ? Number(process.argv[process.argv.indexOf('--limit') + 1])
  : Infinity;
const DOWNLOAD = process.argv.includes('--download');
const WORKERS = 8;
const REQUEST_INTERVAL = 100; // 全局限速约10请求/秒，可按许可要求调低。
const ORIGIN = 'https://www.iachina.cn';
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const exists = (file) => access(file).then(() => true, () => false);

function cleanHtml(value) {
  return value.replace(/<[^>]*>/g, ' ')
    .replaceAll('&nbsp;', ' ').replaceAll('&amp;', '&').replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>').replaceAll('&quot;', '"').replaceAll('&#39;', "'")
    .replace(/\s+/g, ' ').trim();
}

function parseFields(html) {
  const fields = {};
  const pattern = /<strong>([\s\S]*?)<\/strong>\s*<\/td>\s*<td[^>]*>([\s\S]*?)<\/td>/gi;
  for (const match of html.matchAll(pattern)) {
    const key = cleanHtml(match[1]).replace(/：$/, '');
    const value = cleanHtml(match[2]);
    if (key) fields[key] = value;
  }
  return fields;
}

function parseAttachments(html) {
  const found = new Map();
  const pattern = /\.\.\/(03|04|05|06)\/([0-9a-f-]+_(TERMS|RATE|VALUE|EXPLAIN)\.PDF)/gi;
  for (const match of html.matchAll(pattern)) {
    const directory = match[1];
    const filename = match[2];
    const kind = match[3].toUpperCase();
    const url = `${ORIGIN}/IC/tkk/${directory}/${filename}`;
    found.set(url, { kind, filename, url });
  }
  return [...found.values()];
}

let nextRequestAt = 0;
async function throttle() {
  const now = Date.now();
  const wait = Math.max(0, nextRequestAt - now);
  nextRequestAt = Math.max(now, nextRequestAt) + REQUEST_INTERVAL;
  if (wait) await sleep(wait);
}

async function get(url, binary = false) {
  let lastError;
  for (let attempt = 1; attempt <= 4; attempt += 1) {
    try {
      await throttle();
      const response = await fetch(url, { signal: AbortSignal.timeout(binary ? 120000 : 45000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      if (binary) {
        const buffer = Buffer.from(await response.arrayBuffer());
        if (buffer.subarray(0, 5).toString() !== '%PDF-') throw new Error('Not a PDF');
        return buffer;
      }
      const buffer = Buffer.from(await response.arrayBuffer());
      let text;
      try {
        text = new TextDecoder('utf-8', { fatal: true }).decode(buffer);
      } catch {
        text = new TextDecoder('gb18030').decode(buffer);
      }
      if (!text.includes('产品条款')) throw new Error('Unexpected HTML');
      return text;
    } catch (error) {
      lastError = error;
      if (attempt < 4) await sleep(attempt * 1500);
    }
  }
  throw lastError;
}

async function readJsonl(file) {
  try {
    const text = await readFile(file, 'utf8');
    return text.split('\n').filter(Boolean).map((line) => JSON.parse(line));
  } catch (error) {
    if (error.code === 'ENOENT') return [];
    throw error;
  }
}

await mkdir(OUT, { recursive: true });
await mkdir(path.join(OUT, 'attachments'), { recursive: true });
const products = await readJsonl(path.join(OUT, 'products.jsonl'));
const previousDetails = await readJsonl(path.join(OUT, 'details.jsonl'));
const done = new Set(previousDetails.filter((r) => r.ok).map((r) => r.termsno));
const pending = products.filter((r) => r.termsno && !done.has(r.termsno)).slice(0, LIMIT);
const failures = [];
let completed = 0;
let cursor = 0;

async function processProduct(product) {
  const id = product.termsno;
  const basicUrl = `${ORIGIN}/IC/tkk/02/${id}.html`;
  const detailUrl = `${ORIGIN}/IC/tkk/01/${id}.html`;
  try {
    const basicHtml = await get(basicUrl);
    const detailHtml = await get(detailUrl);
    const fields = parseFields(basicHtml);
    const attachments = parseAttachments(detailHtml);
    const record = {
      ok: true, termsno: id, company: product.inscomname, product: product.prodname,
      list: product, fields, basicUrl, detailUrl, attachments,
      retrievedAt: new Date().toISOString(),
    };
    await appendFile(path.join(OUT, 'details.jsonl'), JSON.stringify(record) + '\n');

    for (const attachment of attachments) {
      const subdir = id.slice(0, 2);
      const targetDir = path.join(OUT, 'attachments', subdir);
      const target = path.join(targetDir, attachment.filename);
      const fileRecord = {
        termsno: id, company: product.inscomname, product: product.prodname,
        ...attachment, localPath: path.relative(OUT, target), sourcePage: detailUrl,
      };
      if (DOWNLOAD) {
        try {
          await mkdir(targetDir, { recursive: true });
          let buffer;
          if (await exists(target)) {
            buffer = await readFile(target);
            if (buffer.subarray(0, 5).toString() !== '%PDF-') throw new Error('Existing file not PDF');
          } else {
            buffer = await get(attachment.url, true);
            await writeFile(target, buffer);
          }
          Object.assign(fileRecord, {
            ok: true, bytes: buffer.length, sha256: createHash('sha256').update(buffer).digest('hex'),
            retrievedAt: new Date().toISOString(),
          });
        } catch (error) {
          Object.assign(fileRecord, { ok: false, error: String(error), retrievedAt: new Date().toISOString() });
        }
      }
      await appendFile(path.join(OUT, 'attachments.jsonl'), JSON.stringify(fileRecord) + '\n');
    }
  } catch (error) {
    const failure = { termsno: id, company: product.inscomname, product: product.prodname, error: String(error) };
    failures.push(failure);
    await appendFile(path.join(OUT, 'details.jsonl'), JSON.stringify({ ok: false, ...failure, retrievedAt: new Date().toISOString() }) + '\n');
  } finally {
    completed += 1;
    if (completed % 25 === 0 || completed === pending.length) {
      console.log(`processed=${completed}/${pending.length} success=${completed - failures.length} failed=${failures.length} download=${DOWNLOAD}`);
      await writeFile(path.join(OUT, 'detail_failures_latest.json'), JSON.stringify(failures, null, 2));
    }
  }
}

async function worker() {
  while (cursor < pending.length) {
    const index = cursor;
    cursor += 1;
    await processProduct(pending[index]);
  }
}

await Promise.all(Array.from({ length: Math.min(WORKERS, pending.length) }, worker));
const summary = {
  catalogProducts: products.length, previouslyComplete: done.size,
  attemptedThisRun: pending.length, succeededThisRun: completed - failures.length,
  failedThisRun: failures.length, downloadAttachments: DOWNLOAD,
  finishedAt: new Date().toISOString(), scope: '健康保险；仅本地研究；不公开再分发原始数据',
};
await writeFile(path.join(OUT, 'detail_run_latest.json'), JSON.stringify(summary, null, 2));
await writeFile(path.join(OUT, 'detail_failures_latest.json'), JSON.stringify(failures, null, 2));
console.log(JSON.stringify(summary, null, 2));
