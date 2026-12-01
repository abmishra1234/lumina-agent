export type Intensity = "subtle" | "balanced" | "bold";

export interface Deficiency {
  id: string;
  type: string;
  category: string;
  label: string;
  severity: number;
  region: string;
  explanation: string;
  suggested_skills: string[];
  available: boolean;
  est_gain: number;
  source: string;
}

export interface HealthReport {
  overall_score: number;
  scene_type: string;
  people_count: number;
  deficiencies: Deficiency[];
  top_issues: string[];
  auto_best: string[];
  source: string;
  policy_note?: string;
}

export interface Critic {
  quality: number;
  quality_gain: number;
  identity: number | null;
  passes: boolean;
  rank: number;
  reasons: string[];
}

export interface Candidate {
  image_id: string;
  label: string;
  critic: Critic;
  steps: { task: string; label: string; skill: string | null; fallback_used: boolean; ms: number; cache?: string[] }[];
  what_changed: string;
  scale?: number;          // strength multiplier this candidate was rendered at
}

/** One step's fine-tune settings, sent to /preview. */
export interface StepAdjustment {
  index: number;
  enabled: boolean;
  strength: number;                      // 0..1
  controls: Record<string, number>;      // 0..2 multipliers, 1 = as designed
}

export interface PreviewResult {
  image_id: string;
  critic: Critic;
  what_changed: string;
  notes: string[];
  final: boolean;
}

export interface PlanStep {
  task: string;
  label: string;
  intensity: Intensity;
  strength: number;
  skill: string;
  skill_name: string;
  tier: "device" | "cloud";
  model: string;
  est_latency_ms: number;
  reasons: string[];
}

export interface Plan {
  steps: PlanStep[];
  skipped: { task: string; label: string; reasons: string[] }[];
  est_total_ms: number;
  uses_cloud: boolean;
}

export interface Version {
  id: string;
  parent: string | null;
  label: string;
  summary: string;
  quality?: number;
  rating?: number;
}

export interface Selection {
  id: string;
  intensity: Intensity;
  params?: Record<string, unknown>;
}

export interface StoryVariant {
  tone: string;
  platforms: Record<string, { caption: string; hashtags?: string[] }>;
  alt_text: string;
}

export interface SessionView {
  session_id: string;
  stage: "select" | "feedback" | "done" | "running";
  interrupt:
    | { stage: "select"; report: HealthReport; suggested: Selection[]; protected: string[]; iteration: number }
    | { stage: "feedback"; candidates: Candidate[]; best_index: number; plan: Plan; versions: Version[] }
    | null;
  original_id: string;
  current_id: string;
  versions: Version[];
  iteration: number;
  safety: { people_count: number; allow_identity_edits: boolean; source: string; notes?: string } | null;
  selections: Selection[];
  protected: string[];
  cloud_allowed: boolean;
  feedback_summary: string;
  suggest_finish: boolean;
  story: { variants: StoryVariant[]; source: string; aspects: Record<string, string[]> } | null;
  error: string | null;
  ttl_minutes: number;
}

export interface Capabilities {
  claude: boolean;
  gemini: boolean;
  agent_sdk: boolean;
  publish_dry_run: boolean;
  meta_oauth: boolean;
  linkedin_oauth: boolean;
  identity_threshold: number;
  ephemeral_ttl_minutes: number;
  taxonomy: Record<string, { category: string; label: string }>;
  creative: Record<string, { category: string; label: string }>;
  looks: Look[];
  controls: Record<string, { id: string; label: string }[]>;
}

/** A Dream Scene background: a built-in destination or the user's own upload. */
export interface BackgroundTemplate {
  key: string;
  name: string;
  place: string;
  source: "builtin" | "custom";
  ready: boolean;              // plate exists; built-ins are created once on first use
  palette: number[][] | null;  // placeholder colours until the plate exists
  prompt: string;
}

/** One-tap preset that bundles several refinements; any number can be combined. */
export interface Look {
  id: string;
  label: string;
  description: string;
  tasks: string[];
  needs_cloud: boolean;   // part of the look only runs on cloud models
  cloud_boost: boolean;   // cloud models make it better, but it works on-device
  identity: boolean;      // touches pose/face, so needs a single adult subject
}

export interface GapFeature {
  feature_id: string;
  feature: string;
  area: string;
  level: string;
  achievability: "A" | "B" | "C";
  achievability_text: string;
  change: string;
  observed_change?: string;
  confidence: number;
  magnitude?: Record<string, number[]>;
  time_weeks: number[];
  professional?: string;
}

export interface GapReport {
  features: GapFeature[];
  overall_weeks: number[];
  disclosure: string;
  class_legend: Record<string, string>;
}

export interface CoachPlan {
  id: string;
  targets: Record<string, any>;
  screening: { flags: string[]; gentle_only?: boolean; message: string };
  equipment: string;
  diet: string;
  days_per_week: number;
  weeks: { week: number; phase: string; start: string; sessions: { day: number; type: string; items: string[] }[]; milestones: string[] }[];
  meals: Record<string, string[]>;
  grooming: { feature: string; tip: string }[];
  lifestyle: string[];
  safety: string[];
  disclaimer: string;
  narrative: { summary: string; motivation: string; nutrition_tips: string[]; skin_grooming_tips: string[]; lifestyle_tips: string[]; source: string };
}

export interface CheckIn {
  date: string;
  weight_kg?: number;
  waist_cm?: number;
  sessions_done: number;
  note?: string;
}
