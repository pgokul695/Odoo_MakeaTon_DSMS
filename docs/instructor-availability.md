# Instructor Qualifications, Shifts & Availability

- **Qualifications (`InstructorQualification`)**: Tracks `vehicle_category`, `qualification_code`, `valid_upto`, and `review_status`.
- **Recurring Shifts (`InstructorShift`)**: Weekly recurring windows (`day_of_week` 0–6, `start_time`, `end_time`, `shift_label`) validated against overlaps per day.
- **Leave & Exceptions (`InstructorAvailabilityException`)**: Instructors or staff report `planned_leave`, `sick_leave`, `emergency_absence`, `temporary_unavailability`, or `custom_availability`. Staff with `availability.manage` approve or reject via `POST /schools/{school_id}/instructors/exceptions/{exception_id}/review`.
- **UI**: `/availability` (`frontend/src/app/(protected)/availability/page.tsx`).
