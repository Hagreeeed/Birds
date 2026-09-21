import * as SecureStore from 'expo-secure-store';
import { File } from 'expo-file-system';

export type SpeciesSummary = {
  id: number;
  latinName: string;
  commonName?: string;
  commonNameUa?: string;
  conservationStatus?: string;
  photoUrl?: string | null;
};

export type Species = SpeciesSummary & {
  orderNameUa?: string;
  familyNameUa?: string;
  descriptionUa?: string;
  funFactsUa?: string;
  habitatUa?: string;
  sizeCategory?: string;
  migratory?: boolean;
  wikiUrl?: string;
  photos: string[];
};

export type Tokens = {
  accessToken: string;
  refreshToken: string;
  email: string;
  nickname?: string | null;
};

export type StoredSession = {
  accessToken: string | null;
  email: string | null;
  nickname: string | null;
};

export type ProfileData = {
  email: string;
  nickname?: string | null;
  createdAt: string;
  recognitionCount: number;
  searchCount: number;
  viewCount: number;
  speciesCount: number;
  activeDays: number;
};

export type PredictionDecision = {
  status: 'confident' | 'uncertain' | string;
  reason: string;
};

export type Recognition = {
  historyId?: string;
  decision: PredictionDecision;
  confidence?: number;
  winner?: Species | null;
  alternatives: Species[];
  modelRuns: unknown[];
};

export type SearchHistoryItem = {
  type: 'search';
  id: string;
  createdAt: string;
  query: string;
  resultCount: number;
};

export type RecognitionHistoryItem = {
  type: 'recognition';
  id: string;
  createdAt: string;
  decisionStatus: string;
  confidence?: number | null;
  winner?: Species | null;
  selected?: Species | null;
  thumbnailBase64?: string | null;
  aiSnapshot?: unknown;
};

export type ViewedHistoryItem = {
  type: 'viewed';
  id: string;
  createdAt: string;
  species: Species;
};

export type HistoryItem = RecognitionHistoryItem | ViewedHistoryItem;

export type ImageUpload = {
  uri: string;
  fileName?: string | null;
  mimeType?: string | null;
};

type ErrorPayload = {
  message?: string;
  detail?: string;
  error?: string;
};

const storageKeys = {
  access: 'birds-access',
  refresh: 'birds-refresh',
  email: 'birds-email',
  nickname: 'birds-nickname',
} as const;

const configuredBaseUrl = process.env.EXPO_PUBLIC_API_URL ?? 'http://localhost:8080';
const baseUrl = configuredBaseUrl.replace(/\/$/, '');

let accessToken: string | null = null;
let refreshToken: string | null = null;
let refreshRequest: Promise<boolean> | null = null;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

function mediaUrl(url?: string | null): string | undefined {
  if (!url) return undefined;
  if (/^(?:https?:|data:)/i.test(url)) return url;
  return baseUrl + (url.startsWith('/') ? url : `/${url}`);
}

function hydrateSummary(bird: SpeciesSummary): SpeciesSummary {
  return { ...bird, photoUrl: mediaUrl(bird.photoUrl) };
}

function hydrateSpecies(bird: Species): Species {
  return {
    ...hydrateSummary(bird),
    ...bird,
    photoUrl: mediaUrl(bird.photoUrl),
    photos: bird.photos.map(photo => mediaUrl(photo)).filter((photo): photo is string => Boolean(photo)),
  };
}

function hydrateRecognition(response: Recognition): Recognition {
  return {
    ...response,
    winner: response.winner ? hydrateSpecies(response.winner) : response.winner,
    alternatives: response.alternatives.map(hydrateSpecies),
  };
}

function hydrateHistoryItem(item: HistoryItem): HistoryItem {
  if (item.type === 'viewed') return { ...item, species: hydrateSpecies(item.species) };
  return {
    ...item,
    winner: item.winner ? hydrateSpecies(item.winner) : item.winner,
    selected: item.selected ? hydrateSpecies(item.selected) : item.selected,
  };
}

export async function loadTokens(): Promise<StoredSession> {
  const [storedAccess, storedRefresh, email, nickname] = await Promise.all([
    SecureStore.getItemAsync(storageKeys.access),
    SecureStore.getItemAsync(storageKeys.refresh),
    SecureStore.getItemAsync(storageKeys.email),
    SecureStore.getItemAsync(storageKeys.nickname),
  ]);
  accessToken = storedAccess;
  refreshToken = storedRefresh;
  return { accessToken, email, nickname };
}

