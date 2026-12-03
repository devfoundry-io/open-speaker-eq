import 'dotenv/config';
import express from 'express';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
import {
  deleteUserProfile,
  deleteUserSpeaker,
  getUserProfiles,
  getUserSpeakers,
  saveUserProfile,
  saveUserSpeaker,
} from './src/db/users.ts';
import { requireAuth, type AuthRequest } from './src/middleware/auth.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const ALLOWED_PRESETS = new Set(['flat_target', 'music', 'voice', 'cinema', 'bass_safe']);
const ALLOWED_DRIVERS = new Set(['full_range', '2_way_woofer_tweeter']);
const ALLOWED_ENCLOSURES = new Set([
  'passive_radiator_compact',
  'bass_reflex_plastic',
  'bass_reflex_plastic_large',
]);

function normalizeBandArray(input: unknown): number[] | null {
  if (!Array.isArray(input) || input.length !== 10) {
    return null;
  }
  const normalized: number[] = [];
  for (const val of input) {
    const num = Number(val);
    if (!Number.isFinite(num)) {
      return null;
    }
    normalized.push(Math.max(-12, Math.min(12, Math.round(num * 2) / 2)));
  }
  return normalized;
}

function toSlug(text: string): string {
  return text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
    .slice(0, 64) || 'custom-speaker';
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '256kb' }));

  app.get('/api/health', (_req, res) => {
    res.json({ ok: true });
  });

  // Obtener perfiles de EQ guardados del usuario autenticado
  app.get('/api/profiles', requireAuth, async (req: AuthRequest, res) => {
    const uid = req.user?.uid;
    if (!uid) {
      return res.status(401).json({ error: 'Unauthorized' });
    }

    try {
      const rows = await getUserProfiles(uid);
      return res.json({ profiles: rows });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Unable to load profiles.';
      return res.status(500).json({ error: message });
    }
  });

  // Guardar nuevo perfil de EQ en Cloud SQL para el usuario autenticado
  app.post('/api/profiles', requireAuth, async (req: AuthRequest, res) => {
    const uid = req.user?.uid;
    const email = req.user?.email || '';
    if (!uid) {
      return res.status(401).json({ error: 'Unauthorized' });
    }

    const body = req.body ?? {};
    const name = typeof body.name === 'string' ? body.name.trim().slice(0, 60) : '';
    const speakerId = typeof body.speakerId === 'string' ? body.speakerId.trim().slice(0, 100) : '';
    const speakerName = typeof body.speakerName === 'string' ? body.speakerName.trim().slice(0, 160) : '';
    const clientProfileId =
      typeof body.clientProfileId === 'string' && body.clientProfileId.trim()
        ? body.clientProfileId.trim().slice(0, 80)
        : String(Date.now());
    const presetId =
      typeof body.presetId === 'string' && ALLOWED_PRESETS.has(body.presetId)
        ? body.presetId
        : 'flat_target';

    const userBandOffsets = normalizeBandArray(body.userBandOffsets);
    const micBandOffsets = normalizeBandArray(body.micBandOffsets ?? new Array(10).fill(0));
    const bassDb = Number(body.bassDb ?? 0);
    const trebleDb = Number(body.trebleDb ?? 0);
    const stereoWidthPct = Math.round(Number(body.stereoWidthPct ?? 100));

    if (!name || !speakerId || !speakerName || !userBandOffsets || !micBandOffsets) {
      return res.status(400).json({ error: 'Invalid profile payload.' });
    }
    if (!Number.isFinite(bassDb) || !Number.isFinite(trebleDb) || !Number.isFinite(stereoWidthPct)) {
      return res.status(400).json({ error: 'Invalid tone or stereo values.' });
    }

    try {
      const created = await saveUserProfile(uid, email, {
        clientProfileId,
        name,
        speakerId,
        speakerName,
        presetId,
        userBandOffsets,
        micBandOffsets,
        bassDb: Math.max(-6, Math.min(6, bassDb)),
        trebleDb: Math.max(-6, Math.min(6, trebleDb)),
        stereoWidthPct: Math.max(50, Math.min(150, stereoWidthPct)),
        hpfEnabled: body.hpfEnabled !== false,
        limiterEnabled: body.limiterEnabled !== false,
      });
      return res.status(201).json({ profile: created });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Unable to save profile.';
      return res.status(500).json({ error: message });
    }
  });

  // Eliminar un perfil guardado perteneciente al usuario autenticado
  app.delete('/api/profiles/:id', requireAuth, async (req: AuthRequest, res) => {
    const uid = req.user?.uid;
    if (!uid) {
      return res.status(401).json({ error: 'Unauthorized' });
    }

    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: 'Invalid profile ID.' });
    }

    try {
      const deleted = await deleteUserProfile(uid, id);
      if (!deleted) {
        return res.status(404).json({ error: 'Profile not found.' });
      }
      return res.json({ deleted: true, id });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Unable to delete profile.';
      return res.status(500).json({ error: message });
    }
  });

  // Obtener bocinas personalizadas del usuario autenticado
  app.get('/api/speakers/custom', requireAuth, async (req: AuthRequest, res) => {
    const uid = req.user?.uid;
    if (!uid) {
      return res.status(401).json({ error: 'Unauthorized' });
    }

    try {
      const rows = await getUserSpeakers(uid);
      return res.json({ speakers: rows });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Unable to load custom speakers.';
      return res.status(500).json({ error: message });
    }
  });

  // Guardar bocina personalizada ingresada manualmente
  app.post('/api/speakers/custom', requireAuth, async (req: AuthRequest, res) => {
    const uid = req.user?.uid;
    const email = req.user?.email || '';
    if (!uid) {
      return res.status(401).json({ error: 'Unauthorized' });
    }

    const body = req.body ?? {};
    const modelName = typeof body.modelName === 'string' ? body.modelName.trim().slice(0, 140) : '';
    const brand = typeof body.brand === 'string' ? body.brand.trim().slice(0, 80) : 'Genérica';
    const freqMinHz = Number(body.freqMinHz);
    const freqMaxHz = Number(body.freqMaxHz);
    const impedanceOhms = Number(body.impedanceOhms);
    const powerRmsWatts = Number(body.powerRmsWatts);
    const driverType =
      typeof body.driverType === 'string' && ALLOWED_DRIVERS.has(body.driverType)
        ? body.driverType
        : 'full_range';
    const enclosureType =
      typeof body.enclosureType === 'string' && ALLOWED_ENCLOSURES.has(body.enclosureType)
        ? body.enclosureType
        : 'passive_radiator_compact';
    const claimedPmpoLabel =
      typeof body.claimedPmpoLabel === 'string' && body.claimedPmpoLabel.trim()
        ? body.claimedPmpoLabel.trim().slice(0, 120)
        : null;

    if (!modelName || modelName.length < 2) {
      return res.status(400).json({ error: 'Speaker model name is required.' });
    }
    if (
      !Number.isFinite(freqMinHz) || freqMinHz < 30 || freqMinHz > 300 ||
      !Number.isFinite(freqMaxHz) || freqMaxHz < 8000 || freqMaxHz > 24000 ||
      freqMaxHz <= freqMinHz ||
      !Number.isFinite(powerRmsWatts) || powerRmsWatts < 1 || powerRmsWatts > 500 ||
      !Number.isFinite(impedanceOhms) || impedanceOhms < 2 || impedanceOhms > 16
    ) {
      return res.status(400).json({ error: 'Speaker physical specifications are out of valid bounds.' });
    }

    const category =
      enclosureType === 'bass_reflex_plastic_large'
        ? 'party_trolley'
        : enclosureType === 'bass_reflex_plastic'
          ? 'tower_subwoofer'
          : 'compact_portable';

    try {
      const created = await saveUserSpeaker(uid, email, {
        slug: toSlug(modelName),
        modelName,
        brand: brand || 'Genérica',
        category,
        confidenceLevel: 'estimado',
        dataSource: 'Ingreso manual del usuario en Open Speaker EQ',
        claimedPmpoLabel,
        freqMinHz,
        freqMaxHz,
        impedanceOhms,
        powerRmsWatts,
        driverType,
        enclosureType,
        notes:
          'Perfil ingresado manualmente; los cálculos DSP ignoran cifras PMPO y protegen la excursión del parlante.',
      });
      return res.status(201).json({ speaker: created });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Unable to save custom speaker.';
      return res.status(500).json({ error: message });
    }
  });

  // Eliminar una bocina personalizada perteneciente al usuario autenticado
  app.delete('/api/speakers/custom/:id', requireAuth, async (req: AuthRequest, res) => {
    const uid = req.user?.uid;
    if (!uid) {
      return res.status(401).json({ error: 'Unauthorized' });
    }

    const id = Number(req.params.id);
    if (!Number.isInteger(id) || id <= 0) {
      return res.status(400).json({ error: 'Invalid speaker ID.' });
    }

    try {
      const deleted = await deleteUserSpeaker(uid, id);
      if (!deleted) {
        return res.status(404).json({ error: 'Custom speaker not found.' });
      }
      return res.json({ deleted: true, id });
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : 'Unable to delete custom speaker.';
      return res.status(500).json({ error: message });
    }
  });

  if (process.env.NODE_ENV === 'production') {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      const indexFile = path.join(distDir, 'index.html');
      if (fs.existsSync(indexFile)) {
        res.sendFile(indexFile);
      } else {
        res.status(404).send('Build output not found.');
      }
    });
  } else {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  }

  const port = Number(process.env.PORT || 3000);
  app.listen(port, '0.0.0.0', () => {
    console.log(`Open Speaker EQ server listening on http://localhost:${port}`);
  });
}

startServer().catch((err) => {
  console.error('Failed to start server:', err);
  process.exit(1);
});
