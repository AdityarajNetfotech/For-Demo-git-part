// Single source of truth for role-aware post-login landing.
// Used by Login.submit, App.PublicOnly, and App.HomeRedirect.
const ROLE_LANDING = {
  compliance_officer: "/attestation",
  patient: "/portal",
  pharmacist: "/rx-queue",
  lab_tech: "/lab-entry",
  insurance: "/billing",
};

export function roleLanding(user) {
  if (!user) return "/dashboard";
  return ROLE_LANDING[user.role] || "/dashboard";
}
