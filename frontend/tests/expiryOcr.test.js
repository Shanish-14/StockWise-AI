import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import {
  applyOcrPreset,
  createOcrFormData,
  isSupportedOcrImage,
  mergeOcrSuggestions,
  scanExpiryImage
} from '../src/expiryOcr.js';

test('real image scans send an image field to the expiry scan endpoint', async () => {
  const image = new Blob(['image bytes'], { type: 'image/png' });
  Object.defineProperty(image, 'name', { value: 'label.png' });
  const calls = [];

  const result = await scanExpiryImage(image, async (url, options) => {
    calls.push({ url, options });
    return {
      ok: true,
      json: async () => ({ suggested_expiry_date: '2026-12-15' })
    };
  });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'http://127.0.0.1:8000/api/expiry/scan');
  assert.equal(calls[0].options.method, 'POST');
  assert.equal(calls[0].options.body.get('image').name, 'label.png');
  assert.equal(result.suggested_expiry_date, '2026-12-15');
});

test('supported extensions and MIME types match the API formats', () => {
  for (const [name, type] of [
    ['label.jpg', 'image/jpeg'],
    ['label.jpeg', 'image/jpeg'],
    ['label.png', 'image/png'],
    ['label.webp', 'image/webp']
  ]) {
    assert.equal(isSupportedOcrImage({ name, type }), true);
  }

  assert.equal(isSupportedOcrImage({ name: 'label.gif', type: 'image/gif' }), false);
  assert.equal(isSupportedOcrImage({ name: 'label.png', type: 'image/jpeg' }), false);
});

test('OCR suggestions update only valid non-empty values', () => {
  const existing = {
    sku: 'SKU-1',
    batch: 'MANUAL-BATCH',
    expiryDate: '2026-11-30'
  };

  assert.deepEqual(
    mergeOcrSuggestions(existing, {
      suggested_expiry_date: null,
      suggested_batch_number: ''
    }),
    existing
  );
  assert.deepEqual(
    mergeOcrSuggestions(existing, {
      suggested_expiry_date: '2026-02-30',
      suggested_batch_number: '  '
    }),
    existing
  );
  assert.deepEqual(
    mergeOcrSuggestions(existing, {
      suggested_expiry_date: '2026-12-15',
      suggested_batch_number: 'LOT-42'
    }),
    {
      ...existing,
      expiryDate: '2026-12-15',
      batch: 'LOT-42'
    }
  );
});

test('sample presets apply explicitly labeled sample fields without using scan handler', () => {
  const existing = { sku: '', name: '', batch: '', expiryDate: '' };
  const preset = {
    label: 'Sample carton',
    extracted: {
      sku: 'SKU-1',
      name: 'Sample Product',
      batch: 'BATCH-4',
      expiryDate: '2026-12-15'
    }
  };
  const updated = applyOcrPreset(existing, preset);

  assert.equal(updated.sku, 'SKU-1');
  assert.equal(updated.batch, 'BATCH-4');
  assert.equal(updated.expiryDate, '2026-12-15');
  assert.equal(existing.sku, '');

  const appSource = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  assert.match(appSource, /onClick=\{\(\) => handleApplyOcrPreset\(preset\)\}/);
  assert.doesNotMatch(appSource, /onClick=\{\(\) => triggerOcrScan\(preset\)\}/);
});

test('FormData helper rejects non-file preset objects', () => {
  assert.throws(
    () => createOcrFormData({ extracted: { batch: 'BATCH-4' } }),
    /image file is required/
  );
});
