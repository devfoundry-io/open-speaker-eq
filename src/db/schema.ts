import { relations } from 'drizzle-orm';
import {
  boolean,
  integer,
  jsonb,
  pgTable,
  real,
  serial,
  text,
  timestamp,
} from 'drizzle-orm/pg-core';

export const users = pgTable('users', {
  id: serial('id').primaryKey(),
  uid: text('uid').notNull().unique(),
  email: text('email').notNull(),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const userSpeakers = pgTable('user_speakers', {
  id: serial('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  slug: text('slug').notNull(),
  modelName: text('model_name').notNull(),
  brand: text('brand').notNull(),
  category: text('category').notNull(),
  confidenceLevel: text('confidence_level').notNull().default('estimado'),
  dataSource: text('data_source').notNull(),
  claimedPmpoLabel: text('claimed_pmpo_label'),
  freqMinHz: real('freq_min_hz').notNull(),
  freqMaxHz: real('freq_max_hz').notNull(),
  impedanceOhms: real('impedance_ohms').notNull(),
  powerRmsWatts: real('power_rms_watts').notNull(),
  driverType: text('driver_type').notNull(),
  enclosureType: text('enclosure_type').notNull(),
  notes: text('notes').notNull().default(''),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const eqProfiles = pgTable('eq_profiles', {
  id: serial('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  clientProfileId: text('client_profile_id').notNull(),
  name: text('name').notNull(),
  speakerId: text('speaker_id').notNull(),
  speakerName: text('speaker_name').notNull(),
  presetId: text('preset_id').notNull().default('flat_target'),
  userBandOffsets: jsonb('user_band_offsets').$type<number[]>().notNull(),
  micBandOffsets: jsonb('mic_band_offsets').$type<number[]>().notNull(),
  bassDb: real('bass_db').notNull().default(0),
  trebleDb: real('treble_db').notNull().default(0),
  stereoWidthPct: integer('stereo_width_pct').notNull().default(100),
  hpfEnabled: boolean('hpf_enabled').notNull().default(true),
  limiterEnabled: boolean('limiter_enabled').notNull().default(true),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const usersRelations = relations(users, ({ many }) => ({
  speakers: many(userSpeakers),
  profiles: many(eqProfiles),
}));

export const userSpeakersRelations = relations(userSpeakers, ({ one }) => ({
  owner: one(users, {
    fields: [userSpeakers.userId],
    references: [users.id],
  }),
}));

export const eqProfilesRelations = relations(eqProfiles, ({ one }) => ({
  owner: one(users, {
    fields: [eqProfiles.userId],
    references: [users.id],
  }),
}));
