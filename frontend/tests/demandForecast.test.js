import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import {
  createNextDayForecastRequest,
  createNextDayForecastSeries
} from '../src/demandForecast.js';

test('next-day forecast request includes explicit planned assumptions', () => {
  assert.deepEqual(
    createNextDayForecastRequest({
      storeId: '4',
      productId: '27',
      discount: '0.25',
      holidayFlag: '1'
    }),
    {
      store_id: 4,
      product_id: 27,
      discount: 0.25,
      holiday_flag: 1
    }
  );
});

test('next-day forecast request rejects missing or invalid assumptions', () => {
  assert.throws(
    () => createNextDayForecastRequest({
      storeId: '4',
      productId: '27',
      discount: '',
      holidayFlag: '0'
    }),
    /planned discount and holiday status/
  );
  assert.throws(
    () => createNextDayForecastRequest({
      storeId: '4',
      productId: '27',
      discount: '-0.1',
      holidayFlag: '2'
    }),
    /nonnegative discount/
  );
});

test('forecast chart series labels the future date without fabricating actual sales', () => {
  assert.deepEqual(
    createNextDayForecastSeries({
      forecast_date: '2024-06-26',
      predicted_demand: 123.4
    }),
    [{
      label: '2024-06-26',
      predicted: 123.4,
      actual: null
    }]
  );
});

test('React demand page calls the next-day endpoint and identifies the cutoff', () => {
  const appSource = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');

  assert.match(appSource, /\/api\/demand\/forecast\/next-day/);
  assert.match(appSource, /Historical data cutoff/);
  assert.match(appSource, /Planned Discount/);
  assert.match(appSource, /Planned Holiday/);
  assert.match(appSource, /Next-Day Forecast/);
});
