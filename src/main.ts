import { onAuthStateChanged, signInWithPopup, signOut, type User } from 'firebase/auth';
import { auth, googleAuthProvider, isFirebaseConfigured } from './lib/firebase';

export interface CloudUserInfo {
  uid: string;
  email: string;
  displayName: string;
}

export interface CloudProfilePayload {
  clientProfileId: string;
  name: string;
  speakerId: string;
  speakerName: string;
  presetId: string;
  userBandOffsets: number[];
  micBandOffsets: number[];
  bassDb: number;
  trebleDb: number;
  stereoWidthPct: number;
  hpfEnabled: boolean;
  limiterEnabled: boolean;
}

export interface CloudSpeakerPayload {
  modelName: string;
  brand: string;
  claimedPmpoLabel: string | null;
  freqMinHz: number;
  freqMaxHz: number;
  impedanceOhms: number;
  powerRmsWatts: number;
  driverType: string;
  enclosureType: string;
}

interface CloudBridge {
  getCurrentUser: () => CloudUserInfo | null;
  subscribeAuth: (listener: (user: CloudUserInfo | null) => void) => () => void;
  signInWithGoogle: () => Promise<CloudUserInfo | null>;
  signOutUser: () => Promise<void>;
  fetchProfiles: () => Promise<unknown[]>;
  saveProfile: (payload: CloudProfilePayload) => Promise<unknown>;
  deleteProfile: (id: number) => Promise<void>;
  fetchCustomSpeakers: () => Promise<unknown[]>;
  saveCustomSpeaker: (payload: CloudSpeakerPayload) => Promise<unknown>;
  deleteCustomSpeaker: (id: number) => Promise<void>;
}

declare global {
  interface Window {
    OpenSpeakerCloudBridge?: CloudBridge;
  }
}

let activeFirebaseUser: User | null = null;
const authListeners = new Set<(user: CloudUserInfo | null) => void>();

function toUserInfo(user: User | null): CloudUserInfo | null {
  if (!user) return null;
  return {
    uid: user.uid,
    email: user.email || '',
    displayName: user.displayName || '',
  };
}

if (isFirebaseConfigured && auth && googleAuthProvider) {
  const firebaseAuth = auth;
  const provider = googleAuthProvider;

  onAuthStateChanged(firebaseAuth, (user) => {
    activeFirebaseUser = user;
    const info = toUserInfo(user);
    authListeners.forEach((listener) => listener(info));
  });

  const authorizedFetch = async (url: string, options: RequestInit = {}): Promise<Response> => {
    const user = firebaseAuth.currentUser || activeFirebaseUser;
    if (!user) {
      throw new Error('Debes iniciar sesión para sincronizar tus ajustes.');
    }

    const idToken = await user.getIdToken();
    const headers = new Headers(options.headers || {});
    headers.set('Authorization', `Bearer ${idToken}`);
    if (options.body && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }

    return fetch(url, {
      ...options,
      headers,
    });
  };

  const bridge: CloudBridge = {
    getCurrentUser() {
      return toUserInfo(firebaseAuth.currentUser || activeFirebaseUser);
    },

    subscribeAuth(listener) {
      authListeners.add(listener);
      listener(toUserInfo(firebaseAuth.currentUser || activeFirebaseUser));
      return () => {
        authListeners.delete(listener);
      };
    },

    async signInWithGoogle() {
      const cred = await signInWithPopup(firebaseAuth, provider);
      activeFirebaseUser = cred.user;
      return toUserInfo(cred.user);
    },

    async signOutUser() {
      await signOut(firebaseAuth);
      activeFirebaseUser = null;
    },

    async fetchProfiles() {
      const res = await authorizedFetch('/api/profiles');
      if (!res.ok) {
        throw new Error('No se pudieron cargar los perfiles guardados.');
      }
      const data = await res.json();
      return Array.isArray(data.profiles) ? data.profiles : [];
    },

    async saveProfile(payload) {
      const res = await authorizedFetch('/api/profiles', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error('No se pudo guardar el perfil en tu cuenta.');
      }
      const data = await res.json();
      return data.profile;
    },

    async deleteProfile(id) {
      const res = await authorizedFetch(`/api/profiles/${id}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        throw new Error('No se pudo eliminar el perfil.');
      }
    },

    async fetchCustomSpeakers() {
      const res = await authorizedFetch('/api/speakers/custom');
      if (!res.ok) {
        throw new Error('No se pudieron cargar las bocinas personalizadas.');
      }
      const data = await res.json();
      return Array.isArray(data.speakers) ? data.speakers : [];
    },

    async saveCustomSpeaker(payload) {
      const res = await authorizedFetch('/api/speakers/custom', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        throw new Error('No se pudo guardar la bocina personalizada.');
      }
      const data = await res.json();
      return data.speaker;
    },

    async deleteCustomSpeaker(id) {
      const res = await authorizedFetch(`/api/speakers/custom/${id}`, {
        method: 'DELETE',
      });
      if (!res.ok) {
        throw new Error('No se pudo eliminar la bocina personalizada.');
      }
    },
  };

  window.OpenSpeakerCloudBridge = bridge;
  window.dispatchEvent(new CustomEvent('open-speaker-cloud-ready'));
}
