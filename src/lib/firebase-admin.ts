import fs from 'fs';
import path from 'path';
import { getApps, initializeApp } from 'firebase-admin/app';
import { getAuth, type Auth } from 'firebase-admin/auth';

function resolveProjectId(): string | undefined {
  const configPath = path.resolve(process.cwd(), 'firebase-applet-config.json');
  if (fs.existsSync(configPath)) {
    try {
      const parsed = JSON.parse(fs.readFileSync(configPath, 'utf-8')) as { projectId?: string };
      if (parsed?.projectId) return parsed.projectId;
    } catch {
      // Ignore malformed local config and fall back to env vars
    }
  }
  return (
    process.env.FIREBASE_PROJECT_ID ||
    process.env.GOOGLE_CLOUD_PROJECT ||
    process.env.GCP_PROJECT_ID ||
    undefined
  );
}

const projectId = resolveProjectId();

if (!getApps().length && projectId) {
  initializeApp({ projectId });
}

export const adminAuth: Auth | null = getApps().length > 0 ? getAuth() : null;
