const OCR_IMAGE_TYPES_BY_EXTENSION = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp'
};
const API_BASE_URL =
  import.meta.env?.VITE_API_BASE_URL
  || 'http://127.0.0.1:8000';

export function isSupportedOcrImage(file) {
  const extension = file?.name?.match(/\.([^.]+)$/)?.[1]?.toLowerCase();
  return Boolean(
    extension
    && OCR_IMAGE_TYPES_BY_EXTENSION[extension] === file.type
  );
}

export function createOcrFormData(file) {
  if (!(file instanceof Blob)) {
    throw new TypeError('An image file is required for OCR scanning.');
  }

  const formData = new FormData();
  formData.append('image', file, file.name || 'upload');
  return formData;
}

export async function scanExpiryImage(file, fetchImpl = fetch) {
  const response = await fetchImpl(
    `${API_BASE_URL}/api/expiry/scan`,
    {
      method: 'POST',
      body: createOcrFormData(file)
    }
  );

  let data;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : null;
    throw new Error(detail || 'OCR scanning failed. Please try again.');
  }

  if (!data || typeof data !== 'object') {
    throw new Error('The OCR service returned an invalid response.');
  }

  return data;
}

function isValidIsoDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }

  const parsedDate = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsedDate.getTime())
    && parsedDate.toISOString().slice(0, 10) === value;
}

export function mergeOcrSuggestions(form, result) {
  const updates = {};

  if (isValidIsoDate(result?.suggested_expiry_date)) {
    updates.expiryDate = result.suggested_expiry_date;
  }

  if (
    typeof result?.suggested_batch_number === 'string'
    && result.suggested_batch_number.trim()
  ) {
    updates.batch = result.suggested_batch_number.trim();
  }

  return { ...form, ...updates };
}

export function applyOcrPreset(form, preset) {
  const sample = preset?.extracted;
  if (!sample) return form;

  return {
    ...form,
    sku: sample.sku ?? form.sku,
    name: sample.name ?? form.name,
    category: sample.category ?? form.category,
    batch: sample.batch ?? form.batch,
    qty: sample.qty ?? form.qty,
    expiryDate: sample.expiryDate ?? form.expiryDate,
    store: sample.store ?? form.store
  };
}
