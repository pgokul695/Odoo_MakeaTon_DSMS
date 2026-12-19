export type InstructorGender =
  | "woman"
  | "man"
  | "non_binary"
  | "another_identity"
  | "prefer_not_to_disclose"
  | "not_specified";

export type InstructorPreference = "no_preference" | "prefer_woman" | "woman_only";

export const INSTRUCTOR_GENDER_OPTIONS: ReadonlyArray<{
  value: InstructorGender;
  label: string;
}> = [
  { value: "not_specified", label: "Not specified" },
  { value: "woman", label: "Woman" },
  { value: "man", label: "Man" },
  { value: "non_binary", label: "Non-binary" },
  { value: "another_identity", label: "Another identity" },
  { value: "prefer_not_to_disclose", label: "Prefer not to disclose" },
];

export const INSTRUCTOR_PREFERENCE_OPTIONS: ReadonlyArray<{
  value: InstructorPreference;
  label: string;
  hint: string;
}> = [
  {
    value: "no_preference",
    label: "No preference",
    hint: "Any qualified instructor can be assigned.",
  },
  {
    value: "prefer_woman",
    label: "Prefer a woman instructor",
    hint: "Prioritize women instructors; alternatives require confirmation.",
  },
  {
    value: "woman_only",
    label: "Woman instructor only",
    hint: "Strictly assign only instructors who identify as women.",
  },
];

export const TRAINING_CATEGORY_OPTIONS: ReadonlyArray<{
  value: string;
  label: string;
}> = [
  { value: "manual_car", label: "Manual car" },
  { value: "automatic_car", label: "Automatic car" },
  { value: "scooter", label: "Scooter" },
  { value: "geared_motorcycle", label: "Geared motorcycle" },
  { value: "heavy_vehicle", label: "Heavy vehicle" },
];

export const WEEKDAY_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "mon", label: "Mon" },
  { value: "tue", label: "Tue" },
  { value: "wed", label: "Wed" },
  { value: "thu", label: "Thu" },
  { value: "fri", label: "Fri" },
  { value: "sat", label: "Sat" },
  { value: "sun", label: "Sun" },
];

export const SHIFT_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "morning", label: "Morning (06:00–12:00)" },
  { value: "afternoon", label: "Afternoon (12:00–17:00)" },
  { value: "evening", label: "Evening (17:00–20:00)" },
  { value: "weekend", label: "Weekend" },
];

export function formatGenderLabel(gender: string | null | undefined): string {
  const found = INSTRUCTOR_GENDER_OPTIONS.find((o) => o.value === gender);
  return found ? found.label : "Not specified";
}

export function formatPreferenceLabel(pref: string | null | undefined): string {
  const found = INSTRUCTOR_PREFERENCE_OPTIONS.find((o) => o.value === pref);
  return found ? found.label : "No preference";
}
