import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import {
  getSupplierDelayProbabilityLabel,
  getSupplierDelayRiskBand
} from '../src/supplierDelayUi.js';

test('supplier probability waits for a prediction instead of showing null%', () => {
  assert.equal(getSupplierDelayProbabilityLabel(null), 'Awaiting prediction');
  assert.equal(getSupplierDelayProbabilityLabel(47.25), '47.25%');
});

test('frontend risk bands retain their distinct boundaries', () => {
  assert.equal(getSupplierDelayRiskBand(null), 'Not predicted');
  assert.equal(getSupplierDelayRiskBand(31.99), 'Low');
  assert.equal(getSupplierDelayRiskBand(32), 'Moderate');
  assert.equal(getSupplierDelayRiskBand(59.99), 'Moderate');
  assert.equal(getSupplierDelayRiskBand(60), 'High');
});

test('supplier UI presents the backend classification and discloses input-only factors', () => {
  const appSource = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');

  assert.match(appSource, /const classification = result\.status;/);
  assert.match(appSource, /const backendThreshold = result\.threshold;/);
  assert.match(appSource, /Backend classification: \{delayResult\.classification/);
  assert.match(appSource, /Input Risk Factors/);
  assert.match(appSource, /not model feature importance or explanations/);
  assert.match(appSource, /Trained on synthetic supplier data/);
  assert.doesNotMatch(appSource, /estDelayHours/);
  assert.doesNotMatch(appSource, /\{delayResult\.probability\}%/);
});