export async function storeTokens(tokens?: Tokens): Promise<void> {
  accessToken = tokens?.accessToken ?? null;
  refreshToken = tokens?.refreshToken ?? null;

  if (!tokens) {
    await Promise.all(Object.values(storageKeys).map(key => SecureStore.deleteItemAsync(key)));
    return;
  }

  await Promise.all([
    SecureStore.setItemAsync(storageKeys.access, tokens.accessToken),
    SecureStore.setItemAsync(storageKeys.refresh, tokens.refreshToken),
    SecureStore.setItemAsync(storageKeys.email, tokens.email),
    tokens.nickname
      ? SecureStore.setItemAsync(storageKeys.nickname, tokens.nickname)
      : SecureStore.deleteItemAsync(storageKeys.nickname),
  ]);
}

async function responseError(response: Response): Promise<ApiError> {
  const fallback = `HTTP ${response.status}`;
  const contentType = response.headers.get('content-type') ?? '';

  if (contentType.includes('application/json')) {
    try {
      const payload = await response.json() as ErrorPayload;
      return new ApiError(payload.message || payload.detail || payload.error || fallback, response.status);
    } catch {
      return new ApiError(fallback, response.status);
    }
  }

  const message = await response.text();
  return new ApiError(message || fallback, response.status);
}

async function refreshSession(): Promise<boolean> {
  if (!refreshToken) return false;
  if (refreshRequest) return refreshRequest;

  refreshRequest = (async () => {
    const response = await fetch(`${baseUrl}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refreshToken }),
    });

    if (!response.ok) {
      await storeTokens();
      return false;
    }

    await storeTokens(await response.json() as Tokens);
    return true;
  })().catch(async () => {
    await storeTokens();
    return false;
  }).finally(() => {
    refreshRequest = null;
  });

  return refreshRequest;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === 'string') {
    headers.set('Content-Type', 'application/json');
  }
  if (accessToken) {
    headers.set('Authorization', `Bearer ${accessToken}`);
  }

  const send = () => fetch(baseUrl + path, { ...init, headers });
  let response = await send();

  if (response.status === 401 && !path.startsWith('/api/auth/') && await refreshSession()) {
    headers.set('Authorization', `Bearer ${accessToken}`);
    response = await send();
  }

  if (!response.ok) {
    throw await responseError(response);
  }
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export const api = {
  login: (email: string, password: string) =>
    request<Tokens>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  register: (email: string, password: string, nickname: string) =>
    request<Tokens>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, nickname }),
    }),

  logout: async () => {
    const token = refreshToken;
    try {
      if (token) {
        await request<void>('/api/auth/logout', {
          method: 'POST',
          body: JSON.stringify({ refreshToken: token }),
        });
      }
    } catch {
      // Local logout must still succeed if the server is temporarily unavailable.
    } finally {
      await storeTokens();
    }
  },

  search: async (query: string, save = true) => {
    const result = await request<SpeciesSummary[]>(
      `/api/species/search?q=${encodeURIComponent(query)}&save=${save}`,
    );
    return result.map(hydrateSummary);
  },

  species: async (id: number) =>
    hydrateSpecies(await request<Species>(`/api/species/${id}`)),

  history: async () =>
    (await request<HistoryItem[]>('/api/history')).map(hydrateHistoryItem),

  clearHistory: () => request<void>('/api/history', { method: 'DELETE' }),

  viewSpecies: (speciesId: number) => request<void>(`/api/history/views/${speciesId}`, { method: 'POST' }),

  profile: () => request<ProfileData>('/api/profile'),

  updateProfile: async (nickname: string) => {
    const profile = await request<ProfileData>('/api/profile', { method: 'PATCH', body: JSON.stringify({ nickname }) });
    await SecureStore.setItemAsync(storageKeys.nickname, profile.nickname ?? '');
    return profile;
  },

  select: async (id: string, speciesId: number) => {
    const result = await request<RecognitionHistoryItem>(
      `/api/history/recognitions/${id}/selection`,
      {
        method: 'PATCH',
        body: JSON.stringify({ speciesId }),
      },
    );
    return hydrateHistoryItem(result) as RecognitionHistoryItem;
  },

  recognize: async (asset: ImageUpload) => {
    const file = new File(asset.uri);
    if (!file.exists || file.size === 0) throw new ApiError('Вибране фото порожнє або недоступне', 422);
    const body = new FormData();
    body.append('file', file);
    const result = await request<Recognition>('/api/recognitions', { method: 'POST', body });
    return hydrateRecognition(result);
  },
};
