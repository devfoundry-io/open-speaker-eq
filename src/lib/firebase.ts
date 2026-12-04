import { initializeApp, type FirebaseOptions } from 'firebase/app';
import { getAuth, GoogleAuthProvider, type Auth } from 'firebase/auth';

const configModules = import.meta.glob<{ default: FirebaseOptions }>(
  '../../firebase-applet-config.json',
  { eager: true }
);

const fileConfig = configModules['../../firebase-applet-config.json']?.default;

const envConfig: FirebaseOptions | null =
  import.meta.env.VITE_FIREBASE_API_KEY && import.meta.env.VITE_FIREBASE_PROJECT_ID
    ? {
        apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
        authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
        projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
        appId: import.meta.env.VITE_FIREBASE_APP_ID,
      }
    : null;

const resolvedConfig = fileConfig || envConfig;

export const isFirebaseConfigured = Boolean(resolvedConfig?.apiKey && resolvedConfig?.projectId);

const app = isFirebaseConfigured && resolvedConfig ? initializeApp(resolvedConfig) : null;

export const auth: Auth | null = app ? getAuth(app) : null;
export const googleAuthProvider: GoogleAuthProvider | null = app ? new GoogleAuthProvider() : null;
