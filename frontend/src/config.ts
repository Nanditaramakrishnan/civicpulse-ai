/** Build-time settings (Vite env vars). All of these end up in the public bundle. */

const demoEmail = import.meta.env.VITE_DEMO_EMAIL?.trim();
const demoPassword = import.meta.env.VITE_DEMO_PASSWORD?.trim();

/** The read-only demo account, or null to hide the demo button. */
export const DEMO = demoEmail && demoPassword ? { email: demoEmail, password: demoPassword } : null;

export const REPO_URL = "https://github.com/Nanditaramakrishnan/civicpulse-ai";
