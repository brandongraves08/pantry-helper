import axios from 'axios'

export const API_BASE_URL_STORAGE_KEY = 'pantry.apiBaseUrl'
export const DEFAULT_DEVICE_ID_STORAGE_KEY = 'pantry.defaultDeviceId'

const ENV_API_BASE_URL = import.meta.env.VITE_API_URL ?? ''

/**
 * Sanitize a user-supplied API base URL.
 * - trims whitespace
 * - allows empty string (meaning "use build default / same origin")
 * - rejects URLs with embedded credentials (user:pass@) to avoid leaking secrets
 * - rejects non-http(s) schemes
 * Returns the sanitized URL string, or '' when the input should fall back to default.
 * Throws on invalid/unsafe input so callers can surface a clear error.
 */
export function sanitizeApiBaseUrl(input) {
  const raw = (input ?? '').trim()
  if (!raw) return ''

  let parsed
  try {
    parsed = new URL(raw)
  } catch {
    throw new Error('API base URL must be a valid http(s) URL')
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('API base URL must use http or https')
  }
  if (parsed.username || parsed.password) {
    throw new Error('API base URL must not include credentials')
  }

  // Normalize: drop trailing slash for consistency.
  return parsed.origin + parsed.pathname.replace(/\/$/, '') + parsed.search + parsed.hash
}

export function getStoredApiBaseUrl() {
  try {
    const value = localStorage.getItem(API_BASE_URL_STORAGE_KEY)
    if (value == null) return ''
    return sanitizeApiBaseUrl(value)
  } catch {
    // Corrupt/unsafe stored value — ignore and fall back to build default.
    return ''
  }
}

export function getApiBaseUrl() {
  const stored = getStoredApiBaseUrl()
  return stored || ENV_API_BASE_URL
}

export function setStoredApiBaseUrl(url) {
  const sanitized = sanitizeApiBaseUrl(url)
  if (sanitized) {
    localStorage.setItem(API_BASE_URL_STORAGE_KEY, sanitized)
  } else {
    localStorage.removeItem(API_BASE_URL_STORAGE_KEY)
  }
  apiClient.defaults.baseURL = getApiBaseUrl()
  return sanitized
}

export function getStoredDefaultDeviceId() {
  try {
    return (localStorage.getItem(DEFAULT_DEVICE_ID_STORAGE_KEY) || '').trim()
  } catch {
    return ''
  }
}

export function setStoredDefaultDeviceId(deviceId) {
  const value = (deviceId ?? '').trim()
  if (value) {
    localStorage.setItem(DEFAULT_DEVICE_ID_STORAGE_KEY, value)
  } else {
    localStorage.removeItem(DEFAULT_DEVICE_ID_STORAGE_KEY)
  }
  return value
}

const apiClient = axios.create({
  baseURL: getApiBaseUrl(),
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
})

// Attach shared API token (PANTRY_API_TOKEN) as Bearer on every request,
// so write routes (protected by APIAuthMiddleware) succeed.
const API_TOKEN = import.meta.env.VITE_PANTRY_API_TOKEN
if (API_TOKEN) {
  apiClient.interceptors.request.use((config) => {
    config.headers.Authorization = `Bearer ${API_TOKEN}`
    return config
  })
}

// Request interceptor
apiClient.interceptors.request.use(
  (config) => {
    // Add auth token if available
    const token = localStorage.getItem('token')
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// Response interceptor
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('pantry:auth-expired', {
          detail: {
            message: 'Session expired or invalid API token. Update your token in Settings, then retry.',
          },
        }))
      }
    }
    return Promise.reject(error)
  }
)

// Health Check
export const checkHealth = async () => {
  const { data } = await apiClient.get('/health')
  return data
}

// Ingest API - Image Upload
export const uploadImage = async (file, metadata = {}) => {
  const formData = new FormData()
  formData.append('image', file)
  
  if (metadata.deviceId) {
    formData.append('device_id', metadata.deviceId)
  }
  if (metadata.notes) {
    formData.append('notes', metadata.notes)
  }

  const { data } = await apiClient.post('/v1/captures/manual', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  })
  return data
}

