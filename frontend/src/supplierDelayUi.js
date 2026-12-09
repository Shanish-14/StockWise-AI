export function getSupplierDelayProbabilityLabel(probability) {
  return probability === null ? 'Awaiting prediction' : `${probability}%`;
}

export function getSupplierDelayRiskBand(probability) {
  if (probability === null) return 'Not predicted';
  if (probability >= 60) return 'High';
  if (probability >= 32) return 'Moderate';
  return 'Low';
}
