export function createNextDayForecastRequest({
  storeId,
  productId,
  discount,
  holidayFlag
}) {
  if (
    String(storeId).trim() === ''
    || String(productId).trim() === ''
    || String(discount).trim() === ''
    || String(holidayFlag).trim() === ''
  ) {
    throw new Error('Select a store and product, then enter planned discount and holiday status.');
  }

  const parsedStoreId = Number(storeId);
  const parsedProductId = Number(productId);
  const parsedDiscount = Number(discount);
  const parsedHolidayFlag = Number(holidayFlag);

  if (
    !Number.isInteger(parsedStoreId)
    || !Number.isInteger(parsedProductId)
    || !Number.isFinite(parsedDiscount)
    || parsedDiscount < 0
    || ![0, 1].includes(parsedHolidayFlag)
  ) {
    throw new Error('Enter valid model IDs, a nonnegative discount, and a holiday status of 0 or 1.');
  }

  return {
    store_id: parsedStoreId,
    product_id: parsedProductId,
    discount: parsedDiscount,
    holiday_flag: parsedHolidayFlag
  };
}

export function createNextDayForecastSeries(result) {
  if (
    typeof result.forecast_date !== 'string'
    || !Number.isFinite(result.predicted_demand)
  ) {
    throw new Error('The next-day forecast response is incomplete.');
  }

  return [{
    label: result.forecast_date,
    predicted: result.predicted_demand,
    actual: null
  }];
}