export const overrideInventory = async (payload) => {
  const { data } = await apiClient.post('/v1/inventory/override', payload)
  return data
}

// Prepping Gear API
export const listGear = async (params = {}) => {
  const { data } = await apiClient.get('/v1/gear', { params })
  return data
}

export const createGear = async (payload) => {
  const { data } = await apiClient.post('/v1/gear', payload)
  return data
}

export const updateGear = async (id, payload) => {
  const { data } = await apiClient.patch(`/v1/gear/${id}`, payload)
  return data
}

export const deleteGear = async (id) => {
  await apiClient.delete(`/v1/gear/${id}`)
}

// Devices API
export const listDevices = async () => {
  const { data } = await apiClient.get('/v1/devices')
  return data
}

export const getDevice = async (id) => {
  const { data } = await apiClient.get(`/v1/devices/${id}`)
  return data
}

export const getDeviceHealth = async (id) => {
  const { data } = await apiClient.get(`/v1/devices/${id}/health`)
  return data
}

export const registerDevice = async (payload) => {
  const { data } = await apiClient.post('/v1/devices', payload)
  return data
}

export const updateDevice = async (id, payload) => {
  const { data } = await apiClient.patch(`/v1/devices/${id}`, payload)
  return data
}

export const deleteDevice = async (id) => {
  const { data } = await apiClient.delete(`/v1/devices/${id}`)
  return data
}

// Inventory API
export const listInventory = async (params = {}) => {
  const { data } = await apiClient.get('/v1/inventory', { params })
  return data
}

export const getInventoryItem = async (id) => {
  const { data } = await apiClient.get(`/v1/inventory/${id}`)
  return data
}

// Captures API
export const listCaptures = async (params = {}) => {
  const { data } = await apiClient.get('/v1/captures', { params })
  return data
}

export const getCapture = async (id) => {
  const { data } = await apiClient.get(`/v1/captures/${id}`)
  return data
}

export const deleteCapture = async (id) => {
  const { data } = await apiClient.delete(`/v1/captures/${id}`)
  return data
}

// Zones API
export const listZones = async () => {
  const { data } = await apiClient.get('/v1/zones')
  return data
}

export const getZonesByDevice = async (deviceId) => {
  const { data } = await apiClient.get(`/v1/zones/device/${deviceId}`)
  return data
}

export const getZone = async (id) => {
  const { data } = await apiClient.get(`/v1/zones/${id}`)
  return data
}

export const createZone = async (deviceId, payload) => {
  const { data } = await apiClient.post(`/v1/zones/device/${deviceId}`, payload)
  return data
}

export const deleteZone = async (zoneId) => {
  const { data } = await apiClient.delete(`/v1/zones/${zoneId}`)
  return data
}

export const getZonePatterns = async (zoneId) => {
  const { data } = await apiClient.get(`/v1/zones/${zoneId}/patterns`)
  return data
}

// Household API
export const listMembers = async () => {
  const { data } = await apiClient.get('/v1/household/members')
  return data
}

export const createMember = async (payload) => {
  const { data } = await apiClient.post('/v1/household/members', payload)
  return data
}

export const updateMember = async (id, payload) => {
  const { data } = await apiClient.patch(`/v1/household/members/${id}`, payload)
  return data
}

// Barcode API
export const lookupBarcode = async (barcode) => {
  const { data } = await apiClient.get(`/v1/barcode/${encodeURIComponent(barcode)}`)
  return data
}

export const linkBarcodeToItem = async (barcode, inventoryItemName) => {
  const { data } = await apiClient.post('/v1/barcode/link', { barcode, inventory_item_name: inventoryItemName })
  return data
}

export const addBarcodeToInventory = async (payload) => {
  const { data } = await apiClient.post('/v1/barcode/add-to-inventory', payload)
  return data
}

export const createBarcodeLabel = async (payload) => {
  const { data } = await apiClient.post('/v1/barcode/create-label', payload)
  return data
}

// ── Detections API (per-item vision review) ────────────────────────

export const listDetections = async (captureId) => {
  const { data } = await apiClient.get(`/v1/captures/${captureId}/detections`)
  return data
}

export const approveDetection = async (captureId, index, overrides = {}) => {
  const { data } = await apiClient.post(`/v1/captures/${captureId}/detections/${index}/approve`, overrides)
  return data
}

