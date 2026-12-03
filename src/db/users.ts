import { and, desc, eq } from 'drizzle-orm';
import { db } from './index.ts';
import { eqProfiles, users, userSpeakers } from './schema.ts';

export interface SaveProfileInput {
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

export interface SaveSpeakerInput {
  slug: string;
  modelName: string;
  brand: string;
  category: string;
  confidenceLevel: string;
  dataSource: string;
  claimedPmpoLabel: string | null;
  freqMinHz: number;
  freqMaxHz: number;
  impedanceOhms: number;
  powerRmsWatts: number;
  driverType: string;
  enclosureType: string;
  notes: string;
}

export async function getOrCreateUser(uid: string, email: string) {
  try {
    const result = await db
      .insert(users)
      .values({
        uid,
        email,
      })
      .onConflictDoUpdate({
        target: users.uid,
        set: {
          email,
        },
      })
      .returning();

    return result[0];
  } catch (error) {
    console.error('Failed to upsert user:', error);
    throw new Error('Unable to synchronize user account.', { cause: error });
  }
}

export async function getUserProfiles(uid: string) {
  try {
    return await db
      .select({
        id: eqProfiles.id,
        clientProfileId: eqProfiles.clientProfileId,
        name: eqProfiles.name,
        speakerId: eqProfiles.speakerId,
        speakerName: eqProfiles.speakerName,
        presetId: eqProfiles.presetId,
        userBandOffsets: eqProfiles.userBandOffsets,
        micBandOffsets: eqProfiles.micBandOffsets,
        bassDb: eqProfiles.bassDb,
        trebleDb: eqProfiles.trebleDb,
        stereoWidthPct: eqProfiles.stereoWidthPct,
        hpfEnabled: eqProfiles.hpfEnabled,
        limiterEnabled: eqProfiles.limiterEnabled,
        createdAt: eqProfiles.createdAt,
      })
      .from(eqProfiles)
      .innerJoin(users, eq(eqProfiles.userId, users.id))
      .where(eq(users.uid, uid))
      .orderBy(desc(eqProfiles.createdAt));
  } catch (error) {
    console.error('Database query failed (getUserProfiles):', error);
    throw new Error('Unable to load saved profiles.', { cause: error });
  }
}

export async function saveUserProfile(uid: string, email: string, input: SaveProfileInput) {
  try {
    const user = await getOrCreateUser(uid, email);
    const inserted = await db
      .insert(eqProfiles)
      .values({
        userId: user.id,
        clientProfileId: input.clientProfileId,
        name: input.name,
        speakerId: input.speakerId,
        speakerName: input.speakerName,
        presetId: input.presetId,
        userBandOffsets: input.userBandOffsets,
        micBandOffsets: input.micBandOffsets,
        bassDb: input.bassDb,
        trebleDb: input.trebleDb,
        stereoWidthPct: input.stereoWidthPct,
        hpfEnabled: input.hpfEnabled,
        limiterEnabled: input.limiterEnabled,
      })
      .returning();

    return inserted[0];
  } catch (error) {
    console.error('Database write failed (saveUserProfile):', error);
    throw new Error('Unable to save profile.', { cause: error });
  }
}

export async function deleteUserProfile(uid: string, profileId: number) {
  try {
    const owner = await db
      .select({ id: users.id })
      .from(users)
      .where(eq(users.uid, uid))
      .limit(1);

    if (owner.length === 0) {
      return false;
    }

    const deleted = await db
      .delete(eqProfiles)
      .where(and(eq(eqProfiles.id, profileId), eq(eqProfiles.userId, owner[0].id)))
      .returning({ id: eqProfiles.id });

    return deleted.length > 0;
  } catch (error) {
    console.error('Database delete failed (deleteUserProfile):', error);
    throw new Error('Unable to delete profile.', { cause: error });
  }
}

export async function getUserSpeakers(uid: string) {
  try {
    return await db
      .select({
        id: userSpeakers.id,
        slug: userSpeakers.slug,
        modelName: userSpeakers.modelName,
        brand: userSpeakers.brand,
        category: userSpeakers.category,
        confidenceLevel: userSpeakers.confidenceLevel,
        dataSource: userSpeakers.dataSource,
        claimedPmpoLabel: userSpeakers.claimedPmpoLabel,
        freqMinHz: userSpeakers.freqMinHz,
        freqMaxHz: userSpeakers.freqMaxHz,
        impedanceOhms: userSpeakers.impedanceOhms,
        powerRmsWatts: userSpeakers.powerRmsWatts,
        driverType: userSpeakers.driverType,
        enclosureType: userSpeakers.enclosureType,
        notes: userSpeakers.notes,
        createdAt: userSpeakers.createdAt,
      })
      .from(userSpeakers)
      .innerJoin(users, eq(userSpeakers.userId, users.id))
      .where(eq(users.uid, uid))
      .orderBy(desc(userSpeakers.createdAt));
  } catch (error) {
    console.error('Database query failed (getUserSpeakers):', error);
    throw new Error('Unable to load custom speakers.', { cause: error });
  }
}

export async function saveUserSpeaker(uid: string, email: string, input: SaveSpeakerInput) {
  try {
    const user = await getOrCreateUser(uid, email);
    const inserted = await db
      .insert(userSpeakers)
      .values({
        userId: user.id,
        slug: input.slug,
        modelName: input.modelName,
        brand: input.brand,
        category: input.category,
        confidenceLevel: input.confidenceLevel,
        dataSource: input.dataSource,
        claimedPmpoLabel: input.claimedPmpoLabel,
        freqMinHz: input.freqMinHz,
        freqMaxHz: input.freqMaxHz,
        impedanceOhms: input.impedanceOhms,
        powerRmsWatts: input.powerRmsWatts,
        driverType: input.driverType,
        enclosureType: input.enclosureType,
        notes: input.notes,
      })
      .returning();

    return inserted[0];
  } catch (error) {
    console.error('Database write failed (saveUserSpeaker):', error);
    throw new Error('Unable to save custom speaker.', { cause: error });
  }
}

export async function deleteUserSpeaker(uid: string, speakerDbId: number) {
  try {
    const owner = await db
      .select({ id: users.id })
      .from(users)
      .where(eq(users.uid, uid))
      .limit(1);

    if (owner.length === 0) {
      return false;
    }

    const deleted = await db
      .delete(userSpeakers)
      .where(and(eq(userSpeakers.id, speakerDbId), eq(userSpeakers.userId, owner[0].id)))
      .returning({ id: userSpeakers.id });

    return deleted.length > 0;
  } catch (error) {
    console.error('Database delete failed (deleteUserSpeaker):', error);
    throw new Error('Unable to delete custom speaker.', { cause: error });
  }
}
