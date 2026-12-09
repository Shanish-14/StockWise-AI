import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { WHAT_IF_DEFAULTS } from '../src/whatIf.js';

test('What-if Reset restores all inputs and recalculates from those inputs', () => {
  assert.deepEqual(WHAT_IF_DEFAULTS, {
    baselineDailyDemandInput: '1395',
    demandDeltaPct: 0,
    targetCoverageDays: 10,
    leadTimeBufferDays: 2
  });

  const appSource = readFileSync(new URL('../src/App.jsx', import.meta.url), 'utf8');
  assert.match(appSource, /const handleResetWhatIf = \(\) => \{\s*setBaselineDailyDemandInput\(WHAT_IF_DEFAULTS\.baselineDailyDemandInput\);\s*setDemandDeltaPct\(WHAT_IF_DEFAULTS\.demandDeltaPct\);\s*setTargetCoverageDays\(WHAT_IF_DEFAULTS\.targetCoverageDays\);\s*setLeadTimeBufferDays\(WHAT_IF_DEFAULTS\.leadTimeBufferDays\);/);
  assert.match(appSource, /onClick=\{handleResetWhatIf\}/);
  assert.match(appSource, /baseline_daily_demand: baselineDailyDemand/);
  assert.match(appSource, /demand_change_percent: demandDeltaPct/);
  assert.match(appSource, /target_coverage_days: targetCoverageDays/);
  assert.match(appSource, /lead_time_buffer_days: leadTimeBufferDays/);
  assert.match(appSource, /scenarioDailyDemand: whatIfApiMetrics\.scenario_daily_demand/);
  assert.match(appSource, /requiredStock: whatIfApiMetrics\.required_stock/);
  assert.match(appSource, /shortageUnits: whatIfApiMetrics\.shortage_units/);
  assert.match(appSource, /surplusUnits: whatIfApiMetrics\.surplus_units/);
  assert.match(appSource, /revenueImpact: whatIfApiMetrics\.revenue_impact/);
  assert.match(appSource, /wasteRiskPct: whatIfApiMetrics\.waste_risk_pct/);
});