export const rejectDetection = async (captureId, index) => {
  const { data } = await apiClient.post(`/v1/captures/${captureId}/detections/${index}/reject`)
  return data
}

export const editDetection = async (captureId, index, payload) => {
  const { data } = await apiClient.post(`/v1/captures/${captureId}/detections/${index}/edit`, payload)
  return data
}

// ── Nutrition API ───────────────────────────────────────────────────

export const lookupNutrition = async (query, limit = 5) => {
  const { data } = await apiClient.get('/v1/nutrition/lookup', { params: { q: query, limit } })
  return data
}

export const getItemNutrition = async (itemId) => {
  const { data } = await apiClient.get(`/v1/inventory/${itemId}/nutrition`)
  return data
}

export const saveItemNutrition = async (itemId, payload) => {
  const { data } = await apiClient.post(`/v1/inventory/${itemId}/nutrition`, payload)
  return data
}

// Recipes API
export const listRecipes = async (search = '') => {
  const { data } = await apiClient.get('/v1/recipes', { params: { search } })
  return data
}

export const getRecipe = async (id) => {
  const { data } = await apiClient.get(`/v1/recipes/${id}`)
  return data
}

export const createRecipe = async (payload) => {
  const { data } = await apiClient.post('/v1/recipes', payload)
  return data
}

export const updateRecipe = async (id, payload) => {
  const { data } = await apiClient.put(`/v1/recipes/${id}`, payload)
  return data
}

export const deleteRecipe = async (id) => {
  const { data } = await apiClient.delete(`/v1/recipes/${id}`)
  return data
}

export const getRecipeShoppingNeeds = async (id) => {
  const { data } = await apiClient.get(`/v1/recipes/${id}/shopping-needs`)
  return data
}

// Meal Plans API
export const listMealPlans = async () => {
  const { data } = await apiClient.get('/v1/meal-plans')
  return data
}

export const getMealPlan = async (id) => {
  const { data } = await apiClient.get(`/v1/meal-plans/${id}`)
  return data
}

export const createMealPlan = async (payload) => {
  const { data } = await apiClient.post('/v1/meal-plans', payload)
  return data
}

export const deleteMealPlan = async (id) => {
  const { data } = await apiClient.delete(`/v1/meal-plans/${id}`)
  return data
}

export const addMealPlanEntry = async (planId, payload) => {
  const { data } = await apiClient.post(`/v1/meal-plans/${planId}/entries`, payload)
  return data
}

export const deleteMealPlanEntry = async (entryId) => {
  const { data } = await apiClient.delete(`/v1/meal-plans/entries/${entryId}`)
  return data
}

export const verifyMealPlan = async (planId, params = {}) => {
  const { data } = await apiClient.get(`/v1/meal-plans/${planId}/verify`, { params })
  return data
}

export const updateShoppingFromPlan = async (planId, params = {}) => {
  const { data } = await apiClient.post(`/v1/meal-plans/${planId}/update-shopping`, null, { params })
  return data
}

// ── Reviews API (manual verification queue) ────────────────────────

export const listPendingReviews = async () => {
  const { data } = await apiClient.get('/v1/reviews/pending')
  return data
}

export const resolveReview = async (reviewId, action) => {
  const { data } = await apiClient.post(`/v1/reviews/${reviewId}/${action}`)
  return data
}

// ── Inventory Flags API (user-reported item issues) ────────────────

export const flagInventoryItem = async (itemId, payload) => {
  const { data } = await apiClient.post(`/v1/inventory/${itemId}/flag`, payload)
  return data
}

export const listFlags = async (status = 'open', limit = 50) => {
  const { data } = await apiClient.get('/v1/inventory/flags', { params: { status, limit } })
  return data
}

export const listItemFlags = async (itemId) => {
  const { data } = await apiClient.get(`/v1/inventory/${itemId}/flags`)
  return data
}

export const resolveFlag = async (flagId, resolutionNote = '') => {
  const { data } = await apiClient.post(`/v1/inventory/flags/${flagId}/resolve`, { resolution_note: resolutionNote })
  return data
}

export default apiClient
